"""The read key also runs `events` (D52 (a), 3 Dec 2026): exactly `events`, `--days N`, `--json`."""

import pytest

from mail_bridge import cli


@pytest.fixture
def ran(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "cmd_events", lambda a, now: calls.append((a.days, a.json)) or 0)
    monkeypatch.setattr(cli, "cmd_read", lambda a, now: calls.append(("read", a.ref)) or 0)
    return calls


@pytest.mark.parametrize(
    ("cmd", "want"),
    [
        ("events", (14, False)),
        ("events --json", (14, True)),
        ("events --days 7", (7, False)),
        ("events --days 7 --json", (7, True)),
        ("events --json --days 7", (7, True)),
        ("events --days 1", (1, False)),
        ("events --days 60 --json", (60, True)),
    ],
)
def test_serve_read_passes_events(monkeypatch, ran, cmd, want):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", cmd)
    assert cli.main(["serve-read"]) == 0
    assert ran == [want]


@pytest.mark.parametrize(
    "cmd",
    [
        "events --days 0",
        "events --days 61",
        "events --days 100",
        "events --days -1",
        "events --days 7.5",
        "events --days 007",
        "events --days",
        "events --days x",
        "events --days=7",
        "events --days 7 --days 8",
        "events --json --json",
        "events --json extra",
        "events --foo",
        "events extra",
        "events --days 7 --json extra",
        "events; poll",
        "events $(id)",
        "events --json; poll",
        "calendars",
        "Events",
    ],
)
def test_serve_read_refuses_other_events_forms(monkeypatch, ran, capsys, cmd):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", cmd)
    assert cli.main(["serve-read"]) == 2
    assert ran == []
    assert "'events [--days N] [--json]'" in capsys.readouterr().err


def test_serve_read_still_passes_a_read(monkeypatch, ran):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "read a1b2c3")
    assert cli.main(["serve-read"]) == 0
    assert ran == [("read", "a1b2c3")]
