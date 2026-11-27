"""Quiet hours, 22:00 to 09:00 local: nothing scheduled reaches the home server then (D6 (a))."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

QUIET_START = time(22, 0)
QUIET_END = time(9, 0)


def in_quiet_hours(now: datetime, tz: str) -> bool:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    t = now.astimezone(ZoneInfo(tz)).time()
    return t >= QUIET_START or t < QUIET_END
