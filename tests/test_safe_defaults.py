"""Safe defaults: a fresh install has no phone access and no hands.

Phone access is remote control of agent sessions that may run with
bypassPermissions; hands are a cursor in your real apps, and even "watch"
screenshots the screen and reads the accessibility tree. Both are opt-in.
Opting in keeps working, and a choice someone already made is never undone
by an upgrade. Every test runs in a temp LEEL_VOICE_HOME (conftest.py) and a
temp phone.json; the real ~/.leel-voice is never read or written.
"""
from __future__ import annotations

import asyncio
import io
import json

import pytest

from leel.voice import hands, phone, phone_cli, screen, supervisor, voice_prompt

ENGINE = "/Applications/CuaDriver.app/Contents/MacOS/cua-driver"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    home = tmp_path / "mem-voice"
    home.mkdir()
    monkeypatch.setenv("LEEL_VOICE_HOME", str(home))
    monkeypatch.setattr(phone, "CONFIG", home / "phone.json")
    monkeypatch.delenv("LEEL_TELEGRAM_TOKEN", raising=False)
    monkeypatch.setattr(phone, "_security", lambda: None)     # no Keychain
    monkeypatch.setattr(hands, "driver", lambda: ENGINE)      # engine "installed"
    monkeypatch.setattr(supervisor, "_HELP", "--effort --mcp-config --settings")
    return home


def _gate(tool: str, args: dict | None = None) -> dict:
    out = io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(out):
        hands.gate(io.StringIO(json.dumps({"tool_name": tool, "tool_input": args or {}})))
    return json.loads(out.getvalue()) if out.getvalue().strip() else {}


# ---- fresh install: both off -------------------------------------------------

def test_fresh_install_hands_are_off_for_real(isolated):
    assert hands.level() == "off"
    assert not hands.enabled()
    # written down once, so a later launch cannot reclassify the machine
    assert json.loads((isolated / "hands.json").read_text())["level"] == "off"
    # no hands tools in the voice session, and no gate hook needed for them
    cmd = supervisor.voice_pane_cmd("sid", "haiku")
    assert "--mcp-config" not in cmd
    assert hands.mcp_config() is None
    # the prompt does not describe a cursor it does not have
    assert voice_prompt._CURSOR not in voice_prompt.build("", voice_config="/tmp/v.json")
    # Leel does not ask Cua Driver for the screen either
    assert screen.via_hands() is False


def test_off_refuses_even_looking(isolated):
    """A session started while hands were on keeps its tools attached; off
    must still refuse, and reading the screen is not exempt."""
    assert hands.decide("mcp__hands__get_window_state", {"pid": 1}, "off")[0] == "deny"
    out = _gate("mcp__hands__get_desktop_state", {})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "OFF" in out["hookSpecificOutput"]["permissionDecisionReason"]
    # and Bash still cannot walk around it
    assert hands.decide("Bash", {"command": "cua-driver call click '{}'"}, "off")[0] == "deny"


def test_fresh_install_stays_off_after_its_first_launch(isolated):
    """The launch itself writes the 'port' file, which is a legacy marker.
    settle_default runs before that (cli.py), so the decision sticks."""
    assert hands.settle_default() == "off"
    (isolated / "port").write_text("51234\n")
    assert hands.level() == "off"


def test_fresh_install_phone_is_off(isolated):
    cfg = phone.load()
    assert cfg["enabled"] is False
    assert cfg["allowed"] == []
    assert phone.get_token() == ""                 # so cli.py starts no bot
    assert not phone.is_allowed(123)
    assert not phone.web_token_ok("anything")


def test_fresh_install_refuses_remote_requests(isolated):
    pytest.importorskip("aiohttp")
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from leel.voice.server import Dashboard

    async def ok(_req):
        return web.Response(text="reached")

    async def go():
        app = web.Application(middlewares=[Dashboard._same_origin, Dashboard._remote_auth])
        app.router.add_get("/phone", ok)
        app.router.add_post("/phone/ask", ok)
        async with TestClient(TestServer(app)) as c:
            tok = phone.web_token()            # even with a token minted
            for r in (await c.get(f"/phone?k={tok}", headers={"X-Forwarded-For": "100.64.0.9"},
                                  allow_redirects=False),
                      await c.post("/phone/ask", headers={"Tailscale-User-Login": "x@y"})):
                assert r.status == 403
                assert "off" in (await r.text()).lower()
    asyncio.run(go())


# ---- opt-in keeps working ---------------------------------------------------

@pytest.mark.parametrize("lvl", ["watch", "ask", "free"])
def test_mem_hands_opt_in_turns_them_on(isolated, lvl, capsys):
    assert hands.main([lvl]) == 0
    assert "new voice session" in capsys.readouterr().out     # honest: off -> on needs one
    assert hands.level() == lvl
    cmd = supervisor.voice_pane_cmd("sid", "haiku")
    assert json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]["hands"]
    assert voice_prompt._CURSOR in voice_prompt.build("", voice_config="/tmp/v.json")


def test_ui_switch_can_turn_hands_off_and_on(isolated):
    from leel.voice.hands_broker import Broker

    class Dash:
        call = None
        def emit(self, *_):
            pass
    b = Broker(Dash())
    assert b.snapshot()["level"] == "off"
    assert b.set_level("ask") == "ask" and hands.enabled()
    assert b.set_level("off") == "off" and not hands.enabled()


def test_phone_opt_in_turns_it_on(isolated):
    assert phone_cli.main(["on"]) == 0
    assert phone.load()["enabled"] is True
    phone.update(enabled=False)
    assert phone.try_pair(7, phone.new_pair_code(), "Ada")      # pairing is opting in
    assert phone.load()["enabled"] is True and phone.is_allowed(7)


# ---- existing users keep their choice ---------------------------------------

@pytest.mark.parametrize("lvl", ["watch", "ask", "free", "off"])
def test_existing_explicit_hands_level_is_preserved(isolated, lvl):
    (isolated / "port").write_text("1\n")
    (isolated / "hands.json").write_text(json.dumps({"level": lvl}) + "\n")
    assert hands.settle_default() == lvl
    assert hands.level() == lvl
    assert json.loads((isolated / "hands.json").read_text()) == {"level": lvl}


def test_upgraded_install_that_never_chose_keeps_ask(isolated):
    """An install from before "off" existed, which never touched the switch,
    was running on "ask". An upgrade must not silently take the cursor away."""
    (isolated / "port").write_text("51234\n")
    assert hands.level() == "ask"
    assert json.loads((isolated / "hands.json").read_text())["level"] == "ask"


def test_unreadable_hands_file_fails_towards_off(isolated):
    (isolated / "hands.json").write_text("{not json")
    assert hands.level() == "off"


def test_existing_phone_settings_are_preserved(isolated):
    phone.save({"enabled": True, "allowed": [7], "names": {"7": "Ada"},
                "port": 50000, "speak_on_mac": True, "bot": "ada_mem_bot"})
    cfg = phone.load()
    assert cfg["enabled"] is True and cfg["allowed"] == [7] and cfg["port"] == 50000
    assert phone.is_allowed(7)


def test_lock_cancels_an_outstanding_pairing_code(isolated):
    """/lock says "off until you turn it on at the Mac". try_pair turns access
    on, so a code left waiting would have let its holder undo the lock."""
    phone.update(enabled=True)
    code = phone.new_pair_code()
    phone.lock()
    assert not phone.try_pair(9, code)
    assert phone.load()["enabled"] is False


def test_pairing_code_dies_after_a_few_wrong_guesses(isolated):
    code = phone.new_pair_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(phone.PAIR_MAX_FAILS):
        assert not phone.try_pair(66, wrong)
    assert not phone.try_pair(7, code)          # the real code is gone too
    assert not phone.is_allowed(7)
    # a fresh code from the Mac works, and a near-miss before it does not count
    code = phone.new_pair_code()
    phone.try_pair(66, wrong)
    assert phone.try_pair(7, code)


def test_phone_screen_does_not_use_cached_hands_after_off(isolated, monkeypatch):
    pytest.importorskip("aiohttp")
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from leel.voice.server import Dashboard
    import time as _t
    monkeypatch.setattr(screen, "allowed", lambda: False)
    monkeypatch.setattr(screen, "ask", lambda: None)
    grabbed = []
    monkeypatch.setattr(screen, "grab_jpeg_via_hands", lambda w: grabbed.append(w) or b"jpg")

    async def go():
        dash = Dashboard.__new__(Dashboard)
        dash._hands_screen = (True, _t.time())          # a fresh cached "yes"
        app = web.Application()
        app.router.add_get("/phone/screen.jpg", dash._phone_screen)
        async with TestClient(TestServer(app)) as c:
            r = await c.get("/phone/screen.jpg")
            assert r.status == 409 and not grabbed
    hands.set_level("off")
    asyncio.run(go())
