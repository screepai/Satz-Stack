import { misakiVoice } from './api.js';
import { readVoiceStream } from './misaki-pcm.js';
import { createVisemeSampler } from './misaki-visemes.js';
import { isMuted, prepareAudio } from './sound.js';

const Audio = globalThis.AudioContext || globalThis.webkitAudioContext;
export const voiceSupported = Boolean(Audio);

const playbackKey = (voice) => voice.ticket;

const MAX_CACHED_CLIPS = 16;
const activePlayers = new Set();

/** Stop every active voice player (chat TTS and sentence/word card TTS) across the app. */
export function stopAllVoice(except = null) {
  for (const stopper of activePlayers) {
    if (stopper !== except) stopper();
  }
}

export function createVoicePlayer(setSampler) {
  let playing;
  const clipCache = new Map(); // LRU of recently played replies for instant 0 ms replay in this tab

  function stop() {
    if (!playing) return;
    const { abort, sources, analyser, onState } = playing;
    playing = null;
    abort.abort();
    for (const source of sources) {
      source.onended = null;
      try { source.stop(); } catch { /* already ended on Safari/WebKit */ }
      try { source.disconnect(); } catch {}
    }
    try { analyser.disconnect(); } catch {}
    setSampler(null);
    onState(false);
  }
  activePlayers.add(stop);

  async function play(voice, onState, onStart, onClip) {
    if (isMuted() || !voiceSupported) return;
    stopAllVoice();
    const context = prepareAudio();
    if (!context) return;
    const analyser = context.createAnalyser();
    analyser.connect(context.destination);
    const key = playbackKey(voice);
    const current = { key, onState, analyser, abort: new AbortController(), sources: new Set() };
    playing = current;
    onState(true);
    const timeline = [];
    let next = 0;
    let duration = 0;
    let finished = false;

    function elapsed() {
      const now = context.currentTime;
      for (let i = timeline.length - 1; i >= 0; i--) {
        const block = timeline[i];
        if (block.at <= now) return block.offset + Math.min(now - block.at, block.duration);
      }
      return 0;
    }

    function enqueue(buffer, streamed) {
      if (playing !== current) return;
      const source = context.createBufferSource();
      source.buffer = buffer;
      const first = timeline.length === 0;
      const now = context.currentTime;
      const underrun = !first && next < now;
      const at = next >= now && !first ? next : now + (first ? 0.015 : 0.08);
      if (underrun && typeof context.createGain === 'function') {
        // Short 4 ms fade-in avoids audible clicks after a network jitter underrun.
        const gain = context.createGain();
        gain.gain.setValueAtTime(0, at);
        gain.gain.linearRampToValueAtTime(1, at + 0.004);
        source.connect(gain);
        gain.connect(analyser);
      } else {
        source.connect(analyser);
      }
      next = at + buffer.duration;
      timeline.push({ at, offset: duration, duration: buffer.duration });
      duration += buffer.duration;
      source.onended = () => {
        current.sources.delete(source);
        try { source.disconnect(); } catch {}
        if (playing === current && finished && !current.sources.size) stop();
      };
      source.start(at);
      current.sources.add(source);
      if (first) {
        setSampler(createVisemeSampler(analyser, context.sampleRate));
        onStart(streamed ? null : buffer, elapsed);
      }
    }

    try {
      if (context.state !== 'running') await context.resume();
      if (playing !== current) return;
      if (clipCache.has(key)) {
        const cached = clipCache.get(key);
        clipCache.delete(key);
        clipCache.set(key, cached);
        enqueue(cached, false);
      } else {
        const response = await misakiVoice(voice.ticket, current.abort.signal);
        if (playing !== current) return;
        const streamed = response.headers.get('content-type')?.startsWith('application/octet-stream');
        const buffer = streamed
          ? await readVoiceStream(response, context, (part) => enqueue(part, true), () => next <= context.currentTime)
          : await context.decodeAudioData(await response.arrayBuffer());
        if (playing !== current) return;
        clipCache.set(key, buffer);
        while (clipCache.size > MAX_CACHED_CLIPS) clipCache.delete(clipCache.keys().next().value);
        if (streamed) onClip(buffer);
        else enqueue(buffer, false);
      }
      finished = true;
      if (!current.sources.size) stop();
    } catch (error) {
      if (playing !== current) return;
      stop();
      throw error;
    }
  }

  async function toggle(voice, onState, onStart, onClip) {
    if (playing?.key === playbackKey(voice)) stop();
    else await play(voice, onState, onStart, onClip);
  }

  return { play, toggle, stop };
}
