"""What `mail-bridge events` prints: a small stable interface (docs/design.md, *Calendar*).

Read-only: nothing here talks to a network. A title is the calendar owner's or a feed's own text,
so it is untrusted: control characters are stripped (as for a mail subject), but it is never cut.
"""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from .model import Event
from .sanitize import clean_subject

JSON_KEYS = ("title", "start", "end", "all_day", "calendar")
FULL_KEYS = (*JSON_KEYS, "uid", "description", "categories", "modified")  # with --full
DEFAULT_DAYS = 14
MAX_DAYS = 60


def clean_title(raw: str) -> str:
    return clean_subject(raw, None)


def _local(dt: datetime, tz: str) -> datetime:
    return dt.astimezone(ZoneInfo(tz))


def as_object(e: Event, tz: str) -> dict:
    """One event as the --json list holds it: exactly JSON_KEYS."""
    return {
        "title": clean_title(e.title),
        "start": _local(e.start, tz).isoformat(timespec="minutes"),
        "end": _local(e.end, tz).isoformat(timespec="minutes"),
        "all_day": e.all_day,
        "calendar": clean_title(e.calendar),
    }


def as_full_object(e: Event, tz: str) -> dict:
    """`--json --full`: the five keys plus the event's id, description, categories, modified.

    description and categories are a feed's own text, so untrusted: cleaned as a title is. An
    Outlook event has no description (its body is not fetched). `modified` is the source's
    LAST-MODIFIED, or null when the feed gave none (the fingerprint is internal).
    """
    return {
        **as_object(e, tz),
        "uid": clean_title(e.id),
        "description": None if e.description is None else clean_title(e.description),
        "categories": [clean_title(c) for c in e.categories],
        "modified": _local(e.modified, tz).isoformat(timespec="seconds")
        if e.has_modified
        else None,
    }


def as_line(e: Event, tz: str) -> str:
    start, end = _local(e.start, tz), _local(e.end, tz)
    if e.all_day:
        when = f"{start:%Y-%m-%d} all day"
    elif start.date() == end.date():
        when = f"{start:%Y-%m-%d %H:%M}-{end:%H:%M}"
    else:
        when = f"{start:%Y-%m-%d %H:%M}-{end:%Y-%m-%d %H:%M}"
    return f"{when}  {clean_title(e.title)}  [{clean_title(e.calendar)}]"


def in_order(events: list[Event]) -> list[Event]:
    return sorted(events, key=lambda e: (e.start, e.end, e.title))


@dataclass(frozen=True)
class Change:
    kind: str  # added, changed or removed
    start: datetime
    title: str  # empty for a removed event: state.db keeps no title


def diff(
    previous: dict[str, tuple[datetime, datetime]],
    current: list[Event],
    last_poll: datetime | None,
    now: datetime,
    window_end: datetime,
) -> list[Change]:
    """What changed since the last successful poll (D50 (a)).

    `previous` is {id: (start, modified)} as recorded then. With no `last_poll` this is the
    source's first poll: a baseline, no changes. An id not seen before is "added" only if its
    modified time is newer than the last poll, since an old event also appears when it merely
    slides into the window. A moved modified time is "changed". An id missing now is "removed"
    only if its recorded start is still ahead and inside the window; one that slid into the past
    left silently.
    """
    if last_poll is None:
        return []
    out: list[Change] = []
    here = set()
    for e in in_order(current):
        here.add(e.id)
        old = previous.get(e.id)
        if old is None:
            if e.modified > last_poll:
                out.append(Change("added", e.start, e.title))
        elif e.modified != old[1]:
            out.append(Change("changed", e.start, e.title))
    for id_, (start, _) in sorted(previous.items(), key=lambda kv: kv[1][0]):
        if id_ not in here and now < start <= window_end:
            out.append(Change("removed", start, ""))
    return out
