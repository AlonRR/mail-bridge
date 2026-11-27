from datetime import UTC, datetime
from pathlib import Path

import pytest

from mail_bridge.config import (
    ConfigError,
    add_subscription,
    allow_sender,
    load_config,
    remove_subscription,
)

EXAMPLE = Path(__file__).parent.parent / "examples" / "subscriptions.example.toml"
NOW = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)


def test_example_file_loads():
    cfg = load_config(EXAMPLE, None)
    assert [m.name for m in cfg.mailboxes] == ["personal-gmail", "work-outlook"]
    assert {s.name for s in cfg.subscriptions} == {"shipping", "lecturer mail"}
    assert "gmail.com" in cfg.shared_domains


def test_add_then_remove_roundtrip(tmp_path):
    p = tmp_path / "subscriptions.toml"
    p.write_text('[[mailbox]]\nname = "mb"\nprovider = "gmail"\n', encoding="utf-8")
    add_subscription(
        p,
        address="machine/x",
        name="news",
        keywords=["Hello"],
        senders=["@a.example"],
        mailboxes=["mb"],
        now=NOW,
    )
    cfg = load_config(p, None)
    (s,) = cfg.subscriptions
    assert s.keywords == ["hello"] and s.added == NOW and s.mailboxes == ["mb"]
    remove_subscription(p, address="machine/x", name="news")
    assert load_config(p, None).subscriptions == []


def test_duplicate_name_refused(tmp_path):
    p = tmp_path / "s.toml"
    add_subscription(p, address="machine/x", name="news", keywords=["alpha"], now=NOW)
    with pytest.raises(ConfigError):
        add_subscription(p, address="machine/y", name="news", keywords=["beta"], now=NOW)


@pytest.mark.parametrize(
    "kw",
    [
        dict(address="not an address", name="n", keywords=["alpha"]),
        dict(address="machine/x", name="bad\nname", keywords=["alpha"]),
        dict(address="machine/x", name="n", keywords=[]),
        dict(address="machine/x", name="n", keywords=["alpha"], senders=["not-an-address"]),
        dict(address="machine/x", name="n", keywords=["alpha"], mailboxes=["nope"]),
    ],
)
def test_bad_registrations_refused(tmp_path, kw):
    p = tmp_path / "s.toml"
    p.write_text('[[mailbox]]\nname = "mb"\nprovider = "gmail"\n', encoding="utf-8")
    with pytest.raises(ConfigError):
        add_subscription(p, now=NOW, **kw)


def test_allow_adds_to_known_and_to_a_set_sender_list(tmp_path):
    p = tmp_path / "s.toml"
    add_subscription(p, address="machine/x", name="open", keywords=["alpha"], now=NOW)
    add_subscription(
        p, address="machine/x", name="closed", keywords=["alpha"], senders=["@a.example"], now=NOW
    )
    allow_sender(p, "open", "New@B.example")
    allow_sender(p, "closed", "new@b.example")
    subs = {s.name: s for s in load_config(p, None).subscriptions}
    assert subs["open"].known == ["new@b.example"] and subs["open"].senders == []
    assert "new@b.example" in subs["closed"].senders


def test_local_settings(tmp_path):
    s = tmp_path / "s.toml"
    s.write_text("", encoding="utf-8")
    c = tmp_path / "config.toml"
    c.write_text(
        '[bus]\nfrom = "machine/mail-bridge"\nadmin = "machine/admin"\n'
        '[mail]\nshared_domains_extra = ["mail.example"]\n',
        encoding="utf-8",
    )
    cfg = load_config(s, c)
    assert cfg.from_address == "machine/mail-bridge"
    assert cfg.admin_address == "machine/admin"
    assert "mail.example" in cfg.shared_domains and "gmail.com" in cfg.shared_domains
