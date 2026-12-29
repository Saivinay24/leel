/*
  A call through the link this page came from, for when the phone and the Mac
  have no direct path (mobile data, most of the time). The Mac's side, and why
  it looks like this, is in call_link.py.

  Binary messages are mu-law speech, text messages are what a direct call says
  on its data channel. If the signal drops, the same call is picked up again.
*/
(function () {
  "use strict";
  const IN = 16000, OUT = 24000;
  const GIVE_UP_MS = 20000;       // the Mac waits this long too
  const QUIET_MS = 7000;          // the Mac sends a beat every 2 s

  function encode(x) {
    const out = new Uint8Array(x.length);
    for (let i = 0; i < x.length; i++) {
      const pcm = Math.max(-1, Math.min(1, x[i])) * 32767 | 0;
      const mag = Math.min(Math.abs(pcm), 32635) + 132;
      const exp = 24 - Math.clz32(mag);
      out[i] = ~((pcm < 0 ? 0x80 : 0) | (exp << 4) | ((mag >> (exp + 3)) & 0x0f));
    }
    return out;
  }
  function decode(bytes) {
    const out = new Float32Array(bytes.length);
    for (let i = 0; i < bytes.length; i++) {
      const u = ~bytes[i] & 0xff;
      const mag = ((((u & 0x0f) << 3) + 132) << ((u >> 4) & 7)) - 132;
      out[i] = (u & 0x80 ? -mag : mag) / 32768;
    }
    return out;
  }

  class CallLink {
    /* Must be called from a tap: iOS only lets sound start from one. */
    static context() {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      const ctx = new AC();
      if (ctx.resume) ctx.resume().catch(() => {});
      return ctx;
    }

    constructor(ctx, stream, on) {
      this.ctx = ctx; this.on = on;
      this.ws = null; this.id = ""; this.got = 0;
      this.closed = false; this.lostAt = 0; this.heard = 0; this.timer = 0;
      this.start(stream).catch(() => this.finish("This browser cannot make calls through the link."));
    }

    async start(stream) {
      if (!this.ctx || !this.ctx.audioWorklet) throw new Error("no audio");
      await this.ctx.audioWorklet.addModule("/ui/call-worklet.js");
      if (this.closed) return;
      this.ctx.onstatechange = () => {        // a real phone call interrupts it
        if (!this.closed && this.ctx.state !== "running") this.ctx.resume().catch(() => {});
      };
      this.ctx.resume().catch(() => {});
      this.src = this.ctx.createMediaStreamSource(stream);
      this.mic = new AudioWorkletNode(this.ctx, "leel-mic", { processorOptions: { rate: IN } });
      this.spk = new AudioWorkletNode(this.ctx, "leel-speaker", { processorOptions: { rate: OUT } });
      this.mic.port.onmessage = (e) => {
        const ws = this.ws;
        // More than 3 s waiting means the signal is too weak to keep up.
        // Leave a gap rather than fall further and further behind.
        if (ws && ws.readyState === 1 && this.id && ws.bufferedAmount < 3 * IN) ws.send(encode(e.data));
      };
      this.src.connect(this.mic);
      this.mic.connect(this.ctx.destination);         // silent; it only runs when connected
      this.spk.connect(this.ctx.destination);
      this.lostAt = Date.now();
      this.timer = setInterval(() => this.check(), 1000);
      this.open();
    }

    open() {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      const ws = this.ws = new WebSocket(`${proto}//${location.host}/phone/call/ws` +
                                         (this.id ? `?resume=${encodeURIComponent(this.id)}` : ""));
      ws.binaryType = "arraybuffer";
      this.heard = Date.now(); this.got = 0;
      ws.onmessage = (e) => {
        if (ws !== this.ws || this.closed) return;
        this.heard = Date.now();
        if (typeof e.data !== "string") {
          const bytes = new Uint8Array(e.data);
          this.got += bytes.length;
          this.spk.port.postMessage(decode(bytes));
          this.send({ t: "got", n: this.got });
          return;
        }
        let m;
        try { m = JSON.parse(e.data); } catch (err) { return; }
        if (m.t === "hello") { this.id = m.id; this.lostAt = 0; this.on.up(m.resumed); }
        else if (m.t === "clear") this.spk.port.postMessage("clear");
        else if (m.t !== "beat") this.on.message(m);
      };
      ws.onclose = (e) => {
        if (ws !== this.ws || this.closed) return;
        this.ws = null;
        if (e.code === 4403) this.finish("Access ended. Pair again from Phone on your Mac.");
        else if (e.code === 4001 || e.code === 4404) this.finish("The call ended.");
        else this.drop();
      };
    }

    drop() {
      if (!this.lostAt) { this.lostAt = Date.now(); this.on.lost(); }
    }

    // Once a second: notice a dead link, try again, and know when to stop.
    check() {
      if (this.ws && Date.now() - this.heard > QUIET_MS) {
        const old = this.ws;
        this.ws = null;
        try { old.close(); } catch (e) {}
        this.drop();
      }
      if (this.lostAt && Date.now() - this.lostAt > GIVE_UP_MS) {
        this.finish(this.id ? "The call dropped." : "Could not reach the Mac.");
      } else if (!this.ws) this.open();
    }

    send(m) { if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify(m)); }

    finish(why) { if (!this.closed) { this.close(); this.on.end(why); } }

    close() {
      if (this.closed) return;
      this.closed = true;
      clearInterval(this.timer);
      const ws = this.ws;
      this.ws = null;
      if (ws) { try { if (ws.readyState === 1) ws.send('{"t":"hangup"}'); ws.close(); } catch (e) {} }
      for (const n of [this.src, this.mic, this.spk]) if (n) { try { n.disconnect(); } catch (e) {} }
      if (this.ctx) this.ctx.onstatechange = null;
    }
  }
  CallLink.encode = encode;
  CallLink.decode = decode;
  window.CallLink = CallLink;
})();
