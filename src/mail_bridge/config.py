"""Registrations (subscriptions.toml) and local settings (config.toml), both outside git.

Live files are in the data folder (paths.py). Registrations change only through the CLI's
subscribe / unsubscribe / allow / block, after the owner approved them (D4 (a)).
"""

import re
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import tomli_w

from .fyi import check_name

# Free-mail domains shared by spammers and normal senders: never a known domain (D13 (a)).
SHARED_DOMAINS = frozenset(
    {
        "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com",
        "yahoo.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
        "gmx.com", "gmx.net", "mail.com", "yandex.com", "zoho.com", "walla.co.il",
    }
)  # fmt: skip
PROVIDERS = ("graph", "gmail")
_ADDRESS = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_SENDER = re.compile(r"^([a-z0-9.!#$%&'*+/=?^_`{|}~-]+)?@[a-z0-9-]+(\.[a-z0-9-]+)+$")
_MAILBOX = re.compile(r"^[a-z0-9-]{1,40}$")


class ConfigError(ValueError):
    pass


@dataclass
class Subscription:
    address: str
    name: str
    keywords: list[str]
    senders: list[str] = field(default_factory=list)
    known: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    mailboxes: list[str] = field(default_factory=list)
    added: datetime = field(default_factory=lambda: datetime(1970, 1, 1, tzinfo=UTC))
    kind: str = "fyi"  # the bus kind; request and blocking wake the recipient
    calendar: str = ""  # a calendar source name: the registration is for its changes, no keywords


@dataclass
class MailboxConf:
    name: str
    provider: str


@dataclass
class CalendarConf:
    """A read-only Outlook calendar source (D50 (a)): its own name, grant and token cache."""

    name: str


@dataclass
class FeedConf:
    """A read-only iCal feed source (D58 (a)). Its URL is a secret, in its own owner-only file."""

    name: str


@dataclass
class Config:
    mailboxes: list[MailboxConf]
    subscriptions: list[Subscription]
    calendars: list[CalendarConf] = field(default_factory=list)
    feeds: list[FeedConf] = field(default_factory=list)
    calendar_days: int = 14
    feed_minutes: int = 30  # the least time between two fetches of one feed
    from_address: str = ""
    admin_address: str = ""
    shared_domains: set[str] = field(default_factory=lambda: set(SHARED_DOMAINS))
    timezone: str = "Asia/Jerusalem"
    bus_exe: str = ""
    ha_url: str = ""
    ha_service: str = ""
    graph_client_id: str = ""
    read_limit: int = 8000
    blocked_all: list[str] = field(default_factory=list)


def _read(path: Path | None) -> dict:
    if path is None or not Path(path).exists():
        return {}
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _sender(s: str) -> str:
    s = s.strip().lower()
    if not _SENDER.match(s):
        raise ConfigError(f"not a sender address or @domain: {s!r}")
    return s


def _validate_target(sub: Subscription, calendar_names) -> None:
    """A registration is for mail (keywords) or for one calendar's changes, never both."""
    if sub.calendar:
        if sub.calendar not in calendar_names:
            raise ConfigError(f"no calendar named {sub.calendar!r}")
        if sub.keywords or sub.senders or sub.mailboxes:
            raise ConfigError("a calendar registration takes no keywords, senders or mailboxes")
        return
    kws = [" ".join(k.split()).casefold() for k in sub.keywords]
    if not kws or any(len(k) < 2 for k in kws):
        raise ConfigError("a registration needs at least one keyword of 2 or more characters")
    sub.keywords = kws


def _validate(
    sub: Subscription,
    mailbox_names: set[str],
    calendar_names: frozenset[str] | set[str] = frozenset(),
) -> Subscription:
    if not _ADDRESS.match(sub.address):
        raise ConfigError(f"not a bus address (machine/name): {sub.address!r}")
    try:
        check_name(sub.name)
    except ValueError as e:
        raise ConfigError(str(e)) from None
    _validate_target(sub, calendar_names)
    if sub.kind not in ("fyi", "request", "blocking"):
        raise ConfigError(f"a registration's kind is fyi, request or blocking, not {sub.kind!r}")
    sub.senders = [_sender(s) for s in sub.senders]
    sub.known = [_sender(s) for s in sub.known]
    sub.blocked = [_sender(s) for s in sub.blocked]
    for m in sub.mailboxes:
        if m not in mailbox_names:
            raise ConfigError(f"no mailbox named {m!r}")
    if sub.added.tzinfo is None:
        sub.added = sub.added.replace(tzinfo=UTC)
    return sub


def _parse(data: dict) -> tuple[list[MailboxConf], list[Subscription], list[str]]:
    return _parse_all(data)[:3]


def _parse_all(data: dict):
    mbs = []
    for m in data.get("mailbox", []):
        if not _MAILBOX.match(m.get("name", "")) or m.get("provider") not in PROVIDERS:
            raise ConfigError(f"bad mailbox entry: name {m.get('name')!r}")
        mbs.append(MailboxConf(name=m["name"], provider=m["provider"]))
    cals = []
    for c in data.get("calendar_source", []):
        if not _MAILBOX.match(c.get("name", "")):
            raise ConfigError(f"bad calendar entry: name {c.get('name')!r}")
        cals.append(CalendarConf(name=c["name"]))
    feeds = []
    for f in data.get("feed_source", []):
        if not _MAILBOX.match(f.get("name", "")):
            raise ConfigError(f"bad feed entry: name {f.get('name')!r}")
        feeds.append(FeedConf(name=f["name"]))
    names = {m.name for m in mbs}
    cal_names = {c.name for c in cals}
    feed_names = {f.name for f in feeds}
    every = len(names) + len(cal_names) + len(feed_names)
    if len(names | cal_names | feed_names) != every or any(
        len(group) != n for group, n in ((names, len(mbs)), (cal_names, len(cals)),
                                         (feed_names, len(feeds)))
    ):  # fmt: skip
        raise ConfigError("mailbox, calendar and feed names must be unique across all three")
    cal_names |= feed_names  # a registration's `calendar` may name a feed as well
    subs = []
    for s in data.get("subscription", []):
        subs.append(
            _validate(
                Subscription(
                    address=s.get("address", ""),
                    name=s.get("name", ""),
                    keywords=list(s.get("keywords", [])),
                    senders=list(s.get("senders", [])),
                    known=list(s.get("known", [])),
                    blocked=list(s.get("blocked", [])),
                    mailboxes=list(s.get("mailboxes", [])),
                    added=s.get("added", datetime(1970, 1, 1, tzinfo=UTC)),
                    kind=s.get("kind", "fyi"),
                    calendar=s.get("calendar", ""),
                ),
                names,
                cal_names,
            )
        )
    if len({s.name for s in subs}) != len(subs):
        raise ConfigError("registration names must be unique")
    blocked_all = [_sender(b) for b in data.get("blocked", [])]
    return mbs, subs, blocked_all, cals, feeds


def load_config(subs_path: Path, local_path: Path | None) -> Config:
    mbs, subs, blocked_all, cals, feeds = _parse_all(_read(subs_path))
    for s in subs:
        s.blocked = sorted(set(s.blocked) | set(blocked_all))
    local = _read(local_path)
    bus, ha, mail, graph, cal = (
        local.get(k, {}) for k in ("bus", "ha", "mail", "graph", "calendar")
    )
    cfg = Config(mailboxes=mbs, subscriptions=subs, blocked_all=blocked_all, calendars=cals,
                 feeds=feeds)  # fmt: skip
    cfg.calendar_days = int(cal.get("days", cfg.calendar_days))
    if cfg.calendar_days < 1:
        raise ConfigError("[calendar] days is 1 or more")
    cfg.feed_minutes = int(cal.get("feed_minutes", cfg.feed_minutes))
    if cfg.feed_minutes < 1:
        raise ConfigError("[calendar] feed_minutes is 1 or more")
    cfg.from_address = bus.get("from", cfg.from_address)
    cfg.admin_address = bus.get("admin", cfg.admin_address)
    cfg.bus_exe = bus.get("exe", cfg.bus_exe)
    cfg.ha_url = ha.get("url", "")
    cfg.ha_service = ha.get("service", "")
    cfg.graph_client_id = graph.get("client_id", "")
    cfg.timezone = mail.get("timezone", cfg.timezone)
    cfg.read_limit = int(mail.get("read_limit", cfg.read_limit))
    cfg.shared_domains |= {d.lower() for d in mail.get("shared_domains_extra", [])}
    return cfg


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(tomli_w.dumps(data).encode("utf-8"))
    tmp.replace(path)


def _mutate(path: Path, fn) -> None:
    data = _read(path)
    fn(data)
    _parse(data)  # refuse to write anything that would not load
    _write(path, data)


def add_subscription(
    path: Path,
    *,
    address: str,
    name: str,
    keywords: list[str] | None = None,
    senders: list[str] | None = None,
    mailboxes: list[str] | None = None,
    kind: str = "fyi",
    calendar: str = "",
    now: datetime,
) -> None:
    def fn(data):
        subs = data.setdefault("subscription", [])
        if any(s.get("name") == name for s in subs):
            raise ConfigError(f"a registration named {name!r} already exists")
        entry = {"address": address, "name": name, "keywords": list(keywords or [])}
        entry["senders"] = list(senders or [])
        entry["mailboxes"] = list(mailboxes or [])
        entry["added"] = now.astimezone(UTC)
        if kind != "fyi":
            entry["kind"] = kind
        if calendar:
            entry["calendar"] = calendar
        names = {m.get("name") for m in data.get("mailbox", [])}
        cal_names = {c.get("name") for c in data.get("calendar_source", [])}
        cal_names |= {f.get("name") for f in data.get("feed_source", [])}
        sub = _validate(Subscription(known=[], blocked=[], **entry), names, cal_names)
        entry.update(keywords=sub.keywords, senders=sub.senders)
        if calendar:  # a calendar registration is stored without the mail-only fields
            for k in ("keywords", "senders", "mailboxes"):
                del entry[k]
        subs.append(entry)

    _mutate(path, fn)


def add_calendar(path: Path, name: str) -> None:
    def fn(data):
        cals = data.setdefault("calendar_source", [])
        if any(c.get("name") == name for c in cals):
            raise ConfigError(f"a calendar named {name!r} already exists")
        cals.append({"name": name})

    _mutate(path, fn)


def add_feed(path: Path, name: str) -> None:
    def fn(data):
        feeds = data.setdefault("feed_source", [])
        if any(f.get("name") == name for f in feeds):
            raise ConfigError(f"a feed named {name!r} already exists")
        feeds.append({"name": name})

    _mutate(path, fn)


def remove_subscription(path: Path, *, address: str, name: str) -> None:
    def fn(data):
        subs = data.get("subscription", [])
        keep = [s for s in subs if not (s.get("name") == name and s.get("address") == address)]
        if len(keep) == len(subs):
            raise ConfigError(f"no registration {name!r} for {address!r}")
        data["subscription"] = keep

    _mutate(path, fn)


def _find(data: dict, name: str) -> dict:
    for s in data.get("subscription", []):
        if s.get("name") == name:
            return s
    raise ConfigError(f"no registration named {name!r}")


def allow_sender(path: Path, name: str, sender: str) -> None:
    """Mark a sender known for one registration, after the owner approved it (D4 (a))."""
    sender = _sender(sender)

    def fn(data):
        s = _find(data, name)
        if not sender.startswith("@"):
            s.setdefault("known", [])
            if sender not in s["known"]:
                s["known"].append(sender)
        if s.get("senders") and sender not in s["senders"]:
            s["senders"].append(sender)
        s.setdefault("blocked", [])
        s["blocked"] = [b for b in s["blocked"] if b != sender]

    _mutate(path, fn)


def block_sender(path: Path, name: str | None, sender: str) -> None:
    """Block a sender for one registration, or for all of them when name is None."""
    sender = _sender(sender)

    def fn(data):
        target = data if name is None else _find(data, name)
        target.setdefault("blocked", [])
        if sender not in target["blocked"]:
            target["blocked"].append(sender)

    _mutate(path, fn)
