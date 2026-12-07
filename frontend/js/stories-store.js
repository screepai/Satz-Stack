// Per-story Hören & Lesen completion progress (localStorage + cross-device synced via sync.js).
export const STORAGE_KEY = 'syntaxstack.stories.v1';
const VERSION = 1;
const SAFE_ID = /^[a-z0-9_]{3,40}$/;
const MAX_STORIES = 60;

// Canonical A1 -> A2 progression used by the Daily Guided Path even before /api/stories is fetched.
export const STORY_ORDER = Object.freeze([
  { id: 'a1_baeckerei', level: 'A1', titleDe: 'Morgens beim Bäcker' },
  { id: 'a1_bahnhof', level: 'A1', titleDe: 'Der Zug nach München' },
  { id: 'a1_wohnung', level: 'A1', titleDe: 'Unsere neue Wohnung' },
  { id: 'a1_wochenende', level: 'A1', titleDe: 'Am Wochenende im Park' },
  { id: 'a1_arzt', level: 'A1', titleDe: 'Beim Arzt' },
  { id: 'a2_umzug', level: 'A2', titleDe: 'Ein Umzug mit Freunden' },
  { id: 'a2_urlaub', level: 'A2', titleDe: 'Eine Reise ans Meer' },
  { id: 'a2_bewerbung', level: 'A2', titleDe: 'Das erste Praktikum' },
  { id: 'a2_restaurant', level: 'A2', titleDe: 'Abendessen in Berlin' },
  { id: 'a2_nachbar', level: 'A2', titleDe: 'Der nette Nachbar' },
]);

const num = (v, max = 999) => (Number.isFinite(Number(v)) ? Math.max(0, Math.min(max, Math.trunc(Number(v)))) : 0);

function cleanItem(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const total = Math.max(1, num(raw.total, 20));
  const bestScore = Math.min(total, num(raw.bestScore, 20));
  const completions = num(raw.completions, 999);
  const lastAt = Number.isFinite(Number(raw.lastAt)) && Number(raw.lastAt) >= 0 ? Math.trunc(Number(raw.lastAt)) : 0;
  return { bestScore, total, passed: Boolean(raw.passed || bestScore * 2 >= total), completions, lastAt };
}

export function loadStoryProgress() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (raw && raw.v === VERSION && raw.items && typeof raw.items === 'object') {
      const items = {};
      for (const [k, v] of Object.entries(raw.items)) {
        if (!SAFE_ID.test(k)) continue;
        const cleaned = cleanItem(v);
        if (cleaned) items[k] = cleaned;
      }
      return { v: VERSION, items };
    }
  } catch { /* storage unavailable or corrupt */ }
  return { v: VERSION, items: {} };
}

function persist(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

export function recordStoryResult(storyId, { score = 0, total = 3, passed = false, now = Date.now() } = {}) {
  if (typeof storyId !== 'string' || !SAFE_ID.test(storyId)) return false;
  const state = loadStoryProgress();
  const prev = state.items[storyId];
  const safeTotal = Math.max(1, num(total, 20));
  const safeScore = Math.min(safeTotal, num(score, 20));
  const ok = Boolean(passed || safeScore * 2 >= safeTotal);
  state.items[storyId] = {
    bestScore: Math.max(prev?.bestScore || 0, safeScore),
    total: safeTotal,
    passed: Boolean(prev?.passed || ok),
    completions: Math.min(999, (prev?.completions || 0) + 1),
    lastAt: Math.trunc(Number(now) || Date.now()),
  };
  return persist(state);
}

/** Pick the next best graded story for the learner (A1 first, moving to A2 once ready). */
export function pickRecommendedStory({ rowsCompletedCount = 0, progress = loadStoryProgress(), catalog = STORY_ORDER } = {}) {
  const list = Array.isArray(catalog) && catalog.length ? catalog : STORY_ORDER;
  const items = progress?.items || {};
  const a1 = list.filter((s) => s.level === 'A1');
  const a2 = list.filter((s) => s.level === 'A2');
  const preferA2 = rowsCompletedCount >= 6 || a1.every((s) => items[s.id]?.passed);
  const ordered = preferA2 ? [...a2, ...a1] : [...a1, ...a2];
  const unpassed = ordered.find((s) => !items[s.id]?.passed);
  if (unpassed) return unpassed;
  // All stories passed: revisit the least-recently practiced or lowest-scoring one.
  return [...ordered].sort((a, b) => {
    const pa = items[a.id] || {};
    const pb = items[b.id] || {};
    return ((pa.bestScore || 0) / (pa.total || 1)) - ((pb.bestScore || 0) / (pb.total || 1))
      || (pa.lastAt || 0) - (pb.lastAt || 0);
  })[0];
}

export function mergeStoryProgress(local, remote) {
  const items = {};
  for (const src of [remote, local]) {
    if (!src || typeof src !== 'object' || !src.items || typeof src.items !== 'object') continue;
    for (const [k, raw] of Object.entries(src.items)) {
      if (!SAFE_ID.test(k) || k === '__proto__' || k === 'constructor' || k === 'prototype') continue;
      const entry = cleanItem(raw);
      if (!entry) continue;
      const prev = items[k];
      if (!prev) {
        items[k] = entry;
      } else {
        const total = Math.max(prev.total, entry.total);
        items[k] = {
          bestScore: Math.min(total, Math.max(prev.bestScore, entry.bestScore)),
          total,
          passed: Boolean(prev.passed || entry.passed),
          completions: Math.max(prev.completions, entry.completions),
          lastAt: Math.max(prev.lastAt, entry.lastAt),
        };
      }
    }
  }
  const trimmed = Object.fromEntries(
    Object.entries(items)
      .sort((a, b) => (b[1].lastAt || 0) - (a[1].lastAt || 0))
      .slice(0, MAX_STORIES),
  );
  return { v: VERSION, items: trimmed };
}
