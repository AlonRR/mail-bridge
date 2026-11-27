import pytest

from mail_bridge.notify import HaNotifier

from fakes import FakeResp


class FakePost:
    def __init__(self, status=200):
        self.status, self.calls = status, []

    def __call__(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers, timeout))
        return FakeResp(self.status, {})


def test_notify_posts_to_service():
    post = FakePost()
    n = HaNotifier("http://ha.example:8123", "mobile_app_phone", lambda: "tok", post=post)
    n.notify("Mail bridge: sign-in expired", "mailbox x")
    url, body, headers, timeout = post.calls[0]
    assert url == "http://ha.example:8123/api/services/notify/mobile_app_phone"
    assert body == {"title": "Mail bridge: sign-in expired", "message": "mailbox x"}
    assert headers["Authorization"] == "Bearer tok" and timeout


def test_http_error_raises():
    n = HaNotifier("http://ha.example:8123", "mobile_app_phone", lambda: "tok", post=FakePost(401))
    with pytest.raises(RuntimeError):
        n.notify("t", "m")


@pytest.mark.parametrize("svc", ["", "../states", "a/b", "notify.x y"])
def test_bad_service_refused(svc):
    with pytest.raises(ValueError):
        HaNotifier("http://ha.example:8123", svc, lambda: "tok", post=FakePost())
