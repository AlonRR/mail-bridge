"""A feed source (D58 (a)): `add-feed`, its name, `[calendar] feed_minutes`, and registrations."""

import os
import tomllib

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


def _cfg():
    return C.load_config(paths.subscriptions(), paths.settings())


def test_add_feed_stores_a_feed_source_and_says_where_the_url_goes(home, capsys):
    assert cli.main(["add-feed", "moodle"]) == 0
    assert [f.name for f in _cfg().feeds] == ["moodle"]
    out = capsys.readouterr().out
    assert str(paths.feed_url_file("moodle")) in out
    assert "setup.md" in out
    stored = tomllib.loads(paths.subscriptions().read_text(encoding="utf-8"))
    assert stored["feed_source"] == [{"name": "moodle"}]


def test_add_feed_makes_the_feeds_folder_owner_only(home):
    cli.main(["add-feed", "moodle"])
    folder = paths.feeds_dir()
    assert folder.is_dir()
    if os.name == "posix":
        assert folder.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("name", ["outlook", "outlook-cal", "moodle"])
def test_a_feed_name_is_unique_across_mailboxes_calendars_and_feeds(home, capsys, name):
    cli.main(["add-feed", "moodle"])
    assert cli.main(["add-feed", name]) == 2
    assert [f.name for f in _cfg().feeds] == ["moodle"]


def test_a_mailbox_or_calendar_cannot_take_a_feeds_name(home):
    cli.main(["add-feed", "moodle"])
    assert cli.main(["add-calendar", "moodle"]) == 2
    assert cli.main(["add-mailbox", "moodle", "graph"]) == 2


@pytest.mark.parametrize("name", ["Bad Name", "../x", "", "a/b", "x" * 41])
def test_a_feed_name_is_a_plain_word(home, name):
    assert cli.main(["add-feed", name]) == 2


def test_a_session_can_register_for_a_feeds_changes(home):
    cli.main(["add-feed", "moodle"])
    assert cli.main(["subscribe", "--address", "m/s", "--name", "deadlines", "--calendar",
                     "moodle"]) == 0  # fmt: skip
    [s] = _cfg().subscriptions
    assert (s.calendar, s.keywords) == ("moodle", [])


def test_the_register_key_works_for_a_feed_and_the_owner_is_told(home, monkeypatch):
    cli.main(["add-feed", "moodle"])
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "subscribe --address m/s --name d --calendar moodle")
    assert cli.main(["serve-register"]) == 0
    [row] = State(paths.state_db()).queued()
    assert "calendar: moodle" in row.body


def test_feed_minutes_defaults_to_30_and_is_read_from_config(home):
    assert _cfg().feed_minutes == 30
    (home / "config.toml").write_text("[calendar]\nfeed_minutes = 90\n", encoding="utf-8")
    assert _cfg().feed_minutes == 90


def test_feed_minutes_is_one_or_more(home):
    (home / "config.toml").write_text("[calendar]\nfeed_minutes = 0\n", encoding="utf-8")
    with pytest.raises(C.ConfigError):
        _cfg()


def test_list_shows_the_feed(home, capsys):
    cli.main(["add-feed", "moodle"])
    capsys.readouterr()
    cli.main(["list"])
    assert "moodle (feed)" in capsys.readouterr().out
