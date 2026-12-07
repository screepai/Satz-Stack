// Structured cross-session Study Diary for Misaki (zero PII: date, mode, grammar, checked counts, short takeaway).
// Stored in localStorage and synced via sync.js so Misaki remembers recent sessions across tabs and devices.
import { LIMITS } from './misaki-limits.js';

export const STORAGE_KEY = 'syntaxstack.misaki.diary.v1';
export const MAX_ENTRIES = 6;

const SAFE_MODES = new Set(['chat', 'clinic', 'roleplay', 'speaking', 'exam', 'lesson', 'teach_back']);
const SAFE_GRAMMAR = /^[a-z_]{1,40}$/;
const SAFE_DATE = /^\d{4}-\d{2}-\d{2}$/;

function todayISO(now = Date.now()) {
  const d = new Date(now);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function cleanEntry(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const date = typeof raw.date === 'string' && SAFE_DATE.test(raw.date) ? raw.date : null;
  const mode = SAFE_MODES.has(raw.mode) ? raw.mode : null;
  if (!date || !mode) return null;
  const grammar = typeof raw.grammar === 'string' && SAFE_GRAMMAR.test(raw.grammar) ? raw.grammar : null;
  const passed = Number.isFinite(Number(raw.passed)) ? Math.max(0, Math.min(LIMITS.diary_count_max, Math.trunc(Number(raw.passed)))) : 0;
  const total = Number.isFinite(Number(raw.total)) ? Math.max(passed, Math.min(LIMITS.diary_count_max, Math.trunc(Number(raw.total)))) : 0;
  const note = typeof raw.note === 'string' ? raw.note.trim().slice(0, LIMITS.diary_note_chars) : '';
  return {
    date,
    mode,
    ...(grammar ? { grammar } : {}),
    ...(total > 0 ? { passed, total } : {}),
    ...(note ? { note } : {}),
  };
}

export function loadDiary() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (raw && raw.v === 1 && Array.isArray(raw.entries)) {
      return { v: 1, entries: raw.entries.map(cleanEntry).filter(Boolean).slice(-MAX_ENTRIES) };
    }
  } catch { /* storage unavailable or corrupt */ }
  return { v: 1, entries: [] };
}

function persist(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ v: 1, entries: state.entries.slice(-MAX_ENTRIES) }));
    return true;
  } catch {
    return false;
  }
}

export function recordDiaryEntry({ mode = 'chat', grammar = null, passed = 0, total = 0, note = '', now = Date.now() } = {}) {
  const date = todayISO(now);
  const entry = cleanEntry({ date, mode, grammar, passed, total, note });
  if (!entry) return false;
  const state = loadDiary();
  const idx = state.entries.findIndex((e) => e.date === entry.date && e.mode === entry.mode && (e.grammar || null) === (entry.grammar || null));
  if (idx >= 0) {
    const prev = state.entries[idx];
    state.entries[idx] = cleanEntry({
      ...prev,
      ...entry,
      passed: (prev.passed || 0) + (entry.passed || 0),
      total: (prev.total || 0) + (entry.total || 0),
      note: entry.note || prev.note || '',
    });
  } else {
    state.entries.push(entry);
  }
  return persist(state);
}

export function recentDiary(limit = 4) {
  return loadDiary().entries.slice(-Math.max(1, limit));
}

export function forgetDiary() {
  try {
    localStorage.removeItem(STORAGE_KEY);
    return true;
  } catch {
    return false;
  }
}

export function mergeDiary(local, remote) {
  const byKey = new Map();
  for (const src of [remote, local]) {
    if (!src || typeof src !== 'object' || !Array.isArray(src.entries)) continue;
    for (const raw of src.entries) {
      const entry = cleanEntry(raw);
      if (!entry) continue;
      const key = `${entry.date}|${entry.mode}|${entry.grammar || ''}`;
      const prev = byKey.get(key);
      if (!prev) byKey.set(key, entry);
      else {
        byKey.set(key, cleanEntry({
          ...entry,
          passed: Math.max(prev.passed || 0, entry.passed || 0),
          total: Math.max(prev.total || 0, entry.total || 0),
          note: entry.note || prev.note || '',
        }));
      }
    }
  }
  const entries = [...byKey.values()]
    .sort((a, b) => a.date.localeCompare(b.date) || a.mode.localeCompare(b.mode))
    .slice(-MAX_ENTRIES);
  return { v: 1, entries };
}
