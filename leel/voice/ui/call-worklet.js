/* The audio thread's half of call-link.js: the microphone down to the call's
   rate, and the Mac's voice up to the phone's. */

class Mic extends AudioWorkletProcessor {
  constructor(o) {
    super();
    this.ratio = sampleRate / o.processorOptions.rate;
    this.need = this.ratio;          // input samples still owed to this output sample
    this.sum = 0;
    this.n = 0;
    this.out = new Float32Array(o.processorOptions.rate * 0.04);
  }
  process(inputs) {
    const x = inputs[0][0];
    if (!x) return true;
    for (let i = 0; i < x.length; i++) {
      let left = 1;
      while (left > 1e-9) {          // average, so what is too high to carry does not alias
        const w = Math.min(left, this.need);
        this.sum += x[i] * w; this.need -= w; left -= w;
        if (this.need < 1e-9) {
          this.out[this.n++] = this.sum / this.ratio;
          this.sum = 0; this.need = this.ratio;
          if (this.n === this.out.length) { this.port.postMessage(this.out.slice()); this.n = 0; }
        }
      }
    }
    return true;
  }
}

class Speaker extends AudioWorkletProcessor {
  constructor(o) {
    super();
    this.step = o.processorOptions.rate / sampleRate;
    this.start = o.processorOptions.rate * 0.2;     // hold this much back against jitter
    this.reset();
    this.port.onmessage = (e) => {
      if (e.data === "clear") this.reset();
      else { this.parts.push(e.data); this.have += e.data.length; }
    };
  }
  reset() { this.parts = []; this.at = 0; this.have = 0; this.pos = 0; this.last = 0; this.running = false; this.waited = 0; }
  process(_, outputs) {
    const y = outputs[0][0];
    if (!this.running) {
      if (!this.have) return true;
      this.waited += y.length / sampleRate;
      if (this.have < this.start && this.waited < 0.25) return true;    // a short word still gets out
      this.running = true; this.waited = 0;
    }
    for (let i = 0; i < y.length; i++) {
      while (this.pos >= 1) {
        const p = this.parts[0];
        if (!p) { this.reset(); return true; }       // ran dry: gather a little again
        this.last = p[this.at++]; this.have--; this.pos -= 1;
        if (this.at === p.length) { this.parts.shift(); this.at = 0; }
      }
      const next = this.parts[0] ? this.parts[0][this.at] : 0;
      y[i] = this.last + (next - this.last) * this.pos;
      this.pos += this.step;
    }
    for (let c = 1; c < outputs[0].length; c++) outputs[0][c].set(y);
    return true;
  }
}

registerProcessor("leel-mic", Mic);
registerProcessor("leel-speaker", Speaker);
