"""Microsoft sign-in: one mailbox never borrows another's account, and the paste sign-in.

28 Nov 2026: a mailbox added but never signed in read the other Microsoft mailbox, because an
empty account name asked MSAL for every cached account and took the first. The same day a
school refused the device-code sign-in (Conditional Access, 53003), so a browser sign-in with a
pasted address came in beside it (D31 (a)).
"""

import pytest

from mail_bridge import auth, cli
from mail_bridge.poll import AuthExpired


class FakeApp:
    def __init__(self, accounts=()):
        self.accounts = list(accounts)
        self.asked = []
        self.flow_args = None
        self.response = None

    def get_accounts(self, username=None):
        self.asked.append(username)
        if username is None:
            return list(self.accounts)
        return [a for a in self.accounts if a["username"] == username]

    def acquire_token_silent_with_error(self, scopes, account):
        return {"access_token": "t-" + account["username"][:1]}

    def initiate_auth_code_flow(self, scopes, redirect_uri, **kw):
        self.flow_args = {"scopes": scopes, "redirect_uri": redirect_uri, **kw}
        return {"auth_uri": "https://login.example.com/authorize?x=1", "state": "s"}

    def acquire_token_by_auth_code_flow(self, flow, response):
        self.response = response
        return {"access_token": "a-1", "id_token_claims": {"preferred_username": "me@example.com"}}


def _with_app(monkeypatch, tmp_path, app):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setattr(auth, "_msal_app", lambda client_id: app)


def test_unsigned_mailbox_does_not_borrow_another_account(tmp_path, monkeypatch):
    app = FakeApp([{"username": "other@example.com"}])
    _with_app(monkeypatch, tmp_path, app)
    get = auth.graph_auth("school", "cid")
    with pytest.raises(AuthExpired):
        get()
    assert None not in app.asked


def test_signed_in_mailbox_uses_its_own_account(tmp_path, monkeypatch):
    app = FakeApp([{"username": "a@example.com"}, {"username": "b@example.com"}])
    _with_app(monkeypatch, tmp_path, app)
    auth._save_account("outlook", "b@example.com")
    assert auth.graph_auth("outlook", "cid")() == "t-b"


def test_graph_paste_sign_in(tmp_path, monkeypatch, capsys):
    app = FakeApp()
    _with_app(monkeypatch, tmp_path, app)
    monkeypatch.setattr(
        auth, "_ask_hidden", lambda prompt: "http://localhost:8765/?code=c-1&state=s"
    )
    auth.graph_login("school", "cid", port=8765)
    assert app.flow_args["redirect_uri"] == "http://localhost:8765"
    assert app.response == {"code": "c-1", "state": "s"}
    assert auth.account_of("school") == "me@example.com"
    assert "https://login.example.com/authorize?x=1" in capsys.readouterr().out


def test_graph_paste_refuses_another_address(tmp_path, monkeypatch):
    app = FakeApp()
    _with_app(monkeypatch, tmp_path, app)
    monkeypatch.setattr(auth, "_ask_hidden", lambda prompt: "https://evil.example.com/?code=c")
    with pytest.raises(SystemExit):
        auth.graph_login("school", "cid", port=8765)
    assert app.response is None


def test_cli_graph_login_without_browser_passes_port(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_has_terminal", lambda: True)
    seen = {}
    monkeypatch.setattr(auth, "graph_login", lambda name, cid, **kw: seen.update(name=name, **kw))
    assert cli.main(["add-mailbox", "school", "graph"]) == 0
    assert cli.main(["login", "school", "--no-browser", "--port", "8765"]) == 0
    assert seen == {"name": "school", "port": 8765}
