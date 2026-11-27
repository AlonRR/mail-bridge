"""Signing in and getting access for each mailbox. Run by the owner in their own terminal.

- Microsoft: MSAL device-code flow as a public client (no client secret). The token cache is
  encrypted with Windows DPAPI through msal-extensions.
- Google: the installed-app flow on a loopback port. The refresh grant is kept in Windows
  Credential Manager through keyring; the Google desktop client file stays in the data folder.
- Home Assistant: a long-lived access token typed at a hidden prompt, kept in Credential Manager.

Nothing here prints a credential. Library logging stays at its default level (warnings only).
"""

import getpass
import json
from collections.abc import Callable

import keyring

from . import paths
from .poll import AuthExpired

KEYRING_SERVICE = "mail-bridge"
GRAPH_SCOPES = ["Mail.Read"]  # MSAL adds offline_access, openid and profile itself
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


# Microsoft


def _msal_app(client_id: str):
    import msal
    from msal_extensions import FilePersistenceWithDataProtection, PersistedTokenCache

    if not client_id:
        raise SystemExit("set [graph] client_id in config.toml first (see docs/setup.md)")
    paths.home().mkdir(parents=True, exist_ok=True)
    cache = PersistedTokenCache(FilePersistenceWithDataProtection(str(paths.msal_cache())))
    return msal.PublicClientApplication(
        client_id, authority="https://login.microsoftonline.com/common", token_cache=cache
    )


def graph_login(mailbox: str, client_id: str) -> None:
    app = _msal_app(client_id)
    flow = app.initiate_device_flow(scopes=GRAPH_SCOPES)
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
    print(f"Signed in mailbox {mailbox}.")


def graph_auth(mailbox: str, client_id: str) -> Callable[[], str]:
    app = _msal_app(client_id)
    cached: dict = {}

    def get() -> str:
        if "t" in cached:
            return cached["t"]
        accts = app.get_accounts(username=account_of(mailbox) or None)
        result = (
            app.acquire_token_silent_with_error(GRAPH_SCOPES, account=accts[0]) if accts else None
        )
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


def gmail_login(mailbox: str) -> None:
    import requests
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(paths.google_client()), GMAIL_SCOPES)
    creds = flow.run_local_server(port=0, open_browser=True, prompt="consent")
    if not creds.refresh_token:
        raise SystemExit("Google gave no refresh grant; sign in again")
    keyring.set_password(KEYRING_SERVICE, f"gmail:{mailbox}", creds.refresh_token)
    r = requests.get(
        "https://gmail.googleapis.com/gmail/v1/users/me/profile",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=30,
    )
    if r.ok:
        _save_account(mailbox, r.json().get("emailAddress", ""))
    print(f"Signed in mailbox {mailbox}.")


def gmail_auth(mailbox: str) -> Callable[[], str]:
    cached: dict = {}

    def get() -> str:
        if "t" in cached:
            return cached["t"]
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        grant = keyring.get_password(KEYRING_SERVICE, f"gmail:{mailbox}")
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
    keyring.set_password(KEYRING_SERVICE, "home-assistant", value)
    print("Stored in Windows Credential Manager.")


def ha_auth() -> Callable[[], str]:
    def get() -> str:
        value = keyring.get_password(KEYRING_SERVICE, "home-assistant")
        if not value:
            raise RuntimeError("no Home Assistant token stored: run mail-bridge login ha")
        return value

    return get
