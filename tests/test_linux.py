"""Running on the home server's Linux container (D10 changed, D22 to D24, 27 Nov 2026).

No DPAPI and no Credential Manager there: grants go in owner-only files (D23 (a)). Sessions on
the desktop reach `mail-bridge read` over SSH, through a key fixed to one command (D24 (a)).
"""

import os
import stat
from pathlib import Path

import pytest

from mail_bridge import auth, cli, paths, store
from mail_bridge.poll import AuthExpired

posix_only = pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX")


# Data folder


def test_home_override_wins():
    assert paths.home({"MAIL_BRIDGE_HOME": "/x"}, "posix") == Path("/x")


def test_home_on_windows_is_localappdata():
    assert paths.home({"LOCALAPPDATA": "C:/L"}, "nt") == Path("C:/L") / "mail-bridge"


def test_home_on_linux_is_xdg_state():
    assert paths.home({"XDG_STATE_HOME": "/s"}, "posix") == Path("/s") / "mail-bridge"


def test_home_on_linux_defaults_under_home():
    got = paths.home({"HOME": "/var/lib/mail-bridge"}, "posix")
    assert got == Path("/var/lib/mail-bridge/.local/state/mail-bridge")


# Secret store


def test_file_store_round_trip(tmp_path):
    s = store.FileStore(tmp_path / "secrets")
    assert s.get("gmail:personal-gmail") is None
    s.set("gmail:personal-gmail", "grant-value")
    assert s.get("gmail:personal-gmail") == "grant-value"
    s.set("gmail:personal-gmail", "newer")
    assert s.get("gmail:personal-gmail") == "newer"


@posix_only
def test_file_store_is_owner_only(tmp_path):
    s = store.FileStore(tmp_path / "secrets")
    s.set("home-assistant", "v")
    assert stat.S_IMODE((tmp_path / "secrets").stat().st_mode) == 0o700
    (f,) = (tmp_path / "secrets").iterdir()
    assert stat.S_IMODE(f.stat().st_mode) == 0o600


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "a\\b", ".hidden", "x" * 200])
def test_file_store_refuses_odd_names(tmp_path, bad):
    with pytest.raises(ValueError):
        store.FileStore(tmp_path).set(bad, "v")


def test_store_backend_per_platform(tmp_path):
    assert isinstance(store.for_platform("posix", tmp_path), store.FileStore)
    assert isinstance(store.for_platform("nt", tmp_path), store.KeyringStore)


def test_gmail_grant_missing_from_store_is_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "secret_store", lambda: store.FileStore(tmp_path))
    with pytest.raises(AuthExpired):
        auth.gmail_auth("personal-gmail")()


def test_ha_token_comes_from_store(tmp_path, monkeypatch):
    s = store.FileStore(tmp_path)
    s.set("home-assistant", "ha-value")
    monkeypatch.setattr(auth, "secret_store", lambda: s)
    assert auth.ha_auth()() == "ha-value"


def test_msal_cache_persistence_per_platform(tmp_path):
    from msal_extensions import FilePersistence, FilePersistenceWithDataProtection

    p = str(tmp_path / "cache.bin")
    assert type(auth.msal_persistence(p, "posix")) is FilePersistence
    if os.name == "nt":
        assert isinstance(auth.msal_persistence(p, "nt"), FilePersistenceWithDataProtection)


# Bus client


def test_default_bus_exe_windows():
    exe = cli.default_bus_exe("nt", {"LOCALAPPDATA": "C:/L"}, which=lambda n: None)
    assert exe == os.path.join("C:/L", "agent-msg-bus", "agent-msg-bus.exe")


def test_default_bus_exe_linux_from_path():
    assert cli.default_bus_exe("posix", {}, which=lambda n: "/opt/b/agent-msg-bus") == (
        "/opt/b/agent-msg-bus"
    )


def test_default_bus_exe_linux_fallback():
    assert cli.default_bus_exe("posix", {}, which=lambda n: None) == "/usr/local/bin/agent-msg-bus"


# Gmail sign-in on a machine without a browser


def test_gmail_login_without_browser(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_has_terminal", lambda: True)
    seen = {}
    monkeypatch.setattr(auth, "gmail_login", lambda name, **kw: seen.update(name=name, **kw))
    assert cli.main(["add-mailbox", "personal-gmail", "gmail"]) == 0
    assert cli.main(["login", "personal-gmail", "--no-browser", "--port", "8765"]) == 0
    assert seen == {"name": "personal-gmail", "open_browser": False, "port": 8765}


def test_gmail_login_default_opens_browser(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_has_terminal", lambda: True)
    seen = {}
    monkeypatch.setattr(auth, "gmail_login", lambda name, **kw: seen.update(name=name, **kw))
    cli.main(["add-mailbox", "personal-gmail", "gmail"])
    assert cli.main(["login", "personal-gmail"]) == 0
    assert seen == {"name": "personal-gmail", "open_browser": True, "port": 0}


# A sign-in needs a terminal: without one the hidden prompt echoes, or reads nothing


def test_login_without_terminal_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_has_terminal", lambda: False)
    called = []
    monkeypatch.setattr(auth, "ha_login", lambda: called.append("ha"))
    monkeypatch.setattr(auth, "gmail_login", lambda name, **kw: called.append(name))
    cli.main(["add-mailbox", "personal-gmail", "gmail"])
    assert cli.main(["login", "ha"]) == 2
    assert cli.main(["login", "personal-gmail", "--no-browser", "--port", "8765"]) == 2
    assert called == []
    assert "own terminal window" in capsys.readouterr().err


# SSH forced command: only `read <ref>` gets through


@pytest.fixture
def reads(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "cmd_read", lambda a, now: calls.append(a.ref) or 0)
    return calls


def test_serve_read_passes_a_read(monkeypatch, reads):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "read a1b2c3")
    assert cli.main(["serve-read"]) == 0
    assert reads == ["a1b2c3"]


@pytest.mark.parametrize(
    "cmd",
    [
        "",
        "poll",
        "status",
        "read",
        "read a1b2c3 extra",
        "read a1b2c3; poll",
        "read $(id)",
        "read ../x",
        "subscribe --address a/b --name x --keyword yy",
        "login personal-gmail",
    ],
)
def test_serve_read_refuses_anything_else(monkeypatch, reads, capsys, cmd):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", cmd)
    assert cli.main(["serve-read"]) == 2
    assert reads == []
    assert "only 'read <ref>'" in capsys.readouterr().err


def test_serve_read_without_ssh_refuses(monkeypatch, reads):
    monkeypatch.delenv("SSH_ORIGINAL_COMMAND", raising=False)
    assert cli.main(["serve-read"]) == 2
    assert reads == []


# Gmail sign-in by pasting the redirect address (no listener, no tunnel: the container is reached
# only through the node, so its localhost is out of the browser's reach)


class FakeFlow:
    def __init__(self):
        self.redirect_uri = None
        self.got = None
        self.credentials = type("C", (), {"refresh_token": "g-1", "token": "a-1"})()

    def authorization_url(self, **kw):
        self.kw = kw
        return "https://accounts.example/auth?x=1", "state-1"

    def fetch_token(self, authorization_response):
        self.got = authorization_response


def test_gmail_paste_flow(tmp_path, monkeypatch, capsys):
    from google_auth_oauthlib import flow as gflow

    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    ff = FakeFlow()
    monkeypatch.setattr(gflow.InstalledAppFlow, "from_client_secrets_file", lambda *a, **k: ff)
    pasted = "http://localhost:8765/?state=state-1&code=abc&scope=x"
    monkeypatch.setattr(auth, "_ask_hidden", lambda prompt: pasted)
    s = store.FileStore(tmp_path / "g")
    monkeypatch.setattr(auth, "secret_store", lambda: s)
    monkeypatch.setattr(auth, "_profile_address", lambda creds: "")
    auth.gmail_login("personal-gmail", open_browser=False, port=8765)
    assert ff.redirect_uri == "http://localhost:8765/"
    assert ff.kw["prompt"] == "consent" and ff.kw["access_type"] == "offline"
    assert ff.got == pasted.replace("http://", "https://", 1)
    assert s.get("gmail:personal-gmail") == "g-1"
    out = capsys.readouterr().out
    assert "https://accounts.example/auth?x=1" in out and "abc" not in out


def test_gmail_paste_refuses_other_hosts(tmp_path, monkeypatch):
    from google_auth_oauthlib import flow as gflow

    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setattr(
        gflow.InstalledAppFlow, "from_client_secrets_file", lambda *a, **k: FakeFlow()
    )
    monkeypatch.setattr(auth, "_ask_hidden", lambda p: "https://evil.example/?code=abc")
    with pytest.raises(SystemExit):
        auth.gmail_login("personal-gmail", open_browser=False, port=8765)
