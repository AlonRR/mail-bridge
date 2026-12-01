"""Sessions register themselves (the owner, D47 (a), D48 (a), 1 Dec 2026).

A second SSH key, fixed to `serve-register`, lets a session at home run `subscribe`,
`unsubscribe` and `list`, and nothing else. No approval is asked; instead the owner's admin
session gets an fyi for each registration added or removed, sent like any other bridge message
(held in quiet hours).
"""

import pytest

from mail_bridge import cli, paths
from mail_bridge import config as C
from mail_bridge.state import State

SUB = (
    "subscribe --address m/s --name 'parcel notice' --keyword 'has shipped' --sender @shop.example"
)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text(
        '[bus]\nfrom = "m/mail-bridge"\nadmin = "m/admin"\n', encoding="utf-8"
    )
    return tmp_path


def _run(monkeypatch, command):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
    return cli.main(["serve-register"])


def _subs():
    return C.load_config(paths.subscriptions(), paths.settings()).subscriptions


def _queued():
    return State(paths.state_db()).queued()


def test_a_session_registers_itself_and_the_owner_is_told(home, monkeypatch, capsys):
    assert _run(monkeypatch, SUB + " --kind request") == 0
    [s] = _subs()
    assert (s.name, s.address, s.kind) == ("parcel notice", "m/s", "request")
    assert s.senders == ["@shop.example"]
    assert "Registered 'parcel notice'" in capsys.readouterr().out
    [row] = _queued()
    assert (row.channel, row.target) == ("bus", "m/admin")
    assert "added" in row.subject
    for part in ("parcel notice", "m/s", "request", "has shipped", "@shop.example"):
        assert part in row.body


def test_removing_tells_the_owner_too(home, monkeypatch):
    assert _run(monkeypatch, SUB) == 0
    assert _run(monkeypatch, "unsubscribe --address m/s --name 'parcel notice'") == 0
    assert _subs() == []
    subjects = [r.subject for r in _queued()]
    assert len(subjects) == 2 and "removed" in subjects[1]


def test_list_is_allowed_and_tells_nobody(home, monkeypatch, capsys):
    assert _run(monkeypatch, "list") == 0
    assert "Registrations:" in capsys.readouterr().out
    assert _queued() == []


def test_a_failed_registration_tells_nobody(home, monkeypatch):
    assert _run(monkeypatch, "unsubscribe --address m/s --name nothing") == 2
    assert _queued() == []


@pytest.mark.parametrize(
    "cmd",
    [
        "",
        "poll",
        "status",
        "read a1b2c3",
        "login personal-gmail",
        "add-mailbox x gmail",
        "allow --name x --sender a@b.example",
        "block --sender a@b.example",
        "serve-register",
        "serve-read",
        "subscribe --address m/s",
        "subscribe --address m/s --name x --keyword yy --kind job",
        "list; poll",
        "list 'unclosed",
    ],
)
def test_anything_else_is_refused(home, monkeypatch, capsys, cmd):
    assert _run(monkeypatch, cmd) == 2
    assert "only 'subscribe', 'unsubscribe' or 'list'" in capsys.readouterr().err
    assert _subs() == []
    assert _queued() == []


def test_without_ssh_it_refuses(home, monkeypatch):
    monkeypatch.delenv("SSH_ORIGINAL_COMMAND", raising=False)
    assert cli.main(["serve-register"]) == 2
