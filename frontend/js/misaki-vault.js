// Personal German Word Vault & Anki-style SM-2 Spaced-Repetition Deck.
// Device-local (localStorage) and cross-device synced via sync.js.
// Every tunable lives in the tables below; the functions only read them.
import { LIMITS as API_LIMITS } from './misaki-limits.js';

export const STORAGE_KEY = 'syntaxstack.misaki.vault.v1';
const VERSION = 1;

export const MINUTE_MS = 60 * 1000;
export const DAY_MS = 24 * 60 * MINUTE_MS;

export const LIMITS = Object.freeze({
  maxWords: 250,
  wordChars: 60,
  presentChars: 40,
  counter: 999,
  sessionSize: 40, // cards per Anki session and per due queue
  forecastDays: 7, // days shown in the deck's due forecast (today first)
  leechContext: API_LIMITS.leeches, // leech words sent to Misaki as chat context
  leechChars: API_LIMITS.leech_chars, // the server rejects the whole chat turn when a leech is longer
});
export const MAX_WORDS = LIMITS.maxWords;

// SM-2 scheduler settings (Anki defaults, tuned for A1–A2 learners).
export const SM2 = Object.freeze({
  startEase: 2.5,
  minEase: 1.3,
  maxEase: 3.0,
  maxIntervalDays: 180,
  relearnMs: 10 * MINUTE_MS,
  leechLapses: 3,
});
export const LEECH_LAPSES = SM2.leechLapses;

const roundTo = (n, places) => Math.round(n * 10 ** places) / 10 ** places;

// One row per Anki button: how it moves ease, whether it counts as a pass, and its interval rule.
// `next` gets the card with ease already updated and returns { intervalDays, reps, nextMs? }.
export const RATINGS = Object.freeze([
  {
    value: 1, id: 'again', easeDelta: -0.2, passes: false, lapse: true,
    next: () => ({ intervalDays: roundTo(SM2.relearnMs / DAY_MS, 3), reps: 0, nextMs: SM2.relearnMs }),
  },
  {
    value: 2, id: 'hard', easeDelta: -0.15, passes: true, firstDays: 1, growth: 1.2,
    next(card) {
      const intervalDays = card.reps === 0 ? this.firstDays : Math.max(this.firstDays, Math.round(card.intervalDays * this.growth));
      return { intervalDays, reps: Math.max(1, card.reps) };
    },
  },
  {
    value: 3, id: 'good', easeDelta: 0, passes: true, learningStepsDays: [1, 3], minGainDays: 1,
    next(card) {
      const step = this.learningStepsDays[card.reps];
      const intervalDays = step ?? Math.max(Math.round(card.intervalDays) + this.minGainDays, Math.round(card.intervalDays * card.ease));
      return { intervalDays, reps: card.reps + 1 };
    },
  },
  {
    value: 4, id: 'easy', easeDelta: 0.15, passes: true, firstDays: 4, firstReps: 2, minGainDays: 2, bonus: 1.3,
    next(card) {
      if (card.reps === 0) return { intervalDays: this.firstDays, reps: this.firstReps };
      const intervalDays = Math.max(Math.round(card.intervalDays) + this.minGainDays, Math.round(card.intervalDays * card.ease * this.bonus));
      return { intervalDays, reps: card.reps + 1 };
    },
  },
]);
const DEFAULT_RATING = 3;

export function ratingRow(rating) {
  const lo = RATINGS[0].value;
  const hi = RATINGS[RATINGS.length - 1].value;
  const value = clamp(Math.trunc(Number(rating) || DEFAULT_RATING), lo, hi);
  return RATINGS.find((row) => row.value === value);
}

export function ratingPasses(rating) {
  return ratingRow(rating).passes;
}

// Derived card state. Stored fields stay plain numbers; this is the only place that names the state.
export const CARD_STATES = Object.freeze(['new', 'learning', 'review', 'leech']);
// Due-queue order: stubborn words first, then anything already studied, then brand-new cards.
const QUEUE_RANK = Object.freeze({ leech: 0, learning: 1, review: 1, new: 2 });

export function cardState(entry) {
  if (isLeech(entry)) return 'leech';
  if (!((Number(entry?.lastReviewAt) || 0) > 0)) return 'new';
  return (Number(entry?.intervalDays) || 0) < 1 ? 'learning' : 'review';
}

const ALLOWED_KINDS = new Set([
  'noun', 'verb', 'adjective', 'preposition', 'contraction', 'conjunction', 'adverb', 'phrase', 'number',
]);

export const PERSONS = Object.freeze(['ich', 'du', 'er/sie/es', 'wir', 'ihr', 'sie/Sie']);

// Optional card fields, in stored order. `text` drops values longer than max, `clip` truncates them.
const CARD_FIELDS = Object.freeze([
  { key: 'article', type: 'text', max: 8 },
  { key: 'gender', type: 'text', max: 4 },
  { key: 'plural', type: 'text', max: 60 },
  { key: 'genitive', type: 'text', max: 60 },
  { key: 'dative_plural', type: 'text', max: 60 },
  { key: 'mass', type: 'flag' },
  { key: 'plural_only', type: 'flag' },
  { key: 'present', type: 'present' },
  { key: 'past_ich', type: 'text', max: 40 },
  { key: 'perfekt', type: 'text', max: 60 },
  { key: 'particle', type: 'text', max: 20 },
  { key: 'frames', type: 'list', max: 4 },
  { key: 'comparative', type: 'text', max: 40 },
  { key: 'superlative', type: 'text', max: 40 },
  { key: 'case', type: 'text', max: 16 },
  { key: 'expansion', type: 'text', max: 40 },
  { key: 'vi', type: 'clip', max: 120 },
  { key: 'en', type: 'clip', max: 120 },
]);

const FIELD_READERS = {
  text: (v, max) => (typeof v === 'string' && v.length <= max ? v : undefined),
  clip: (v, max) => (typeof v === 'string' ? v.slice(0, max) : undefined),
  flag: (v) => (v ? true : undefined),
  list: (v, max) => (Array.isArray(v) ? v.filter((f) => typeof f === 'string').slice(0, max) : undefined),
  present: (v) => cleanPresent(v) ?? undefined,
};

// Study progress per card, in stored order. `merge` says how two devices' copies combine.
const PROGRESS_FIELDS = Object.freeze([
  { key: 'reviews', read: counter, merge: 'max' },
  { key: 'correct', read: counter, merge: 'max' },
  { key: 'ease', read: (v) => (finite(v) ? roundTo(clamp(Number(v), SM2.minEase, SM2.maxEase), 2) : SM2.startEase), merge: 'newer' },
  { key: 'intervalDays', read: (v) => (finite(v) ? roundTo(clamp(Number(v), 0, SM2.maxIntervalDays), 3) : 0), merge: 'newer' },
  { key: 'reps', read: counter, merge: 'newer' },
  { key: 'lapses', read: counter, merge: 'max' },
  { key: 'dueAt', read: timestamp, merge: 'newer' },
  { key: 'lastReviewAt', read: timestamp, merge: 'max' },
]);
const MERGE_POLICIES = {
  max: (prev, entry, _newer, key) => Math.max(prev[key], entry[key]),
  newer: (_prev, _entry, newer, key) => newer[key],
};

// Folded like the server's lexicon ids (Python str.casefold for German: lower case, ß → ss), so a word saved
// from a chat Word Card and the same word saved from the Dictionary are one card, not two.
function foldWord(word) {
  return word.toLowerCase().replace(/ß/g, 'ss');
}

/** A stored key in its current form; older keys kept ß ("noun:straße"). */
export function canonicalKey(key) {
  const at = key.indexOf(':');
  return at < 0 ? key : `${key.slice(0, at)}:${foldWord(key.slice(at + 1))}`;
}

export function vaultKey(card) {
  if (typeof card?.id === 'string' && card.id.includes(':')) {
    const [k, ...rest] = card.id.split(':');
    const w = foldWord(rest.join(':').trim());
    if (ALLOWED_KINDS.has(k) && w) return `${k}:${w}`;
  }
  const kind = ALLOWED_KINDS.has(card?.kind) ? card.kind : 'word';
  const word = typeof card?.word === 'string' ? card.word.trim().slice(0, LIMITS.wordChars) : '';
  return word ? `${kind}:${foldWord(word)}` : '';
}

function clamp(n, lo, hi) {
  return Math.max(lo, Math.min(hi, n));
}

function finite(v) {
  return Number.isFinite(Number(v));
}

function counter(v) {
  return Math.max(0, Math.min(LIMITS.counter, Math.trunc(Number(v) || 0)));
}

function timestamp(v) {
  return finite(v) && Number(v) >= 0 ? Math.trunc(Number(v)) : 0;
}

function cleanPresent(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const out = {};
  for (const k of PERSONS) {
    if (typeof raw[k] === 'string' && raw[k].trim()) out[k] = raw[k].trim().slice(0, LIMITS.presentChars);
  }
  return Object.keys(out).length ? out : null;
}

function cleanEntry(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const word = typeof raw.word === 'string' ? raw.word.trim().slice(0, LIMITS.wordChars) : '';
  const kind = ALLOWED_KINDS.has(raw.kind) ? raw.kind : null;
  if (!word || !kind) return null;
  const entry = { kind, word };
  for (const { key, type, max } of CARD_FIELDS) {
    const value = FIELD_READERS[type](raw[key], max);
    if (value !== undefined) entry[key] = value;
  }
  entry.savedAt = finite(raw.savedAt) ? Number(raw.savedAt) : Date.now();
  for (const { key, read } of PROGRESS_FIELDS) entry[key] = read(raw[key]);
  return entry;
}

function recency(entry) {
  return Math.max(entry.lastReviewAt || 0, entry.savedAt || 0);
}

function newestFirst(items) {
  return Object.entries(items).sort((a, b) => recency(b[1]) - recency(a[1]));
}

export function loadVault() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (raw && raw.v === VERSION && raw.items && typeof raw.items === 'object') {
      const items = {};
      for (const [k, v] of Object.entries(raw.items)) {
        const cleaned = cleanEntry(v);
        if (!cleaned) continue;
        const key = canonicalKey(k); // two old keys can fold into one card: combine their progress
        items[key] = items[key] ? combine(items[key], cleaned) : cleaned;
      }
      return { v: VERSION, items };
    }
  } catch { /* storage unavailable or corrupt */ }
  return { v: VERSION, items: {} };
}

/** Fired on window whenever the stored deck changes (a save, a grade, a removal, or a sync merge). */
export const VAULT_EVENT = 'vault:changed';

export function announceChange() {
  globalThis.dispatchEvent?.(new Event(VAULT_EVENT));
}

function persist(state) {
  if (Object.keys(state.items).length > LIMITS.maxWords) {
    state = { v: VERSION, items: Object.fromEntries(newestFirst(state.items).slice(0, LIMITS.maxWords)) };
  }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    return false;
  }
  announceChange();
  return true;
}

export function hasWord(card) {
  const key = vaultKey(card);
  return Boolean(key && loadVault().items[key]);
}

export function saveWord(card, now = Date.now()) {
  const key = vaultKey(card);
  const entry = cleanEntry({ ...card, savedAt: now });
  if (!key || !entry) return false;
  const state = loadVault();
  const prev = state.items[key];
  if (prev) {
    // Re-saving refreshes the card's content but never resets its study progress.
    entry.savedAt = prev.savedAt || now;
    for (const { key: field } of PROGRESS_FIELDS) entry[field] = prev[field];
  }
  state.items[key] = entry;
  return persist(state);
}

export function removeWord(keyOrCard) {
  const key = typeof keyOrCard === 'string' ? keyOrCard : vaultKey(keyOrCard);
  if (!key) return false;
  const state = loadVault();
  if (!state.items[key]) return false;
  delete state.items[key];
  return persist(state);
}

/**
 * Compute next Anki SM-2 scheduling state for a rating from RATINGS (1 Again … 4 Easy).
 * Pure function so UI interval previews and grading always match identically.
 */
export function scheduleSM2(entry, rating, now = Date.now()) {
  const row = ratingRow(rating);
  let ease = finite(entry?.ease) ? Number(entry.ease) : SM2.startEase;
  if (row.easeDelta < 0) ease = Math.max(SM2.minEase, ease + row.easeDelta);
  else if (row.easeDelta > 0) ease = Math.min(SM2.maxEase, ease + row.easeDelta);
  const card = {
    ease,
    intervalDays: finite(entry?.intervalDays) ? Number(entry.intervalDays) : 0,
    reps: Math.max(0, Math.trunc(Number(entry?.reps) || 0)),
  };
  const lapses = Math.max(0, Math.trunc(Number(entry?.lapses) || 0));
  const step = row.next(card);
  let { intervalDays } = step;
  let nextMs = step.nextMs ?? intervalDays * DAY_MS;
  if (intervalDays > SM2.maxIntervalDays) {
    intervalDays = SM2.maxIntervalDays;
    nextMs = intervalDays * DAY_MS;
  }
  return {
    ease: roundTo(ease, 2),
    intervalDays,
    reps: step.reps,
    lapses: row.lapse ? Math.min(LIMITS.counter, lapses + 1) : lapses,
    dueAt: now + nextMs,
    lastReviewAt: now,
  };
}

// Short interval labels per UI language; anything unknown falls back to Vietnamese.
const INTERVAL_UNITS = {
  en: { minute: 'm', hour: 'h', day: 'd', month: 'mo' },
  vi: { minute: 'p', hour: 'h', day: 'n', month: 'th' },
};
const DAYS_PER_MONTH = 30;

export function formatInterval(days, lang = 'vi') {
  const unit = INTERVAL_UNITS[lang] || INTERVAL_UNITS.vi;
  const minutes = Math.round(days * 24 * 60);
  if (minutes < 60) return `${Math.max(1, minutes)}${unit.minute}`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}${unit.hour}`;
  const rounded = Math.max(1, Math.round(days));
  if (rounded >= DAYS_PER_MONTH) return `${roundTo(rounded / DAYS_PER_MONTH, 1)}${unit.month}`;
  return `${rounded}${unit.day}`;
}

export function previewIntervals(entry, lang = 'vi', now = Date.now()) {
  return Object.fromEntries(RATINGS.map(({ value }) => [value, formatInterval(scheduleSM2(entry, value, now).intervalDays, lang)]));
}

export function gradeWord(key, rating, now = Date.now()) {
  const state = loadVault();
  const entry = state.items[key];
  if (!entry) return null;
  const updated = {
    ...entry,
    ...scheduleSM2(entry, rating, now),
    reviews: Math.min(LIMITS.counter, (entry.reviews || 0) + 1),
    correct: Math.min(LIMITS.counter, (entry.correct || 0) + (ratingPasses(rating) ? 1 : 0)),
  };
  state.items[key] = updated;
  return persist(state) ? { key, ...updated, state: cardState(updated) } : null;
}

/** Backward-compatible 2-button helper used by quick inline widgets. */
export function recordVaultDrill(key, passed, now = Date.now()) {
  return Boolean(gradeWord(key, passed ? DEFAULT_RATING : RATINGS[0].value, now));
}

export function isLeech(entry) {
  return (Number(entry?.lapses) || 0) >= SM2.leechLapses;
}

export function isDue(entry, now = Date.now()) {
  return (Number(entry?.dueAt) || 0) <= now;
}

export function listVault() {
  const { items } = loadVault();
  return Object.entries(items)
    .map(([key, item]) => ({ key, ...item, state: cardState(item) }))
    .sort((a, b) => (a.dueAt - b.dueAt) || (b.lapses - a.lapses) || (b.savedAt - a.savedAt));
}

export function dueWords(now = Date.now(), { limit = LIMITS.sessionSize } = {}) {
  return listVault()
    .filter((item) => isDue(item, now))
    .sort((a, b) => QUEUE_RANK[a.state] - QUEUE_RANK[b.state] || a.dueAt - b.dueAt || b.savedAt - a.savedAt)
    .slice(0, limit);
}

export function dueCount(now = Date.now()) {
  return listVault().filter((item) => isDue(item, now)).length;
}

/** Local midnight `offset` days from `now`, in ms (DST-safe: steps by calendar day, not by 24 h). */
function dayStart(now, offset) {
  const d = new Date(now);
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() + offset);
  return d.getTime();
}

/**
 * Everything the deck overview shows, in one pass:
 * - byState: cards per CARD_STATES entry
 * - due: due now, split into brand-new cards and reviews (learning, review and leech cards)
 * - forecast: cards falling due on each of the next `days` local days; overdue cards count today
 * - nextDueAt: when the soonest not-yet-due card comes due (null when none)
 */
export function deckOverview(now = Date.now(), days = LIMITS.forecastDays) {
  const items = listVault();
  const byState = Object.fromEntries(CARD_STATES.map((s) => [s, 0]));
  const due = { new: 0, review: 0 };
  const starts = Array.from({ length: days + 1 }, (_, i) => dayStart(now, i));
  const forecast = starts.slice(0, days).map((start) => ({ start, count: 0 }));
  let nextDueAt = null;
  for (const item of items) {
    byState[item.state]++;
    if (isDue(item, now)) due[item.state === 'new' ? 'new' : 'review']++;
    else if (nextDueAt === null || item.dueAt < nextDueAt) nextDueAt = item.dueAt;
    const day = item.dueAt < starts[1] ? 0 : starts.findIndex((s, i) => i < days && item.dueAt >= s && item.dueAt < starts[i + 1]);
    if (day >= 0) forecast[day].count++;
  }
  return { total: items.length, byState, due, dueTotal: due.new + due.review, forecast, nextDueAt };
}

export function displayWord(item) {
  return item.kind === 'noun' && item.article ? `${item.article} ${item.word}` : item.word;
}

/** Stubborn leech words to feed back into Misaki's context. */
export function leechWords(limit = LIMITS.leechContext) {
  return listVault()
    .filter((item) => item.state === 'leech')
    .sort((a, b) => b.lapses - a.lapses || b.lastReviewAt - a.lastReviewAt)
    .slice(0, limit)
    .map((item) => displayWord(item).slice(0, LIMITS.leechChars));
}

// Gloss language preference per UI language.
const GLOSS_ORDER = { en: ['en', 'vi'], vi: ['vi', 'en'] };

export function glossOf(item, lang = 'vi') {
  for (const key of GLOSS_ORDER[lang] || GLOSS_ORDER.vi) if (item[key]) return item[key];
  return '';
}

const ANKI_TAG = 'satz-stack';
const withGloss = (item, gloss) => `${item.word}${gloss ? ` (${gloss})` : ''}`;
const joinParts = (parts) => parts.filter(Boolean).join(' · ');

// Front/back of the exported Anki note, per word kind. Kinds not listed use the plain face.
const ANKI_FACES = {
  noun: (item, gloss) => ({
    front: gloss || item.word,
    back: joinParts([displayWord(item), item.plural && `Pl. die ${item.plural}`, item.genitive && `Gen. ${item.genitive}`]),
  }),
  verb: (item, gloss) => ({
    front: withGloss(item, gloss),
    back: joinParts([
      item.present?.['er/sie/es'] && `er/sie ${item.present['er/sie/es']}`,
      item.perfekt && `Perfekt: ${item.perfekt}`,
      item.frames?.length && item.frames.join(', '),
    ]) || gloss,
  }),
  adjective: (item, gloss) => ({
    front: withGloss(item, gloss),
    back: item.comparative && item.superlative ? `${item.comparative} · am ${item.superlative}en` : gloss,
  }),
  preposition: (item, gloss) => ({
    front: withGloss(item, gloss),
    back: item.case ? `${item.case.toUpperCase()}${gloss ? ` · ${gloss}` : ''}` : gloss,
  }),
};
const plainFace = (item, gloss) => ({ front: item.word, back: gloss });

/** Export personal deck as UTF-8 TSV for Anki Desktop (Front \t Back \t Tags). */
export function exportAnkiTsv(lang = 'vi') {
  const esc = (s) => String(s || '').replace(/[\t\r\n]+/g, ' ').trim();
  return listVault().map((item) => {
    const { front, back } = (ANKI_FACES[item.kind] || plainFace)(item, glossOf(item, lang));
    const tags = [ANKI_TAG, item.kind, ...(item.state === 'leech' ? ['leech'] : [])].join(' ');
    return `${esc(front)}\t${esc(back)}\t${esc(tags)}`;
  }).join('\n');
}

export function forgetVault() {
  try {
    localStorage.removeItem(STORAGE_KEY);
    announceChange();
    return true;
  } catch {
    return false;
  }
}

/** Two copies of one card (two devices, or two old keys): newest content, progress per PROGRESS_FIELDS. */
function combine(prev, entry) {
  const newer = entry.lastReviewAt >= prev.lastReviewAt ? entry : prev;
  const merged = { ...entry, savedAt: Math.max(prev.savedAt, entry.savedAt) };
  for (const { key, merge } of PROGRESS_FIELDS) merged[key] = MERGE_POLICIES[merge](prev, entry, newer, key);
  return merged;
}

export function mergeVault(local, remote) {
  const items = {};
  for (const src of [remote, local]) {
    if (!src || typeof src !== 'object' || !src.items || typeof src.items !== 'object') continue;
    for (const [rawKey, raw] of Object.entries(src.items)) {
      const k = canonicalKey(rawKey);
      if (k === '__proto__' || k === 'constructor' || k === 'prototype') continue;
      const entry = cleanEntry(raw);
      if (!entry) continue;
      items[k] = items[k] ? combine(items[k], entry) : entry;
    }
  }
  return { v: VERSION, items: Object.fromEntries(newestFirst(items).slice(0, LIMITS.maxWords)) };
}
