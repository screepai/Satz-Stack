// Short recordings are held in memory, transcribed once, then discarded. Nothing sends the transcript as chat.
import { createMachine } from './state-machine.js';

export const MAX_RECORDING_MS = 15000;
export const MAX_AUDIO_BYTES = 256000;
export const recordingSupported = () => !!(globalThis.navigator?.mediaDevices?.getUserMedia && globalThis.MediaRecorder);

export const RECORDER_TRANSITIONS = Object.freeze({
  idle: ['permission'],
  permission: ['recording', 'idle'],
  recording: ['transcribing', 'idle'],
  transcribing: ['idle'],
});

export function createGermanRecorder({ transcribe, onTranscript, onState, onError, onLevel = null, autoStopSilenceMs = 0 }) {
  const fsm = createMachine({
    name: 'misaki-recorder',
    initial: 'idle',
    transitions: RECORDER_TRANSITIONS,
    onTransition: (next) => onState(next),
  });
  let stream = null;
  let recorder = null;
  let timer = null;
  let meterRaf = 0;
  let meterCtx = null;
  let request = null;
  const stopMeter = () => {
    if (meterRaf && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(meterRaf);
    meterRaf = 0;
    if (meterCtx) {
      try { void meterCtx.close(); } catch {}
      meterCtx = null;
    }
    onLevel?.(0);
  };
  const release = () => {
    clearTimeout(timer);
    timer = null;
    stopMeter();
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
  };
  function cancel() {
    fsm.bump();
    request?.abort();
    request = null;
    const active = recorder;
    recorder = null;
    try {
      if (active?.state === 'recording') active.stop();
    } catch {
      /* stopping an already-ended or stream-closed MediaRecorder can throw on Safari/Firefox */
    }
    release();
    fsm.tryTo('idle'); // no-op when already idle so callers' attention state is never clobbered
  }
  async function start() {
    if (!recordingSupported()) return onError('unsupported');
    if (!fsm.is('idle')) return;
    const mine = fsm.bump();
    fsm.to('permission');
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (fsm.stale(mine)) {
        acquired.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = acquired;
      const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
        .find((mime) => MediaRecorder.isTypeSupported(mime));
      if (!mimeType) throw new Error('unsupported');
      const current = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 32000 });
      recorder = current;
      const chunks = [];
      let size = 0;
      current.ondataavailable = ({ data }) => {
        if (fsm.stale(mine) || !data.size) return;
        size += data.size;
        if (size <= MAX_AUDIO_BYTES) chunks.push(data);
        else if (current.state === 'recording') current.stop();
      };
      current.onerror = () => {
        if (fsm.stale(mine)) return;
        cancel();
        onError('failed');
      };
      current.onstop = async () => {
        if (fsm.stale(mine)) return;
        release();
        recorder = null;
        if (!size || size > MAX_AUDIO_BYTES) {
          fsm.to('idle');
          return onError(size ? 'size' : 'empty');
        }
        fsm.to('transcribing');
        request = new AbortController();
        try {
          const bytes = new Uint8Array(await new Blob(chunks, { type: mimeType }).arrayBuffer());
          if (fsm.stale(mine)) return;
          let binary = '';
          for (let index = 0; index < bytes.length; index += 8000) {
            binary += String.fromCharCode(...bytes.subarray(index, index + 8000));
          }
          const result = await transcribe({ mime: mimeType.split(';')[0], audio: btoa(binary) }, request.signal);
          if (fsm.stale(mine)) return;
          if (typeof result?.transcript !== 'string' || !result.transcript.trim()) onError('empty');
          else onTranscript(result.transcript.trim().slice(0, 500), typeof result.pronunciation_tip === 'string' ? result.pronunciation_tip.trim().slice(0, 140) : '');
        } catch {
          if (!fsm.stale(mine)) onError('failed');
        } finally {
          if (!fsm.stale(mine)) { request = null; fsm.to('idle'); }
        }
      };
      current.start(1000);
      fsm.to('recording');
      timer = setTimeout(() => { if (current.state === 'recording') current.stop(); }, MAX_RECORDING_MS);
      // Optional live mic level meter + silence auto-stop (VAD) when AudioContext is available.
      const AudioCtx = globalThis.AudioContext || globalThis.webkitAudioContext;
      if ((onLevel || autoStopSilenceMs > 0) && AudioCtx && typeof requestAnimationFrame === 'function') {
        try {
          meterCtx = new AudioCtx();
          if (meterCtx.state === 'suspended') void meterCtx.resume().catch(() => {});
          const source = meterCtx.createMediaStreamSource(stream);
          const analyser = meterCtx.createAnalyser();
          analyser.fftSize = 512;
          source.connect(analyser);
          const buf = new Float32Array(analyser.fftSize);
          let heardSpeechAt = 0;
          let silentSince = 0;
          const tick = () => {
            if (fsm.stale(mine) || current.state !== 'recording') return;
            analyser.getFloatTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
            const rms = Math.sqrt(sum / buf.length);
            const norm = Math.min(1, rms * 6);
            onLevel?.(norm);
            const now = Date.now();
            if (rms > 0.025) {
              if (!heardSpeechAt) heardSpeechAt = now;
              silentSince = 0;
            } else if (autoStopSilenceMs > 0 && heardSpeechAt && (now - heardSpeechAt) >= 800) {
              if (!silentSince) silentSince = now;
              else if (now - silentSince >= autoStopSilenceMs) {
                current.stop();
                return;
              }
            }
            meterRaf = requestAnimationFrame(tick);
          };
          meterRaf = requestAnimationFrame(tick);
        } catch {
          stopMeter();
        }
      }
    } catch (error) {
      if (fsm.stale(mine)) return;
      release();
      fsm.tryTo('idle');
      const code = error.name === 'NotAllowedError' ? 'permission'
        : (error.name === 'NotFoundError' || error.name === 'NotReadableError') ? 'mic_unavailable'
        : error.message === 'unsupported' ? 'unsupported'
        : 'failed';
      onError(code);
    }
  }
  return {
    cancel,
    get phase() { return fsm.state; },
    toggle() {
      if (fsm.is('recording')) { if (recorder?.state === 'recording') recorder.stop(); }
      else if (!fsm.is('idle')) cancel();
      else void start();
    },
  };
}
