"""The one-off review of recent senders (Q8, 26 Nov 2026): senders and subjects, never a body."""

from datetime import UTC, datetime, timedelta

from mail_bridge import cli, review
from mail_bridge.model import Mail

T = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def _mail(box, sender, subject, minutes, body="SECRET-BODY"):
    return Mail(
        mailbox=box,
        provider_id=f"{box}-{minutes}",
        message_id=None,
        sender=sender,
        subject=subject,
        received=T - timedelta(minutes=minutes),
        link="https://mail.example/x",
        body_text=body,
    )


def test_groups_by_sender_newest_first_within_limit():
    mails = [
        _mail("a", "Shop <orders@shop.example>", "Your order shipped", 1),
        _mail("a", "orders@shop.example", "Order placed", 5),
        _mail("b", "Lecturer <lect@uni.example>", "Week 3 slides", 3),
        _mail("b", "old@far.example", "Too old for the limit", 99),
    ]
    rows = review.summarize(mails, limit=3)
    assert [r.address for r in rows] == ["orders@shop.example", "lect@uni.example"]
    shop = rows[0]
    assert shop.count == 2 and shop.mailboxes == ["a"]
    assert shop.subjects == ["Your order shipped", "Order placed"]


def test_subjects_are_cleaned_and_capped():
    mails = [_mail("a", "x@y.example", "line\nbreak \x1b[31m" + "z" * 300, i) for i in range(4)]
    (row,) = review.summarize(mails, limit=50)
    assert len(row.subjects) == 2
    assert all("\n" not in s and "\x1b" not in s and len(s) <= 120 for s in row.subjects)


def test_render_never_shows_a_body():
    rows = review.summarize([_mail("a", "x@y.example", "Hello", 1)], limit=50)
    text = review.render(rows)
    assert "x@y.example" in text and "Hello" in text and "SECRET-BODY" not in text


class FakeReader:
    def __init__(self, mails):
        self.mails = mails
        self.since = None

    def fetch(self, since):
        self.since = since
        return self.mails


def test_cli_review_reads_each_mailbox_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    cli.main(["add-mailbox", "box-a", "gmail"])
    reader = FakeReader([_mail("box-a", "x@y.example", "Hello", 1)])
    monkeypatch.setattr(cli, "make_reader", lambda cfg, mb: reader)
    assert cli.main(["review", "--days", "7", "--limit", "50"], now=T) == 0
    assert reader.since == T - timedelta(days=7)
    out = capsys.readouterr().out
    assert "x@y.example" in out and "SECRET-BODY" not in out
