"""A session subscribes to a calendar source's changes with `subscribe --calendar <source>`."""

import pytest

from mail_bridge import cli, paths
from mail_bridge import config as C
from mail_bridge.state import State


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text(
        '[bus]\nfrom = "m/mail-bridge"\nadmin = "m/admin"\n', encoding="utf-8"
    )
    cli.main(["add-calendar", "outlook-cal"])
    cli.main(["add-mailbox", "outlook", "graph"])
    return tmp_path


def _subs():
    return C.load_config(paths.subscriptions(), paths.settings()).subscriptions


SUB = "subscribe --address m/s --name 'agenda watch' --calendar outlook-cal"


def test_a_calendar_registration_needs_no_keywords(home, capsys):
    assert cli.main(["subscribe", "--address", "m/s", "--name", "agenda", "--calendar",
                     "outlook-cal"]) == 0  # fmt: skip
    [s] = _subs()
    assert (s.calendar, s.keywords, s.kind) == ("outlook-cal", [], "fyi")
    assert "calendar" in capsys.readouterr().out


def test_the_kind_is_the_registrations_own(home):
    assert cli.main(["subscribe", "--address", "m/s", "--name", "agenda", "--calendar",
                     "outlook-cal", "--kind", "request"]) == 0  # fmt: skip
    assert _subs()[0].kind == "request"


@pytest.mark.parametrize(
    "extra",
    [["--calendar", "nope"], ["--calendar", "outlook"],  # not a calendar source
     ["--calendar", "outlook-cal", "--keyword", "yy"],
     ["--calendar", "outlook-cal", "--sender", "@shop.example"],
     ["--calendar", "outlook-cal", "--mailbox", "outlook"], []],
)  # fmt: skip
def test_a_bad_calendar_registration_is_refused(home, capsys, extra):
    assert cli.main(["subscribe", "--address", "m/s", "--name", "agenda", *extra]) == 2
    assert _subs() == []


def test_a_mail_registration_still_needs_a_keyword(home):
    assert cli.main(["subscribe", "--address", "m/s", "--name", "agenda"]) == 2


def test_list_shows_the_calendar_registration_and_sources(home, capsys):
    cli.main(
        SUB.replace("subscribe ", "subscribe ").split()[:1]
        + ["--address", "m/s", "--name", "agenda", "--calendar", "outlook-cal"]
    )
    capsys.readouterr()
    cli.main(["list"])
    out = capsys.readouterr().out
    assert "Calendars:" in out and "outlook-cal" in out
    assert "calendar:  outlook-cal" in out


def test_unsubscribe_removes_it(home):
    cli.main(["subscribe", "--address", "m/s", "--name", "agenda", "--calendar", "outlook-cal"])
    assert cli.main(["unsubscribe", "--address", "m/s", "--name", "agenda"]) == 0
    assert _subs() == []


def test_over_the_register_key_it_works_and_the_owner_is_told(home, monkeypatch):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", SUB)
    assert cli.main(["serve-register"]) == 0
    [s] = _subs()
    assert s.calendar == "outlook-cal"
    [row] = State(paths.state_db()).queued()
    assert (row.target, "added" in row.subject) == ("m/admin", True)
    assert "calendar: outlook-cal" in row.body
