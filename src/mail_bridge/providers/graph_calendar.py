"""Outlook calendars through Microsoft Graph, read-only (Calendars.Read, D50 (a)).

Every request is a GET (`GraphGet._get`). Nothing here creates, edits or deletes an event, and
no title or calendar name is logged: callers log counts only.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ..model import Event
from . import check_id
from .graph import GRAPH, GraphGet

SELECT = "id,subject,start,end,isAllDay,lastModifiedDateTime"
MAX_PAGES = 20


@dataclass(frozen=True)
class Calendar:
    id: str
    name: str


def _parse_utc(s: str) -> datetime:
    """A Graph timestamp: Z or an offset, with up to 7 fractional digits."""
    s = _trim_fraction(s).replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(UTC)


def _trim_fraction(s: str) -> str:
    if "." not in s:
        return s
    head, rest = s.split(".", 1)
    digits = "".join(c for c in rest if c.isdigit())
    tail = rest[len(digits) :]
    return f"{head}.{digits[:6]}{tail}"


class GraphCalendarReader(GraphGet):
    """Reads one calendar source. `timezone` is the config's mail.timezone."""

    def __init__(self, source: str, auth: Callable[[], str], timezone: str, session=None):
        super().__init__(source, auth, session)
        self.timezone = timezone
        self.prefer = f'outlook.timezone="{timezone}"'

    def _pages(self, url: str, params: dict | None = None):
        data = self._get(url, params)
        yield from data.get("value", [])
        pages = 1
        while data.get("@odata.nextLink") and pages < MAX_PAGES:
            data = self._get(data["@odata.nextLink"])
            yield from data.get("value", [])
            pages += 1

    def calendars(self) -> list[Calendar]:
        return [
            Calendar(check_id(c["id"]), c.get("name") or "")
            for c in self._pages(f"{GRAPH}/me/calendars", {"$select": "id,name"})
        ]

    def _event(self, e: dict, calendar: str) -> Event:
        def when(part: dict) -> datetime:
            raw = _trim_fraction(part["dateTime"])
            moment = datetime.fromisoformat(raw)
            if moment.tzinfo is None:  # local to the zone asked for in the Prefer header
                zone = UTC if part.get("timeZone") == "UTC" else ZoneInfo(self.timezone)
                moment = moment.replace(tzinfo=zone)
            return moment.astimezone(UTC)

        return Event(
            id=e["id"],
            title=e.get("subject") or "",
            start=when(e["start"]),
            end=when(e["end"]),
            all_day=bool(e.get("isAllDay")),
            calendar=calendar,
            modified=_parse_utc(e["lastModifiedDateTime"]),
        )

    def fetch(self, start: datetime, end: datetime) -> list[Event]:
        """Every event of every calendar that overlaps [start, end]."""
        params = {
            "startDateTime": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "endDateTime": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "$select": SELECT,
            "$top": "100",
        }
        out: list[Event] = []
        for cal in self.calendars():
            url = f"{GRAPH}/me/calendars/{cal.id}/calendarView"
            out += [self._event(e, cal.name) for e in self._pages(url, params)]
        return out
