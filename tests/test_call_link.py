"""Calls through the page's own link, for a phone with no direct path to the Mac."""
import asyncio
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

# These need the microphone packages (the voice extra). Without them, skip.
np = pytest.importorskip("numpy")

pytest.importorskip("aiohttp")

from leel.voice import call_link as L
from tests.test_call import _client_for, _FakeSTT, _FakeVAD, _Voice

UI = Path(__file__).resolve().parents[1] / "leel/voice/ui"
R = {"Host": "mac.tailnet.ts.net"}
PCM = [0, 90, -400, 3000, -12000, 32767, -32768]


# ---- the pieces ---------------------------------------------------------------

def test_mulaw_keeps_speech_close_and_matches_the_standard():
    x = np.sin(np.linspace(0, 200, 8000)).astype("float32") * np.linspace(0.001, 1, 8000)
    back = L.mulaw_decode(L.mulaw_encode(x))
    assert np.abs(back - x).max() < 0.04
    noise = float(((back - x) ** 2).mean())
    assert 10 * np.log10(float((x ** 2).mean()) / noise) > 30
    assert L.mulaw_encode([0.0]) == b"\xff" and L.mulaw_encode([1.0]) == b"\x80"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_phone_and_mac_use_the_same_sound_format():
    x = [p / 32767 for p in PCM]
    out = subprocess.run(["node", "-e", """
global.window = {};
require(process.argv[1]);
const {encode, decode} = window.CallLink;
const b = encode(Float32Array.from(JSON.parse(process.argv[2])));
const all = Uint8Array.from({length: 256}, (_, i) => i);
console.log(JSON.stringify([[...b], [...decode(all)]]));
""", str(UI / "call-link.js"), json.dumps(x)], capture_output=True, text=True, check=True, timeout=10)
    enc, dec = json.loads(out.stdout)
    assert bytes(enc) == L.mulaw_encode(x)
    assert np.allclose(dec, L.mulaw_decode(bytes(range(256))))


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_phone_audio_thread_resamples_and_drops_what_was_interrupted():
    subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
global.sampleRate = 44100;
const made = {};
global.AudioWorkletProcessor = class { constructor(){ this.port = {postMessage: (m) => this.sent.push(m)}; this.sent = []; } };
global.registerProcessor = (n, c) => { made[n] = c; };
require(process.argv[1]);
const mic = new made["leel-mic"]({processorOptions: {rate: 16000}});
for (let i = 0; i < 44100; i += 128) mic.process([[new Float32Array(128).fill(0.5)]]);
const n = mic.sent.reduce((a, b) => a + b.length, 0);
assert.ok(Math.abs(n - 16000) < 800, "mic made " + n);
assert.ok(mic.sent.every(p => p.every(v => Math.abs(v - 0.5) < 1e-4)));
const spk = new made["leel-speaker"]({processorOptions: {rate: 24000}});
const play = () => { const o = new Float32Array(128); spk.process([], [[o]]); return o; };
const loud = (o) => o.some(v => Math.abs(v) > 0.1);
spk.port.onmessage({data: new Float32Array(24000).fill(0.4)});
let heard = 0;
for (let i = 0; i < 700; i++) heard += play().filter(v => v > 0.1).length;
assert.ok(Math.abs(heard - 44100) < 300, "played " + heard);
spk.port.onmessage({data: new Float32Array(24000).fill(0.4)});
play(); assert.ok(loud(play()));
spk.port.onmessage({data: "clear"});
assert.ok(!loud(play()));
""", str(UI / "call-worklet.js")], check=True, timeout=10)


def test_speech_is_sent_only_a_little_ahead():
    out = L.LinkOut()
    out.push(np.full(24000 * 5, 0.2, dtype="float32"), 24000)
    sent = 0
    while (piece := out.take()):
        sent += len(piece)
    assert L.LEAD_S - 0.1 < sent / L.OUT_RATE < L.LEAD_S + 0.2
    assert out.playing
    out.clear()
    assert not out.playing and out.take() == b""


def test_its_own_voice_coming_back_is_not_a_request():
    async def run():
        call = L.LinkCall(type("D", (), {"call": None})(), log_timings=False)
        call._say("The design review is at four. Shall I send the notes?")
        return [call._is_echo(t) for t in ("design review is at four", "send the notes",
                                           "move the design review to five")]
    assert asyncio.run(run()) == [True, False, False]


# ---- a whole call, over a real socket ------------------------------------------

def _dash(tmp_path, monkeypatch, synth_s=0.4):
    from leel.voice import phone
    from leel.voice.server import Dashboard
    monkeypatch.setattr(phone, "CONFIG", tmp_path / "phone.json")
    phone.update(enabled=True)
    real = L.LinkCall.__init__

    def init(self, dash, **kw):
        kw.update(vad=_FakeVAD(), stt=_FakeSTT(), log_timings=False,
                  synth=lambda t: (np.full(int(24000 * synth_s), 0.2, dtype="float32"), 24000))
        real(self, dash, **kw)
    monkeypatch.setattr(L.LinkCall, "__init__", init)
    dash = Dashboard(model="sonnet", permission_mode="acceptEdits")
    dash.voice = _Voice()
    return dash, {**R, "Cookie": f"mem_k={phone.web_token()}"}


async def _talk(ws, seconds, level=0.4):
    x = level * np.sin(2 * np.pi * 300 * np.arange(640) / 16000).astype("float32")
    for _ in range(int(seconds / 0.04)):
        await ws.send_bytes(L.mulaw_encode(x))


async def _until(ws, want, seconds=5, ack=True):
    """Read until `want(messages, audio)`; returns both."""
    msgs, audio = [], b""
    end = time.monotonic() + seconds
    while not want(msgs, audio):
        m = await ws.receive(timeout=max(0.01, end - time.monotonic()))
        if isinstance(m.data, bytes):
            audio += m.data
            if ack:
                await ws.send_json({"t": "got", "n": len(audio)})
        elif isinstance(m.data, str):
            msgs.append(json.loads(m.data))
        else:
            raise AssertionError(f"socket closed early: {m} after {msgs}")
    return msgs, audio


def test_a_call_through_the_link_hears_asks_and_answers(tmp_path, monkeypatch):
    dash, H = _dash(tmp_path, monkeypatch)

    async def run():
        async with _client_for(dash) as c:
            ws = await c.ws_connect("/phone/call/ws", headers=H)
            await _talk(ws, 0.6)
            await _talk(ws, 0.6, 0)
            msgs, audio = await _until(ws, lambda m, a: len(a) > 0.5 * L.OUT_RATE)
            await ws.send_json({"t": "hangup"})
            for _ in range(50):
                await asyncio.sleep(0.02)
                if dash.call is None:
                    break
            return msgs, audio
    msgs, audio = asyncio.run(run())
    assert msgs[0]["t"] == "hello"
    assert dash.voice.asked == [("what is next", False)]
    assert {"t": "you", "v": "what is next"} in msgs
    assert np.abs(L.mulaw_decode(audio)).max() > 0.1
    assert dash.call is None


def test_a_dropped_call_is_picked_up_again_by_the_same_phone(tmp_path, monkeypatch):
    dash, H = _dash(tmp_path, monkeypatch)

    async def run():
        async with _client_for(dash) as c:
            ws = await c.ws_connect("/phone/call/ws", headers=H)
            msgs, _ = await _until(ws, lambda m, a: m)
            cid, call = msgs[0]["id"], dash.call
            ws._response.connection.transport.abort()            # the signal went
            await asyncio.sleep(0.2)
            alive = not call.closed and dash.call is call
            wrong = await c.ws_connect("/phone/call/ws?resume=guess", headers=H)
            refused = (await wrong.receive_json())["t"]
            again = await c.ws_connect(f"/phone/call/ws?resume={cid}", headers=H)
            hello = await again.receive_json()
            await _talk(again, 0.6)
            await _talk(again, 0.6, 0)
            await _until(again, lambda m, a: a)
            same = dash.call is call
            await again.send_json({"t": "hangup"})
            return alive, refused, hello["resumed"], same
    assert asyncio.run(run()) == (True, "ended", True, True)
    assert len(dash.voice.asked) == 1


def test_a_call_nobody_comes_back_to_ends(tmp_path, monkeypatch):
    dash, H = _dash(tmp_path, monkeypatch)
    monkeypatch.setattr(L, "GRACE_S", 0.2)

    async def run():
        async with _client_for(dash) as c:
            ws = await c.ws_connect("/phone/call/ws", headers=H)
            await _until(ws, lambda m, a: m)
            call = dash.call
            ws._response.connection.transport.abort()
            await asyncio.sleep(0.6)
            return call.closed, dash.call
    assert asyncio.run(run()) == (True, None)


def test_a_slow_phone_is_not_buried_and_an_interruption_reaches_it(tmp_path, monkeypatch):
    dash, H = _dash(tmp_path, monkeypatch, synth_s=8)

    async def run():
        async with _client_for(dash) as c:
            ws = await c.ws_connect("/phone/call/ws", headers=H)
            await _until(ws, lambda m, a: m)
            dash.call._say("A long answer.")
            t0, audio, msgs = time.monotonic(), 0, []
            while time.monotonic() - t0 < 2.6:                   # never says "got"
                try:
                    m = await ws.receive(timeout=0.2)
                except asyncio.TimeoutError:
                    continue
                audio += len(m.data) if isinstance(m.data, bytes) else 0
            assert dash.call.out.playing
            await ws.send_json({"t": "stop"})
            msgs, _ = await _until(ws, lambda m, a: any(x["t"] == "clear" for x in m))
            quiet = not dash.call.out.playing
            await ws.send_json({"t": "hangup"})
            return audio / L.OUT_RATE, quiet
    held, quiet = asyncio.run(run())
    assert 1.0 < held <= L.MAX_UNHEARD_S + 0.1
    assert quiet


# ---- who may call ---------------------------------------------------------------

def test_the_link_call_needs_the_phone_login_and_ends_with_it(tmp_path, monkeypatch):
    from aiohttp import WSServerHandshakeError
    from leel.voice import phone
    dash, H = _dash(tmp_path, monkeypatch)

    async def run():
        async with _client_for(dash) as c:
            codes = []
            for h in (R, {**H, "Origin": "https://evil.example"}):
                with pytest.raises(WSServerHandshakeError) as e:
                    await c.ws_connect("/phone/call/ws", headers=h)
                codes.append(e.value.status)
            ws = await c.ws_connect("/phone/call/ws", headers=H)
            await _until(ws, lambda m, a: m)
            call = dash.call
            phone.update(enabled=False)
            for _ in range(40):
                await asyncio.sleep(0.05)
                if call.closed:
                    break
            return codes, call.closed, dash.call
    assert asyncio.run(run()) == ([401, 403], True, None)


def test_removing_the_phone_ends_a_direct_call(tmp_path, monkeypatch):
    """Its audio does not pass through the server, so nothing else would."""
    from leel.voice import call as C, phone
    dash, H = _dash(tmp_path, monkeypatch)

    class Direct(C.Talk):
        def __init__(self, dash, **kw):
            super().__init__(dash, L.LinkOut(), **kw)
        async def answer(self, sdp, kind):
            return {"sdp": "x", "type": "answer"}
        async def _hang_up(self):
            pass
    monkeypatch.setattr(C, "Call", Direct)

    async def run():
        async with _client_for(dash) as c:
            r = await c.post("/phone/call", json={"sdp": "x"}, headers=H)
            call = dash.call
            await asyncio.sleep(1.2)
            before = call.closed
            phone.update(enabled=False)
            await asyncio.sleep(1.3)
            return r.status, before, call.closed
    assert asyncio.run(run()) == (200, False, True)
