"""Mailbox readers. Each has fetch(since) -> list[Mail] and fetch_one(provider_id) -> Mail."""

import re

TIMEOUT = 30
_ID = re.compile(r"^[A-Za-z0-9_=+-]{1,400}$")


def check_id(provider_id: str) -> str:
    if not _ID.match(provider_id or ""):
        raise ValueError("not a provider message id")
    return provider_id
