import base64
from datetime import UTC, datetime

import pytest

from mail_bridge.poll import AuthExpired
from mail_bridge.providers.gmail import GmailReader

from fakes import FakeResp, FakeSession

SINCE = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
BASE = "https://gmail.googleapis.com/gmail/v1/users/me/messages"


def b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def full(mid="g1", msgid="<m1@shop.example>", text="Tracking number 123", html=None):
    parts = []
    if text is not None:
        parts.append({"mimeType": "text/plain", "body": {"data": b64(text)}})
    if html is not None:
        parts.append({"mimeType": "text/html", "body": {"data": b64(html)}})
    return {
        "id": mid,
        "internalDate": str(int(datetime(2026, 11, 27, 10, 0, tzinfo=UTC).timestamp() * 1000)),
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "From", "value": "Shop Orders <orders@shop.example>"},
                {"name": "Subject", "value": "Your order has shipped"},
                {"name": "Message-ID", "value": msgid},
            ],
            "parts": parts,
        },
    }


def reader(routes, account=""):
    s = FakeSession(routes)
    return GmailReader("personal-gmail", lambda: "tok", session=s, account=account), s


def test_fetch_lists_then_gets():
    r, s = reader(
        [
            (lambda u, p: u == BASE, FakeResp(200, {"messages": [{"id": "g1"}]})),
            (lambda u, p: u == BASE + "/g1", FakeResp(200, full())),
        ]
    )
    (m,) = r.fetch(SINCE)
    assert m.provider_id == "g1" and m.message_id == "<m1@shop.example>"
    assert m.subject == "Your order has shipped"
    assert m.received == datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    assert m.body_text == "Tracking number 123"
    assert m.link == "https://mail.google.com/mail/#search/rfc822msgid%3Am1%40shop.example"
    url, params, headers = s.calls[0]
    assert params["q"].startswith(f"after:{int(SINCE.timestamp())} ")
    assert headers["Authorization"] == "Bearer tok"
    assert s.calls[1][1]["format"] == "full"


def test_link_names_the_account_when_known():
    r, _ = reader(
        [
            (lambda u, p: u == BASE, FakeResp(200, {"messages": [{"id": "g1"}]})),
            (lambda u, p: u == BASE + "/g1", FakeResp(200, full())),
        ],
        account="owner@freemail.example",
    )
    assert "authuser=owner%40freemail.example" in r.fetch(SINCE)[0].link


def test_pages():
    r, _ = reader(
        [
            (
                lambda u, p: u == BASE and p.get("pageToken") == "n2",
                FakeResp(200, {"messages": [{"id": "g2"}]}),
            ),
            (
                lambda u, p: u == BASE,
                FakeResp(200, {"messages": [{"id": "g1"}], "nextPageToken": "n2"}),
            ),
            (lambda u, p: u == BASE + "/g1", FakeResp(200, full("g1"))),
            (lambda u, p: u == BASE + "/g2", FakeResp(200, full("g2", "<m2@shop.example>"))),
        ]
    )
    assert [m.provider_id for m in r.fetch(SINCE)] == ["g1", "g2"]


def test_empty_list():
    r, _ = reader([(lambda u, p: u == BASE, FakeResp(200, {"resultSizeEstimate": 0}))])
    assert r.fetch(SINCE) == []


def test_html_only_body():
    r, _ = reader(
        [
            (lambda u, p: u == BASE, FakeResp(200, {"messages": [{"id": "g1"}]})),
            (
                lambda u, p: u == BASE + "/g1",
                FakeResp(200, full(text=None, html="<p>Hi <b>there</b></p>")),
            ),
        ]
    )
    assert r.fetch(SINCE)[0].body_text == "Hi there"


def test_401_is_auth_expired():
    r, _ = reader([(lambda u, p: True, FakeResp(401, {}))])
    with pytest.raises(AuthExpired):
        r.fetch(SINCE)


def test_fetch_one_refuses_odd_ids():
    r, _ = reader([])
    with pytest.raises(ValueError):
        r.fetch_one("../send")


def test_query_leaves_out_drafts_and_sent():
    r, s = reader([(lambda u, p: u == BASE, FakeResp(200, {}))])
    r.fetch(SINCE)
    q = s.calls[0][1]["q"]
    assert "-in:drafts" in q and "-in:sent" in q


def test_draft_or_sent_label_skipped_even_if_listed():
    draft = {**full("g1"), "labelIds": ["DRAFT"]}
    sent = {**full("g2", "<m2@shop.example>"), "labelIds": ["SENT"]}
    kept = {**full("g3", "<m3@shop.example>"), "labelIds": ["INBOX"]}
    r, _ = reader(
        [
            (
                lambda u, p: u == BASE,
                FakeResp(200, {"messages": [{"id": "g1"}, {"id": "g2"}, {"id": "g3"}]}),
            ),
            (lambda u, p: u == BASE + "/g1", FakeResp(200, draft)),
            (lambda u, p: u == BASE + "/g2", FakeResp(200, sent)),
            (lambda u, p: u == BASE + "/g3", FakeResp(200, kept)),
        ]
    )
    assert [m.provider_id for m in r.fetch(SINCE)] == ["g3"]
