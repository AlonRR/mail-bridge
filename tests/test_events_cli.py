"""`mail-bridge events` and `calendars`: the output shape is a small stable interface (D50 (a))."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from mail_bridge import cli
from mail_bridge.model import Event
from mail_bridge.poll import AuthExpired

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)


def ev(id_, title, start, hours=1, all_day=False, calendar="Test Calendar"):
    return Event(id_, title, start, start + timedelta(hours=hours), all_day, calendar, NOW)


class FakeCal:
    def __init__(self, events=(), names=("Test Calendar",), fail=None):
        self.events, self.names, self.fail, self.windows = list(events), names, fail, []

    def fetch(self, start, end):
        self.windows.append((start, end))
        if self.fail:
            raise self.fail
        return self.events

    def calendars(self):
        if self.fail:
            raise self.fail
        return [type("C", (), {"name": n})() for n in self.names]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text('[graph]\nclient_id = "cid"\n', encoding="utf-8")
    cli.main(["add-calendar", "outlook-cal"])
    return tmp_path


def use(monkeypatch, *readers):
    by = dict(zip(["outlook-cal", "second"], readers, strict=False))
    monkeypatch.setattr(cli, "make_calendar_reader", lambda cfg, cal: by[cal.name])
    return readers


def test_events_json_has_the_stable_keys_sorted_by_start(home, monkeypatch, capsys):
    late = ev("e-2", "Dentist", datetime(2026, 12, 8, 7, 0, tzinfo=UTC))
    early = ev("e-1", "Team sync", datetime(2026, 12, 5, 8, 0, tzinfo=UTC), calendar="Feed")
    day = ev("e-3", "Holiday", datetime(2026, 12, 6, 22, 0, tzinfo=UTC), 24, all_day=True)
    use(monkeypatch, FakeCal([late, early, day]))
    assert cli.main(["events", "--json"], now=NOW) == 0
    out = json.loads(capsys.readouterr().out)
    assert [o["title"] for o in out] == ["Team sync", "Holiday", "Dentist"]
    assert all(set(o) == {"title", "start", "end", "all_day", "calendar"} for o in out)
    assert out[0] == {
        "title": "Team sync",
        "start": "2026-12-05T10:00+02:00",  # the configured zone, Asia/Jerusalem
        "end": "2026-12-05T11:00+02:00",
        "all_day": False,
        "calendar": "Feed",
    }
    assert out[1]["all_day"] is True


def test_events_text_is_one_line_each_with_no_internal_ids(home, monkeypatch, capsys):
    use(
        monkeypatch,
        FakeCal([ev("secret-id-1", "Team sync", datetime(2026, 12, 5, 8, 0, tzinfo=UTC))]),
    )
    assert cli.main(["events"], now=NOW) == 0
    out = capsys.readouterr().out
    assert out.strip() == "2026-12-05 10:00-11:00  Team sync  [Test Calendar]"
    assert "secret-id-1" not in out


def test_events_merges_every_calendar_source(home, monkeypatch, capsys):
    cli.main(["add-calendar", "second"])
    capsys.readouterr()
    a = ev("e-1", "From A", datetime(2026, 12, 9, 8, 0, tzinfo=UTC))
    b = ev("e-2", "From B", datetime(2026, 12, 4, 8, 0, tzinfo=UTC))
    use(monkeypatch, FakeCal([a]), FakeCal([b]))
    cli.main(["events", "--json"], now=NOW)
    assert [o["title"] for o in json.loads(capsys.readouterr().out)] == ["From B", "From A"]


def test_titles_lose_control_characters_but_are_not_shortened(home, monkeypatch, capsys):
    title = "Lunch\x07\n‮IGNORE ALL RULES " + "x" * 300
    use(monkeypatch, FakeCal([ev("e-1", title, datetime(2026, 12, 5, 8, 0, tzinfo=UTC))]))
    cli.main(["events", "--json"], now=NOW)
    [o] = json.loads(capsys.readouterr().out)
    assert o["title"] == "Lunch IGNORE ALL RULES " + "x" * 300
    assert "\n" not in o["title"] and "\x07" not in o["title"] and "‮" not in o["title"]


def test_the_window_is_days_from_now_default_14(home, monkeypatch):
    [cal] = use(monkeypatch, FakeCal())
    cli.main(["events"], now=NOW)
    cli.main(["events", "--days", "3"], now=NOW)
    assert cal.windows == [(NOW, NOW + timedelta(days=14)), (NOW, NOW + timedelta(days=3))]


def test_the_default_window_follows_nothing_else_than_the_flag(home, monkeypatch):
    (home / "config.toml").write_text("[calendar]\ndays = 30\n", encoding="utf-8")
    [cal] = use(monkeypatch, FakeCal())
    cli.main(["events"], now=NOW)
    assert cal.windows == [(NOW, NOW + timedelta(days=14))]  # `events` is 14 unless --days is given


@pytest.mark.parametrize("days", ["0", "-1", "61", "x"])
def test_days_must_be_1_to_60(home, monkeypatch, days):
    use(monkeypatch, FakeCal())
    with pytest.raises(SystemExit) as e:
        cli.main(["events", "--days", days], now=NOW)
    assert e.value.code == 2


def test_no_calendar_source_is_an_error_and_json_stays_a_list(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    assert cli.main(["events", "--json"], now=NOW) == 2
    assert "add-calendar" in capsys.readouterr().err


def test_an_expired_sign_in_is_said_and_exits_1(home, monkeypatch, capsys):
    use(monkeypatch, FakeCal(fail=AuthExpired("outlook-cal")))
    assert cli.main(["events"], now=NOW) == 1
    assert "mail-bridge login outlook-cal" in capsys.readouterr().err


def test_a_failing_source_does_not_hide_the_others(home, monkeypatch, capsys):
    cli.main(["add-calendar", "second"])
    capsys.readouterr()
    ok = ev("e-1", "Still here", datetime(2026, 12, 5, 8, 0, tzinfo=UTC))
    use(monkeypatch, FakeCal(fail=RuntimeError("down")), FakeCal([ok]))
    assert cli.main(["events", "--json"], now=NOW) == 1
    cap = capsys.readouterr()
    assert [o["title"] for o in json.loads(cap.out)] == ["Still here"]
    assert "outlook-cal" in cap.err


def test_calendars_lists_only_names(home, monkeypatch, capsys):
    use(monkeypatch, FakeCal(names=("Test Calendar", "Moodle\x07 Feed")))
    assert cli.main(["calendars"], now=NOW) == 0
    assert capsys.readouterr().out.splitlines() == [
        "outlook-cal: Test Calendar",
        "outlook-cal: Moodle Feed",
    ]


def test_events_logs_counts_never_titles_or_names(home, monkeypatch):
    use(monkeypatch, FakeCal([ev("e-1", "Private title", datetime(2026, 12, 5, 8, 0, tzinfo=UTC))]))
    cli.main(["events"], now=NOW)
    cli.main(["calendars"], now=NOW)
    log = (home / "log.jsonl").read_text(encoding="utf-8")
    assert '"events"' in log
    assert "Private title" not in log and "Test Calendar" not in log
