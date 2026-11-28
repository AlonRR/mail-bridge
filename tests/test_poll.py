"""The poll loop with fake readers, a fake bus and a fake notifier: no network, no real mail."""

import json
from datetime import UTC, datetime, timedelta

from mail_bridge.config import Config, MailboxConf
from mail_bridge.log import EventLog
from mail_bridge.poll import AuthExpired, run_poll
from mail_bridge.state import State

from conftest import T0, make_mail, make_sub

NIGHT = datetime(2026, 11, 27, 21, 0, tzinfo=UTC)  # 23:00 in Israel
MORNING = datetime(2026, 11, 28, 7, 5, tzinfo=UTC)  # 09:05 in Israel


class FakeReader:
    def __init__(self, mails=(), fail=None):
        self.mails = list(mails)
        self.fail = fail
        self.calls = []

    def fetch(self, since):
        self.calls.append(since)
        if self.fail:
            raise self.fail
        return [m for m in self.mails if m.received >= since]


class FakeBus:
    def __init__(self, fail=False):
        self.sent = []
        self.kinds = []
        self.fail = fail

    def send(self, to, subject, body, kind="fyi"):
        if self.fail:
            raise RuntimeError("broker down")
        self.sent.append((to, subject, body))
        self.kinds.append(kind)
        return f"bus-{len(self.sent)}"


class FakeNotifier:
    def __init__(self):
        self.sent = []

    def notify(self, title, message):
        self.sent.append((title, message))


def setup(tmp_path, subs, mails=(), reader=None, mailboxes=("personal-gmail",)):
    cfg = Config(
        mailboxes=[MailboxConf(name=n, provider="gmail") for n in mailboxes],
        subscriptions=subs,
        admin_address="machine/admin",
        shared_domains={"gmail.com", "outlook.com"},
        timezone="Asia/Jerusalem",
    )
    state = State(tmp_path / "state.db")
    # Watermark already set, as after a first run.
    for n in mailboxes:
        state.set_watermark(n, T0 - timedelta(minutes=5))
    readers = {n: reader or FakeReader(mails) for n in mailboxes}
    log = EventLog(tmp_path / "log.jsonl")
    return cfg, state, readers, log


def run(cfg, state, readers, log, bus, ha=None, now=T0 + timedelta(minutes=1)):
    return run_poll(cfg, state, readers, bus, ha or FakeNotifier(), log, now=now)


def test_one_match_one_fyi_and_never_twice(tmp_path):
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [make_mail()])
    bus = FakeBus()
    run(cfg, state, readers, log, bus)
    assert len(bus.sent) == 1
    to, subject, body = bus.sent[0]
    assert to == "machine/inventory" and subject == "mail match: shipping"
    assert "Hello. Tracking number" not in body  # the mail body never goes to the bus
    run(cfg, state, readers, log, bus, now=T0 + timedelta(minutes=6))
    assert len(bus.sent) == 1


def test_same_mail_in_two_mailboxes_one_fyi(tmp_path):
    m1 = make_mail(mailbox="school", provider_id="g-1")
    m2 = make_mail(mailbox="personal-gmail", provider_id="p-9")
    cfg, state, _, log = setup(tmp_path, [make_sub()], mailboxes=("school", "personal-gmail"))
    readers = {"school": FakeReader([m1]), "personal-gmail": FakeReader([m2])}
    bus = FakeBus()
    run(cfg, state, readers, log, bus)
    assert len(bus.sent) == 1


def test_two_subscribers_each_get_one(tmp_path):
    subs = [make_sub(), make_sub(address="machine/other", name="other")]
    cfg, state, readers, log = setup(tmp_path, subs, [make_mail()])
    bus = FakeBus()
    run(cfg, state, readers, log, bus)
    assert sorted(t for t, _, _ in bus.sent) == ["machine/inventory", "machine/other"]


def test_failed_send_is_retried_next_run(tmp_path):
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [make_mail()])
    run(cfg, state, readers, log, FakeBus(fail=True))
    bus = FakeBus()
    run(cfg, state, readers, log, bus, now=T0 + timedelta(minutes=6))
    assert len(bus.sent) == 1


def test_crash_between_send_and_mark_resends_once(tmp_path, monkeypatch):
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [make_mail()])
    bus = FakeBus()

    def boom(*a, **k):
        raise KeyboardInterrupt  # a crash after the send, before it is marked sent

    monkeypatch.setattr(state, "mark_sent", boom)
    try:
        run(cfg, state, readers, log, bus)
    except KeyboardInterrupt:
        pass
    monkeypatch.undo()
    run(cfg, state, readers, log, bus, now=T0 + timedelta(minutes=6))
    assert len(bus.sent) == 2  # at-least-once: one duplicate, never a loss
    run(cfg, state, readers, log, bus, now=T0 + timedelta(minutes=11))
    assert len(bus.sent) == 2


def test_night_holds_then_morning_releases(tmp_path):
    m = make_mail(received=NIGHT - timedelta(minutes=1))
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [m])
    state.set_watermark("personal-gmail", NIGHT - timedelta(minutes=5))
    bus = FakeBus()
    run(cfg, state, readers, log, bus, now=NIGHT)
    assert bus.sent == []
    assert len(state.queued()) == 1
    run(cfg, state, readers, log, bus, now=MORNING)
    assert len(bus.sent) == 1


def test_first_run_starts_from_now_no_backfill(tmp_path):
    cfg, state, _, log = setup(tmp_path, [make_sub()])
    state2 = State(tmp_path / "fresh.db")
    reader = FakeReader([make_mail(received=T0 - timedelta(days=3))])
    bus = FakeBus()
    run(cfg, state2, {"personal-gmail": reader}, log, bus)
    assert bus.sent == [] and reader.calls == []
    assert state2.mailbox("personal-gmail").watermark is not None


def test_rereads_last_hour(tmp_path):
    cfg, state, readers, log = setup(tmp_path, [make_sub()])
    run(cfg, state, readers, log, FakeBus())
    (since,) = readers["personal-gmail"].calls
    assert since == T0 - timedelta(minutes=5) - timedelta(hours=1)


def test_expired_sign_in_alerts_once_and_others_carry_on(tmp_path):
    m = make_mail(mailbox="school")
    cfg, state, _, log = setup(tmp_path, [make_sub()], mailboxes=("personal-gmail", "school"))
    readers = {"personal-gmail": FakeReader(fail=AuthExpired("x")), "school": FakeReader([m])}
    bus, ha = FakeBus(), FakeNotifier()
    run(cfg, state, readers, log, bus, ha)
    run(cfg, state, readers, log, bus, ha, now=T0 + timedelta(minutes=6))
    admin = [s for s in bus.sent if s[0] == "machine/admin"]
    assert len(admin) == 1 and "personal-gmail" in admin[0][2]
    assert len(ha.sent) == 1
    assert [s for s in bus.sent if s[0] == "machine/inventory"]
    assert state.mailbox("personal-gmail").status == "expired"
    assert len(readers["personal-gmail"].calls) == 1  # an expired mailbox is not read again


def test_expiry_alert_held_at_night(tmp_path):
    cfg, state, _, log = setup(tmp_path, [make_sub()])
    readers = {"personal-gmail": FakeReader(fail=AuthExpired("x"))}
    bus, ha = FakeBus(), FakeNotifier()
    run(cfg, state, readers, log, bus, ha, now=NIGHT)
    assert bus.sent == [] and ha.sent == []
    run(cfg, state, readers, log, bus, ha, now=MORNING)
    assert len(bus.sent) == 1 and len(ha.sent) == 1


def test_other_reader_error_is_logged_and_others_carry_on(tmp_path):
    m = make_mail(mailbox="school")
    cfg, state, _, log = setup(tmp_path, [make_sub()], mailboxes=("personal-gmail", "school"))
    readers = {"personal-gmail": FakeReader(fail=OSError("dns")), "school": FakeReader([m])}
    bus = FakeBus()
    run(cfg, state, readers, log, bus)
    assert len(bus.sent) == 1
    assert state.mailbox("personal-gmail").status == "ok"


def test_log_never_holds_subject_sender_or_body(tmp_path):
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [make_mail()])
    run(cfg, state, readers, log, FakeBus())
    text = (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    for secret in ("shipped", "orders@shop.example", "Tracking", "mail.example"):
        assert secret not in text
    events = [json.loads(line)["event"] for line in text.splitlines()]
    assert "run_start" in events and "sent" in events and "run_end" in events


def test_sender_tag_and_ref_in_fyi(tmp_path):
    cfg, state, readers, log = setup(tmp_path, [make_sub(senders=["@shop.example"])], [make_mail()])
    bus = FakeBus()
    run(cfg, state, readers, log, bus)
    body = bus.sent[0][2]
    assert "  sender:   new at known domain" in body
    ref = [ln.split(":", 1)[1].strip() for ln in body.splitlines() if ln.strip().startswith("ref:")]
    assert state.by_ref(ref[0]).provider_id == "p-1"


def test_watermark_advances(tmp_path):
    m = make_mail(received=T0 + timedelta(seconds=30))
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [m])
    run(cfg, state, readers, log, FakeBus())
    assert state.mailbox("personal-gmail").watermark == T0 + timedelta(seconds=30)


def test_unknown_sender_does_not_make_its_domain_known(tmp_path):
    m1 = make_mail(sender="x@stranger.example", provider_id="a", message_id="<a@s.example>")
    m2 = make_mail(sender="y@stranger.example", provider_id="b", message_id="<b@s.example>")
    cfg, state, readers, log = setup(tmp_path, [make_sub()], [m1, m2])
    bus = FakeBus()
    run(cfg, state, readers, log, bus)
    tags = [ln.split(":", 1)[1].strip() for _, _, b in bus.sent for ln in b.splitlines()
            if ln.strip().startswith("sender:")]  # fmt: skip
    assert tags == ["unknown", "unknown"]
    assert state.seen_domains("shipping") == set()


def test_known_sender_domain_is_remembered(tmp_path):
    m = make_mail(sender="orders@shop.example")
    cfg, state, readers, log = setup(tmp_path, [make_sub(known=["orders@shop.example"])], [m])
    run(cfg, state, readers, log, FakeBus())
    assert state.seen_domains("shipping") == {"shop.example"}
