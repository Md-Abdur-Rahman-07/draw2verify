/* Draw2Verify PCM capture worklet (Milestone 7, step 4). Downmixes the
 * microphone input to mono, resamples to 24 kHz with linear
 * interpolation, converts to 16-bit little-endian PCM and posts
 * 3840-byte (~80 ms) chunks to the page. No DOM here; nothing to escape. */
const OUT_RATE = 24000;
const CHUNK_SAMPLES = 1920;

class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this._tail = new Float32Array(0);
    this._phase = 0;
    this._out = new Int16Array(CHUNK_SAMPLES);
    this._count = 0;
    this._stopped = false;
    this.port.onmessage = (e) => {
      if (e.data === 'stop') this._stopped = true;
    };
  }

  process(inputs) {
    const channels = (inputs && inputs[0]) || [];
    if (channels.length && channels[0].length) {
      const len = channels[0].length;
      const mono = new Float32Array(len);
      for (let i = 0; i < len; i++) {
        let sum = 0;
        for (let c = 0; c < channels.length; c++) sum += channels[c][i] || 0;
        mono[i] = sum / channels.length;
      }
      const drop = Math.floor(this._phase);
      const joined = new Float32Array(this._tail.length - drop + len);
      joined.set(this._tail.subarray(drop), 0);
      joined.set(mono, this._tail.length - drop);
      this._tail = joined;
      this._phase -= drop;
      const step = sampleRate / OUT_RATE;
      while (true) {
        const i0 = Math.floor(this._phase);
        if (i0 + 1 >= this._tail.length) break;
        const frac = this._phase - i0;
        const s = this._tail[i0] * (1 - frac) + this._tail[i0 + 1] * frac;
        const clamped = Math.max(-1, Math.min(1, s));
        this._out[this._count++] =
          clamped < 0 ? clamped * 0x8000 : clamped * 0x7FFF;
        this._phase += step;
        if (this._count >= CHUNK_SAMPLES) {
          const chunk = this._out.buffer.slice(0);
          this.port.postMessage(chunk, [chunk]);
          this._count = 0;
        }
      }
    }
    return !this._stopped;
  }
}

registerProcessor('pcm-capture', PcmCapture);
