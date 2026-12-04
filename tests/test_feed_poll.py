"""A feed in the poll (D58 (a)): fetched no more often than feed_minutes, then the same window,
diff, baseline and change signal as an Outlook calendar, from the cache in between."""

from datetime import UTC, datetime, timedelta

import pytest
from test_poll import FakeBus, FakeNotifier

from mail_bridge.config import Config, FeedConf
from mail_bridge.feed_cache import CachedFeed
from mail_bridge.log import EventLog
from mail_bridge.model import Event
from mail_bridge.poll import AuthExpired, NeverSignedIn, run_poll
from mail_bridge.providers.ical_feed import FeedError
from mail_bridge.state import State

from conftest import make_sub

T = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)  # 12:00 in Israel: outside quiet hours
DAY = timedelta(days=1)
MIN = timedelta(minutes=1)


def ev(id_, title="Assignment 3 is due", start=None, modified=None):
    start = start or T + 2 * DAY
    return Event(id_, title, start, start + timedelta(hours=1), False, "moodle",
                 modified or T - 10 * DAY)  # fmt: skip


class FakeFeed:
    """Stands in for IcalFeedReader: counts every read, can fail, can say the URL file changed."""

    def __init__(self, events=(), fail=None):
        self.events, self.fail, self.reads, self.rewritten = list(events), fail, 0, False

    def read_all(self):
        self.reads += 1
        if self.fail:
            raise self.fail
        return list(self.events)

    def url_changed_since(self, when):
        return self.rewritten


def setup(tmp_path, minutes=30):
    cfg = Config(
        mailboxes=[],
        subscriptions=[make_sub(name="deadlines", address="machine/sessions", keywords=[],
                                calendar="moodle")],
        feeds=[FeedConf("moodle")],
        feed_minutes=minutes,
        admin_address="machine/admin",
        timezone="Asia/Jerusalem",
    )  # fmt: skip
    return cfg, State(tmp_path / "state.db"), EventLog(tmp_path / "log.jsonl")


def poll(cfg, state, log, feed, bus, now, ha=None):
    cached = CachedFeed("moodle", feed, state, cfg.feed_minutes, now)
    return run_poll(cfg, state, {"moodle": cached}, bus, ha or FakeNotifier(), log, now=now)


def baseline(tmp_path, events, **kw):
    cfg, state, log = setup(tmp_path, **kw)
    feed, bus = FakeFeed(events), FakeBus()
    poll(cfg, state, log, feed, bus, T)
    return cfg, state, log, feed, bus


def test_the_first_poll_sets_the_baseline_and_sends_nothing(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1", modified=T - 60 * MIN)])
    assert bus.sent == []
    assert state.calendar_events("moodle").keys() == {"u-1"}
    assert state.mailbox("moodle").watermark == T


def test_the_feed_is_fetched_no_more_often_than_feed_minutes(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    for minutes in (5, 10, 29):
        poll(cfg, state, log, feed, bus, T + minutes * MIN)
    assert feed.reads == 1
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    assert feed.reads == 2
    poll(cfg, state, log, feed, bus, T + 40 * MIN)
    assert feed.reads == 2


def test_an_event_made_between_a_fetch_and_a_cached_poll_is_still_announced(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.events.append(ev("u-2", "Quiz 1", start=T + 3 * DAY, modified=T + 10 * MIN))
    poll(cfg, state, log, feed, bus, T + 15 * MIN)  # cached: the feed is not asked
    poll(cfg, state, log, feed, bus, T + 25 * MIN)
    assert bus.sent == []
    poll(cfg, state, log, feed, bus, T + 30 * MIN)  # the fetch that shows it
    [(to, subject, body)] = bus.sent
    assert (to, subject) == ("machine/sessions", "calendar change: deadlines")
    assert "  added    2026-12-06 12:00  [untrusted] Quiz 1" in body
    poll(cfg, state, log, feed, bus, T + 35 * MIN)
    poll(cfg, state, log, feed, bus, T + 65 * MIN)
    assert len(bus.sent) == 1


def test_the_watermark_of_a_feed_is_the_time_of_its_data(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    poll(cfg, state, log, feed, bus, T + 20 * MIN)  # cached
    assert state.mailbox("moodle").watermark == T
    poll(cfg, state, log, feed, bus, T + 31 * MIN)  # fetched
    assert state.mailbox("moodle").watermark == T + 31 * MIN


def test_a_moved_deadline_is_a_change(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.events = [ev("u-1", "Assignment 3 is due", start=T + 4 * DAY, modified=T + 5 * MIN)]
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    [(_, _, body)] = bus.sent
    assert "  changed  2026-12-07 12:00  [untrusted] Assignment 3 is due" in body


def test_a_removed_deadline_is_a_removal(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.events = []
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    [(_, _, body)] = bus.sent
    assert "  removed  2026-12-05 12:00" in body


def test_the_cache_holds_the_whole_feed_not_only_the_polls_window(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("near"), ev("far", start=T + 40 * DAY)])
    assert state.calendar_events("moodle").keys() == {"near"}  # the 14-day window of the poll
    cached = CachedFeed("moodle", feed, state, 30, T + 5 * MIN)
    got = cached.fetch(T + 5 * MIN, T + 60 * DAY)
    assert {e.id for e in got} == {"near", "far"} and feed.reads == 1


def test_the_cache_survives_a_new_state_handle_and_keeps_titles_in_state_db_only(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1", "Quiz 1")])
    state.close()
    again = State(tmp_path / "state.db")
    got = CachedFeed("moodle", feed, again, 30, T + 5 * MIN).fetch(T, T + 14 * DAY)
    assert [e.title for e in got] == ["Quiz 1"] and feed.reads == 1
    assert "Quiz 1" not in (tmp_path / "log.jsonl").read_text(encoding="utf-8")


def test_an_expired_url_alerts_once_and_the_feed_is_retried_at_the_polite_rate(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    ha = FakeNotifier()
    feed.fail = AuthExpired("moodle")
    poll(cfg, state, log, feed, bus, T + 31 * MIN, ha)
    assert [s[0] for s in bus.sent] == ["machine/admin"]
    assert len(ha.sent) == 1
    n_bus, n_ha = len(bus.sent), len(ha.sent)
    poll(cfg, state, log, feed, bus, T + 40 * MIN, ha)  # within the wait: no read, no alert
    poll(cfg, state, log, feed, bus, T + 70 * MIN, ha)  # read again, still bad: no second alert
    assert (len(bus.sent), len(ha.sent)) == (n_bus, n_ha)
    assert feed.reads == 3  # T, T+31, T+70
    assert state.mailbox("moodle").status == "expired"
    feed.fail = None  # the owner fixed the feed
    poll(cfg, state, log, feed, bus, T + 101 * MIN, ha)
    assert state.mailbox("moodle").status == "ok" and feed.reads == 4


def test_the_expiry_message_tells_the_owner_how_to_renew_a_feed_not_to_log_in(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.fail = AuthExpired("moodle")
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    [(to, subject, body)] = [s for s in bus.sent if "expired" in s[1]]
    assert to == "machine/admin" and "feed moodle" in body
    assert "mail-bridge login" not in body and "setup.md" in body


def test_a_rewritten_url_file_is_tried_at_once(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.fail = AuthExpired("moodle")
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    assert feed.reads == 2
    feed.fail, feed.rewritten = None, True
    poll(cfg, state, log, feed, bus, T + 35 * MIN)
    assert feed.reads == 3 and state.mailbox("moodle").status == "ok"


def test_a_feed_not_set_up_yet_waits_quietly(tmp_path):
    cfg, state, log = setup(tmp_path)
    feed, bus, ha = FakeFeed(fail=NeverSignedIn("moodle")), FakeBus(), FakeNotifier()
    poll(cfg, state, log, feed, bus, T, ha)
    poll(cfg, state, log, feed, bus, T + 31 * MIN, ha)
    assert bus.sent == [] and ha.sent == []
    assert state.mailbox("moodle").status == "ok"
    assert '"not_signed_in"' in (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    feed.fail, feed.events, feed.rewritten = None, [ev("u-1")], True  # the owner writes the URL
    poll(cfg, state, log, feed, bus, T + 33 * MIN, ha)
    assert state.calendar_events("moodle").keys() == {"u-1"} and bus.sent == []


def test_another_error_is_logged_by_type_and_keeps_the_baseline(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.fail = FeedError("ConnectionError")
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    assert state.calendar_events("moodle").keys() == {"u-1"}
    assert state.mailbox("moodle").watermark == T
    assert state.mailbox("moodle").last_error == "ConnectionError"
    assert bus.sent == []
    text = (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    assert '"read_error"' in text and "ConnectionError" in text
    feed.fail, feed.events = None, [ev("u-1"), ev("u-2", modified=T + 35 * MIN)]
    poll(cfg, state, log, feed, bus, T + 62 * MIN)  # the next good read is diffed against T
    [(_, _, body)] = bus.sent
    assert "added" in body


def test_a_failing_feed_is_not_hammered(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")])
    feed.fail = FeedError("TimeoutError")
    for minutes in (31, 36, 41, 55):
        poll(cfg, state, log, feed, bus, T + minutes * MIN)
    assert feed.reads == 2  # the baseline read and one failed try
    poll(cfg, state, log, feed, bus, T + 62 * MIN)
    assert feed.reads == 3


def test_a_feed_that_has_never_worked_is_not_hammered_either(tmp_path):
    cfg, state, log = setup(tmp_path)
    feed, bus = FakeFeed(fail=FeedError("TimeoutError")), FakeBus()
    for minutes in (0, 5, 10, 29):
        poll(cfg, state, log, feed, bus, T + minutes * MIN)
    assert feed.reads == 1
    errs = (tmp_path / "log.jsonl").read_text(encoding="utf-8").count('"read_error"')
    assert errs == 1


def test_the_log_carries_counts_only(tmp_path):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1", "Secret quiz title")])
    feed.events.append(ev("u-2", "Another private title", modified=T + MIN))
    poll(cfg, state, log, feed, bus, T + 31 * MIN)
    text = (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    assert '"calendar_read"' in text
    assert "Secret quiz" not in text and "private title" not in text


@pytest.mark.parametrize("minutes", [1, 30, 120])
def test_feed_minutes_is_the_setting(tmp_path, minutes):
    cfg, state, log, feed, bus = baseline(tmp_path, [ev("u-1")], minutes=minutes)
    poll(cfg, state, log, feed, bus, T + (minutes - 1) * MIN)
    assert feed.reads == 1
    poll(cfg, state, log, feed, bus, T + (minutes + 1) * MIN)
    assert feed.reads == 2
