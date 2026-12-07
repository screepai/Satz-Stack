// localStorage helpers. Every access is wrapped: storage may be blocked.
const HS_KEY = 'syntaxstack.rescue.highscore';
export const RESCUE_PREFS_KEY = 'syntaxstack.rescue.prefs';

// Convert stored values during upgrade. Game inputs use the current IDs directly.
const RENAMED_LEVELS = new Map([['beginner', 'easy'], ['intermediate', 'standard'], ['advanced', 'standard']]);

export function upgradeStoredDifficulty(record) {
  const level = RENAMED_LEVELS.get(record?.level);
  return level ? { ...record, level } : record;
}

export function getHighScore() {
  try {
    return Number(localStorage.getItem(HS_KEY)) || 0;
  } catch {
    return 0;
  }
}

export function setHighScore(n) {
  try {
    if (n > getHighScore()) localStorage.setItem(HS_KEY, String(n));
  } catch {
    /* ignore */
  }
}

export function loadPrefs() {
  try {
    const saved = JSON.parse(localStorage.getItem(RESCUE_PREFS_KEY)) || {};
    const prefs = upgradeStoredDifficulty(saved);
    if (prefs !== saved) savePrefs(prefs);
    return prefs;
  } catch {
    return {};
  }
}

export function savePrefs(p) {
  try {
    localStorage.setItem(RESCUE_PREFS_KEY, JSON.stringify(p));
  } catch {
    /* ignore */
  }
}

// ---- Satz Rows progress: { r1: { stars, score }, ... } ----
const ROWS_KEY = 'syntaxstack.rows.progress';

export function loadRowsProgress() {
  try {
    const v = JSON.parse(localStorage.getItem(ROWS_KEY));
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}

export function saveRowsProgress(all) {
  try {
    localStorage.setItem(ROWS_KEY, JSON.stringify(all));
  } catch {
    /* ignore */
  }
}

/** Keeps the best stars and score per level. Returns the updated progress map. */
export function recordRowsResult(id, stars, score) {
  const all = loadRowsProgress();
  const prev = all[id] || { stars: 0, score: 0 };
  all[id] = { stars: Math.max(prev.stars, stars), score: Math.max(prev.score, score) };
  saveRowsProgress(all);
  return all;
}

const PRACTICE_KEY = 'syntaxstack.practice.mistakes';

export function practiceHistory() {
  try {
    const value = JSON.parse(localStorage.getItem(PRACTICE_KEY));
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

export function recordMistake(mistake) {
  try {
    const entry = mistake && typeof mistake === 'object' ? { ...mistake, ts: mistake.ts ?? Date.now() } : mistake;
    localStorage.setItem(PRACTICE_KEY, JSON.stringify([...practiceHistory(), entry].slice(-40)));
  } catch {
    /* ignore */
  }
}

export function practiceFocus(topics) {
  const recent = practiceHistory().reverse().filter((entry) => topics.includes(entry?.topic));
  const counts = new Map();
  for (const entry of recent) counts.set(entry.topic, (counts.get(entry.topic) || 0) + 1);
  const topic = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a))[0];
  const rows = recent.find((entry) => entry.topic === topic && entry.levelId);
  return {
    topic,
    count: counts.get(topic) || 0,
    levelId: rows?.levelId,
    errorGroup: rows?.errorGroup,
    rows: rows?.rows,
    puzzleId: recent.find((entry) => entry.topic === topic && entry.puzzleId)?.puzzleId,
  };
}

/** The (up to `limit`) topics the learner got wrong most often in the last 40 mistakes, most frequent first. Sent to Misaki as a hint. */
export function weakTopics(topics, limit = 4) {
  const counts = new Map();
  for (const entry of practiceHistory()) if (topics.includes(entry?.topic)) counts.set(entry.topic, (counts.get(entry.topic) || 0) + 1);
  return [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a)).slice(0, limit);
}

// ---- Skill map: per-template outcomes of Wort Rescue bank puzzles ----
const SKILLS_KEY = 'syntaxstack.skills';
const SKILLS_SEEN_KEY = 'syntaxstack.skills.seen';

/** { [templateId]: { topic, type, attempts, correct, recent: boolean[<=6], lastWrongPrompt, updatedAt } } */
export function loadSkills() {
  try {
    const v = JSON.parse(localStorage.getItem(SKILLS_KEY));
    return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}

export function recordSkill({ templateId, topic, type, correct, prompt = '' }) {
  if (!templateId || !topic || !type) return;
  try {
    const all = loadSkills();
    const e = all[templateId] || { topic, type, attempts: 0, correct: 0, recent: [], lastWrongPrompt: '', updatedAt: 0 };
    e.topic = topic;
    e.type = type;
    e.attempts += 1;
    if (correct) e.correct += 1;
    e.recent = [...(Array.isArray(e.recent) ? e.recent : []), !!correct].slice(-6);
    if (!correct && prompt) e.lastWrongPrompt = String(prompt).slice(0, 300);
    e.updatedAt = Date.now();
    all[templateId] = e;
    localStorage.setItem(SKILLS_KEY, JSON.stringify(all));
  } catch {
    /* ignore */
  }
}

// ---- Grammar points: the last 10 outcomes per point ({ v: 1, points: { [key]: { recent: (1|0)[<=10], updatedAt } } }) ----
const GRAMMAR_KEY = 'syntaxstack.grammar';

export function loadGrammar() {
  try {
    const v = JSON.parse(localStorage.getItem(GRAMMAR_KEY));
    return v && v.v === 1 && v.points && typeof v.points === 'object' && !Array.isArray(v.points) ? v.points : {};
  } catch {
    return {};
  }
}

export function recordGrammar(key, correct) {
  if (!key || typeof key !== 'string') return;
  try {
    const points = loadGrammar();
    const old = Array.isArray(points[key]?.recent) ? points[key].recent : [];
    points[key] = { recent: [...old, correct ? 1 : 0].slice(-10), updatedAt: Date.now() };
    localStorage.setItem(GRAMMAR_KEY, JSON.stringify({ v: 1, points }));
  } catch {
    /* ignore */
  }
}

/** A coarse 0–10 estimate from the grammar section of the skill map, or null with little recent practice. */
export function grammarMatchBand() {
  const cutoff = Date.now() - 30 * 24 * 60 * 60 * 1000;
  const recent = Object.values(loadGrammar())
    .filter((point) => Number.isFinite(point?.updatedAt) && point.updatedAt >= cutoff && Array.isArray(point.recent))
    .map((point) => point.recent.slice(-5).filter((result) => result === 0 || result === 1))
    .filter((results) => results.length >= 3);
  const attempts = recent.reduce((total, results) => total + results.length, 0);
  if (recent.length < 3 || attempts < 12) return null;
  const accuracy = recent.reduce((total, results) => total + results.filter((result) => result === 1).length / results.length, 0);
  return Math.round(10 * accuracy / recent.length);
}

// ---- Grammar cards the learner has opened (keys only): drives the "new" dot on the Skills rows. Local only, never synced. ----
const GRAMMAR_SEEN_KEY = 'syntaxstack.grammar.seen';

/** Returns a Set of opened card keys, or null when storage cannot be read (then no dots are shown). */
export function loadGrammarSeen() {
  try {
    const v = JSON.parse(localStorage.getItem(GRAMMAR_SEEN_KEY));
    return new Set(Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []);
  } catch {
    return null;
  }
}

export function markGrammarSeen(key) {
  if (!key || typeof key !== 'string') return;
  try {
    const seen = loadGrammarSeen();
    if (!seen) return;
    if (seen.has(key)) return;
    seen.add(key);
    localStorage.setItem(GRAMMAR_SEEN_KEY, JSON.stringify([...seen]));
  } catch {
    /* storage blocked: no dots at all, so nothing to keep */
  }
}

/** Mastery levels shown the last time the map was opened: { 'topic:type': 0..3 }. */
export function loadSkillsSeen() {
  try {
    const v = JSON.parse(localStorage.getItem(SKILLS_SEEN_KEY));
    return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}

export function saveSkillsSeen(levels) {
  try {
    localStorage.setItem(SKILLS_SEEN_KEY, JSON.stringify(levels));
  } catch {
    /* ignore */
  }
}

const MISAKI_LANGUAGE_KEY = 'syntaxstack.misaki.language';

export function loadMisakiVoiceLanguage() {
  try { return localStorage.getItem(MISAKI_LANGUAGE_KEY); } catch { return null; }
}

export function saveMisakiVoiceLanguage(language) {
  try { localStorage.setItem(MISAKI_LANGUAGE_KEY, language); } catch { /* keep the choice in memory */ }
}

const MISAKI_AUTOPLAY_KEY = 'syntaxstack.misaki.autoplay';

export function loadMisakiAutoplay() {
  try { return localStorage.getItem(MISAKI_AUTOPLAY_KEY) === '1'; } catch { return false; }
}

export function saveMisakiAutoplay(enabled) {
  try { localStorage.setItem(MISAKI_AUTOPLAY_KEY, enabled ? '1' : '0'); } catch { /* keep the choice in memory */ }
}

// ---- Chat with Misaki: which body her model shows ('chibi' is the default, 'normal' the tall form) ----
const BODY_KEY = 'syntaxstack.misaki.body';

export function loadMisakiBody() {
  try {
    return localStorage.getItem(BODY_KEY) === 'normal' ? 'normal' : 'chibi';
  } catch {
    return 'chibi';
  }
}

export function saveMisakiBody(name) {
  try {
    localStorage.setItem(BODY_KEY, name === 'normal' ? 'normal' : 'chibi');
  } catch {
    /* ignore */
  }
}

// ---- Chat with Misaki: is her stage panel hidden? (default: shown) ----
const STAGE_KEY = 'syntaxstack.misaki.stage';

export function loadMisakiStageHidden() {
  try {
    return localStorage.getItem(STAGE_KEY) === 'hidden';
  } catch {
    return false;
  }
}

export function saveMisakiStageHidden(hidden) {
  try {
    localStorage.setItem(STAGE_KEY, hidden ? 'hidden' : 'shown');
  } catch {
    /* ignore */
  }
}

// ---- Misaki can build a set from the learner's recent mistakes: the bank puzzle ids they got wrong (never custom "c-" ids) ----
/** Up to `limit` distinct bank puzzle ids from the recent mistakes, newest first. */
export function recentMistakePuzzleIds(limit = 5) {
  const ids = [];
  for (const entry of practiceHistory().reverse()) {
    const id = entry?.puzzleId;
    if (typeof id === 'string' && id && id.length <= 80 && !id.startsWith('c-') && !ids.includes(id)) ids.push(id);
    if (ids.length >= limit) break;
  }
  return ids;
}

// ---- Bank puzzle ids already served (last 500, oldest first), sent as exclude_ids. Custom "c-" ids are per set and never stored ----
const SEEN_PUZZLES_KEY = 'syntaxstack.puzzles.seen';
export const SEEN_PUZZLES_MAX = 500;

export function loadSeenPuzzles() {
  try {
    const v = JSON.parse(localStorage.getItem(SEEN_PUZZLES_KEY));
    return Array.isArray(v) ? v.filter((id) => typeof id === 'string' && id && !id.startsWith('c-')).slice(-SEEN_PUZZLES_MAX) : [];
  } catch {
    return [];
  }
}

export function recordSeenPuzzle(id) {
  if (typeof id !== 'string' || !id || id.length > 80 || id.startsWith('c-')) return;
  try {
    const ids = loadSeenPuzzles().filter((x) => x !== id);
    localStorage.setItem(SEEN_PUZZLES_KEY, JSON.stringify([...ids, id].slice(-SEEN_PUZZLES_MAX)));
  } catch {
    /* ignore */
  }
}

// ---- Listening practice (Wort Rescue practice, sentence ordering): the "Nghe" switch ----
const LISTEN_KEY = 'syntaxstack.practice.listen';

export function loadListen() {
  try { return localStorage.getItem(LISTEN_KEY) === '1'; } catch { return false; }
}

export function saveListen(on) {
  try { localStorage.setItem(LISTEN_KEY, on ? '1' : '0'); } catch { /* keep the choice in memory */ }
}

// ---- Grammar points the learner has met (keys only, oldest first, at most 80): sent as `met_grammar` with next-puzzle requests ----
const GRAMMAR_MET_KEY = 'syntaxstack.grammar.met';
export const GRAMMAR_MET_MAX = 80; // the server caps the list at 80
const keyOk = (k) => typeof k === 'string' && /^[a-z0-9_]{1,80}$/.test(k);

export function loadMetGrammar() {
  try {
    const v = JSON.parse(localStorage.getItem(GRAMMAR_MET_KEY));
    return Array.isArray(v) ? v.filter(keyOk).slice(-GRAMMAR_MET_MAX) : [];
  } catch {
    return [];
  }
}

export function recordMetGrammar(key) {
  if (!keyOk(key)) return;
  try {
    const met = loadMetGrammar();
    if (met.includes(key)) return;
    localStorage.setItem(GRAMMAR_MET_KEY, JSON.stringify([...met, key].slice(-GRAMMAR_MET_MAX)));
  } catch {
    /* ignore */
  }
}

// ---- First-time tips (Misaki's one-line hint the first time a puzzle type appears): the types already shown ----
const TIPS_KEY = 'syntaxstack.tips.seen';

export function loadTipsSeen() {
  try {
    const v = JSON.parse(localStorage.getItem(TIPS_KEY));
    return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

export function markTipSeen(type) {
  if (typeof type !== 'string' || !type) return;
  try {
    const seen = loadTipsSeen();
    if (!seen.includes(type)) localStorage.setItem(TIPS_KEY, JSON.stringify([...seen, type]));
  } catch {
    /* storage blocked: the tip may show again next time */
  }
}
