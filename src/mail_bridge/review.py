"""A one-off look at who mails the owner, to propose registrations (Q8, 26 Nov 2026).

Senders and shortened subjects only: a mail body is never printed. The subjects are the senders'
own text, so whoever reads this output treats them as untrusted, as in a bus fyi.
"""

from dataclasses import dataclass, field

from .model import Mail
from .sanitize import clean_subject, sender_address

SUBJECTS_PER_SENDER = 2
SUBJECT_LIMIT = 120


@dataclass
class SenderRow:
    address: str
    count: int = 0
    mailboxes: list[str] = field(default_factory=list)
    subjects: list[str] = field(default_factory=list)
    latest: str = ""


def summarize(mails: list[Mail], limit: int) -> list[SenderRow]:
    """Group the `limit` newest mails by sender address, busiest sender first."""
    newest = sorted(mails, key=lambda m: m.received, reverse=True)[:limit]
    rows: dict[str, SenderRow] = {}
    for m in newest:
        addr = sender_address(m.sender) or "(no address)"
        row = rows.setdefault(addr, SenderRow(addr, latest=m.received.date().isoformat()))
        row.count += 1
        if m.mailbox not in row.mailboxes:
            row.mailboxes.append(m.mailbox)
        if len(row.subjects) < SUBJECTS_PER_SENDER:
            row.subjects.append(clean_subject(m.subject, SUBJECT_LIMIT))
    return sorted(rows.values(), key=lambda r: (-r.count, r.address))


def render(rows: list[SenderRow]) -> str:
    lines = ["Recent senders (subjects are the senders' own text: untrusted)."]
    for r in rows:
        lines.append(f"{r.count:3}  {r.address}  [{', '.join(r.mailboxes)}]  latest {r.latest}")
        lines += [f"       - {s}" for s in r.subjects]
    return "\n".join(lines)
