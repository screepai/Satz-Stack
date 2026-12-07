// Satz Rows: pure state and rules. No DOM, no network.
// A level (from the API) is { id, order, kind: 'satz', title, goal, sentence_goals, rows, cols, tokens: [{id, text, w, topic, pinned?}] }.
import { bump, withHabits } from './step-feedback.js';
export const STAR_BASE = 300;
export const DISTRACTOR_BONUS = 50;
export const isPinned = (s, id) => !!tokenOf(s, id)?.pinned;

/** `log` (optional): the move list of a verified run (docs/syntax-rows.md#8-verified-satz-rows-runs). Without it nothing is logged. */
export function newState(level, { log = null } = {}) {
  const state = {
    level,
    log, // verified run only: place / remove / check moves are appended here as they happen
    placed: {}, // tokenId -> { row, col }
    runs: 0,
    hintsMax: 0, // highest hint level ever opened (drives stars)
    ctxGroup: null, // error group the visible hints belong to
    hintsShown: [], // hint texts for the current context
    lastGroup: null,
    mistakeCounts: {}, // row -> { error group -> count }: stepped feedback (hint, rule, show answer), sent with every check
    revealed: false, // a row's answer was shown: the scene still finishes, but earns the minimum star
    errorRow: null,
    passed: false,
    result: null,
  };
  // The verb of each row starts placed and only slides within its row.
  for (const t of level.tokens) if (t.pinned) state.placed[t.id] = { row: t.pinned.row, col: t.pinned.col };
  return state;
}

export const tokenOf = (s, id) => s.level.tokens.find((t) => t.id === id);

export function rowTokens(s, row, ignoreId = null) {
  return Object.entries(s.placed)
    .filter(([id, p]) => p.row === row && id !== ignoreId)
    .map(([id, p]) => ({ id, col: p.col, w: tokenOf(s, id).w, text: tokenOf(s, id).text }))
    .sort((a, b) => a.col - b.col);
}

/** Can token `id` sit with its left edge at (row, col)? Ignores the token's own current position. */
export function canPlace(s, id, row, col) {
  const t = tokenOf(s, id);
  const { rows, cols } = s.level;
  if (!t || row < 0 || row >= rows || col < 0 || col + t.w > cols) return false;
  if (t.pinned && row !== t.pinned.row) return false;
  const others = rowTokens(s, row, id);
  if (others.some((o) => col < o.col + o.w && o.col < col + t.w)) return false;
  return true;
}

/** Nearest valid column to `col` within `maxDist`, or null. Makes taps and drops forgiving. */
export function fitCol(s, id, row, col, maxDist = Infinity) {
  const t = tokenOf(s, id);
  if (!t) return null;
  const hi = s.level.cols - t.w;
  const want = Math.max(0, Math.min(hi, col));
  for (let d = 0; d <= Math.min(maxDist, s.level.cols); d++) {
    for (const c of d === 0 ? [want] : [want - d, want + d]) if (c >= 0 && c <= hi && canPlace(s, id, row, c)) return c;
  }
  return null;
}

export function place(s, id, row, col) {
  if (!canPlace(s, id, row, col)) return false;
  s.placed[id] = { row, col };
  s.log?.push({ t: 'place', id, r: row, c: col });
  return true;
}

export function remove(s, id) {
  if (isPinned(s, id) || !s.placed[id]) return; // a pinned verb never goes back to the tray
  delete s.placed[id];
  s.log?.push({ t: 'remove', id });
}

export const unplaced = (s) => s.level.tokens.filter((t) => !s.placed[t.id]);

/** Sentences as the server will assemble them: one entry per non-empty row. */
export function lines(s) {
  const out = [];
  for (let r = 0; r < s.level.rows; r++) {
    const toks = rowTokens(s, r);
    if (!toks.length) continue;
    out.push({ row: r, text: toks.map((t) => t.text).join(' '), ids: toks.map((t) => t.id), parts: toks.map((t) => t.text) });
  }
  return out;
}

/** The game adds the final punctuation itself: "?" on a question row (level.sentence_questions[row]), "!" on an imperative row (level.sentence_exclamations[row]), "." otherwise. */
export const sentenceEnd = (level, row) => (level.sentence_questions?.[row] ? '?' : level.sentence_exclamations?.[row] ? '!' : '.');

/** Preview sentences for every board row (empty rows stay blank so they line up with the board). */
export function previewLines(s) {
  const byRow = new Map(lines(s).map((l) => [l.row, l]));
  return Array.from({ length: s.level.rows }, (_, r) => {
    const l = byRow.get(r);
    return {
      n: r + 1, row: r, parts: l ? l.parts : [],
      text: l ? l.text.replace(/\s+([.,!?;:])/g, '$1') : '',
      end: l ? sentenceEnd(s.level, r) : '', // shown after the tiles, also while the row is still wrong
    };
  });
}

export function payload(s) {
  const rows = [];
  for (let r = 0; r < s.level.rows; r++) {
    const toks = rowTokens(s, r);
    if (toks.length) rows.push({ row: r, tokens: toks.map((t) => ({ id: t.id, col: t.col })) });
  }
  return { rows };
}

/** Counts as the server wants them: { "0": { "negation": 1 } } (zero-based rows). Empty rows are left out. */
export function mistakeCountsPayload(s, habits = []) {
  const out = {};
  for (let row = 0; row < s.level.rows; row++) {
    const groups = withHabits(s.mistakeCounts[row], habits);
    if (Object.keys(groups).length) out[row] = groups;
  }
  return out;
}

/** A failed row: only its diagnosed group goes up (3 is the last step, so it stops there). */
export function noteMistake(s, row, group) {
  if (row == null) return;
  bump((s.mistakeCounts[row] = s.mistakeCounts[row] || {}), group);
}

/** Put the revealed answer of one row on the board: its own tiles go there, every other tile in that row goes back to the tray. */
export function placeRevealed(s, answer) {
  const ids = new Set(answer.tokens.map((t) => t.id));
  for (const [id, p] of Object.entries(s.placed)) if (ids.has(id) || (p.row === answer.row && !isPinned(s, id))) delete s.placed[id];
  let ok = true;
  for (const t of answer.tokens) ok = place(s, t.id, answer.row, t.col) && ok;
  return ok;
}

/** Stars: runs includes the passing check. */
export function starsFor(runs, hintsMax) {
  if (runs <= 1 && hintsMax === 0) return 3;
  if (runs <= 3 && hintsMax <= 1) return 2;
  return 1;
}

export function scoreFor(stars, unusedDistractors) {
  return Math.round((STAR_BASE * stars) / 3) + DISTRACTOR_BONUS * (unusedDistractors || 0);
}

export function recordRun(s) {
  s.runs++;
  s.log?.push({ t: 'check' });
}

/** Hints belong to the error group of the latest run. A new group restarts the visible hint list. */
export function setHintContext(s, group) {
  if (s.ctxGroup === group) return;
  s.ctxGroup = group;
  s.hintsShown = [];
}

export function addHint(s, hint) {
  s.hintsShown.push(hint);
  s.hintsMax = Math.max(s.hintsMax, s.hintsShown.length);
}

export const GROUP_LABEL = {
  missing_comma: 'Thiếu dấu phẩy',
  clause_needs_verb: 'Động từ không đi với mệnh đề này',
  split_particle_in_sub: 'Động từ tách phải viết liền',
  sub_verb_position: 'Động từ chưa đứng cuối mệnh đề phụ',
  zu_infinitive: 'Thiếu, thừa hoặc sai vị trí zu',
  wrong_conjunction: 'Sai liên từ',
  relative_pronoun: 'Đại từ quan hệ',
  wrong_order: 'Sai thứ tự',
  word_order: 'Sai thứ tự trong câu',
  negation: 'Sai phủ định',
  missing_element: 'Thiếu thành phần',
  verb_position: 'Sai vị trí động từ',
  extra_word: 'Thừa từ',
  wrong_preposition: 'Sai giới từ',
  question_word: 'Sai từ để hỏi',
  pronoun_case: 'Sai cách của đại từ',
  pronoun_order: 'Thứ tự đại từ và tân ngữ',
  wrong_auxiliary: 'Sai trợ động từ Perfekt',
  participle_position: 'Partizip II phải đứng cuối',
  participle_form: 'Sai dạng Partizip II',
  wrong_case: 'Sai cách',
  wrong_article: 'Sai mạo từ',
  wrong_conjugation: 'Sai chia động từ',
  imperative_form: 'Sai dạng mệnh lệnh',
  wrong_meaning: 'Sai nghĩa',
  unchanged_transform: 'Chưa thay đổi câu',
  adjective_ending: 'Đuôi tính từ',
  genitive_ending: 'Đuôi sở hữu cách',
  comparative_form: 'Dạng so sánh',
  comparison_word: 'Từ so sánh (als/wie)',
  empty: 'Chưa có từ',
};

// ---- progress helpers (levels come from the API list, progress from storage) ------------------
export function isUnlocked(levels, progress, id) {
  const i = levels.findIndex((l) => l.id === id);
  if (i <= 0) return i === 0;
  return (progress[levels[i - 1].id]?.stars || 0) >= 1;
}

export function totals(levels, progress) {
  let stars = 0;
  let score = 0;
  let done = 0;
  for (const l of levels) {
    const p = progress[l.id];
    if (p?.stars) {
      stars += p.stars;
      score += p.score || 0;
      done++;
    }
  }
  return { stars, score, done, max: levels.length * 3 };
}
