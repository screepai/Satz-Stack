// AudioWorklet for Misaki Live: collects mono mic frames off the main thread and posts them in fixed-size batches.
// The main thread downsamples each batch to 16 kHz PCM and sends it over the Live WebSocket.
class MisakiLiveCapture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.size = Math.max(128, options?.processorOptions?.batchFrames || 4096);
    this.batch = new Float32Array(this.size);
    this.filled = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (channel) {
      for (let i = 0; i < channel.length; i++) {
        this.batch[this.filled++] = channel[i];
        if (this.filled === this.size) {
          this.port.postMessage(this.batch, [this.batch.buffer]);
          this.batch = new Float32Array(this.size);
          this.filled = 0;
        }
      }
    }
    return true;
  }
}

registerProcessor('misaki-live-capture', MisakiLiveCapture);
