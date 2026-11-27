"""The bus sender: a fake runner, and the real bus client against a local stub of POST /send."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from mail_bridge.bus import BusSender

BODY = 'line one\nsubject: [untrusted] $(rm -rf /) `x` "q"\nlast'


class FakeRun:
    def __init__(self, rc=0, stderr="sent 20261127T1-1  machine/mail-bridge  ->  machine/x\n"):
        self.rc, self.stderr, self.calls, self.bodies = rc, stderr, [], []

    def __call__(self, args, **kw):
        self.calls.append((args, kw))
        self.bodies.append(Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8"))
        return subprocess.CompletedProcess(args, self.rc, stdout="", stderr=self.stderr)


def test_send_uses_argument_list_fyi_and_body_file():
    run = FakeRun()
    b = BusSender("bus.exe", "machine/mail-bridge", runner=run)
    assert b.send("machine/x", "mail match: shipping", BODY) == "20261127T1-1"
    args, kw = run.calls[0]
    assert isinstance(args, list) and not kw.get("shell")
    if os.name == "nt":
        assert kw.get("creationflags", 0) & subprocess.CREATE_NO_WINDOW  # no console flash
    assert args[args.index("--kind") + 1] == "fyi"
    assert args[args.index("--from") + 1] == "machine/mail-bridge"
    assert args[args.index("--to") + 1] == "machine/x"
    assert "--body" not in args
    assert run.bodies[0] == BODY
    assert not Path(args[args.index("--body-file") + 1]).exists()  # temp file removed


def test_nonzero_exit_raises():
    b = BusSender("bus.exe", "machine/mail-bridge", runner=FakeRun(rc=1, stderr="error"))
    with pytest.raises(RuntimeError):
        b.send("machine/x", "s", "b")


def test_warning_on_stderr_is_not_failure():
    err = "warning: sender not registered\nsent 20261127T1-2  machine/mail-bridge  ->  machine/x\n"
    b = BusSender("bus.exe", "machine/mail-bridge", runner=FakeRun(stderr=err))
    assert b.send("machine/x", "s", "b") == "20261127T1-2"


def test_bad_addresses_refused():
    b = BusSender("bus.exe", "machine/mail-bridge", runner=FakeRun())
    with pytest.raises(ValueError):
        b.send("--kind=request", "s", "b")
    with pytest.raises(ValueError):
        BusSender("bus.exe", "", runner=FakeRun())


def test_newline_in_subject_refused():
    b = BusSender("bus.exe", "machine/mail-bridge", runner=FakeRun())
    with pytest.raises(ValueError):
        b.send("machine/x", "a\nb", "body")


BUS_EXE = os.environ.get(
    "MAIL_BRIDGE_TEST_BUS_EXE",
    str(Path(os.environ.get("LOCALAPPDATA", "")) / "agent-msg-bus" / "agent-msg-bus.exe"),
)


@pytest.mark.skipif(not Path(BUS_EXE).is_file(), reason="the bus client is not installed here")
def test_real_bus_client_against_stub(tmp_path):
    got = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            got.append((self.path, json.loads(self.rfile.read(n))))
            out = json.dumps({"id": "stub-1"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}"
        b = BusSender(BUS_EXE, "machine/mail-bridge", url=url)
        assert b.send("machine/x", "mail match: shipping", BODY) == "stub-1"
    finally:
        srv.shutdown()
    (path, sent), *_ = [g for g in got if g[0].startswith("/send")]
    assert sent["kind"] == "fyi" and sent["to"] == "machine/x"
    assert sent["from"] == "machine/mail-bridge" and sent["body"] == BODY
    assert sent["subject"] == "mail match: shipping"
