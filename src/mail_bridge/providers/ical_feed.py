"""An iCal feed (a Moodle calendar export URL), read-only (D58 (a)).

The URL carries the owner's access key, so it is a secret: it lives only in an owner-only file the
owner wrote, is read here to make one request, and is never printed, logged, stored or put in an
error. A transport or parser exception can quote the URL in its message, so every failure leaves
this module as a `FeedError` holding only the exception's type name, with no chained cause.

Every request is one GET. Nothing here writes to the feed. Recurrence rules are not expanded:
Moodle exports each deadline as a single event.
"""

import hashlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..model import Event
from ..poll import AuthExpired, NeverSignedIn

TIMEOUT = 30  # seconds
MAX_BYTES = 5 * 1024 * 1024
_ICAL = b"BEGIN:VCALENDAR"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FINGERPRINT_SPAN = 30 * 365 * 86400  # seconds: a fingerprint falls in 1970-2000


class FeedError(Exception):
    """A feed read failed. `kind` is a type name or a short reason: never a URL or feed text."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


class FeedWait(Exception):
    """The last read of a feed failed, and it is too soon to try again."""


def _fingerprint(title: str, start: datetime, end: datetime) -> datetime:
    """A stable stand-in for a modified time: changes when the title or the times change.

    It always falls in 1970-2000, well before any poll, so such an event can be seen to change
    but is never taken for a new one.
    """
    digest = hashlib.sha256(f"{title}\n{start.isoformat()}\n{end.isoformat()}".encode()).digest()
    return _EPOCH + timedelta(seconds=int.from_bytes(digest[:8], "big") % _FINGERPRINT_SPAN)


def _categories(comp) -> tuple[str, ...]:
    """CATEGORIES may repeat and may list several values (Moodle: the course short name)."""
    found = comp.get("CATEGORIES")
    if found is None:
        return ()
    lines = found if isinstance(found, list) else [found]
    return tuple(str(c) for line in lines for c in line.cats)


class IcalFeedReader:
    """Reads one feed. `url_file` is the owner-only file with the URL; `timezone` is local time."""

    def __init__(self, source: str, url_file: Path, timezone: str, session=None):
        self.source = source
        self.url_file = Path(url_file)
        self.tz = ZoneInfo(timezone)
        self._session = session

    def url_changed_since(self, when: datetime) -> bool:
        """True if the owner rewrote the URL file after `when` (a fix to retry at once)."""
        try:
            mtime = datetime.fromtimestamp(self.url_file.stat().st_mtime, UTC)
        except OSError:
            return False
        return mtime > when

    def _url(self) -> str:
        try:
            lines = self.url_file.read_text(encoding="utf-8").strip().splitlines()
        except FileNotFoundError:
            raise NeverSignedIn(self.source) from None
        # The first line only: keys pressed after a paste can land below it.
        text = lines[0].strip() if lines else ""
        if not text.startswith(("https://", "http://")) or any(c.isspace() for c in text):
            raise FeedError("BadUrlFile")
        return text

    def _body(self, url: str) -> bytes:
        if self._session is None:
            import requests

            self._session = requests.Session()
        resp = self._session.get(url, timeout=TIMEOUT, stream=True)
        try:
            if resp.status_code in (401, 403):
                raise AuthExpired(self.source)
            if resp.status_code >= 400:
                raise FeedError(f"HTTP{resp.status_code}")
            body = b""
            for chunk in resp.iter_content(chunk_size=65536):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise FeedError("TooLarge")
        finally:
            resp.close()
        head = body.lstrip(b"\xef\xbb\xbf \t\r\n")
        if not head.upper().startswith(_ICAL):
            if head[:1] == b"<":  # a login page where the calendar should be: the key is revoked
                raise AuthExpired(self.source)
            raise FeedError("NotICalendar")
        return body

    def read_all(self) -> list[Event]:
        """Every event of the feed, whatever its date. One GET."""
        url = self._url()
        try:
            return self._parse(self._body(url))
        except (AuthExpired, FeedError):
            raise
        except Exception as e:
            # Its message may hold the URL or feed text: keep the type name only.
            raise FeedError(type(e).__name__) from None

    def _instant(self, value) -> tuple[datetime, bool]:
        """(UTC moment, is it a whole date). A floating time and a date are local."""
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=self.tz)
            return value.astimezone(UTC), False
        if isinstance(value, date):
            return datetime(value.year, value.month, value.day, tzinfo=self.tz).astimezone(
                UTC
            ), True
        raise ValueError("not a date")

    def _parse(self, body: bytes) -> list[Event]:
        from icalendar import Calendar

        out = []
        for comp in Calendar.from_ical(body).walk("VEVENT"):
            uid, dtstart = comp.get("UID"), comp.get("DTSTART")
            if not uid or dtstart is None:
                continue
            start, all_day = self._instant(dtstart.dt)
            dtend = comp.get("DTEND")
            if dtend is not None:
                end, _ = self._instant(dtend.dt)
            else:
                end = start + timedelta(days=1) if all_day else start
            title = str(comp.get("SUMMARY") or "")
            stamp = comp.get("LAST-MODIFIED")
            if stamp is not None:
                modified, _ = self._instant(stamp.dt)
            else:
                modified = _fingerprint(title, start, end)
            desc = comp.get("DESCRIPTION")
            ident = str(uid)
            recurrence = comp.get("RECURRENCE-ID")
            if recurrence is not None:
                ident += f"#{self._instant(recurrence.dt)[0].isoformat()}"
            out.append(Event(ident, title, start, end, all_day, self.source, modified,
                             None if desc is None else str(desc), _categories(comp),
                             stamp is not None))  # fmt: skip
        return out
