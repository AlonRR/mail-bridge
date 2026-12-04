"""A feed read through the cache in state.db (D58 (a)): one fetch per `feed_minutes`.

The poll and `events` both read a feed through `CachedFeed.fetch(start, end)`, so the university's
server sees one request per window however often either runs. The cache holds the whole feed, not
the window of whoever fetched it. A failed try counts as a try: a feed that is down is not asked
again until the window has passed (unless the owner has rewritten the URL file since). Read-only:
the only request is the reader's GET.
"""

from datetime import datetime, timedelta

from .model import Event
from .providers.ical_feed import FeedWait
from .state import State


class CachedFeed:
    def __init__(self, source: str, reader, state: State, minutes: int, now: datetime,
                 stale_ok: bool = False):  # fmt: skip
        """`stale_ok`: after a failed try, still answer from the last good fetch (for `events`).
        The poll does not: it must see the failure, or serving the cache would look like success."""
        self.source, self.reader, self.state, self.stale_ok = source, reader, state, stale_ok
        self.wait, self.now = timedelta(minutes=minutes), now
        self.fetched_at: datetime | None = None  # when the data last returned was fetched

    def _all(self) -> list[Event]:
        c = self.state.feed_cache(self.source)
        if c is not None and self.now - c.tried_at < self.wait \
                and not self.reader.url_changed_since(c.tried_at):  # fmt: skip
            if c.events is None or (c.failed and not self.stale_ok):
                raise FeedWait(self.source)
            self.fetched_at = c.fetched_at
            return c.events
        self.state.note_feed_try(self.source, self.now)
        events = self.reader.read_all()
        self.state.save_feed(self.source, self.now, events)
        self.fetched_at = self.now
        return events

    def fetch(self, start: datetime, end: datetime) -> list[Event]:
        """The events that overlap [start, end], from the cache or one fresh fetch."""
        return [e for e in self._all() if e.end >= start and e.start <= end]
