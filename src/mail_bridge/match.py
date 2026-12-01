"""Does a mail match a registration, and how well is its sender known (D13 (a))."""

from .config import Subscription
from .model import Mail
from .sanitize import sender_address


def _domain(addr: str) -> str:
    return addr.rsplit("@", 1)[1] if "@" in addr else ""


def _in_domain(dom: str, listed: str) -> bool:
    """The domain itself or any subdomain of it, never a lookalike (mailshop.example)."""
    return bool(dom) and (dom == listed or dom.endswith("." + listed))


def sender_matches(entry: str, addr: str) -> bool:
    entry = entry.lower()
    if entry.startswith("@"):
        return _in_domain(_domain(addr), entry[1:])
    return addr == entry


def matches(sub: Subscription, mail: Mail) -> bool:
    if sub.mailboxes and mail.mailbox not in sub.mailboxes:
        return False
    if mail.received < sub.added:  # no backfill: a registration starts when it is added
        return False
    addr = sender_address(mail.sender)
    if any(sender_matches(b, addr) for b in sub.blocked):
        return False
    if sub.senders and not any(sender_matches(e, addr) for e in sub.senders):
        return False
    hay = (mail.subject or "").casefold() + "\n" + (mail.body_text or "").casefold()
    return any(k.casefold() in hay for k in sub.keywords)


def sender_tag(
    sub: Subscription, addr: str, seen_domains: set[str], shared_domains: set[str]
) -> str:
    """known / new at known domain / unknown. Computed by the bridge, never taken from the mail.

    A domain shared by spammers and normal senders (free mail) never counts as a known domain:
    there only an exact address can be known.
    """
    exact = {e.lower() for e in sub.senders if not e.startswith("@")} | {
        k.lower() for k in sub.known
    }
    if addr and addr in exact:
        return "known"
    dom = _domain(addr)
    if not dom or dom in shared_domains:
        return "unknown"
    listed = {e[1:].lower() for e in sub.senders if e.startswith("@")}
    listed |= {_domain(e.lower()) for e in exact}
    if any(_in_domain(dom, d) for d in listed) or dom in seen_domains:
        return "new at known domain"
    return "unknown"
