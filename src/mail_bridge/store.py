"""Where sign-in grants are kept: Windows Credential Manager, or owner-only files on Linux.

On the home server's container there is no Credential Manager and no DPAPI, so each grant is a file
readable by the service user alone (D23 (a), 27 Nov 2026). The folder is left out of the
container's backups, so a lost container means signing in again, not grants in backup copies.
"""

import os
import re
from pathlib import Path

KEYRING_SERVICE = "mail-bridge"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_-]{0,79}$")


def _check(name: str) -> str:
    if not _NAME.match(name or ""):
        raise ValueError(f"not a grant name: {name!r}")
    return name


class KeyringStore:
    def get(self, name: str) -> str | None:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, _check(name))

    def set(self, name: str, value: str) -> None:
        import keyring

        keyring.set_password(KEYRING_SERVICE, _check(name), value)


class FileStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def _path(self, name: str) -> Path:
        return self.folder / _check(name).replace(":", "--")

    def get(self, name: str) -> str | None:
        p = self._path(name)
        return p.read_text(encoding="utf-8") if p.exists() else None

    def set(self, name: str, value: str) -> None:
        p = self._path(name)
        self.folder.mkdir(parents=True, exist_ok=True)
        os.chmod(self.folder, 0o700)
        tmp = p.with_name(p.name + ".new")
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(value)
        os.replace(tmp, p)


def for_platform(os_name: str, folder: Path):
    return KeyringStore() if os_name == "nt" else FileStore(folder)
