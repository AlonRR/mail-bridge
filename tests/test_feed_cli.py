"""A feed through the command line (D58 (a)): `events`, `calendars`, `poll`, `status`, and the
promise that the feed's URL, which holds an access key, is written nowhere."""

import json
import os
from datetime import UTC, datetime, timedelta

import pytest
from test_ical_feed import DEADLINE, KEY, URL, Resp, ics

from mail_bridge import cli, paths
from mail_bridge.model import Event
from mail_bridge.state import State

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)


class Session:
    def __init__(self, resp=None, boom=None):
        self.resp, self.boom, self.gets = resp, boom, 0

    def get(self, url, timeout=None, stream=False, **kw):
        self.gets += 1
        if self.boom:
            raise self.boom
        return self.resp


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text(
        '[graph]\nclient_id = "cid"\n[bus]\nfrom = "m/mail-bridge"\nadmin = "m/admin"\n'
        '[ha]\nurl = "http://ha.example"\nservice = "notify.x"\n',
        encoding="utf-8",
    )
    cli.main(["add-feed", "moodle"])
    url_file = paths.feed_url_file("moodle")
    url_file.write_text(URL + "\n", encoding="utf-8")
    os.utime(url_file, (1_600_000_000, 1_600_000_000))  # written long before the fake clock
    return tmp_path


def feed(monkeypatch, session):
    monkeypatch.setattr(cli, "feed_session", lambda: session)
    return session


def test_events_lists_feed_events_with_the_feed_name_as_calendar(home, monkeypatch, capsys):
    feed(monkeypatch, Session(Resp(200, ics(DEADLINE))))
    assert cli.main(["events", "--json"], now=NOW) == 0
    [o] = json.loads(capsys.readouterr().out)
    assert o == {
        "title": "Assignment 3 is due",
        "start": "2026-12-05T10:00+02:00",
        "end": "2026-12-05T11:00+02:00",
        "all_day": False,
        "calendar": "moodle",
    }


def test_events_text_says_when_the_feed_was_fetched_on_stderr(home, monkeypatch, capsys):
    feed(monkeypatch, Session(Resp(200, ics(DEADLINE))))
    assert cli.main(["events"], now=NOW) == 0
    cap = capsys.readouterr()
    assert cap.out.strip() == "2026-12-05 10:00-11:00  Assignment 3 is due  [moodle]"
    assert cap.err.strip() == "moodle: fetched 2026-12-03 12:00"  # local time, from the cache


def test_json_mode_has_nothing_on_stderr_and_events_use_the_cache(home, monkeypatch, capsys):
    s = feed(monkeypatch, Session(Resp(200, ics(DEADLINE))))
    cli.main(["events", "--json"], now=NOW)
    cli.main(["events", "--json"], now=NOW + 10 * MIN)
    cap = capsys.readouterr()
    assert cap.err == "" and s.gets == 1
    cli.main(["events", "--json"], now=NOW + 31 * MIN)
    assert s.gets == 2


def test_events_after_a_failed_try_still_answer_from_the_last_good_fetch(home, monkeypatch, capsys):
    s = feed(monkeypatch, Session(Resp(200, ics(DEADLINE))))
    cli.main(["events", "--json"], now=NOW)
    s.resp = Resp(503, "down")
    cli.main(["events", "--json"], now=NOW + 31 * MIN)  # tries, fails
    capsys.readouterr()
    assert cli.main(["events", "--json"], now=NOW + 35 * MIN) == 0
    assert len(json.loads(capsys.readouterr().out)) == 1 and s.gets == 2


def test_feed_events_merge_with_outlook_events(home, monkeypatch, capsys):
    cli.main(["add-calendar", "outlook-cal"])
    capsys.readouterr()
    other = Event("o-1", "Dentist", datetime(2026, 12, 4, 8, 0, tzinfo=UTC),
                  datetime(2026, 12, 4, 9, 0, tzinfo=UTC), False, "Test Calendar", NOW)  # fmt: skip
    cal = type("C", (), {"fetch": lambda self, a, b: [other]})()
    monkeypatch.setattr(cli, "make_calendar_reader", lambda cfg, c: cal)
    feed(monkeypatch, Session(Resp(200, ics(DEADLINE))))
    cli.main(["events", "--json"], now=NOW)
    out = json.loads(capsys.readouterr().out)
    assert [(o["title"], o["calendar"]) for o in out] == [
        ("Dentist", "Test Calendar"), ("Assignment 3 is due", "moodle")]  # fmt: skip


def test_only_a_feed_is_enough_for_events(home, monkeypatch, capsys):
    feed(monkeypatch, Session(Resp(200, ics())))
    assert cli.main(["events", "--json"], now=NOW) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_a_feed_not_set_up_yet_is_said_without_alarm(home, monkeypatch, capsys):
    paths.feed_url_file("moodle").unlink()
    feed(monkeypatch, Session())
    assert cli.main(["events", "--json"], now=NOW) == 1
    err = capsys.readouterr().err
    assert "moodle: not set up yet" in err and "setup.md" in err


def test_an_expired_feed_url_is_said_in_words_for_a_feed(home, monkeypatch, capsys):
    feed(monkeypatch, Session(Resp(403, "no")))
    assert cli.main(["events"], now=NOW) == 1
    err = capsys.readouterr().err
    assert "moodle" in err and "no longer works" in err and "mail-bridge login" not in err


def test_calendars_lists_a_feed_without_asking_the_network(home, monkeypatch, capsys):
    s = feed(monkeypatch, Session())
    assert cli.main(["calendars"], now=NOW) == 0
    assert capsys.readouterr().out.splitlines() == ["moodle: (feed)"]
    assert s.gets == 0


def test_status_lists_the_feed(home, monkeypatch, capsys):
    State(paths.state_db()).mark_ok("moodle", NOW)
    cli.main(["status"], now=NOW)
    assert "moodle (feed): ok" in capsys.readouterr().out


class FakeBus:
    def __init__(self):
        self.sent = []

    def send(self, to, subject, body, kind="fyi"):
        self.sent.append((to, subject, body))
        return "b-1"


def test_poll_reads_the_feed_and_signals_a_change(home, monkeypatch, capsys):
    monkeypatch.setattr(cli, "make_bus", lambda cfg: bus)
    monkeypatch.setattr(cli, "make_notifier", lambda cfg: None)
    bus = FakeBus()
    cli.main(["subscribe", "--address", "m/s", "--name", "d", "--calendar", "moodle"])
    s = feed(monkeypatch, Session(Resp(200, ics(DEADLINE))))
    cli.main(["poll"], now=NOW)
    assert bus.sent == [] and s.gets == 1  # the baseline
    newer = DEADLINE.replace("20261201T080000Z", "20261203T100500Z")  # LAST-MODIFIED moved
    s.resp = Resp(200, ics(newer))
    cli.main(["poll"], now=NOW + 31 * MIN)
    [(to, subject, _)] = bus.sent
    assert (to, subject) == ("m/s", "calendar change: d")


def _everything_written(home):
    for f in home.rglob("*"):
        if f.is_file() and f != paths.feed_url_file("moodle"):
            yield f, f.read_bytes()


@pytest.mark.parametrize("cmd", [["events"], ["events", "--json"], ["calendars"], ["poll"]])
@pytest.mark.parametrize(
    "resp,boom",
    [
        (Resp(200, ics(DEADLINE)), None),
        (Resp(403, "no"), None),
        (Resp(200, "<html>login</html>"), None),
        (Resp(500, "oops"), None),
        (None, ConnectionError(f"Max retries exceeded with url: {URL}")),
        (None, TimeoutError(f"timed out: {URL}")),
    ],
)
def test_the_feed_url_and_its_key_appear_nowhere(home, monkeypatch, capsys, cmd, resp, boom):
    monkeypatch.setattr(cli, "make_bus", lambda cfg: FakeBus())
    monkeypatch.setattr(cli, "make_notifier", lambda cfg: None)
    feed(monkeypatch, Session(resp, boom))
    for step in range(3):  # a first read, a cached one, a retry after the wait
        cli.main(cmd, now=NOW + step * 31 * MIN)
    cap = capsys.readouterr()
    for text in (cap.out, cap.err):
        assert KEY not in text and "export_execute" not in text
    for f, data in _everything_written(home):
        assert KEY.encode() not in data, f
        assert b"export_execute" not in data, f
