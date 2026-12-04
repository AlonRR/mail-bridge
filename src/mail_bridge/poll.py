"""One poll run: read each mailbox from its watermark, match, queue, then send what is queued.

Sending is skipped in quiet hours (D6 (a)): the queue keeps everything until the first run after
09:00. Reading carries on at night, since it touches only the providers' clouds.
"""

import time
from datetime import datetime, timedelta
from typing import Protocol

from .config import Config
from .fyi import build_body, bus_subject
from .log import EventLog
from .match import matches, sender_tag
from .model import Mail
from .quiet import in_quiet_hours
from .sanitize import sender_address
from .state import State

REREAD = timedelta(hours=1)


class AuthExpired(Exception):
    """A mailbox's sign-in can no longer be refreshed; the owner must log in again."""


class NeverSignedIn(AuthExpired):
    """No sign-in yet: a source added before its first login. Not an expiry, so no alert."""


class Reader(Protocol):
    def fetch(self, since: datetime) -> list[Mail]: ...


class Bus(Protocol):
    def send(self, to: str, subject: str, body: str, kind: str = "fyi") -> str: ...


class Notifier(Protocol):
    def notify(self, title: str, message: str) -> None: ...


def _expiry_text(mailbox: str, since: datetime, tz: str, what: str = "mailbox") -> str:
    from zoneinfo import ZoneInfo

    when = since.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M")
    if what == "feed":
        return (
            f"The mail bridge has not read feed {mailbox} since {when}: its URL no longer works "
            "(the export key was revoked or changed).\n"
            "The owner exports a new URL and writes it again, see docs/setup.md section 9.\n"
            "Sent by the mail bridge; no reply is read."
        )
    return (
        f"The mail bridge has not read {what} {mailbox} since {when}: its sign-in expired.\n"
        f"The owner signs in again with: uv run mail-bridge login {mailbox}\n"
        "Sent by the mail bridge; no reply is read."
    )


def _queue_expiry(cfg: Config, state: State, mailbox: str, now: datetime,
                  what: str = "mailbox") -> None:  # fmt: skip
    key = f"expiry:{mailbox}:{now.isoformat()}"
    text = _expiry_text(mailbox, now, cfg.timezone, what)
    what_expired = "feed URL expired" if what == "feed" else "sign-in expired"
    if cfg.admin_address:
        state.enqueue(key + ":bus", "bus", cfg.admin_address, f"mail bridge: {what_expired}", text,
                      now=now, mailbox=mailbox)  # fmt: skip
    state.enqueue(key + ":ha", "ha", "", f"Mail bridge: {what_expired}", text.splitlines()[0],
                  now=now, mailbox=mailbox)  # fmt: skip


def read_and_queue(cfg: Config, state: State, readers: dict, log: EventLog, now: datetime) -> int:
    queued = 0
    for mb in cfg.mailboxes:
        st = state.mailbox(mb.name)
        reader = readers.get(mb.name)
        if reader is None or st.status == "expired":
            continue
        if st.watermark is None:  # first run: start from now, no backfill
            state.set_watermark(mb.name, now)
            state.mark_ok(mb.name, now)
            log.write("mailbox_started", mailbox=mb.name)
            continue
        try:
            mails = reader.fetch(st.watermark - REREAD)
        except AuthExpired:
            if state.mark_expired(mb.name, now):
                _queue_expiry(cfg, state, mb.name, now)
            log.write("sign_in_expired", mailbox=mb.name)
            continue
        except Exception as e:  # one mailbox's failure never stops the others
            state.mark_error(mb.name, type(e).__name__)
            log.write("read_error", mailbox=mb.name, error=type(e).__name__)
            continue
        state.mark_ok(mb.name, now)
        n_match = 0
        for mail in mails:
            addr = sender_address(mail.sender)
            for sub in cfg.subscriptions:
                if sub.calendar or not matches(sub, mail):
                    continue
                n_match += 1
                tag = sender_tag(sub, addr, state.seen_domains(sub.name), cfg.shared_domains)
                ref = state.new_ref()
                body = build_body(name=sub.name, sender=addr, tag=tag, subject=mail.subject,
                                  received=mail.received, link=mail.link, ref=ref,
                                  tz=cfg.timezone)  # fmt: skip
                key = f"mail:{mail.dedup_id}:{sub.address}"
                if state.enqueue(key, "bus", sub.address, bus_subject(sub.name), body, now=now,
                                 ref=ref, mailbox=mb.name, provider_id=mail.provider_id,
                                 sub_name=sub.name):  # fmt: skip
                    queued += 1
                    log.write("queued", ref=ref, registration=sub.name, mailbox=mb.name)
                if tag == "known":  # only a confirmed sender teaches the bridge its domain
                    state.record_sender(sub.name, addr)
        newest = max((m.received for m in mails), default=None)
        if newest and newest > st.watermark:
            state.set_watermark(mb.name, newest)
        log.write("mailbox_read", mailbox=mb.name, count=len(mails), matches=n_match)
    return queued


def _send_kind(kinds: dict[str, str], sub_name: str) -> str:
    """The registration's kind; fyi for anything else (sign-in expiry, a removed registration)."""
    return kinds.get(sub_name, "fyi") if sub_name else "fyi"


def flush(cfg: Config, state: State, bus: Bus, ha: Notifier | None, log: EventLog,
          now: datetime) -> dict:  # fmt: skip
    rows = state.queued()
    if in_quiet_hours(now, cfg.timezone):
        if rows:
            log.write("held", held=len(rows), reason="quiet hours")
        return {"sent": 0, "failed": 0, "held": len(rows)}
    sent = failed = 0
    kinds = {s.name: s.kind for s in cfg.subscriptions}
    for row in rows:
        state.note_attempt(row.id)
        try:
            if row.channel == "bus":
                bus_id = bus.send(
                    row.target, row.subject, row.body, kind=_send_kind(kinds, row.sub_name)
                )
            elif row.channel == "ha":
                if ha is None:
                    raise RuntimeError("no Home Assistant notifier configured")
                ha.notify(row.subject, row.body)
                bus_id = None
            else:
                raise RuntimeError("unknown channel")
        except Exception as e:
            failed += 1
            log.write("send_failed", ref=row.ref, channel=row.channel, error=type(e).__name__)
            continue
        state.mark_sent(row.id, bus_id, now=now)
        sent += 1
        log.write("sent", ref=row.ref, channel=row.channel, bus_id=bus_id)
    return {"sent": sent, "failed": failed, "held": 0}


def run_poll(cfg: Config, state: State, readers: dict, bus: Bus, ha: Notifier | None,
             log: EventLog, *, now: datetime) -> dict:  # fmt: skip
    t0 = time.monotonic()
    log.write("run_start")
    from .calendar_poll import read_calendars  # after AuthExpired, which it imports from here

    queued = read_and_queue(cfg, state, readers, log, now)
    queued += read_calendars(cfg, state, readers, log, now)
    result = flush(cfg, state, bus, ha, log, now)
    result["queued"] = queued
    log.write("run_end", duration_s=round(time.monotonic() - t0, 2), **result)
    return result
