// Resume after a reload (docs/tournament.md section 16.2). While a ranked, race or tournament run is open, this tab
// keeps the run, its move log and the last settled game in sessionStorage, so a reload carries the same run on.
//
// "Settled" means no puzzle, animation or dialog is in progress (phase play or locked). A puzzle served after that
// point, and the answer given to it, are kept in `pending`: after a reload in the middle of a puzzle the game shows
// the same puzzle again, or applies the answer already given, instead of asking the server for a new one. The server
// counts only the first answer and rejects a log that skips an answered puzzle (rescue_engine check_none_skipped),
// so a second tab or an edited save loses that run rather than gaining a retry.
const KEY = 'satz.openRun';
const VERSION = 1;

function store() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

let saved = null; // { v, run, moves, game, rngCalls, pending }

function write() {
  try {
    store()?.setItem(KEY, JSON.stringify(saved));
  } catch {
    /* full or blocked storage: the run simply cannot resume */
  }
}

/** The game's rng without its function: the counted seed calls rebuild it (countedRng). */
const plainGame = (G) => ({ ...G, rng: undefined });

/** A settled point: the whole state, with nothing pending. */
export function checkpoint({ run, moves, game, rngCalls }) {
  saved = { v: VERSION, run, moves, game: plainGame(game), rngCalls, pending: null };
  write();
}

/** A puzzle step began from the last checkpoint: `action` = { t: 'lock' } | { t: 'bugfix', bug } | { t: 'last_commit' }. */
export function beginStep(action) {
  if (!saved) return;
  saved.pending = { action, puzzles: [] };
  write();
}

export function servedPuzzle(puzzle) {
  if (!saved?.pending) return;
  saved.pending.puzzles.push({ puzzle });
  write();
}

/** Remember the highest hint level (and opened hint payload) for the last served puzzle before it is answered. */
export function hinted(level, hintObj = null) {
  const last = saved?.pending?.puzzles.at(-1);
  if (!last) return;
  last.hint = Math.max(last.hint || 0, level | 0);
  if (hintObj) {
    last.hints = Array.isArray(last.hints) ? [...last.hints, hintObj] : [hintObj];
  }
  write();
}

/** The answer to the last served puzzle, as openPuzzle returned it (only the fields the game needs). */
export function answered(res) {
  const last = saved?.pending?.puzzles.at(-1);
  if (!last) return;
  last.res = { correct: !!res.correct, maxHint: res.maxHint | 0, response: res.response ?? null, answer: res.answer ?? null, puzzle: res.puzzle ?? null };
  write();
}

export function clear() {
  saved = null;
  try {
    store()?.removeItem(KEY);
  } catch {
    /* ignore */
  }
}

/** The save left by a reloaded page, or null. Adopted as the current save, so the resumed game keeps writing it. */
export function load() {
  let d = null;
  try {
    d = JSON.parse(store()?.getItem(KEY) || 'null');
  } catch {
    d = null;
  }
  if (!d || d.v !== VERSION || !d.run?.id || !d.run?.token || !Array.isArray(d.moves) || !d.game) {
    clear();
    return null;
  }
  saved = d;
  return d;
}

/** mulberry32 from `seed`, already advanced `skip` calls, that counts its calls (rngCalls in the save). */
export function countedRng(make, seed, skip = 0) {
  const next = make(seed);
  for (let i = 0; i < skip; i++) next();
  let calls = skip;
  const rng = () => {
    calls++;
    return next();
  };
  rng.calls = () => calls;
  return rng;
}
