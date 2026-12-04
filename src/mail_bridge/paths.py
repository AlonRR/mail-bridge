"""Where the bridge keeps its local files: registrations, settings, state, log and token cache.

All of it is outside git: %LOCALAPPDATA%\\mail-bridge on Windows; on Linux
$XDG_STATE_HOME/mail-bridge or ~/.local/state/mail-bridge (on the home server, ~ is the volume
left out of backups); or MAIL_BRIDGE_HOME when set (tests).
"""

import os
from pathlib import Path


def home(env=None, os_name: str | None = None) -> Path:
    env = os.environ if env is None else env
    os_name = os_name or os.name
    if env.get("MAIL_BRIDGE_HOME"):
        return Path(env["MAIL_BRIDGE_HOME"])
    if os_name == "nt":
        return Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "mail-bridge"
    if env.get("XDG_STATE_HOME"):
        return Path(env["XDG_STATE_HOME"]) / "mail-bridge"
    return Path(env.get("HOME") or Path.home()) / ".local" / "state" / "mail-bridge"


def subscriptions() -> Path:
    return home() / "subscriptions.toml"


def settings() -> Path:
    return home() / "config.toml"


def state_db() -> Path:
    return home() / "state.db"


def log_file() -> Path:
    return home() / "log.jsonl"


def lock_file() -> Path:
    return home() / "poll.lock"


def msal_cache() -> Path:
    return home() / "msal-cache.bin"


def msal_cache_calendar() -> Path:
    """The calendar grant's own cache: a Calendars.Read sign-in never shares one with mail."""
    return home() / "msal-cache-calendar.bin"


def google_client() -> Path:
    return home() / "google-client.json"


def accounts() -> Path:
    return home() / "accounts.json"


def secrets_dir() -> Path:
    return home() / "grants"


def feeds_dir() -> Path:
    return home() / "feeds"


def feed_url_file(name: str) -> Path:
    """The owner-only file holding a feed's URL, which carries its access key (D58 (a))."""
    return feeds_dir() / f"{name}.url"
