"""One mail as a reader hands it over. Everything in it is untrusted text from the sender."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Event:
    """One calendar event as the reader hands it over. The title is untrusted text."""

    id: str  # Graph's id for this occurrence: internal, never printed
    title: str
    start: datetime  # timezone-aware
    end: datetime
    all_day: bool
    calendar: str  # the calendar's name
    modified: datetime  # lastModifiedDateTime: internal, for the change signal
    description: str | None = None  # a feed's DESCRIPTION: untrusted; None for Graph events
    categories: tuple[str, ...] = ()  # a feed's CATEGORIES (Moodle: the course short name)
    has_modified: bool = True  # False when `modified` is a fingerprint, not LAST-MODIFIED


@dataclass(frozen=True)
class Mail:
    mailbox: str  # the local mailbox name from subscriptions.toml
    provider_id: str  # the provider's own id (Graph immutable id, Gmail message id)
    message_id: str | None  # RFC 5322 Message-ID header, the de-duplication key
    sender: str  # the raw From header, display name and all
    subject: str
    received: datetime  # timezone-aware
    link: str  # opens the mail in the provider's web client
    body_text: str = ""  # plain text, for matching only; never stored, logged or sent

    @property
    def dedup_id(self) -> str:
        """The RFC Message-ID, or (mailbox, provider id) for a mail without one."""
        if self.message_id and self.message_id.strip():
            return "msgid:" + self.message_id.strip().lower()
        return f"local:{self.mailbox}:{self.provider_id}"
