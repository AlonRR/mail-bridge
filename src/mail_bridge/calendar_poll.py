"""The calendar half of a poll run (D50 (a)): read each calendar source and queue its changes.

Read-only. A source's last successful poll is its watermark in state.db; the events it saw are
kept as id, start and modified time only. Logs carry counts, never a title.
"""

from datetime import datetime, timedelta

from .config import Config
from .events import diff
from .fyi import build_calendar_body, calendar_subject
from .log import EventLog
from .poll import AuthExpired, NeverSignedIn, _queue_expiry
from .state import State


def read_calendars(cfg: Config, state: State, readers: dict, log: EventLog, now: datetime) -> int:
    queued = 0
    for cal in cfg.calendars:
        st = state.mailbox(cal.name)
        reader = readers.get(cal.name)
        if reader is None or st.status == "expired":
            continue
        end = now + timedelta(days=cfg.calendar_days)
        try:
            events = reader.fetch(now, end)
        except NeverSignedIn:
            log.write("not_signed_in", calendar=cal.name)
            continue
        except AuthExpired:
            if state.mark_expired(cal.name, now):
                _queue_expiry(cfg, state, cal.name, now, what="calendar")
            log.write("sign_in_expired", calendar=cal.name)
            continue
        except Exception as e:  # one source's failure never stops the others
            state.mark_error(cal.name, type(e).__name__)
            log.write("read_error", calendar=cal.name, error=type(e).__name__)
            continue
        state.mark_ok(cal.name, now)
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
        state.set_watermark(cal.name, now)
        kinds = [c.kind for c in changes]
        log.write("calendar_read", calendar=cal.name, count=len(events), added=kinds.count("added"),
                  changed=kinds.count("changed"), removed=kinds.count("removed"))  # fmt: skip
    return queued
