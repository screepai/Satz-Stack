// Listening practice audio. A puzzle fetched with listen on may carry `speech_audio`, a same-origin WAV made by the server
// (docs/api-contract.md): it is played with an Audio element for everyone, "Chậm" = playbackRate 0.75 with the pitch kept.
// When there is no `speech_audio`, or the file fails to load or play (error, 503), the browser's speechSynthesis reads the
// sentence instead. Everything degrades quietly: with neither, speak() resolves false and the caller keeps the normal
// (reading) mode. canSpeak() only looks at the browser voice.
import { loadListen, saveListen } from './storage.js';

export const speechSupported = typeof window !== 'undefined' && !!window.speechSynthesis && typeof SpeechSynthesisUtterance !== 'undefined';
export const NORMAL_RATE = 0.9;
export const SLOW_RATE = 0.6;
export const AUDIO_SLOW_RATE = 0.75;

let listenOn = loadListen();
export const isListening = () => listenOn;
export function setListening(on) {
  listenOn = !!on;
  saveListen(listenOn);
}

const isGerman = (v) => /^de([-_]|$)/i.test(v.lang || '');
function pickVoice() {
  const all = speechSynthesis.getVoices();
  const german = all.filter(isGerman);
  return german.find((v) => /^de[-_]DE$/i.test(v.lang)) || german[0] || null;
}

let voice = null;
/** Resolves with a German voice, or null. Voices load late in some browsers, so wait briefly for `voiceschanged`. */
export function germanVoice() {
  if (!speechSupported) return Promise.resolve(null);
  if (voice) return Promise.resolve(voice);
  voice = pickVoice();
  if (voice || speechSynthesis.getVoices().length) return Promise.resolve(voice);
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(timer);
      speechSynthesis.removeEventListener('voiceschanged', done);
      voice = pickVoice();
      resolve(voice);
    };
    const timer = setTimeout(done, 1500);
    speechSynthesis.addEventListener('voiceschanged', done);
  });
}

export const canSpeak = async () => Boolean(await germanVoice());

// ---- server audio ----
/** The URL when it is a same-origin address (the server only issues those), else null. */
export function audioUrl(url) {
  if (typeof url !== 'string' || !url || typeof Audio === 'undefined') return null;
  try {
    return new URL(url, location.href).origin === location.origin ? url : null;
  } catch {
    return null;
  }
}

const clips = new Map(); // url -> Audio, only the clips of the puzzle in play
let cancelClip = null;

/** Starts loading a clip (call when its puzzle opens, never earlier). Returns the Audio element, or null when the URL is not usable. */
export function preloadAudio(url) {
  const ok = audioUrl(url);
  if (!ok) return null;
  let a = clips.get(ok);
  if (!a) {
    a = new Audio();
    a.preload = 'auto';
    a.src = ok;
    clips.set(ok, a);
  }
  return a;
}

/** Drops a clip when its puzzle closes. */
export function releaseAudio(url) {
  const a = clips.get(url);
  if (!a) return;
  a.pause();
  a.removeAttribute('src');
  a.load();
  clips.delete(url);
}

/** 'done' | 'blocked' (autoplay not allowed yet: stay quiet) | 'failed' (load or playback error). */
function playClip(url, slow) {
  const a = preloadAudio(url);
  if (!a) return Promise.resolve('failed');
  stopSpeaking();
  a.playbackRate = slow ? AUDIO_SLOW_RATE : 1;
  a.preservesPitch = true;
  a.webkitPreservesPitch = true;
  a.mozPreservesPitch = true;
  try { a.currentTime = 0; } catch { /* not loaded yet: it starts at 0 anyway */ }
  return new Promise((resolve) => {
    const end = (r) => {
      a.removeEventListener('ended', onEnded);
      a.removeEventListener('error', onError);
      if (cancelClip === cancel) cancelClip = null;
      resolve(r);
    };
    const onEnded = () => end('done');
    const onError = () => end('failed');
    const cancel = () => { a.pause(); end('done'); }; // stopped on purpose (another play, closing): not a failure
    a.addEventListener('ended', onEnded);
    a.addEventListener('error', onError);
    cancelClip = cancel;
    a.play().catch((e) => end(e && e.name === 'NotAllowedError' ? 'blocked' : 'failed'));
  });
}

export function stopSpeaking() {
  const stop = cancelClip;
  cancelClip = null;
  if (stop) stop();
  if (speechSupported) speechSynthesis.cancel();
}

/**
 * Reads `text` aloud: the server clip `audio` first, the browser voice when there is none or it fails.
 * Resolves true when something played (or was stopped on purpose), false when there was nothing to speak with.
 */
export async function speak(text, { slow = false, audio = null } = {}) {
  if (audioUrl(audio)) {
    const r = await playClip(audio, slow);
    if (r !== 'failed') return true;
  }
  const v = await germanVoice();
  if (!v || !text) return false;
  speechSynthesis.cancel();
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(String(text));
    u.lang = 'de-DE';
    u.voice = v;
    u.rate = slow ? SLOW_RATE : NORMAL_RATE;
    u.onend = () => resolve(true);
    u.onerror = (e) => resolve(e?.error === 'canceled' || e?.error === 'interrupted'); // cancelled by the next play: not a failure
    speechSynthesis.speak(u);
  });
}
