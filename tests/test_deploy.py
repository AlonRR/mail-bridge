"""The install script's invariants that a syntax check cannot see.

It runs under `pct exec`, whose PATH has no /usr/local/bin, where the container keeps uv and the bus
client (the home server's maintainers, 28 Nov 2026).
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(os.environ.get("MAIL_BRIDGE_INSTALL_SH", ROOT / "deploy" / "install.sh"))


def _lines():
    return SCRIPT.read_text(encoding="utf-8").splitlines()


def test_path_is_set_before_uv_is_looked_up():
    lines = _lines()
    path_at = next(i for i, ln in enumerate(lines) if ln.startswith("export PATH="))
    uv_at = next(i for i, ln in enumerate(lines) if "command -v uv" in ln)
    assert path_at < uv_at
    assert "/usr/local/bin" in lines[path_at].split("=", 1)[1].split(":")


def test_wrapper_sets_path_before_runuser():
    lines = _lines()
    start = next(
        i for i, ln in enumerate(lines) if ln.startswith("cat > /usr/local/bin/mail-bridge")
    )
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "EOF")
    body = lines[start + 1 : end]
    path_at = next(i for i, ln in enumerate(body) if ln.startswith("PATH="))
    run_at = next(i for i, ln in enumerate(body) if "runuser" in ln)
    assert path_at < run_at and "/usr/sbin" in body[path_at]


def test_service_sets_home():
    unit = (ROOT / "deploy" / "mail-bridge-poll.service").read_text(encoding="utf-8")
    assert "Environment=HOME=/var/lib/mail-bridge" in unit
