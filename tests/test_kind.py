"""A registration may ask for a bus kind other than fyi (the owner, 28 Nov 2026).

`fyi` stays the default and the recommended one: it waits for the recipient's next turn, while
`request` and `blocking` wake it. Messages that are not a registration's (sign-in expiry) stay fyi.
"""

import pytest

from mail_bridge import bus, cli
from mail_bridge import config as C
from mail_bridge.poll import _send_kind


def test_bus_sends_the_kind_asked():
    seen = {}

    def runner(args, **kw):
        seen["kind"] = args[args.index("--kind") + 1]

        class R:
            returncode = 0
            stdout = "sent 1-2  a/b  ->  c/d\n"
            stderr = ""

        return R()

    sender = bus.BusSender("amb", "a/b", runner=runner)
    sender.send("c/d", "subj", "body", kind="request")
    assert seen["kind"] == "request"
    sender.send("c/d", "subj", "body")
    assert seen["kind"] == "fyi"


def test_bus_refuses_an_unknown_kind():
    with pytest.raises(ValueError):
        bus.BusSender("amb", "a/b", runner=None).send("c/d", "s", "b", kind="timer")


def test_subscribe_kind_defaults_to_fyi_and_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    assert cli.main(["subscribe", "--address", "m/a", "--name", "one", "--keyword", "kw"]) == 0
    args = ["subscribe", "--address", "m/b", "--name", "two", "--keyword", "kw"]
    assert cli.main([*args, "--kind", "blocking"]) == 0
    from mail_bridge import paths

    subs = {
        s.name: s.kind for s in C.load_config(paths.subscriptions(), paths.settings()).subscriptions
    }
    assert subs == {"one": "fyi", "two": "blocking"}


def test_subscribe_refuses_another_kind(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_BRIDGE_HOME", str(tmp_path))
    with pytest.raises(SystemExit):
        cli.main(
            ["subscribe", "--address", "m/a", "--name", "x", "--keyword", "kw", "--kind", "job"]
        )


def test_send_kind_comes_from_the_registration():
    kinds = {"two": "request"}
    assert _send_kind(kinds, "two") == "request"
    assert _send_kind(kinds, "gone") == "fyi"
    assert _send_kind(kinds, "") == "fyi"
