"""Phone without Tailscale: a public quick-tunnel address, so the door is the
device approval. The address alone gets nothing; a QR code works once; a
phone that used it waits until the Mac allows it; then its own key works."""
from __future__ import annotations

import asyncio

import pytest

from leel.voice import phone


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "CONFIG", tmp_path / "phone.json")
    phone._fails.clear()
    phone.update(enabled=True)


REMOTE = {"Cf-Connecting-Ip": "203.0.113.7", "X-Forwarded-For": "203.0.113.7",
          "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}


def _app():
    from aiohttp import web
    from leel.voice.server import Dashboard

    async def ok(_req):
        return web.Response(text="reached")
    app = web.Application(middlewares=[Dashboard._same_origin, Dashboard._remote_auth])
    for path in ("/phone", "/phone/wait", "/phone/wait/state", "/api/x"):
        app.router.add_get(path, ok)
    return app


def test_code_is_single_use_and_device_waits_for_the_mac():
    code = phone.new_device_pair()
    got = phone.claim_device_pair(code, "an iPhone", "1.2.3.4")
    assert got and phone.device_status(got[1]) == "pending"
    assert phone.claim_device_pair(code, "x", "5.6.7.8") is None      # used up
    assert phone.set_device(got[0], True)
    assert phone.device_status(got[1]) == "approved"
    assert "key" not in phone.devices()[0]                            # hash never leaves
    phone.lock()
    assert phone.device_status(got[1]) == ""                          # lock removes all


def test_through_the_tunnel_only_an_approved_phone_gets_in():
    pytest.importorskip("aiohttp")
    from aiohttp.test_utils import TestClient, TestServer

    async def go():
        async with TestClient(TestServer(_app())) as c:
            # the address alone: nothing
            r = await c.get("/api/x", headers=REMOTE)
            assert r.status == 401
            # scan the QR: a waiting page, not the app
            code = phone.new_device_pair()
            r = await c.get(f"/phone?pair={code}", headers=REMOTE, allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == "/phone/wait"
            key = r.cookies[phone.DEVICE_COOKIE].value
            cookie = {"Cookie": f"{phone.DEVICE_COOKIE}={key}"}
            r = await c.get("/api/x", headers={**REMOTE, **cookie})
            assert r.status == 200 and "reached" not in await r.text()   # waiting page
            assert (await (await c.get("/phone/wait/state", headers={**REMOTE, **cookie})).json()
                    )["status"] == "pending"
            # allowed on the Mac: in
            phone.set_device(phone.devices()[0]["id"], True)
            r = await c.get("/api/x", headers={**REMOTE, **cookie})
            assert await r.text() == "reached"
            # the same code again: refused
            r = await c.get(f"/phone?pair={code}", headers=REMOTE, allow_redirects=False)
            assert r.status == 401
    asyncio.run(go())


def test_repeated_failures_are_turned_away():
    pytest.importorskip("aiohttp")
    from aiohttp.test_utils import TestClient, TestServer

    async def go():
        async with TestClient(TestServer(_app())) as c:
            for _ in range(phone.FAIL_LIMIT):
                phone.note_failure("203.0.113.7")
            r = await c.get("/phone", headers=REMOTE)
            assert r.status == 429
    asyncio.run(go())


def test_quick_tunnel_parses_the_address_and_reports_missing_binary(monkeypatch):
    from leel.voice import quicktunnel
    assert quicktunnel.URL_RE.search("INF |  https://abc-def-1.trycloudflare.com  |").group(0) \
        == "https://abc-def-1.trycloudflare.com"
    monkeypatch.setattr(quicktunnel, "cli", lambda: "")
    t = quicktunnel.QuickTunnel(1)
    assert t.start()["state"] == "failed" and "brew install cloudflared" in t.error


def test_phone_pairing_is_managed_on_mac_and_revocation_reaches_open_sockets():
    pytest.importorskip("aiohttp")
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from leel.voice.server import Dashboard, Hub, REMOTE_PHONE

    class Socket(dict):
        __hash__ = object.__hash__

    ws = Socket({REMOTE_PHONE: True})
    ws.send_json = AsyncMock()
    dash = object.__new__(Dashboard)
    dev, key = phone.claim_device_pair(phone.new_device_pair(), "test", "1.2.3.4")
    req = SimpleNamespace(host="test.example", headers=REMOTE, cookies={phone.DEVICE_COOKIE: key})
    asyncio.run(dash._command({"t": "phone.allow", "id": dev}, ws))
    assert not dash._still_allowed(req)
    phone.set_device(dev, True)
    assert dash._still_allowed(req)
    hub = Hub()
    hub.add(ws)
    ws.send_json.reset_mock()
    asyncio.run(hub.send({"t": "phone.link", "v": {}}))
    ws.send_json.assert_not_called()
    phone.set_device(dev, False)
    assert not dash._still_allowed(req)


def test_revoked_phone_control_socket_closes_while_idle():
    pytest.importorskip("aiohttp")
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from unittest.mock import AsyncMock
    from leel.voice.server import Dashboard, Hub

    async def exercise():
        dash = object.__new__(Dashboard)
        dash.hub = Hub()
        dash._snapshot = AsyncMock()
        app = web.Application(middlewares=[Dashboard._same_origin, Dashboard._remote_auth])
        app.router.add_get("/ws", dash._control_ws)
        dev, key = phone.claim_device_pair(phone.new_device_pair(), "test", "1.2.3.4")
        phone.set_device(dev, True)
        async with TestClient(TestServer(app)) as client:
            ws = await client.ws_connect("/ws", headers={**REMOTE, "Cookie": f"{phone.DEVICE_COOKIE}={key}"})
            await ws.send_json({"t": "phone.link.get"})
            assert (await ws.receive_json(timeout=3))["t"] == "error"
            phone.set_device(dev, False)
            msg = await ws.receive(timeout=4)
            assert msg.type == web.WSMsgType.CLOSE and msg.data == 4403

    asyncio.run(exercise())


def test_device_deadlines_and_link_reset(monkeypatch):
    now = phone.time.time()
    monkeypatch.setattr(phone.time, "time", lambda: now)
    dev, key = phone.claim_device_pair(phone.new_device_pair(), "QA", "test")
    assert phone.match_code(key) == dev[-4:].upper()
    now += 601
    assert not phone.set_device(dev, True)
    dev, key = phone.claim_device_pair(phone.new_device_pair(), "QA", "test")
    assert phone.set_device(dev, True, "approvals")
    assert not phone.set_device(dev, True, "agent")
    now += 43201
    assert not phone.device_status(key)
    dev, key = phone.claim_device_pair(phone.new_device_pair(), "QA", "test")
    phone.set_device(dev, True)
    phone.end_link()
    assert not phone.device_status(key)


def test_single_decision_phone():
    pytest.importorskip("aiohttp")
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from leel.voice.server import Dashboard, Hub
    from leel.voice.hands_broker import Broker

    async def exercise():
        dash = object.__new__(Dashboard)
        dash.hub = Hub()
        dash.hub.loop = asyncio.get_running_loop()
        dash.voice = None
        dash.hands = Broker(dash)
        app = web.Application(middlewares=[Dashboard._same_origin, Dashboard._remote_auth])
        app.router.add_get("/ws", dash._control_ws)
        dev, key = phone.claim_device_pair(phone.new_device_pair(), "QA", "test")
        assert phone.set_device(dev, True, "approvals")
        headers = {**REMOTE, "Cookie": f"{phone.DEVICE_COOKIE}={key}"}
        async with TestClient(TestServer(app)) as client:
            assert (await client.get("/phone?k=" + phone.web_token(), headers=REMOTE)).status == 401
            assert "Approvals only" in await (await client.get("/phone", headers=headers)).text()
            for path in ["/phone/screen.jpg", "/pty/1", "/", "/api/x"]:
                assert (await client.get(path, headers=headers)).status == 403
            assert (await client.post("/phone/ask", headers=headers)).status == 403
            ws = await client.ws_connect("/ws", headers=headers)
            assert (await ws.receive_json(timeout=2))["t"] == "hands"
            await dash.hub.send({"t": "clone", "v": "private"})
            task = asyncio.create_task(dash.hands.ask("open preview", risky=True))
            msg = await ws.receive_json(timeout=2)
            assert msg["t"] == "hands"
            answer = dict(t="hands.answer", id=msg["v"]["pending"][0]["id"], allow=True)
            for bad in [dict(t="hands.level"), dict(answer, minutes=3), dict(answer, id="")]:
                await ws.send_json(bad)
                assert (await ws.receive_json(timeout=2))["t"] == "error"
                assert not task.done()
            await ws.send_json(answer)
            assert (await asyncio.wait_for(task, 2))["allow"]
            await ws.close()

    asyncio.run(exercise())


@pytest.mark.parametrize("value", [[], None, "bad", {"port": "bad"}, {"port": 65536},
                                   {"port": True}, {"port": 0}, {"enabled": "false"}])
def test_invalid_phone_config_starts_closed(value):
    import json
    phone.CONFIG.write_text(json.dumps(value))
    cfg = phone.load()
    assert cfg["enabled"] is False
    assert cfg["port"] == phone.DEFAULT_PORT


@pytest.mark.parametrize("patch", [{"scope": None}, {"scope": "old"}, {"approved": "false"},
                                   {"created": "bad"}, {"key": 1}])
def test_malformed_grant_never_becomes_full_access(patch):
    dev, key = phone.claim_device_pair(phone.new_device_pair(), "test", "1.2.3.4")
    assert phone.set_device(dev, True, "approvals")
    grant = phone.load()["devices"][0]
    grant.update(patch)
    phone.update(devices=[grant])
    assert not phone.device_status(key)
    assert not phone.devices()
