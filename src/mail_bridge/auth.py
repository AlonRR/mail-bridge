"""Signing in and getting access for each mailbox. Run by the owner in their own terminal.

- Microsoft: MSAL device-code flow as a public client (no client secret). The token cache is
  encrypted with Windows DPAPI through msal-extensions on Windows; on Linux it is an owner-only
  file in the data folder (D23 (a), 27 Nov 2026).
- Google: the installed-app flow on a loopback port. On the container, which no browser at home
  can reach, the owner opens the printed link at home and pastes back the address the browser
  ends on (`--no-browser --port`). The
  refresh grant is kept in the secret store (`store.py`); the Google desktop client file stays in
  the data folder.
- Home Assistant: a long-lived access token typed at a hidden prompt, kept in the secret store.

Nothing here prints a credential. Library logging stays at its default level (warnings only).
"""

import getpass
import json
import os
from collections.abc import Callable

from . import paths, store
from .poll import AuthExpired, NeverSignedIn

GRAPH_SCOPES = ["Mail.Read"]  # MSAL adds offline_access, openid and profile itself
CALENDAR_SCOPES = ["Calendars.Read"]  # a calendar source has its own grant (D50 (a))
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 - a public endpoint


def _accounts() -> dict:
    p = paths.accounts()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save_account(mailbox: str, username: str) -> None:
    data = _accounts()
    data[mailbox] = username
    paths.accounts().parent.mkdir(parents=True, exist_ok=True)
    paths.accounts().write_text(json.dumps(data, indent=1), encoding="utf-8")


def account_of(mailbox: str) -> str:
    return _accounts().get(mailbox, "")


EXPIRY_ERRORS = {"invalid_grant", "interaction_required", "consent_required", "login_required"}


def msal_result_or_raise(mailbox: str, result: dict | None) -> str:
    """The access token, AuthExpired for a grant that is gone, RuntimeError for anything passing.

    Only an expired or revoked grant stops a mailbox being read; a token endpoint that is down
    for a moment must not, or one outage would need the owner to sign in again.
    """
    if not result:
        raise AuthExpired(mailbox)
    if "access_token" in result:
        return result["access_token"]
    if result.get("error") in EXPIRY_ERRORS:
        raise AuthExpired(mailbox)
    raise RuntimeError(f"token refresh failed: {result.get('error')}")


def google_refresh_is_expiry(exc: Exception) -> bool:
    if getattr(exc, "retryable", False):
        return False
    return "invalid_grant" in str(exc)


def secret_store():
    return store.for_platform(os.name, paths.secrets_dir())


# Microsoft


def msal_persistence(path: str, os_name: str):
    from msal_extensions import FilePersistence, FilePersistenceWithDataProtection

    if os_name == "nt":
        return FilePersistenceWithDataProtection(path)
    return FilePersistence(path)


def _msal_app(client_id: str, calendar: bool = False):
    import msal
    from msal_extensions import PersistedTokenCache

    if not client_id:
        raise SystemExit("set [graph] client_id in config.toml first (see docs/setup.md)")
    paths.home().mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(paths.home(), 0o700)
    cache_path = paths.msal_cache_calendar() if calendar else paths.msal_cache()
    cache = PersistedTokenCache(msal_persistence(str(cache_path), os.name))
    return msal.PublicClientApplication(
        client_id, authority="https://login.microsoftonline.com/common", token_cache=cache
    )


def _app(client_id: str, calendar: bool):
    return _msal_app(client_id, calendar=True) if calendar else _msal_app(client_id)


def _graph_paste_sign_in(app, port: int, scopes: list[str]) -> dict:
    """A browser sign-in with no listener, for a school that refuses the device code (D31 (a)).

    The registration needs the redirect URI http://localhost (Mobile and desktop applications);
    Microsoft accepts any port on it for a public client.
    """
    from urllib.parse import parse_qsl, urlsplit

    flow = app.initiate_auth_code_flow(
        scopes, redirect_uri=f"http://localhost:{port}", prompt="select_account"
    )
    print("Open this link in your browser and sign in:", flush=True)
    print(flow["auth_uri"], flush=True)
    print("The browser then ends on a page that does not load. Copy that page's whole address",
          flush=True)  # fmt: skip
    pasted = _ask_hidden("and paste it here (hidden): ")
    if not pasted.startswith(f"http://localhost:{port}"):
        raise SystemExit(f"that is not the http://localhost:{port} address; sign in again")
    return app.acquire_token_by_auth_code_flow(flow, dict(parse_qsl(urlsplit(pasted).query)))


def graph_login(mailbox: str, client_id: str, port: int = 0, calendar: bool = False) -> None:
    app = _app(client_id, calendar)
    scopes = CALENDAR_SCOPES if calendar else GRAPH_SCOPES
    if port:
        result = _graph_paste_sign_in(app, port, scopes)
    else:
        flow = app.initiate_device_flow(scopes=scopes)
        if "user_code" not in flow:
            raise SystemExit(f"Microsoft refused to start the sign-in: {flow.get('error')}")
        print(flow["message"], flush=True)  # the URL and the one-time code, for the owner
        result = app.acquire_token_by_device_flow(flow)
    if "access_token" not in result:
        raise SystemExit(
            f"sign-in failed: {result.get('error')}: {result.get('error_description')}"
        )
    username = (result.get("id_token_claims") or {}).get("preferred_username", "")
    _save_account(mailbox, username)
    print(f"Signed in {'calendar' if calendar else 'mailbox'} {mailbox}.")


def graph_auth(mailbox: str, client_id: str, calendar: bool = False) -> Callable[[], str]:
    app = _app(client_id, calendar)
    scopes = CALENDAR_SCOPES if calendar else GRAPH_SCOPES
    cached: dict = {}

    def get() -> str:
        if "t" in cached:
            return cached["t"]
        username = account_of(mailbox)
        if not username:
            # Never signed in. Asking MSAL with no name returns every cached account, and the
            # first would be another mailbox's (28 Nov 2026).
            raise NeverSignedIn(mailbox)
        accts = app.get_accounts(username=username)
        result = app.acquire_token_silent_with_error(scopes, account=accts[0]) if accts else None
        cached["t"] = msal_result_or_raise(mailbox, result)
        return cached["t"]

    return get


# Google


def _client() -> dict:
    p = paths.google_client()
    if not p.exists():
        raise SystemExit(f"put the Google desktop client file at {p} first (see docs/setup.md)")
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get("installed") or data.get("web") or {}


def _ask_hidden(prompt: str) -> str:
    return getpass.getpass(prompt).strip()


def _profile_address(creds) -> str:
    import requests

    r = requests.get(
        "https://gmail.googleapis.com/gmail/v1/users/me/profile",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=30,
    )
    return r.json().get("emailAddress", "") if r.ok else ""


def _paste_sign_in(flow, port: int):
    """Sign in with no listener: the browser ends on a localhost page that does not load, and the
    owner pastes its address here. Used on the container, which no browser at home can reach."""
    flow.redirect_uri = f"http://localhost:{port}/"
    url, _ = flow.authorization_url(prompt="consent", access_type="offline")
    print("Open this link in your browser and sign in:", flush=True)
    print(url, flush=True)
    print("The browser then ends on a page that does not load. Copy that page's whole address",
          flush=True)  # fmt: skip
    pasted = _ask_hidden("and paste it here (hidden): ")
    if not pasted.startswith((f"http://localhost:{port}/", f"https://localhost:{port}/")):
        raise SystemExit(f"that is not the http://localhost:{port}/ address; sign in again")
    # oauthlib takes only https; the library's own loopback flow makes the same swap.
    flow.fetch_token(authorization_response=pasted.replace("http://", "https://", 1))
    return flow.credentials


def gmail_login(mailbox: str, open_browser: bool = True, port: int = 0) -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(paths.google_client()), GMAIL_SCOPES)
    if open_browser:
        creds = flow.run_local_server(port=port, open_browser=True, prompt="consent")
    else:
        creds = _paste_sign_in(flow, port)
    if not creds.refresh_token:
        raise SystemExit("Google gave no refresh grant; sign in again")
    secret_store().set(f"gmail:{mailbox}", creds.refresh_token)
    address = _profile_address(creds)
    if address:
        _save_account(mailbox, address)
    print(f"Signed in mailbox {mailbox}.")


def gmail_auth(mailbox: str) -> Callable[[], str]:
    cached: dict = {}

    def get() -> str:
        if "t" in cached:
            return cached["t"]
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        grant = secret_store().get(f"gmail:{mailbox}")
        if not grant:
            raise AuthExpired(mailbox)
        c = _client()
        creds = Credentials(
            None,
            refresh_token=grant,
            token_uri=c.get("token_uri", GOOGLE_TOKEN_URI),
            client_id=c.get("client_id"),
            client_secret=c.get("client_secret"),
            scopes=GMAIL_SCOPES,
        )
        try:
            creds.refresh(Request())
        except RefreshError as e:
            if google_refresh_is_expiry(e):
                raise AuthExpired(mailbox) from None
            raise RuntimeError("Google token refresh failed") from None
        cached["t"] = creds.token
        return cached["t"]

    return get


# Home Assistant


def ha_login() -> None:
    value = getpass.getpass("Home Assistant long-lived access token (hidden): ").strip()
    if not value:
        raise SystemExit("nothing entered")
    secret_store().set("home-assistant", value)
    print("Stored." if os.name != "nt" else "Stored in Windows Credential Manager.")


def ha_auth() -> Callable[[], str]:
    def get() -> str:
        value = secret_store().get("home-assistant")
        if not value:
            raise RuntimeError("no Home Assistant token stored: run mail-bridge login ha")
        return value

    return get
