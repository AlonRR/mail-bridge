"""state.db: the outbox, each mailbox's watermark and sign-in state, and senders seen.

The outbox holds every message the bridge will send (bus fyi or Home Assistant notification),
keyed so that one mail reaches one address once. A row is `queued` until its send succeeds and is
marked `sent`; a crash in between sends it again on the next run: at-least-once (D9 (a)).
A sent row keeps its ref and where the mail lives (for `mail-bridge read`), and drops the text.
"""

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .model import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    channel TEXT NOT NULL,          -- 'bus' or 'ha'
    target TEXT NOT NULL,           -- bus address, or '' for Home Assistant
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    ref TEXT UNIQUE,                -- only for mail matches
    mailbox TEXT NOT NULL DEFAULT '',
    provider_id TEXT NOT NULL DEFAULT '',
    sub_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,           -- 'queued' or 'sent'
    created TEXT NOT NULL,
    sent_at TEXT,
    bus_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS mailbox (
    name TEXT PRIMARY KEY,
    watermark TEXT,
    status TEXT NOT NULL DEFAULT 'ok',
    expired_since TEXT,
    last_good TEXT,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS cal_event (   -- the calendar change signal: no title is kept
    source TEXT NOT NULL,
    id TEXT NOT NULL,
    start TEXT NOT NULL,
    modified TEXT NOT NULL,
    PRIMARY KEY (source, id)
);
CREATE TABLE IF NOT EXISTS feed_cache (  -- a feed's last parse, so it is fetched politely (D58)
    source TEXT PRIMARY KEY,
    tried_at TEXT NOT NULL,         -- the last fetch attempt, good or bad
    fetched_at TEXT,                -- the last good fetch
    events TEXT,                    -- JSON, titles and descriptions included: this file only
    failed INTEGER NOT NULL DEFAULT 0  -- 1 while the last try has not worked
);
CREATE TABLE IF NOT EXISTS sender_seen (
    sub_name TEXT NOT NULL,
    address TEXT NOT NULL,
    PRIMARY KEY (sub_name, address)
);
"""


@dataclass
class OutRow:
    id: int
    key: str
    channel: str
    target: str
    subject: str
    body: str
    ref: str | None
    mailbox: str
    provider_id: str
    sub_name: str
    status: str
    created: str
    sent_at: str | None
    bus_id: str | None
    attempts: int


@dataclass
class MailboxState:
    name: str
    watermark: datetime | None
    status: str
    expired_since: str | None
    last_good: str | None
    last_error: str | None


@dataclass
class FeedCache:
    tried_at: datetime
    fetched_at: datetime | None
    events: list[Event] | None  # None until a fetch has worked
    failed: bool = False  # the last try did not work


def _event_json(e: Event) -> dict:
    return {"id": e.id, "title": e.title, "start": _iso(e.start), "end": _iso(e.end),
            "all_day": e.all_day, "calendar": e.calendar, "modified": _iso(e.modified),
            "description": e.description, "categories": list(e.categories),
            "has_modified": e.has_modified}  # fmt: skip


def _event_from(d: dict) -> Event:
    return Event(d["id"], d["title"], datetime.fromisoformat(d["start"]),
                 datetime.fromisoformat(d["end"]), d["all_day"], d["calendar"],
                 datetime.fromisoformat(d["modified"]), d["description"],
                 tuple(d["categories"]), d["has_modified"])  # fmt: skip


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        raise ValueError("timezone-aware datetimes only")
    return dt.isoformat()


class State:
    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    # outbox
    def new_ref(self) -> str:
        while True:
            ref = secrets.token_hex(3)
            if not self.db.execute("SELECT 1 FROM outbox WHERE ref=?", (ref,)).fetchone():
                return ref

    def enqueue(
        self,
        key: str,
        channel: str,
        target: str,
        subject: str,
        body: str,
        *,
        now: datetime,
        ref: str | None = None,
        mailbox: str = "",
        provider_id: str = "",
        sub_name: str = "",
    ) -> bool:
        """Queue a message once per key. False if that key was queued or sent before."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO outbox (key, channel, target, subject, body, ref, mailbox,"
            " provider_id, sub_name, status, created) VALUES (?,?,?,?,?,?,?,?,?,'queued',?)",
            (key, channel, target, subject, body, ref, mailbox, provider_id, sub_name, _iso(now)),
        )
        return cur.rowcount == 1

    def _rows(self, where: str, args=(), order: str = "id") -> list[OutRow]:
        cols = ", ".join(OutRow.__dataclass_fields__)
        sql = f"SELECT {cols} FROM outbox WHERE {where} ORDER BY {order}"  # noqa: S608
        return [OutRow(*r) for r in self.db.execute(sql, args)]

    def queued(self) -> list[OutRow]:
        return self._rows("status='queued'")

    def note_attempt(self, row_id: int) -> None:
        self.db.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=?", (row_id,))

    def mark_sent(self, row_id: int, bus_id: str | None, *, now: datetime) -> None:
        self.db.execute(
            "UPDATE outbox SET status='sent', sent_at=?, bus_id=?, subject='', body='' WHERE id=?",
            (_iso(now), bus_id, row_id),
        )

    def by_ref(self, ref: str) -> OutRow | None:
        rows = self._rows("ref=?", (ref,))
        return rows[0] if rows else None

    def recent_sent(self, limit: int = 10) -> list[OutRow]:
        return self._rows("status='sent'", order=f"sent_at DESC LIMIT {int(limit)}")[::-1]

    # mailboxes
    def mailbox(self, name: str) -> MailboxState:
        r = self.db.execute(
            "SELECT watermark, status, expired_since, last_good, last_error FROM mailbox"
            " WHERE name=?",
            (name,),
        ).fetchone()
        if not r:
            return MailboxState(name, None, "ok", None, None, None)
        wm = datetime.fromisoformat(r[0]) if r[0] else None
        return MailboxState(name, wm, r[1], r[2], r[3], r[4])

    def _ensure(self, name: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO mailbox (name) VALUES (?)", (name,))

    def set_watermark(self, name: str, dt: datetime) -> None:
        self._ensure(name)
        self.db.execute("UPDATE mailbox SET watermark=? WHERE name=?", (_iso(dt), name))

    def mark_ok(self, name: str, now: datetime) -> None:
        self._ensure(name)
        self.db.execute(
            "UPDATE mailbox SET status='ok', expired_since=NULL, last_good=?, last_error=NULL"
            " WHERE name=?",
            (_iso(now), name),
        )

    def mark_error(self, name: str, what: str) -> None:
        self._ensure(name)
        self.db.execute("UPDATE mailbox SET last_error=? WHERE name=?", (what[:200], name))

    def mark_expired(self, name: str, now: datetime) -> bool:
        """Mark a mailbox's sign-in expired. True only the first time, so it is reported once."""
        self._ensure(name)
        cur = self.db.execute(
            "UPDATE mailbox SET status='expired', expired_since=?"
            " WHERE name=? AND status!='expired'",
            (_iso(now), name),
        )
        return cur.rowcount == 1

    # calendar events: id, start and lastModifiedDateTime per event, nothing else
    def calendar_events(self, source: str) -> dict[str, tuple[datetime, datetime]]:
        rows = self.db.execute(
            "SELECT id, start, modified FROM cal_event WHERE source=?", (source,)
        )
        return {i: (datetime.fromisoformat(s), datetime.fromisoformat(m)) for i, s, m in rows}

    def replace_calendar_events(self, source: str, events) -> None:
        self.db.execute("BEGIN")
        try:
            self.db.execute("DELETE FROM cal_event WHERE source=?", (source,))
            self.db.executemany(
                "INSERT OR REPLACE INTO cal_event (source, id, start, modified) VALUES (?,?,?,?)",
                [(source, e.id, _iso(e.start), _iso(e.modified)) for e in events],
            )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    # feeds: the whole last parse, so `events` and the poll fetch a feed no more than every
    # feed_minutes (D58 (a)). It keeps titles and descriptions: state.db stays on the container.
    def feed_cache(self, source: str) -> FeedCache | None:
        r = self.db.execute(
            "SELECT tried_at, fetched_at, events, failed FROM feed_cache WHERE source=?", (source,)
        ).fetchone()
        if not r:
            return None
        got = None if r[2] is None else [_event_from(d) for d in json.loads(r[2])]
        return FeedCache(datetime.fromisoformat(r[0]),
                         datetime.fromisoformat(r[1]) if r[1] else None, got,
                         bool(r[3]))  # fmt: skip

    def note_feed_try(self, source: str, now: datetime) -> None:
        self.db.execute(
            "INSERT INTO feed_cache (source, tried_at, failed) VALUES (?,?,1)"
            " ON CONFLICT(source) DO UPDATE SET tried_at=excluded.tried_at, failed=1",
            (source, _iso(now)),
        )

    def save_feed(self, source: str, now: datetime, events) -> None:
        blob = json.dumps([_event_json(e) for e in events], ensure_ascii=False)
        self.db.execute(
            "INSERT OR REPLACE INTO feed_cache (source, tried_at, fetched_at, events, failed)"
            " VALUES (?,?,?,?,0)",
            (source, _iso(now), _iso(now), blob),
        )

    # senders
    def record_sender(self, sub_name: str, address: str) -> None:
        if address:
            self.db.execute("INSERT OR IGNORE INTO sender_seen VALUES (?,?)", (sub_name, address))

    def seen_domains(self, sub_name: str) -> set[str]:
        rows = self.db.execute("SELECT address FROM sender_seen WHERE sub_name=?", (sub_name,))
        return {a.rsplit("@", 1)[1] for (a,) in rows if "@" in a}
