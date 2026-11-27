"""Where the bridge keeps its local files: registrations, settings, state, log and token cache.

All of it is outside git: %LOCALAPPDATA%\\mail-bridge, or MAIL_BRIDGE_HOME when set (tests).
"""

import os
from pathlib import Path


def home() -> Path:
    override = os.environ.get("MAIL_BRIDGE_HOME")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "mail-bridge"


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


def google_client() -> Path:
    return home() / "google-client.json"


def accounts() -> Path:
    return home() / "accounts.json"
