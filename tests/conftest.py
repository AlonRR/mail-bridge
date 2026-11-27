"""Shared fixtures. All mail here is made up, under reserved example domains (RFC 2606)."""

from datetime import UTC, datetime

import pytest

from mail_bridge.config import Subscription
from mail_bridge.model import Mail

T0 = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)  # 12:00 in Israel: outside quiet hours


def make_mail(**kw) -> Mail:
    base = dict(
        mailbox="personal-gmail",
        provider_id="p-1",
        message_id="<m1@shop.example>",
        sender='"Shop Orders" <orders@shop.example>',
        subject="Your order has shipped",
        received=T0,
        link="https://mail.example/m/p-1",
        body_text="Hello. Tracking number 123.",
    )
    base.update(kw)
    return Mail(**base)


def make_sub(**kw) -> Subscription:
    base = dict(
        address="machine/inventory",
        name="shipping",
        keywords=["has shipped", "tracking number"],
        senders=[],
        known=[],
        blocked=[],
        mailboxes=[],
        added=datetime(2026, 11, 1, tzinfo=UTC),
    )
    base.update(kw)
    return Subscription(**base)


@pytest.fixture
def mail():
    return make_mail()


@pytest.fixture
def sub():
    return make_sub()
