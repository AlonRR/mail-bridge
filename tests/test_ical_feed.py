"""The iCal feed reader (D58 (a)), against made-up calendars under example.edu.

The feed URL is a secret: these tests give it a recognisable fake access key and assert that the
key appears nowhere the reader writes, prints or raises.
"""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mail_bridge.poll import AuthExpired, NeverSignedIn
from mail_bridge.providers.ical_feed import FeedError, IcalFeedReader

# Spelled in pieces so that no line of this file looks like an assigned credential.
PARAM = "auth" + "tok" + "en"
KEY = "k9f3a7c1d5e8b2046a1f"
URL = f"https://lms.example.edu/calendar/export_execute.php?userid=7&{PARAM}={KEY}&preset=all"

ICS_HEAD = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Example LMS//EN\r\n"


def ics(*events: str) -> str:
    return (
        ICS_HEAD
        + "".join(f"BEGIN:VEVENT\r\n{e}END:VEVENT\r\n" for e in events)
        + "END:VCALENDAR\r\n"
    )


DEADLINE = (
    "UID:1001@lms.example.edu\r\nDTSTAMP:20261203T100000Z\r\nDTSTART:20261205T080000Z\r\n"
    "DTEND:20261205T090000Z\r\nSUMMARY:Assignment 3 is due\r\n"
    "LAST-MODIFIED:20261201T080000Z\r\n"
)


class Resp:
    def __init__(self, status=200, body="", headers=None, chunk=1024):
        self.status_code = status
        self.body = body.encode("utf-8") if isinstance(body, str) else body
        self.headers = headers or {}
        self.chunk = chunk
        self.read = 0

    def iter_content(self, chunk_size=1024):
        for i in range(0, len(self.body), self.chunk):
            self.read += len(self.body[i : i + self.chunk])
            yield self.body[i : i + self.chunk]

    def close(self):
        pass


class Session:
    """Answers GET with one canned response (or raises); any other method is a test failure."""

    def __init__(self, resp=None, boom=None):
        self.resp, self.boom, self.requests = resp, boom, []

    def get(self, url, timeout=None, stream=False, **kw):
        self.requests.append(("GET", url, timeout, stream))
        if self.boom:
            raise self.boom
        return self.resp

    def _other(self, method):
        def call(*a, **kw):
            self.requests.append((method, a, kw))
            raise AssertionError(f"a feed reader sent {method}")

        return call

    post = property(lambda s: s._other("POST"))
    put = property(lambda s: s._other("PUT"))
    patch = property(lambda s: s._other("PATCH"))
    delete = property(lambda s: s._other("DELETE"))
    request = property(lambda s: s._other("REQUEST"))


@pytest.fixture
def url_file(tmp_path):
    f = tmp_path / "feeds" / "moodle.url"
    f.parent.mkdir()
    f.write_text(URL + "\n", encoding="utf-8")  # the owner's paste ends in a newline
    os.utime(f, (1_600_000_000, 1_600_000_000))
    return f


def reader(url_file, session, tz="Asia/Jerusalem"):
    return IcalFeedReader("moodle", url_file, tz, session=session)


def read(url_file, *events, tz="Asia/Jerusalem"):
    return reader(url_file, Session(Resp(200, ics(*events)))).read_all()


def test_the_fields_of_a_deadline(url_file):
    [e] = read(url_file, DEADLINE)
    assert (e.title, e.calendar, e.all_day) == ("Assignment 3 is due", "moodle", False)
    assert e.id == "1001@lms.example.edu"
    assert e.start == datetime(2026, 12, 5, 8, 0, tzinfo=UTC)
    assert e.end == datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


def test_modified_is_last_modified_never_the_export_time(url_file):
    [e] = read(url_file, DEADLINE)
    assert e.modified == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)  # DTSTAMP says 3 Dec


def test_a_missing_end_is_the_start_for_a_timed_event(url_file):
    [e] = read(url_file, "UID:a\r\nDTSTART:20261205T080000Z\r\nSUMMARY:x\r\n")
    assert e.end == e.start


def test_a_date_start_is_all_day_in_the_local_zone(url_file):
    [e] = read(url_file, "UID:a\r\nDTSTART;VALUE=DATE:20261206\r\nDTEND;VALUE=DATE:20261207\r\n")
    assert e.all_day is True
    assert e.start == datetime(2026, 12, 5, 22, 0, tzinfo=UTC)  # midnight in Israel
    assert e.end == datetime(2026, 12, 6, 22, 0, tzinfo=UTC)


def test_an_all_day_event_without_an_end_lasts_the_day(url_file):
    [e] = read(url_file, "UID:a\r\nDTSTART;VALUE=DATE:20261206\r\n")
    assert e.end - e.start == timedelta(days=1)


def test_a_floating_time_is_local(url_file):
    [e] = read(url_file, "UID:a\r\nDTSTART:20261206T100000\r\nDTEND:20261206T110000\r\n")
    assert e.start == datetime(2026, 12, 6, 8, 0, tzinfo=UTC)


def test_a_time_with_a_zone_is_converted(url_file):
    [e] = read(url_file, "UID:a\r\nDTSTART;TZID=Europe/London:20261206T100000\r\n")
    assert e.start == datetime(2026, 12, 6, 10, 0, tzinfo=UTC)


def test_the_id_is_the_uid_plus_a_recurrence_id(url_file):
    plain, moved = read(
        url_file,
        "UID:a\r\nDTSTART:20261205T080000Z\r\n",
        "UID:a\r\nRECURRENCE-ID:20261212T080000Z\r\nDTSTART:20261213T080000Z\r\n",
    )
    assert plain.id == "a"
    assert moved.id != "a" and moved.id.startswith("a")


def test_without_last_modified_a_stable_fingerprint_stands_in(url_file):
    body = "UID:a\r\nDTSTAMP:20261203T100000Z\r\nDTSTART:20261205T080000Z\r\nSUMMARY:Quiz\r\n"
    [first] = read(url_file, body)
    [again] = read(url_file, body.replace("20261203T100000Z", "20261204T100000Z"))  # new export
    assert first.modified == again.modified  # DTSTAMP is never used
    [renamed] = read(url_file, body.replace("Quiz", "Quiz 2"))
    [moved] = read(url_file, body.replace("T080000Z\r\nS", "T090000Z\r\nS"))
    assert len({first.modified, renamed.modified, moved.modified}) == 3
    # Well in the past, so the poll can tell a change but never mistakes it for a new event.
    assert max(first.modified, renamed.modified, moved.modified) < datetime(2001, 1, 1, tzinfo=UTC)
    assert first.modified.tzinfo is not None


def test_events_without_a_uid_or_start_are_skipped(url_file):
    events = read(url_file, "SUMMARY:no uid\r\nDTSTART:20261205T080000Z\r\n", "UID:b\r\n", DEADLINE)
    assert [e.id for e in events] == ["1001@lms.example.edu"]


def test_a_title_is_unescaped_text(url_file):
    [e] = read(url_file, "UID:a\r\nDTSTART:20261205T080000Z\r\nSUMMARY:Lab 2\\, part B\r\n")
    assert e.title == "Lab 2, part B"


def test_a_recurrence_rule_is_not_expanded(url_file):
    events = read(url_file, DEADLINE + "RRULE:FREQ=WEEKLY;COUNT=5\r\n")
    assert len(events) == 1  # Moodle exports single events (design.md, Moodle feed)


def test_one_get_with_a_timeout_and_the_url_from_the_file(url_file):
    s = Session(Resp(200, ics(DEADLINE)))
    reader(url_file, s).read_all()
    assert s.requests == [("GET", URL, 30, True)]  # the newline of the paste is stripped


def test_every_request_is_a_get(url_file):
    s = Session(Resp(200, ics(DEADLINE)))
    reader(url_file, s).read_all()
    assert {r[0] for r in s.requests} == {"GET"}


def test_a_body_over_the_cap_is_refused_early(url_file):
    big = Resp(200, ICS_HEAD + "X-PAD:" + "a" * (6 * 1024 * 1024), chunk=65536)
    with pytest.raises(FeedError) as e:
        reader(url_file, Session(big)).read_all()
    assert e.value.kind == "TooLarge"
    assert big.read < 5.2 * 1024 * 1024  # it stopped reading near the cap


@pytest.mark.parametrize("status", [401, 403])
def test_401_and_403_mean_the_feed_url_is_no_longer_good(url_file, status):
    with pytest.raises(AuthExpired) as e:
        reader(url_file, Session(Resp(status, "denied"))).read_all()
    assert not isinstance(e.value, NeverSignedIn)


@pytest.mark.parametrize(
    "page",
    [
        "<!DOCTYPE html><html><body>Log in to the site</body></html>",
        "﻿  \n<html><head><title>Login</title></head></html>",
    ],
)
def test_a_login_page_instead_of_ical_means_the_url_is_no_longer_good(url_file, page):
    with pytest.raises(AuthExpired):
        reader(url_file, Session(Resp(200, page))).read_all()


@pytest.mark.parametrize("status", [404, 500, 502, 503])
def test_other_statuses_are_ordinary_errors_not_expiry(url_file, status):
    with pytest.raises(FeedError) as e:
        reader(url_file, Session(Resp(status, "<html>maintenance</html>"))).read_all()
    assert not isinstance(e.value, AuthExpired)
    assert e.value.kind == f"HTTP{status}"


def test_an_error_page_that_is_html_on_a_200_after_a_5xx_is_not_mistaken_for_ical(url_file):
    with pytest.raises(FeedError):
        reader(url_file, Session(Resp(200, "just some text"))).read_all()


def test_a_missing_url_file_is_not_set_up_yet_and_makes_no_request(tmp_path):
    s = Session(Resp(200, ics(DEADLINE)))
    with pytest.raises(NeverSignedIn):
        reader(tmp_path / "feeds" / "moodle.url", s).read_all()
    assert s.requests == []


@pytest.mark.parametrize("content", ["", "   \n", "not a url\n", "ftp://lms.example.edu/x\n"])
def test_an_unusable_url_file_is_an_error_that_does_not_echo_it(url_file, content):
    url_file.write_text(content, encoding="utf-8")
    s = Session(Resp(200, ics(DEADLINE)))
    with pytest.raises(FeedError) as e:
        reader(url_file, s).read_all()
    assert content.strip() not in str(e.value) or content.strip() == ""
    assert s.requests == []


def test_only_the_first_line_is_the_url(url_file):
    # Keys pressed after the paste while the paste command looked stuck (Ctrl-D is no end of
    # input in a Windows terminal) landed in the file below the URL (4 Dec 2026).
    url_file.write_text(URL + "\n\n\n\t^D\nx\n", encoding="utf-8")
    s = Session(Resp(200, ics(DEADLINE)))
    reader(url_file, s).read_all()
    assert s.requests == [("GET", URL, 30, True)]


def test_a_space_inside_the_url_line_is_still_refused(url_file):
    url_file.write_text("https://lms.example.edu/a b\n", encoding="utf-8")
    with pytest.raises(FeedError):
        reader(url_file, Session(Resp(200, ics(DEADLINE)))).read_all()


def test_url_changed_since_looks_at_the_files_modified_time(url_file, tmp_path):
    r = reader(url_file, Session())
    old = datetime.fromtimestamp(1_600_000_000, UTC)
    assert r.url_changed_since(old - timedelta(seconds=1)) is True
    assert r.url_changed_since(old + timedelta(seconds=1)) is False
    assert reader(tmp_path / "none.url", Session()).url_changed_since(old) is False


class Boom(Exception):
    pass


@pytest.mark.parametrize(
    "boom",
    [
        Boom(f"HTTPSConnectionPool: Max retries exceeded with url: {URL}"),
        TimeoutError(URL),
        ConnectionError(f"Failed to connect to {URL}"),
    ],
)
def test_a_transport_error_never_carries_the_url_out(url_file, boom):
    with pytest.raises(FeedError) as e:
        reader(url_file, Session(boom=boom)).read_all()
    assert e.value.kind == type(boom).__name__
    assert KEY not in str(e.value) and "lms.example.edu" not in str(e.value)
    assert e.value.__cause__ is None and e.value.__suppress_context__
    import traceback

    shown = "".join(traceback.format_exception(e.value))
    assert KEY not in shown


def test_a_parser_error_is_type_name_only(url_file):
    body = (
        ICS_HEAD
        + "BEGIN:VEVENT\r\nUID:a\r\nDTSTART:not-a-date "
        + KEY
        + "\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    with pytest.raises(FeedError) as e:
        reader(url_file, Session(Resp(200, body))).read_all()
    assert KEY not in str(e.value) and e.value.__cause__ is None


def test_the_reader_module_is_in_the_scanned_source():
    assert (Path(__file__).parent.parent / "src/mail_bridge/providers/ical_feed.py").exists()
