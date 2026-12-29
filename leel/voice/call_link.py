"""
call_link: a call that travels through the phone page's own link.

A direct WebRTC call (call.py) needs a network path between the two devices.
Mobile networks usually have none, and a tunnel carries only web traffic. So
the phone falls back to a WebSocket to the address its page already came from:

    phone mic ──16 kHz mu-law──▶  the page's link  ──▶ this Mac
    phone speaker ◀──24 kHz mu-law──                ◀── the clone's voice

Binary messages are audio, text messages are the same JSON a direct call sends
on its data channel. Through the Cloudflare link the audio passes through
Cloudflare, like the rest of that page. Over Tailscale it stays in the tailnet.

A WebSocket is a reliable, ordered pipe, so on a weak signal audio queues
instead of getting lost. Two limits keep the call live:

  * speech is sent only slightly ahead of real time, and
  * never more than MAX_UNHEARD_S beyond what the phone says it received,

so talking over the answer stops it, instead of waiting behind a backlog. A
socket that drops may come back within GRACE_S and carry on the same call.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import re
import secrets
import threading
import time

from .call import IN_RATE, VAD_FRAME, Talk, _resample

OUT_RATE = 24000                      # what Kokoro makes; more would be wasted data
CHUNK = OUT_RATE * 60 // 1000         # 60 ms, one byte per sample
LEAD_S = 0.5                          # how far ahead of real time to send
MAX_UNHEARD_S = 1.5                   # sent, not yet confirmed by the phone
GRACE_S = 20.0                        # how long a dropped call waits for the phone
BEAT_S = 2.0                          # so the phone notices a dead link
MAX_MSG = 64 * 1024

GONE, ENDED = 4404, 4001              # close codes: nothing to resume; the call ended


# --------------------------------------------------------------------------
# G.711 mu-law: speech at one byte per sample, the way phone lines carry it
# --------------------------------------------------------------------------

def mulaw_encode(x) -> bytes:
    import numpy as np
    pcm = (np.clip(np.asarray(x, dtype="float32"), -1.0, 1.0) * 32767).astype("int32")
    mag = np.minimum(np.abs(pcm), 32635) + 132
    exp = np.floor(np.log2(mag)).astype("int32") - 7
    return (~(np.where(pcm < 0, 0x80, 0) | (exp << 4) | ((mag >> (exp + 3)) & 0x0F))
            & 0xFF).astype("uint8").tobytes()


def mulaw_decode(data: bytes):
    import numpy as np
    u = ~np.frombuffer(data, dtype="uint8").astype("int32") & 0xFF
    mag = ((((u & 0x0F) << 3) + 132) << ((u >> 4) & 7)) - 132
    return (np.where(u & 0x80, -mag, mag) / 32768.0).astype("float32")


class LinkOut:
    """Speech waiting to go to the phone, and a clock of when it will have been
    heard. Same `push` / `clear` / `playing` as the direct call's track."""

    def __init__(self, on_clear=lambda: None):
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._ends = 0.0              # when what was sent will have finished playing
        self._on_clear = on_clear

    def push(self, samples, sr: int) -> None:
        data = mulaw_encode(_resample(samples, sr, OUT_RATE))
        with self._lock:
            self._buf += data

    def clear(self) -> None:
        with self._lock:
            had = self.playing
            self._buf.clear()
            self._ends = 0.0
        if had:
            self._on_clear()          # the phone still holds a little: drop that too

    def take(self) -> bytes:
        """The next piece, if it is time to send one."""
        now = time.monotonic()
        with self._lock:
            if not self._buf or self._ends - now > LEAD_S:
                return b""
            data = bytes(self._buf[:CHUNK])
            del self._buf[:CHUNK]
            self._ends = max(self._ends, now) + len(data) / OUT_RATE
            return data

    @property
    def playing(self) -> bool:
        return bool(self._buf) or time.monotonic() < self._ends

    @property
    def remaining_s(self) -> float:
        return len(self._buf) / OUT_RATE + max(0.0, self._ends - time.monotonic())


class LinkCall(Talk):
    """One call over the page's link. It outlives a single socket."""

    # The delay makes the phone's echo cancellation less sure of itself, so it
    # takes a little more talking to interrupt than on a direct call.
    barge_in_s = 0.5

    def __init__(self, dash, *, who: str = "", **kw):
        super().__init__(dash, LinkOut(lambda: self.send({"t": "clear"})), **kw)
        self.id = secrets.token_urlsafe(24)
        self._who = who
        self._ws = None
        self._sent = self._got = 0    # audio bytes on this socket, and confirmed
        self._begun = False
        self._grace: asyncio.Task | None = None
        self._said: list[tuple[float, str]] = []

    def matches(self, call_id: str, who: str) -> bool:
        return (not self.closed and hmac.compare_digest(self.id.encode(), call_id.encode())
                and hmac.compare_digest(self._who.encode(), who.encode()))

    # ---- the socket ------------------------------------------------------

    async def serve(self, ws) -> None:
        """Carry the call on this socket until it closes."""
        from aiohttp import WSMsgType
        old, self._ws = self._ws, ws
        self._sent = self._got = 0
        if self._grace is not None:
            self._grace.cancel()
            self._grace = None
        if old is not None and not old.closed:
            await old.close()
        await ws.send_str(json.dumps({"t": "hello", "id": self.id, "in": IN_RATE,
                                      "out": OUT_RATE, "resumed": self._begun}))
        self.send({"t": "state", "v": self._state})
        if not self._begun:
            self._begun = True
            self._begin()
        pump = asyncio.create_task(self._pump(ws))
        import numpy as np
        pending = np.zeros(0, dtype="float32")
        try:
            async for msg in ws:
                if self.closed or not self.access():
                    break
                if msg.type is WSMsgType.TEXT:
                    self._on_message(msg.data)
                elif msg.type is WSMsgType.BINARY and msg.data:
                    pending = np.concatenate([pending, mulaw_decode(msg.data)])
                    while len(pending) >= VAD_FRAME:
                        self._hear(pending[:VAD_FRAME])
                        pending = pending[VAD_FRAME:]
        finally:
            pump.cancel()
            if self._ws is ws:
                self._ws = None
                # A page that hangs up or closes says so first ("hangup").
                # Silence is a lost signal, and the phone may be on its way
                # back. The close code cannot tell: aiohttp reports a dropped
                # connection as an ordinary close.
                if self.closed or not self.access():
                    await self.close()
                else:
                    self._grace = asyncio.create_task(self._give_up())

    async def _give_up(self) -> None:
        await asyncio.sleep(GRACE_S)
        if self._ws is None:
            self._grace = None        # close() must not cancel the task it runs in
            await self.close()

    async def _pump(self, ws) -> None:
        beat = 0.0
        while not ws.closed and not self.closed:
            now = time.monotonic()
            try:
                if now - beat >= BEAT_S:
                    beat = now
                    await ws.send_str('{"t":"beat"}')
                if self._sent - self._got < MAX_UNHEARD_S * OUT_RATE:
                    data = self.out.take()
                    if data:
                        self._sent += len(data)
                        await ws.send_bytes(data)
                        continue
            except ConnectionError:
                return
            await asyncio.sleep(0.02)

    async def _hang_up(self) -> None:
        if self._grace is not None:
            self._grace.cancel()
            self._grace = None
        ws, self._ws = self._ws, None
        if ws is not None and not ws.closed:
            try:
                await ws.send_str('{"t":"ended"}')
            finally:
                await ws.close(code=ENDED, message=b"call ended")

    def _send_now(self, text: str) -> None:
        ws = self._ws
        if ws is None or ws.closed:
            return
        async def go():
            try:
                await ws.send_str(text)
            except ConnectionError:
                pass
        asyncio.ensure_future(go())

    def _on_message(self, raw) -> None:
        try:
            m = json.loads(raw)
        except (TypeError, ValueError):
            return
        if not isinstance(m, dict):
            return
        if m.get("t") == "got":
            n = m.get("n")
            if isinstance(n, int) and self._got < n <= self._sent:
                self._got = n
            return
        super()._on_message(raw)

    # ---- not answering itself ----------------------------------------------

    def _say(self, text: str, progress: bool = False) -> None:
        now = time.monotonic()
        self._said = [(t, s) for t, s in self._said if now - t < 60] + [(now, text)]
        super()._say(text, progress)

    def _is_echo(self, text: str) -> bool:
        """Four or more words in a row that Leel itself just said are its own
        voice coming back, not a request. Shorter ones are kept: "yes, send it"
        may well repeat the question."""
        words = re.findall(r"\w+", text.lower())
        if len(words) < 4 or not self._said:
            return False
        said = " " + " ".join(re.findall(r"\w+", " ".join(s for _, s in self._said).lower())) + " "
        return f" {' '.join(words)} " in said
