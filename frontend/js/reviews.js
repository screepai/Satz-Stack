// Spaced review of mistakes ("Ôn tập"). Browser-only, one versioned object in localStorage so it can be synced later:
//   { v: 1, items: { [puzzleId]: { topic, templateId, tier, step, due, added, lastSeen } }, day: { date, done }, misakiDay }
// Dates are local 'YYYY-MM-DD'. Pure logic + storage; the session UI lives in review-session.js.
const KEY = 'syntaxstack.reviews';
export const INTERVALS = [1, 3, 7, 14]; // days after each correct review, by step
export const MAX_ITEMS = 200;
export const DAILY_CAP = 10;

const pad = (n) => String(n).padStart(2, '0');
export const dateKey = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** Local date `n` days after `from` ('YYYY-MM-DD'); built from y/m/d so DST never shifts the day. */
export function addDays(from, n) {
  const [y, m, d] = from.split('-').map(Number);
  return dateKey(new Date(y, m - 1, d + n));
}

// `retired`: { [puzzleId]: 'YYYY-MM-DD' } for items passed at the 14-day step, kept 60 days so a sync with another
// device that still holds the item does not bring it back (sync.js drops an item retired on or after its lastSeen).
export const RETIRED_KEEP_DAYS = 60;
const empty = () => ({ v: 1, items: {}, retired: {}, day: { date: dateKey(), done: 0 }, misakiDay: '' });

export function load() {
  const out = empty();
  try {
    const raw = JSON.parse(localStorage.getItem(KEY));
    if (raw && raw.v === 1 && raw.items && typeof raw.items === 'object') {
      for (const [id, it] of Object.entries(raw.items)) {
        if (it && typeof it.due === 'string' && Number.isInteger(it.step)) out.items[id] = it;
      }
      if (raw.day && typeof raw.day.date === 'string') out.day = { date: raw.day.date, done: Number(raw.day.done) || 0 };
      if (typeof raw.misakiDay === 'string') out.misakiDay = raw.misakiDay;
      if (raw.retired && typeof raw.retired === 'object') {
        const oldest = addDays(dateKey(), -RETIRED_KEEP_DAYS);
        for (const [id, d] of Object.entries(raw.retired)) if (typeof d === 'string' && d >= oldest) out.retired[id] = d;
      }
    }
  } catch {
    /* storage blocked or corrupt: start empty */
  }
  if (out.day.date !== dateKey()) out.day = { date: dateKey(), done: 0 }; // a new day starts at zero
  return out;
}

function save(state) {
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    /* ignore */
  }
}

/** Only bank puzzles qualify: custom sets ("c-" ids) never enter the schedule. */
export const reviewable = (puzzle) => !!puzzle && typeof puzzle.id === 'string' && !puzzle.id.startsWith('c-');

export const focusId = ({ grammar, prep, conjunction, verb }) => `rule:${[grammar, verb, prep || conjunction].filter(Boolean).join(':')}`;

export function noteGrammarMiss(focus, source) {
  if (!focus?.grammar) return false;
  const s = load();
  const id = focusId(focus);
  const old = s.items[id];
  const today = dateKey();
  const tomorrow = addDays(today, 1);
  const previousPuzzle = old?.source?.puzzle_id !== source.puzzle_id ? old?.source?.puzzle_id : null;
  delete s.retired[id];
  s.items[id] = {
    focus, source, variants: [...new Set([...(old?.variants || []), previousPuzzle].filter(Boolean))].slice(-4), step: 0,
    due: old && old.due < tomorrow ? old.due : tomorrow, added: old?.added ?? Date.now(), lastSeen: today,
  };
  trimItems(s);
  save(s);
  return true;
}

/** Keep sentences shown as retries out of the next review. */
export function skipVariant(id, puzzleId) {
  const s = load();
  const item = s.items[id];
  if (!item?.focus) return;
  item.variants = [...(item.variants || []).filter((p) => p !== puzzleId), puzzleId].slice(-4);
  save(s);
}

export function retireUnavailable(id) {
  const s = load();
  if (!s.items[id]?.focus) return;
  delete s.items[id];
  s.retired[id] = dateKey();
  save(s);
}

/** A wrong answer on a new or already scheduled puzzle: back to step 0, due tomorrow. */
export function noteMistake(puzzle, topic) {
  if (!reviewable(puzzle)) return;
  const s = load();
  const today = dateKey();
  const old = s.items[puzzle.id];
  delete s.retired[puzzle.id]; // a new mistake brings a retired puzzle back
  s.items[puzzle.id] = {
    topic: topic || puzzle.topic || old?.topic || null,
    templateId: puzzle.template_id ?? old?.templateId ?? null,
    tier: puzzle.tier ?? old?.tier ?? 1,
    step: 0,
    due: addDays(today, 1),
    added: old?.added ?? Date.now(),
    lastSeen: today,
  };
  trimItems(s);
  save(s);
}

function trimItems(s) {
  const ids = Object.keys(s.items);
  if (ids.length > MAX_ITEMS) {
    ids.sort((a, b) => (s.items[a].added || 0) - (s.items[b].added || 0));
    for (const id of ids.slice(0, ids.length - MAX_ITEMS)) delete s.items[id];
  }
}

/** Items due today or earlier, oldest due first: [{ id, ...item }]. */
export function dueItems(s = load()) {
  const today = dateKey();
  return Object.entries(s.items)
    .filter(([, it]) => it.due <= today)
    .map(([id, it]) => ({ id, ...it }))
    .sort((a, b) => (a.due < b.due ? -1 : a.due > b.due ? 1 : (a.added || 0) - (b.added || 0)));
}

/** What the badge shows: min(due, 10 - done today). */
export function todayCount(s = load()) {
  return Math.max(0, Math.min(dueItems(s).length, DAILY_CAP - s.day.done));
}

/** The reviews to run now (oldest due first, capped by what is left of today's 10). */
export function sessionItems() {
  const s = load();
  return dueItems(s).slice(0, todayCount(s));
}

/** Result of one review. Correct: step + 1 (retired after the 14-day step). Wrong: step 0, due tomorrow. */
export function recordResult(id, correct, label) {
  const s = load();
  const it = s.items[id];
  const today = dateKey();
  if (!it || it.due > today || s.day.done >= DAILY_CAP) return null;
  s.day.done += 1;
  let out;
  if (!correct) {
    s.items[id] = { ...it, step: 0, due: addDays(today, 1), lastSeen: today };
    out = { retired: false, due: s.items[id].due };
  } else if (it.step >= INTERVALS.length - 1) {
    delete s.items[id];
    s.retired[id] = today;
    out = { retired: true, due: null };
  } else {
    s.items[id] = { ...it, step: it.step + 1, due: addDays(today, INTERVALS[it.step + 1]), lastSeen: today };
    out = { retired: false, due: s.items[id].due };
  }
  if (it.focus && s.items[id]) s.items[id].firstTry = { correct, label, at: Date.now() };
  save(s);
  return out;
}

/** Earliest due date among items still scheduled after a session (null when nothing is left). */
export function nextDue() {
  const dues = Object.values(load().items).map((it) => it.due).sort();
  return dues[0] || null;
}

/** "ngày mai" or "ngày DD/MM" for a due date. */
export function dueLabel(due) {
  const today = dateKey();
  if (!due) return '';
  if (due <= addDays(today, 1)) return due <= today ? 'hôm nay' : 'ngày mai';
  const [, m, d] = due.split('-');
  return `ngày ${d}/${m}`;
}

/** The Misaki nudge shows once per day while something is due. */
export function misakiNudge() {
  const s = load();
  const n = todayCount(s);
  return n > 0 && s.misakiDay !== dateKey() ? n : 0;
}

export function markMisakiDay() {
  const s = load();
  s.misakiDay = dateKey();
  save(s);
}

/** ?mock=1&reviews=demo: n due items, built from mock puzzles ({ id, topic, template_id, tier }). Keeps day / misakiDay. */
export function seedDemo(puzzles) {
  const s = load();
  s.items = {};
  const now = Date.now();
  puzzles.forEach((p, i) => {
    s.items[p.id] = { topic: p.topic, templateId: p.template_id, tier: p.tier || 1, step: i % 3, due: addDays(dateKey(), -(i % 3)), added: now - (puzzles.length - i) * 1000, lastSeen: addDays(dateKey(), -4) };
  });
  save(s);
}
