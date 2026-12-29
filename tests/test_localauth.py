"""The per-launch secret on the window's local endpoints (localauth.py).

Loopback is reachable by every process on the Mac, other users included, and
a local program sends whatever Origin it likes. These pin that a request from
this machine without the launch token gets 403 everywhere (HTTP and the
websocket upgrade), that the window's cookie and the local tools' header both
work, that the phone keeps its own login, and that neither token stands in for
the other.
"""
import asyncio
import json
import os
import stat
import threading

import pytest

pytest.importorskip("aiohttp")

from aiohttp import WSServerHandshakeError, web                     # noqa: E402
from aiohttp.test_utils import TestClient, TestServer               # noqa: E402

from leel.voice import localauth, phone                              # noqa: E402
from leel.voice.server import Dashboard                              # noqa: E402

REMOTE = {"Host": "mac.tailnet.ts.net"}


@pytest.fixture
def phone_cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "CONFIG", tmp_path / "phone.json")


def _dash():
    return Dashboard(model="sonnet", permission_mode="acceptEdits")


def _run(coro):
    return asyncio.run(coro)


# ---- HTTP -------------------------------------------------------------------

def test_no_token_is_403_on_every_local_http_endpoint(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            out = {}
            for method, path in (("GET", "/"), ("GET", "/phone"), ("GET", "/ui/app.js"),
                                 ("POST", "/hands/ask"), ("POST", "/phone/ask"),
                                 ("POST", "/phone/call"), ("GET", "/phone/screen.jpg"),
                                 ("GET", "/phone/tts/x.wav"), ("GET", "/pty/nope"),
                                 ("GET", "/no-such-route")):
                r = await c.request(method, path)
                out[path] = r.status
            return out
    assert set(_run(go()).values()) == {403}


def test_wrong_token_is_403_as_query_cookie_or_header(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            name = localauth.cookie_name(c.server.port)
            # One character changed. Never the same one: a token that began with "x"
            # made this the right token, about one run in sixty-four.
            bad = ("y" if dash.local_token[0] == "x" else "x") + dash.local_token[1:]
            q = await c.get(f"/?t={bad}")
            ck = await c.get("/", headers={"Cookie": f"{name}={bad}"})
            hd = await c.get("/", headers={"X-Mem-Token": bad})
            empty = await c.get("/", headers={"X-Mem-Token": ""})
            # the right token under another port's cookie name is not this window's
            other = await c.get("/", headers={"Cookie": f"mem_local_1={dash.local_token}"})
            return q.status, ck.status, hd.status, empty.status, other.status, "set-cookie" in q.headers
    assert _run(go()) == (403, 403, 403, 403, 403, False)


def test_window_link_becomes_a_strict_httponly_cookie_and_leaves_the_url(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            name = localauth.cookie_name(c.server.port)
            r = await c.get(f"/?t={dash.local_token}")
            body = await r.text()
            setc = r.headers.get("Set-Cookie", "")
            # the jar now holds it: the page, a static asset and the
            # websocket all work with no token in the URL
            page = await c.get("/")
            asset = await c.get("/ui/app.js")
            ws = await c.ws_connect("/ws")
            first = await asyncio.wait_for(ws.receive(), timeout=10)
            await ws.close()
            return (r.status, setc, body, name, page.status, asset.status, first.type,
                    dash.local_token)
    status, setc, body, name, page, asset, first, tok = _run(go())
    assert status == 200
    assert setc.startswith(f"{name}=") and "HttpOnly" in setc
    assert "SameSite=Strict" in setc and "Path=/" in setc
    assert "Max-Age" not in setc and "expires" not in setc.lower()  # dies with the session
    # it sends the window on to the same address without the token
    assert 'location.replace("/")' in body and tok not in body
    assert (page, asset) == (200, 200)
    from aiohttp import WSMsgType
    assert first is WSMsgType.TEXT


def test_window_link_keeps_other_query_params(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            r = await c.get(f"/phone?a=1&t={dash.local_token}")
            return await r.text(), dash.local_token
    body, tok = _run(go())
    assert 'location.replace("/phone?a=1")' in body and tok not in body


def test_header_token_is_accepted_for_local_tools(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            r = await c.get("/", headers={"X-Mem-Token": dash.local_token})
            return r.status
    assert _run(go()) == 200


def test_origin_check_still_applies_with_a_valid_token(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            r = await c.get("/ws", headers={"X-Mem-Token": dash.local_token,
                                            "Origin": "https://evil.example"})
            return r.status
    assert _run(go()) == 403


# ---- websocket --------------------------------------------------------------

def test_websocket_upgrade_without_token_is_403(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            codes = []
            for path in ("/ws", "/pty/anything"):
                with pytest.raises(WSServerHandshakeError) as e:
                    await c.ws_connect(path)
                codes.append(e.value.status)
            # a forged same-origin header does not help a local program
            host = f"{c.server.host}:{c.server.port}"
            with pytest.raises(WSServerHandshakeError) as e:
                await c.ws_connect("/ws", headers={"Origin": f"http://{host}"})
            codes.append(e.value.status)
            return codes
    assert _run(go()) == [403, 403, 403]


def test_websocket_upgrade_with_header_token_connects(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            ws = await c.ws_connect("/ws", headers={"X-Mem-Token": dash.local_token})
            msg = await asyncio.wait_for(ws.receive(), timeout=10)
            await ws.close()
            return json.loads(msg.data).get("t") is not None
    assert _run(go())


# ---- the phone path ---------------------------------------------------------

def test_phone_session_needs_no_desktop_token(phone_cfg):
    phone.update(enabled=True)
    tok = phone.web_token()

    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            login = await c.get(f"/phone?k={tok}", headers=REMOTE, allow_redirects=False)
            page = await c.get("/phone", headers={**REMOTE, "Cookie": f"mem_k={tok}"})
            ws = await c.ws_connect("/ws", headers={**REMOTE, "Cookie": f"mem_k={tok}"})
            await ws.close()
            return login.status, page.status
    assert _run(go()) == (302, 200)


def test_desktop_token_does_not_open_the_phone_path(phone_cfg):
    phone.update(enabled=True)
    phone.web_token()

    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            name = localauth.cookie_name(c.server.port)
            a = await c.get("/phone", headers={**REMOTE, "X-Mem-Token": dash.local_token})
            b = await c.get("/phone", headers={**REMOTE, "Cookie": f"{name}={dash.local_token}"})
            # looking remote by adding a forwarding header moves a local caller
            # to the phone check; the desktop token does not pass it
            d = await c.get("/phone", headers={"X-Forwarded-For": "100.64.0.9",
                                               "X-Mem-Token": dash.local_token})
            # and the window link is not a phone login either
            e = await c.get(f"/phone?t={dash.local_token}", headers=REMOTE)
            return a.status, b.status, d.status, e.status
    assert _run(go()) == (401, 401, 401, 401)


def test_phone_token_does_not_open_the_local_path(phone_cfg):
    phone.update(enabled=True)
    tok = phone.web_token()

    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            a = await c.get("/", headers={"Cookie": f"mem_k={tok}"})
            b = await c.get(f"/phone?k={tok}", allow_redirects=False)
            c_ = await c.post("/hands/ask", json={"what": "x"}, headers={"Cookie": f"mem_k={tok}"})
            return a.status, b.status, c_.status
    assert _run(go()) == (403, 403, 403)


def test_phone_off_still_refuses_remote_before_any_token(phone_cfg):
    async def go():
        dash = _dash()
        async with TestClient(TestServer(dash.app)) as c:
            r = await c.get("/phone", headers={**REMOTE, "X-Mem-Token": dash.local_token})
            return r.status
    assert _run(go()) == 403


# ---- the token file ---------------------------------------------------------

def test_token_file_is_0600_and_holds_port_and_token():
    p = localauth.write(4321, "abc")
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert json.loads(p.read_text()) == {"port": 4321, "token": "abc"}
    assert p.parent == localauth._home() and p.name == "local-token"
    # no temp files left behind next to it
    assert [x.name for x in p.parent.iterdir()] == ["local-token"]


def test_token_file_0600_even_with_a_permissive_umask():
    old = os.umask(0)
    try:
        p = localauth.write(1, "t")
    finally:
        os.umask(old)
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_token_for_refuses_another_windows_port():
    localauth.write(5000, "tok5000")
    assert localauth.token_for(5000) == "tok5000"
    assert localauth.token_for("5000\n") == "tok5000"
    assert localauth.token_for(5001) == ""
    assert localauth.token_for() == "tok5000"


def test_remove_only_deletes_our_own_file():
    localauth.write(1, "first")
    localauth.write(2, "second")           # a later window took over
    localauth.remove("first")              # the first one exits
    assert localauth.token_for() == "second"
    localauth.remove("second")
    assert not localauth.token_path().exists()
    localauth.remove("second")             # already gone: no error


def test_same_is_strict():
    assert localauth.same("a", "a")
    assert not localauth.same("", "")
    assert not localauth.same(None, "a")
    assert not localauth.same("a", "")
    assert not localauth.same("é", "a")    # non-ascii does not raise


# ---- the hands gate as a client --------------------------------------------

def _serve_in_thread(dash):
    """A real listening server, so hands._ask_mem talks HTTP like the hook does."""
    loop = asyncio.new_event_loop()
    runner = web.AppRunner(dash.app)
    loop.run_until_complete(runner.setup())
    site = web.TCPSite(runner, "127.0.0.1", 0)
    loop.run_until_complete(site.start())
    port = site._server.sockets[0].getsockname()[1]
    t = threading.Thread(target=loop.run_forever, daemon=True)
    t.start()

    def stop():
        loop.call_soon_threadsafe(loop.stop)
        t.join(5)
    return port, loop, stop


def test_hands_gate_sends_the_token_and_gets_its_answer(phone_cfg, monkeypatch):
    from leel.voice import hands
    dash = _dash()
    port, loop, stop = _serve_in_thread(dash)
    try:
        monkeypatch.setenv("LEEL_PORT", str(port))
        localauth.write(port, dash.local_token)

        def answer():
            import time
            for _ in range(200):
                if dash.hands.pending:
                    dash.hands.answer(None, True)
                    return
                time.sleep(0.02)
        threading.Thread(target=answer, daemon=True).start()
        ok, why = hands._ask_mem("open Notes", "click", False)
        assert ok, why
    finally:
        stop()


def test_hands_gate_without_a_token_file_is_refused(phone_cfg, monkeypatch):
    from leel.voice import hands
    dash = _dash()
    port, loop, stop = _serve_in_thread(dash)
    try:
        monkeypatch.setenv("LEEL_PORT", str(port))
        ok, why = hands._ask_mem("open Notes", "click", False)
        assert not ok and "not open" in why
        # a file from another window (another port) is not sent here
        localauth.write(port + 1, dash.local_token)
        ok, why = hands._ask_mem("open Notes", "click", False)
        assert not ok and not dash.hands.pending
    finally:
        stop()


def test_a_window_without_voice_does_not_say_starting_forever():
    """--no-voice, a missing mic or a missing model: no voice loop ever sends a state."""
    async def run():
        dash = Dashboard(model="sonnet", permission_mode="acceptEdits")
        sent = []

        class Page:
            async def send_json(self, message):
                sent.append(message)

        assert dash.voice is None
        await dash._snapshot(Page())
        return [m["v"] for m in sent if m["t"] == "state"]
    assert asyncio.run(run()) == ["idle"]
