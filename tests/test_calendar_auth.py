"""A calendar source has its own name, grant and cache, asking only for Calendars.Read (D50)."""

import pytest

from mail_bridge import auth, cli, paths
from mail_bridge import config as C
from mail_bridge.poll import NeverSignedIn


class ScopeApp:
    """A fake MSAL app that records the scopes it is asked for."""

    def __init__(self, accounts=()):
        self.accounts = list(accounts)
        self.scopes = []

    def get_accounts(self, username=None):
        return [a for a in self.accounts if username is None or a["username"] == username]

    def acquire_token_silent_with_error(self, scopes, account):
        self.scopes.append(list(scopes))
        return {"access_token": "a-cal"}

    def initiate_device_flow(self, scopes):
        self.scopes.append(list(scopes))
        return {"user_code": "X", "message": "go to https://login.example.com and enter X"}

    def acquire_token_by_device_flow(self, flow):
        return {"access_token": "a-1", "id_token_claims": {"preferred_username": "me@example.com"}}

    def initiate_auth_code_flow(self, scopes, redirect_uri, **kw):
        self.scopes.append(list(scopes))
        return {"auth_uri": "https://login.example.com/authorize?x=1", "state": "s"}

    def acquire_token_by_auth_code_flow(self, flow, response):
        return {"access_token": "a-1", "id_token_claims": {"preferred_username": "me@example.com"}}


@pytest.fixture
def apps(tmp_path, monkeypatch):
    """Fake MSAL apps by cache: `mail` and `calendar` are different objects."""
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    made = {"mail": ScopeApp([{"username": "me@example.com"}]),
            "calendar": ScopeApp([{"username": "me@example.com"}])}  # fmt: skip
    monkeypatch.setattr(auth, "_msal_app", lambda cid, calendar=False: made[
        "calendar" if calendar else "mail"])  # fmt: skip
    return made


def test_the_scopes_are_exact():
    assert auth.CALENDAR_SCOPES == ["Calendars.Read"]
    assert auth.GRAPH_SCOPES == ["Mail.Read"]


def test_the_calendar_cache_is_not_the_mail_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    assert paths.msal_cache_calendar() != paths.msal_cache()


def test_calendar_login_asks_only_for_calendar_scopes(apps, monkeypatch, capsys):
    auth.graph_login("outlook-cal", "cid", calendar=True)
    assert apps["calendar"].scopes == [["Calendars.Read"]]
    assert apps["mail"].scopes == []
    assert auth.account_of("outlook-cal") == "me@example.com"


def test_calendar_paste_login_asks_only_for_calendar_scopes(apps, monkeypatch):
    monkeypatch.setattr(auth, "_ask_hidden", lambda prompt: "http://localhost:8765/?code=c&state=s")
    auth.graph_login("outlook-cal", "cid", port=8765, calendar=True)
    assert apps["calendar"].scopes == [["Calendars.Read"]]


def test_mail_login_still_asks_only_for_mail(apps):
    auth.graph_login("outlook", "cid")
    assert apps["mail"].scopes == [["Mail.Read"]]
    assert apps["calendar"].scopes == []


def test_calendar_token_is_got_with_calendar_scopes(apps):
    auth.graph_login("outlook-cal", "cid", calendar=True)
    assert auth.graph_auth("outlook-cal", "cid", calendar=True)() == "a-cal"
    assert apps["calendar"].scopes[-1] == ["Calendars.Read"]


def test_an_unsigned_calendar_is_never_signed_in_not_borrowed(apps):
    with pytest.raises(NeverSignedIn):
        auth.graph_auth("never-signed", "cid", calendar=True)()


# the registry


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text('[graph]\nclient_id = "cid"\n', encoding="utf-8")
    return tmp_path


def test_add_calendar_registers_a_source(home, capsys):
    assert cli.main(["add-calendar", "outlook-cal"]) == 0
    cfg = C.load_config(paths.subscriptions(), paths.settings())
    assert [c.name for c in cfg.calendars] == ["outlook-cal"]
    assert cfg.mailboxes == []
    assert "mail-bridge login outlook-cal" in capsys.readouterr().out


def test_a_calendar_name_cannot_repeat_a_mailbox_or_calendar(home, capsys):
    assert cli.main(["add-mailbox", "outlook", "graph"]) == 0
    assert cli.main(["add-calendar", "outlook"]) == 2
    assert cli.main(["add-calendar", "cal"]) == 0
    assert cli.main(["add-calendar", "cal"]) == 2
    assert cli.main(["add-mailbox", "cal", "graph"]) == 2


def test_calendar_days_default_and_setting(home):
    assert C.load_config(paths.subscriptions(), paths.settings()).calendar_days == 14
    (home / "config.toml").write_text("[calendar]\ndays = 30\n", encoding="utf-8")
    assert C.load_config(paths.subscriptions(), paths.settings()).calendar_days == 30


def test_login_of_a_calendar_source_uses_the_calendar_grant(home, monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "_has_terminal", lambda: True)
    monkeypatch.setattr(auth, "graph_login", lambda name, cid, port=0, calendar=False:
                        seen.append((name, cid, port, calendar)))  # fmt: skip
    cli.main(["add-calendar", "outlook-cal"])
    assert cli.main(["login", "outlook-cal"]) == 0
    assert cli.main(["login", "outlook-cal", "--no-browser", "--port", "8765"]) == 0
    assert seen == [("outlook-cal", "cid", 0, True), ("outlook-cal", "cid", 8765, True)]
