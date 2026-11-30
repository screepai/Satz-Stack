// Browser text-to-speech for listening practice: reads a German sentence with speechSynthesis (no server audio).
// Everything degrades quietly: no speechSynthesis, or no German voice installed -> canSpeak() resolves false and the
// caller keeps the normal (reading) mode.
import { loadListen, saveListen } from './storage.js';

export const speechSupported = typeof window !== 'undefined' && !!window.speechSynthesis && typeof SpeechSynthesisUtterance !== 'undefined';
export const NORMAL_RATE = 0.9;
export const SLOW_RATE = 0.6;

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

export function stopSpeaking() {
  if (speechSupported) speechSynthesis.cancel();
}

/** Reads `text` aloud. Resolves true when it finished, false when there was nothing to speak with. */
export async function speak(text, { slow = false } = {}) {
  const v = await germanVoice();
  if (!v || !text) return false;
  speechSynthesis.cancel();
  return new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(String(text));
    u.lang = 'de-DE';
    u.voice = v;
    u.rate = slow ? SLOW_RATE : NORMAL_RATE;
    u.onend = () => resolve(true);
    u.onerror = () => resolve(false);
    speechSynthesis.speak(u);
  });
}
