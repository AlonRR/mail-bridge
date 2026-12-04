"""The Graph calendar reader, against recorded made-up answers: GET only, and no title is logged."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from mail_bridge.poll import AuthExpired
from mail_bridge.providers.graph_calendar import GraphCalendarReader

from fakes import FakeResp, RecordingSession

G = "https://graph.microsoft.com/v1.0"
START = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
END = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)


def ev(id_, title, start, end, all_day=False, modified="2026-12-01T08:00:00.0000000Z"):
    return {
        "id": id_,
        "subject": title,
        "start": {"dateTime": start, "timeZone": "Asia/Jerusalem"},
        "end": {"dateTime": end, "timeZone": "Asia/Jerusalem"},
        "isAllDay": all_day,
        "lastModifiedDateTime": modified,
    }


def session(status=200):
    calendars = {"value": [{"id": "cal-1=", "name": "Test Calendar"},
                           {"id": "cal-2", "name": "Subscribed Feed"}]}  # fmt: skip
    page1 = {
        "value": [
            ev("e-1", "Team sync", "2026-12-05T10:00:00.0000000", "2026-12-05T11:00:00.0000000")
        ],
        "@odata.nextLink": f"{G}/me/calendars/cal-1=/calendarView?$skiptoken=p2",
    }
    page2 = {"value": [ev("e-2", "Holiday", "2026-12-06T00:00:00.0000000",
                          "2026-12-07T00:00:00.0000000", all_day=True)]}  # fmt: skip
    feed = {
        "value": [
            ev("e-3", "Lecture 1", "2026-12-04T09:00:00.0000000", "2026-12-04T10:30:00.0000000")
        ]
    }
    return RecordingSession([
        (lambda u, p: u == f"{G}/me/calendars", FakeResp(status, calendars)),
        (lambda u, p: u.endswith("cal-1=/calendarView") and "$skiptoken" not in u,
         FakeResp(200, page1)),
        (lambda u, p: "$skiptoken=p2" in u, FakeResp(200, page2)),
        (lambda u, p: u.endswith("cal-2/calendarView"), FakeResp(200, feed)),
    ])  # fmt: skip


def reader(s):
    return GraphCalendarReader("outlook-cal", lambda: "a-1", "Asia/Jerusalem", session=s)


def test_calendars_lists_names():
    s = session()
    assert [c.name for c in reader(s).calendars()] == ["Test Calendar", "Subscribed Feed"]


def test_events_across_calendars_and_pages_with_the_wanted_fields():
    s = session()
    events = reader(s).fetch(START, END)
    assert sorted(e.id for e in events) == ["e-1", "e-2", "e-3"]
    e1 = next(e for e in events if e.id == "e-1")
    assert (e1.title, e1.calendar, e1.all_day) == ("Team sync", "Test Calendar", False)
    assert e1.start == datetime(2026, 12, 5, 8, 0, tzinfo=UTC)  # 10:00 in Israel
    assert e1.end == datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
    assert e1.modified == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    assert next(e for e in events if e.id == "e-2").all_day is True
    assert next(e for e in events if e.id == "e-3").calendar == "Subscribed Feed"


def test_the_request_asks_for_the_window_the_fields_and_the_timezone():
    s = session()
    reader(s).fetch(START, END)
    views = [r for r in s.requests if r[1].endswith("/cal-1=/calendarView")]
    _, _, params, headers = views[0]
    assert params["startDateTime"] == "2026-12-03T10:00:00Z"
    assert params["endDateTime"] == "2026-12-17T10:00:00Z"
    assert set(params["$select"].split(",")) == {
        "id", "subject", "start", "end", "isAllDay", "lastModifiedDateTime"}  # fmt: skip
    assert headers["Prefer"] == 'outlook.timezone="Asia/Jerusalem"'
    assert headers["Authorization"] == "Bearer a-1"
    assert any("$skiptoken=p2" in r[1] for r in s.requests)  # the nextLink was followed


def test_every_request_is_a_get():
    s = session()
    r = reader(s)
    r.calendars()
    r.fetch(START, END)
    assert s.requests and set(s.methods) == {"GET"}


def test_a_401_means_the_sign_in_expired():
    with pytest.raises(AuthExpired):
        reader(session(401)).calendars()


def test_a_link_to_another_host_is_refused():
    s = session()
    evil = {"value": [], "@odata.nextLink": "https://evil.example.com/x"}
    s.routes.insert(0, (lambda u, p: u.endswith("cal-1=/calendarView") and "$skiptoken" not in u,
                        FakeResp(200, evil)))  # fmt: skip
    with pytest.raises(RuntimeError, match="another host"):
        reader(s).fetch(START, END)


def test_a_calendar_id_cannot_reach_another_path():
    bad = {"value": [{"id": "../me/messages", "name": "x"}]}
    s = RecordingSession([(lambda u, p: u == f"{G}/me/calendars", FakeResp(200, bad))])
    with pytest.raises(ValueError):
        reader(s).fetch(START, END)


# No write path (D50 (a)): the source of everything the calendar feature adds holds only GET.

SRC = Path(__file__).parent.parent / "src" / "mail_bridge"
CALENDAR_SOURCES = [
    "providers/graph_calendar.py",
    "providers/graph.py",
    "providers/ical_feed.py",
    "events.py",
    "calendar_poll.py",
    "feed_cache.py",
]


@pytest.mark.parametrize("name", CALENDAR_SOURCES)
def test_the_calendar_source_has_no_write_call(name):
    text = (SRC / name).read_text(encoding="utf-8")
    assert text, name
    for call in (".post(", ".patch(", ".put(", ".delete(", ".request("):
        assert call not in text, f"{name} has {call}"
    verbs = re.findall(r"""["']\s*(GET|POST|PATCH|PUT|DELETE|HEAD|OPTIONS)\s*["']""", text, re.I)
    assert [v for v in verbs if v.upper() != "GET"] == [], name
