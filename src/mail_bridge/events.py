"""What `mail-bridge events` prints: a small stable interface (docs/design.md, *Calendar*).

Read-only: nothing here talks to a network. A title is the calendar owner's or a feed's own text,
so it is untrusted: control characters are stripped (as for a mail subject), but it is never cut.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from .model import Event
from .sanitize import clean_subject

JSON_KEYS = ("title", "start", "end", "all_day", "calendar")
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
