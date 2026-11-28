"""Sending through the bus's own client, so the bridge never reads the bus token.

Kind is `fyi` unless a registration asks for `request` or `blocking` (the owner, 28 Nov 2026;
`fyi` stays the default and the recommended one). No other kind is ever sent.
The body goes in a temporary file (--body-file), never as an argument, and the command is an
argument list, never a shell line, so nothing in a mail subject can be expanded.
"""

import os
import re
import subprocess
import tempfile

KIND = "fyi"
KINDS = ("fyi", "request", "blocking")
_ADDRESS = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_SENT = re.compile(r"^sent (\S+)\s", re.MULTILINE)


def _addr(a: str) -> str:
    if not _ADDRESS.match(a or ""):
        raise ValueError(f"not a bus address: {a!r}")
    return a


class BusSender:
    def __init__(self, exe: str, from_address: str, url: str = "", runner=subprocess.run):
        self.exe = exe
        self.from_address = _addr(from_address)
        self.url = url
        self.runner = runner

    def send(self, to: str, subject: str, body: str, kind: str = KIND) -> str:
        if kind not in KINDS:
            raise ValueError(f"not a kind the bridge sends: {kind!r}")
        _addr(to)
        if not subject or any(c in subject for c in "\r\n") or len(subject) > 200:
            raise ValueError("bad bus subject")
        fd, path = tempfile.mkstemp(prefix="mail-bridge-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(body)
            args = [self.exe, "send", "--from", self.from_address, "--to", to,
                    "--kind", kind, "--subject", subject, "--body-file", path]  # fmt: skip
            if self.url:
                args += ["--url", self.url]
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0  # no console flash
            r = self.runner(args, capture_output=True, text=True, timeout=60, shell=False,
                            creationflags=flags)  # fmt: skip
        finally:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
        if r.returncode != 0:  # judged by exit code: an unregistered sender only warns on stderr
            raise RuntimeError(f"bus send failed with exit code {r.returncode}")
        m = _SENT.search((r.stderr or "") + "\n" + (r.stdout or ""))
        return m.group(1) if m else ""
