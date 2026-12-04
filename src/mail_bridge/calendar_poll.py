"""The calendar half of a poll run (D50 (a)): read each calendar source and queue its changes.

Read-only. A source's last successful poll is its watermark in state.db; the events it saw are
kept as id, start and modified time only. Logs carry counts, never a title.
"""

from datetime import datetime, timedelta

from .config import Config, FeedConf
from .events import diff
from .fyi import build_calendar_body, calendar_subject
from .log import EventLog
from .poll import AuthExpired, NeverSignedIn, _queue_expiry
from .providers.ical_feed import FeedWait
from .state import State


def _fetch(cfg, state, cal, reader, log, now, end):
    """The source's events, or None when it could not be read (and why is recorded)."""
    try:
        return reader.fetch(now, end)
    except FeedWait:  # a feed's last try failed and it is too soon to ask again
        pass
    except NeverSignedIn:
        log.write("not_signed_in", calendar=cal.name)
    except AuthExpired:
        if state.mark_expired(cal.name, now):
            what = "feed" if isinstance(cal, FeedConf) else "calendar"
            _queue_expiry(cfg, state, cal.name, now, what=what)
        log.write("sign_in_expired", calendar=cal.name)
    except Exception as e:  # one source's failure never stops the others
        kind = getattr(e, "kind", type(e).__name__)  # a FeedError holds only a type name
        state.mark_error(cal.name, kind)
        log.write("read_error", calendar=cal.name, error=kind)
    return None


def read_calendars(cfg: Config, state: State, readers: dict, log: EventLog, now: datetime) -> int:
    queued = 0
    for cal in [*cfg.calendars, *cfg.feeds]:
        st = state.mailbox(cal.name)
        reader = readers.get(cal.name)
        # A grant stays expired until `login`; a feed has none, so it is retried at its own polite
        # rate and recovers by itself when the URL works again (or the owner rewrites it).
        if reader is None or (st.status == "expired" and not isinstance(cal, FeedConf)):
            continue
        end = now + timedelta(days=cfg.calendar_days)
        events = _fetch(cfg, state, cal, reader, log, now, end)
        if events is None:
            continue
        state.mark_ok(cal.name, now)
        # The time of the data: a cached feed read is older than this poll, and an event made
        # since that fetch must still count as new at the next one.
        stamp = getattr(reader, "fetched_at", None) or now
        changes = diff(state.calendar_events(cal.name), events, st.watermark, now, end)
        for sub in cfg.subscriptions:
            if sub.calendar != cal.name or not changes:
                continue
            key = f"cal:{cal.name}:{sub.address}:{sub.name}:{now.isoformat()}"
            body = build_calendar_body(name=sub.name, changes=changes, tz=cfg.timezone)
            if state.enqueue(key, "bus", sub.address, calendar_subject(sub.name), body, now=now,
                             sub_name=sub.name):  # fmt: skip
                queued += 1
        state.replace_calendar_events(cal.name, events)
        state.set_watermark(cal.name, stamp)
        kinds = [c.kind for c in changes]
        log.write("calendar_read", calendar=cal.name, count=len(events), added=kinds.count("added"),
                  changed=kinds.count("changed"), removed=kinds.count("removed"))  # fmt: skip
    return queued
