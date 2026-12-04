from datetime import UTC, datetime

from mail_bridge.state import State

T = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)


def test_enqueue_is_once_per_key(tmp_path):
    s = State(tmp_path / "state.db")
    assert s.enqueue("k1", "bus", "machine/a", "subj", "body", now=T, ref="aaaaaa")
    assert not s.enqueue("k1", "bus", "machine/a", "subj", "body", now=T, ref="bbbbbb")
    assert len(s.queued()) == 1


def test_sent_stays_deduplicated_and_body_is_cleared(tmp_path):
    s = State(tmp_path / "state.db")
    s.enqueue(
        "k1",
        "bus",
        "machine/a",
        "subj",
        "body",
        now=T,
        ref="aaaaaa",
        mailbox="mb",
        provider_id="p1",
        sub_name="shipping",
    )
    (row,) = s.queued()
    s.mark_sent(row.id, "bus-1", now=T)
    assert s.queued() == []
    assert not s.enqueue("k1", "bus", "machine/a", "subj", "body", now=T, ref="cccccc")
    kept = s.by_ref("aaaaaa")
    assert kept.body == "" and kept.subject == ""
    assert kept.mailbox == "mb" and kept.provider_id == "p1" and kept.bus_id == "bus-1"


def test_state_survives_reopen(tmp_path):
    p = tmp_path / "state.db"
    State(p).enqueue("k1", "bus", "machine/a", "s", "b", now=T, ref="aaaaaa")
    assert len(State(p).queued()) == 1


def test_watermark_roundtrip(tmp_path):
    s = State(tmp_path / "state.db")
    assert s.mailbox("mb").watermark is None
    s.set_watermark("mb", T)
    assert s.mailbox("mb").watermark == T


def test_expiry_reported_once(tmp_path):
    s = State(tmp_path / "state.db")
    assert s.mark_expired("mb", T) is True
    assert s.mark_expired("mb", T) is False
    assert s.mailbox("mb").status == "expired"
    s.mark_ok("mb", T)
    assert s.mailbox("mb").status == "ok"
    assert s.mark_expired("mb", T) is True


def test_seen_domains(tmp_path):
    s = State(tmp_path / "state.db")
    s.record_sender("shipping", "a@shop.example")
    assert s.seen_domains("shipping") == {"shop.example"}
    assert s.seen_domains("other") == set()


def test_new_ref_is_six_hex(tmp_path):
    s = State(tmp_path / "state.db")
    assert all(len(r) == 6 and int(r, 16) >= 0 for r in (s.new_ref() for _ in range(200)))


def test_new_ref_skips_a_ref_already_used(tmp_path, monkeypatch):
    # Unique against the outbox, not across unqueued draws: 200 free draws from 16.7 million
    # collide about once in 800 runs, which is what made the old set-size test fail once
    # (4 Dec 2026).
    s = State(tmp_path / "state.db")
    s.enqueue("k1", "bus", "machine/a", "subj", "body", now=T, ref="aaaaaa")
    draws = iter(["aaaaaa", "aaaaaa", "bbbbbb"])
    monkeypatch.setattr("mail_bridge.state.secrets.token_hex", lambda n: next(draws))
    assert s.new_ref() == "bbbbbb"
