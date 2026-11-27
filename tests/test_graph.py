from datetime import UTC, datetime

import pytest

from mail_bridge.poll import AuthExpired
from mail_bridge.providers.graph import GraphReader

from fakes import FakeResp, FakeSession

SINCE = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)

MSG = {
    "id": "AAMk-immutable-1",
    "internetMessageId": "<m1@shop.example>",
    "from": {"emailAddress": {"name": "Shop Orders", "address": "orders@shop.example"}},
    "subject": "Your order has shipped",
    "receivedDateTime": "2026-11-27T10:00:00Z",
    "webLink": "https://outlook.example/owa/?ItemID=AAMk",
    "body": {"contentType": "text", "content": "Tracking number 123"},
}


FOLDERS = [
    (lambda u, p: u.endswith("/me/mailFolders/sentitems"), FakeResp(200, {"id": "F-SENT"})),
    (lambda u, p: u.endswith("/me/mailFolders/drafts"), FakeResp(200, {"id": "F-DRAFT"})),
]


def reader(routes, token="tok"):
    s = FakeSession(FOLDERS + routes)
    return GraphReader("work-outlook", lambda: token, session=s), s


def test_fetch_parses_and_filters_by_since():
    r, s = reader([(lambda u, p: "messages" in u, FakeResp(200, {"value": [MSG]}))])
    (m,) = r.fetch(SINCE)
    assert m.mailbox == "work-outlook" and m.provider_id == "AAMk-immutable-1"
    assert m.message_id == "<m1@shop.example>"
    assert m.sender == "Shop Orders <orders@shop.example>"
    assert m.received == datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
    assert m.link.startswith("https://") and m.body_text == "Tracking number 123"
    url, params, headers = next(c for c in s.calls if c[0].endswith("/me/messages"))
    assert url == "https://graph.microsoft.com/v1.0/me/messages"
    assert params["$filter"] == "receivedDateTime ge 2026-11-27T09:00:00Z"
    assert "body" in params["$select"] and "internetMessageId" in params["$select"]
    assert 'IdType="ImmutableId"' in headers["Prefer"]
    assert 'outlook.body-content-type="text"' in headers["Prefer"]
    assert headers["Authorization"] == "Bearer tok"


def test_follows_next_link():
    page1 = {"value": [MSG], "@odata.nextLink": "https://graph.microsoft.com/v1.0/next?x=1"}
    page2 = {"value": [{**MSG, "id": "AAMk-2", "internetMessageId": "<m2@shop.example>"}]}
    r, _ = reader(
        [
            (lambda u, p: u.endswith("/next?x=1"), FakeResp(200, page2)),
            (lambda u, p: u.endswith("/me/messages"), FakeResp(200, page1)),
        ]
    )
    assert [m.provider_id for m in r.fetch(SINCE)] == ["AAMk-immutable-1", "AAMk-2"]


def test_next_link_to_another_host_is_refused():
    page1 = {"value": [MSG], "@odata.nextLink": "https://evil.example/steal"}
    r, _ = reader([(lambda u, p: True, FakeResp(200, page1))])
    with pytest.raises(RuntimeError):
        r.fetch(SINCE)


def test_401_is_auth_expired():
    r, _ = reader(
        [(lambda u, p: True, FakeResp(401, {"error": {"code": "InvalidAuthenticationToken"}}))]
    )
    with pytest.raises(AuthExpired):
        r.fetch(SINCE)


def test_html_body_is_turned_into_text():
    html = {**MSG, "body": {"contentType": "html", "content": "<p>Tracking <b>number</b></p>"}}
    r, _ = reader([(lambda u, p: True, FakeResp(200, {"value": [html]}))])
    assert r.fetch(SINCE)[0].body_text == "Tracking number"


def test_fetch_one():
    r, s = reader([(lambda u, p: u.endswith("/me/messages/AAMk-immutable-1"), FakeResp(200, MSG))])
    m = r.fetch_one("AAMk-immutable-1")
    assert m.body_text == "Tracking number 123"


def test_fetch_one_refuses_odd_ids():
    r, _ = reader([])
    with pytest.raises(ValueError):
        r.fetch_one("../me/sendMail")


def test_drafts_and_sent_items_are_skipped():
    folders = {"sentitems": "F-SENT", "drafts": "F-DRAFT"}
    msgs = [
        {**MSG, "id": "in", "parentFolderId": "F-INBOX", "isDraft": False},
        {**MSG, "id": "sent", "parentFolderId": "F-SENT", "isDraft": False},
        {**MSG, "id": "draft", "parentFolderId": "F-DRAFT", "isDraft": True},
    ]
    routes = [
        (lambda u, p, k=k: u.endswith(f"/me/mailFolders/{k}"), FakeResp(200, {"id": v}))
        for k, v in folders.items()
    ] + [(lambda u, p: u.endswith("/me/messages"), FakeResp(200, {"value": msgs}))]
    r, s = reader(routes)
    assert [m.provider_id for m in r.fetch(SINCE)] == ["in"]
    assert "parentFolderId" in s.calls[-1][1]["$select"]
