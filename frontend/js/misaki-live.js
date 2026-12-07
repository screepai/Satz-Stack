// Real-time bidirectional voice client for Misaki (/api/misaki/live/ws -> Gemini 3.8 Live).
// Streams 16 kHz mono 16-bit PCM from the mic and plays 24 kHz mono 16-bit PCM with Live2D lip-sync and barge-in.
import { lang } from './i18n.js';
import { getDeviceId } from './identity-store.js';
import { prepareAudio } from './sound.js';
import { createVisemeSampler } from './misaki-visemes.js';

const AudioCtx = globalThis.AudioContext || globalThis.webkitAudioContext;
export const liveSupported = Boolean(AudioCtx && globalThis.AudioWorkletNode && globalThis.WebSocket && navigator.mediaDevices?.getUserMedia);

export const AUDIO = Object.freeze({
  captureRate: 16000, // what the server forwards to Gemini Live
  playbackRate: 24000, // what Gemini Live sends back
  batchFrames: 4096, // mic frames per message (~85 ms at 48 kHz)
  fallbackInputRate: 48000,
  playbackLeadSec: 0.02, // small gap before the first chunk so playback never starts mid-buffer
  mic: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
});
const WS_PATH = '/api/misaki/live/ws';
// addModule bypasses the import map, so carry this module's ?v=<build> stamp over to the worklet by hand.
const WORKLET_URL = new URL(`./misaki-live-capture.worklet.js${new URL(import.meta.url).search}`, import.meta.url);
const WORKLET_NAME = 'misaki-live-capture';

// The session's phases and which moves are legal. Every change goes through setPhase, which emits onState.
export const PHASES = Object.freeze(['idle', 'connecting', 'live', 'closing']);
const TRANSITIONS = Object.freeze({
  idle: ['connecting'],
  connecting: ['live', 'closing'],
  live: ['closing'],
  closing: ['idle'],
});

function downsampleToInt16(float32, inputRate) {
  if (!float32?.length) return new Int16Array(0);
  const ratio = inputRate / AUDIO.captureRate;
  const outLen = Math.max(1, Math.floor(float32.length / ratio));
  const pcm = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(float32.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) { sum += float32[j]; count++; }
    const sample = count ? sum / count : float32[start] || 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    pcm[i] = clamped < 0 ? Math.round(clamped * 32768) : Math.round(clamped * 32767);
  }
  return pcm;
}

function bytesToBase64(bytes) {
  let bin = '';
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) {
    bin += String.fromCharCode(...bytes.subarray(i, i + step));
  }
  return btoa(bin);
}

function base64ToFloat32Pcm(b64) {
  const bin = atob(b64);
  const len = Math.floor(bin.length / 2);
  const out = new Float32Array(len);
  for (let i = 0; i < len; i++) {
    const lo = bin.charCodeAt(i * 2);
    const hi = bin.charCodeAt(i * 2 + 1);
    const val = (hi << 8) | lo;
    out[i] = (val >= 0x8000 ? val - 0x10000 : val) / 32768;
  }
  return out;
}

export function createLiveClient({
  onState = () => {},
  onTranscript = () => {},
  onTurnDone = () => {},
  onSafety = () => {},
  onError = () => {},
  setSampler = () => {},
} = {}) {
  let phase = 'idle';
  let ws = null;
  let stream = null;
  let captureCtx = null;
  let captureNode = null;
  let micSource = null;
  let playCtx = null;
  let ownsPlayCtx = false; // true only for a fallback context made here; the shared sound.js context is never closed
  let workletReady = null; // addModule() promise, started inside the click
  let analyser = null;
  const sources = new Set();
  let nextAt = 0;
  let generation = 0; // bumps on every start/stop so a stale async result never revives an old session

  function setPhase(next) {
    if (!TRANSITIONS[phase].includes(next)) return false;
    phase = next;
    onState(next);
    return true;
  }
  const isOpen = () => phase === 'connecting' || phase === 'live';

  function flushPlayback() {
    for (const src of sources) {
      src.onended = null;
      try { src.stop(); } catch {}
      try { src.disconnect(); } catch {}
    }
    sources.clear();
    nextAt = 0;
  }

  function enqueuePcm(b64) {
    if (phase !== 'live') return;
    if (!playCtx) {
      playCtx = prepareAudio();
      if (!playCtx) {
        playCtx = new AudioCtx();
        ownsPlayCtx = true;
      }
      analyser = playCtx.createAnalyser();
      analyser.connect(playCtx.destination);
      setSampler(createVisemeSampler(analyser, playCtx.sampleRate));
    }
    if (playCtx.state !== 'running') void playCtx.resume().catch(() => {});
    const samples = base64ToFloat32Pcm(b64);
    if (!samples.length) return;
    const buffer = playCtx.createBuffer(1, samples.length, AUDIO.playbackRate);
    buffer.copyToChannel(samples, 0);
    const src = playCtx.createBufferSource();
    src.buffer = buffer;
    src.connect(analyser);
    const now = playCtx.currentTime;
    const at = nextAt > now ? nextAt : now + AUDIO.playbackLeadSec;
    nextAt = at + buffer.duration;
    src.onended = () => {
      sources.delete(src);
      try { src.disconnect(); } catch {}
    };
    sources.add(src);
    src.start(at);
  }

  function releaseCapture() {
    if (captureNode) {
      captureNode.port.onmessage = null;
      try { captureNode.disconnect(); } catch {}
      captureNode = null;
    }
    if (micSource) {
      try { micSource.disconnect(); } catch {}
      micSource = null;
    }
    if (captureCtx) {
      try { void captureCtx.close(); } catch {}
      captureCtx = null;
    }
    workletReady = null;
    if (stream) {
      for (const track of stream.getTracks()) track.stop();
      stream = null;
    }
  }

  function stop() {
    if (!isOpen()) return;
    generation++;
    setPhase('closing');
    flushPlayback();
    setSampler(null);
    releaseCapture();
    if (analyser) {
      try { analyser.disconnect(); } catch {}
      analyser = null;
    }
    if (playCtx && ownsPlayCtx) {
      try { void playCtx.close(); } catch {}
    }
    playCtx = null;
    ownsPlayCtx = false;
    if (ws) {
      const sock = ws;
      ws = null;
      try {
        if (sock.readyState === WebSocket.OPEN) sock.send(JSON.stringify({ type: 'stop' }));
        sock.close();
      } catch {}
    }
    setPhase('idle');
  }

  /** End the session, then report why: stopping first means the idle notice never paints over the error. */
  function fail(code) {
    stop();
    onError(code);
  }

  // What each server message does. Unknown types are ignored.
  const MESSAGE_HANDLERS = {
    ready(_msg, sock) {
      if (setPhase('live')) void beginMicStreaming(sock, generation);
    },
    audio(msg) { if (msg.data) enqueuePcm(msg.data); },
    interrupted() { flushPlayback(); },
    user_transcript(msg) { onTranscript('user', msg.text || ''); },
    ai_transcript(msg) { onTranscript('misaki', msg.text || ''); },
    turn_done(msg) { onTurnDone(msg); },
    safety(msg) { onSafety(msg.reply); stop(); },
    timeout() { fail('timeout'); },
    error(msg) { fail(msg.code || 'failed'); },
  };

  async function start({ scenario = '' } = {}) {
    if (phase !== 'idle') return;
    if (!liveSupported) {
      onError('unsupported');
      return;
    }
    const mine = ++generation;
    setPhase('connecting');
    try {
      // Create and resume the capture context now, inside the click: iOS Safari keeps a context made
      // after the getUserMedia / WebSocket awaits suspended, and the worklet would then never deliver audio.
      captureCtx = new AudioCtx();
      void captureCtx.resume?.().catch(() => {});
      workletReady = captureCtx.audioWorklet.addModule(WORKLET_URL);
      workletReady.catch(() => {}); // reported when streaming starts
      const mic = await navigator.mediaDevices.getUserMedia({ audio: AUDIO.mic });
      if (mine !== generation) { // stopped (or restarted) while the permission prompt was open
        for (const track of mic.getTracks()) track.stop();
        return;
      }
      stream = mic;
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const qs = new URLSearchParams({ lang: lang(), device_id: getDeviceId() });
      if (scenario) qs.set('scenario', scenario);
      const sock = new WebSocket(`${proto}//${location.host}${WS_PATH}?${qs.toString()}`);
      ws = sock;
      sock.onmessage = (event) => {
        if (!isOpen() || ws !== sock) return;
        let msg;
        try { msg = JSON.parse(event.data); } catch { return; }
        MESSAGE_HANDLERS[msg?.type]?.(msg, sock);
      };
      sock.onerror = () => {
        if (ws === sock && isOpen()) fail('failed');
      };
      sock.onclose = () => {
        if (ws === sock && isOpen()) stop();
      };
    } catch (err) {
      if (mine !== generation) return; // a newer session owns the state now
      fail(err?.name === 'NotAllowedError' ? 'permission' : 'mic_unavailable');
    }
  }

  async function beginMicStreaming(sock, mine) {
    const ctx = captureCtx;
    if (phase !== 'live' || !stream || !ctx || !workletReady) return;
    try {
      await workletReady;
    } catch {
      if (mine !== generation) return;
      fail('mic_unavailable');
      return;
    }
    if (ctx.state !== 'running') await ctx.resume().catch(() => {});
    if (mine !== generation || captureCtx !== ctx) return; // stopped while the worklet loaded
    const inputRate = ctx.sampleRate || AUDIO.fallbackInputRate;
    micSource = ctx.createMediaStreamSource(stream);
    captureNode = new AudioWorkletNode(ctx, WORKLET_NAME, {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 1,
      processorOptions: { batchFrames: AUDIO.batchFrames },
    });
    captureNode.port.onmessage = (event) => {
      if (phase !== 'live' || sock.readyState !== WebSocket.OPEN) return;
      const pcm = downsampleToInt16(event.data, inputRate);
      if (!pcm.length) return;
      const bytes = new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength);
      sock.send(JSON.stringify({ type: 'audio', data: bytesToBase64(bytes) }));
    };
    // The graph must reach the destination to be pulled; a muted gain keeps the mic out of the speakers.
    const silent = ctx.createGain();
    silent.gain.value = 0;
    micSource.connect(captureNode);
    captureNode.connect(silent);
    silent.connect(ctx.destination);
  }

  return {
    start,
    stop,
    phase: () => phase,
    isActive: () => phase !== 'idle',
  };
}
