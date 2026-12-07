// Pure helpers for the classroom tournament (docs/tournament.md). No DOM and no network, so node can test them
// (frontend/tools/tournament.test.mjs). Times in API data are epoch SECONDS (floats), as the spec's REAL columns are.

export const MAX_ATTEMPTS = 5;
export const CUTOFF_S = 30; // no attempt starts in the last 30 s of a round
export const COUNTDOWN_S = 3;
export const WARN_S = 60; // timer turns yellow
export const CRIT_S = 10; // timer turns red
export const LEFT_MERGE_MS = 1000; // a blur followed by hidden (or the reverse) within this window counts once
export const MARKER_KEY = 'syntaxstack.tournament.open';

// ---- clock ----------------------------------------------------------------------------------------------------
/** Offset in ms to add to Date.now() to get server time. Measured when a response arrives. */
export const clockOffset = (serverNowS, localNowMs) => serverNowS * 1000 - localNowMs;
/** Server time in seconds, from the local clock and the offset. */
export const serverNow = (offsetMs, localNowMs = Date.now()) => (localNowMs + offsetMs) / 1000;
export const cutoffAt = (endsAt) => endsAt - CUTOFF_S;
export const secondsLeft = (endsAt, nowS) => Math.max(0, Math.ceil(endsAt - nowS));

/** 5 -> "0:05", 125 -> "2:05". Whole minutes are not padded, so "7:00" stays narrow. */
export function fmtClock(totalS) {
  const s = Math.max(0, Math.ceil(Number(totalS) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/** ok > 60 s, warn <= 60 s (yellow), crit <= 10 s (red). */
export const timerTone = (left) => (left <= CRIT_S ? 'crit' : left <= WARN_S ? 'warn' : 'ok');

/** 3, 2, 1 while the start is 3 s or less away; 0 ("LOS!") once it has passed; null while it is further away. */
export function countdownStep(startsAt, nowS) {
  const rem = startsAt - nowS;
  if (rem <= 0) return 0;
  if (rem > COUNTDOWN_S) return null;
  return Math.ceil(rem);
}

// ---- attempts -------------------------------------------------------------------------------------------------
/**
 * Can the student start an attempt now, and if not, why not?
 * view: { state, starts_at, ends_at, you: { attempts_left } }
 * -> { ok: true } | { ok: false, reason: 'closed' | 'cap' | 'cutoff' | 'early' }
 */
export function attemptGate(view, nowS) {
  if (!view || view.state !== 'round' || nowS >= view.ends_at) return { ok: false, reason: 'closed' };
  const left = view.you?.attempts_left;
  if (typeof left === 'number' && left <= 0) return { ok: false, reason: 'cap' };
  if (nowS >= cutoffAt(view.ends_at)) return { ok: false, reason: 'cutoff' };
  if (nowS < view.starts_at - COUNTDOWN_S) return { ok: false, reason: 'early' };
  return { ok: true };
}

/** Where a round is on the clock: 'before' | 'live' | 'closing' (past ends_at, the server has not closed it yet). */
export function roundClock(view, nowS) {
  if (nowS < view.starts_at) return 'before';
  return nowS < view.ends_at ? 'live' : 'closing';
}

/** "Lượt N/5": the total is what the server says is left plus this attempt, else the cap of 5. */
export function attemptLabel(no, attemptsLeft) {
  const total = Number.isInteger(no) && Number.isInteger(attemptsLeft) ? no + attemptsLeft : MAX_ATTEMPTS;
  return { no, total };
}

// ---- left-game counting ---------------------------------------------------------------------------------------
/**
 * Counts the times a player left the game: the page becoming hidden or the window losing focus.
 * A blur followed by hidden (either order) within one second is one departure, not two.
 */
export function createLeftCounter() {
  let count = 0;
  let last = null; // { type, t, merged }
  return {
    get count() {
      return count;
    },
    reset() {
      count = 0;
      last = null;
    },
    /** type: 'blur' | 'hidden'; t: ms. Returns true when it was counted. */
    event(type, t) {
      if (last && last.type !== type && !last.merged && t - last.t <= LEFT_MERGE_MS) {
        last.merged = true;
        return false;
      }
      count++;
      last = { type, t, merged: false };
      return true;
    },
  };
}

// ---- reload marker --------------------------------------------------------------------------------------------
/** While an attempt is open the marker sits in sessionStorage; a reload leaves it behind. */
export function markAttemptOpen(store, { code, round_no }) {
  try {
    store.setItem(MARKER_KEY, JSON.stringify({ code, round_no }));
  } catch {
    /* storage blocked: the toast is only a courtesy */
  }
}
export function clearAttemptMarker(store) {
  try {
    store.removeItem(MARKER_KEY);
  } catch {
    /* ignore */
  }
}
/** True when a marker of the same room and round is waiting (the attempt was lost on reload). Always clears the marker. */
export function takeLostMarker(store, { code, round_no }) {
  let hit = false;
  try {
    const m = JSON.parse(store.getItem(MARKER_KEY));
    hit = !!m && m.code === code && m.round_no === round_no;
    store.removeItem(MARKER_KEY);
  } catch {
    /* no marker */
  }
  return hit;
}

// ---- standings ------------------------------------------------------------------------------------------------
/** "▲2" up, "▼1" down, "–" unchanged or unknown. `move` > 0 means the player rose. */
export function moveLabel(move) {
  const m = Number(move) || 0;
  return m > 0 ? `▲${m}` : m < 0 ? `▼${-m}` : '–';
}

/** Rows for the projector: voided players dropped, at most 10, in rank order as the server sent them. */
export const projectorRows = (list, max = 10) => (list || []).filter((r) => !r.voided).slice(0, max);

/** { 1: [...], 2: [...], 3: [...] } players sharing a place stand on the same step. */
export function podiumGroups(standings) {
  const out = { 1: [], 2: [], 3: [] };
  for (const r of standings || []) if (out[r.rank]) out[r.rank].push(r);
  return out;
}

/** Players with any fair-play flag or void. The button shows this number, never names. */
/** Whether one {round_no, left, fast, voided} entry is listed in the teacher's fair-play panel: flagged or voided rounds
 *  always; on the results screen also every player of the round just played, so any score can be voided (spec 7.4). */
export const fairRoundShown = (r, state, roundNo) =>
  r.left > 0 || r.fast > 0 || !!r.voided || (state === 'results' && r.round_no === roundNo);

export const flaggedCount = (fair) => (fair || []).filter((p) => (p.rounds || []).some((r) => r.left > 0 || r.fast > 0 || r.voided)).length;

/** Server `most_improved.value` is a 0..1 percentile rise (e.g. 0.5, 1.0) -> integer percentage points (50, 100). */
export const improvedPercent = (fraction) => Math.round((Number(fraction) || 0) * 100);

// ---- teams (docs/tournament.md 16.3) -----------------------------------------------------------------------------------------
export const MIN_TEAM = 2;

/** Players per team, 1..count, from the teacher block's `teams` ({ count, members: [{ team }] }), plus those with no team. */
export function teamSizes(teams) {
  const sizes = {};
  for (let n = 1; n <= (teams?.count || 0); n++) sizes[n] = 0;
  let unplaced = 0;
  for (const m of teams?.members || []) {
    if (m.team in sizes) sizes[m.team]++;
    else unplaced++;
  }
  return { sizes, unplaced };
}

/** Why the next round cannot start yet, as the server will say it (null when it can). roundNo = rounds played so far. */
export function teamProblem(teams, roundNo) {
  if (!teams?.count) return null;
  const { sizes, unplaced } = teamSizes(teams);
  if (roundNo === 0 && unplaced) return `Còn ${unplaced} học sinh chưa có đội: hãy xếp đội cho mọi người trước vòng 1.`;
  if (Math.min(...Object.values(sizes)) < MIN_TEAM) {
    return roundNo === 0 ? 'Mỗi đội cần ít nhất 2 người: hãy chuyển người chơi hoặc dùng ít đội hơn.'
      : 'Mỗi đội cần ít nhất 2 người: hãy chuyển người chơi sang đội đang thiếu.';
  }
  return null;
}

// ---- the 1v1 final (docs/tournament.md 16.4) ---------------------------------------------------------------------------------
/** Keeps the teacher's finalist pick valid as snapshots arrive: every `must` player stays in, players outside `pool`
 *  are dropped, and at most 2 remain (preserving order). */
export function syncFinalPick(pool, must, current) {
  const valid = new Set((pool || []).map((p) => (typeof p === 'string' ? p : p.player_id)));
  const out = [];
  for (const id of must || []) if (valid.has(id) && !out.includes(id)) out.push(id);
  for (const id of current || []) if (valid.has(id) && !out.includes(id) && out.length < 2) out.push(id);
  return out;
}

/** Toggles one candidate in the tie-boundary picker. `must` players cannot be deselected; tapping a third candidate
 *  replaces the oldest optional pick so the teacher never has to uncheck before switching. */
export function toggleFinalPick(pool, must, current, playerId) {
  const valid = new Set((pool || []).map((p) => (typeof p === 'string' ? p : p.player_id)));
  const locked = new Set((must || []).filter((id) => valid.has(id)));
  const pick = syncFinalPick(pool, must, current);
  if (!valid.has(playerId) || locked.has(playerId)) return pick;
  if (pick.includes(playerId)) return pick.filter((id) => id !== playerId);
  if (pick.length < 2) return [...pick, playerId];
  const opt = pick.findIndex((id) => !locked.has(id));
  if (opt === -1) return pick;
  return [...pick.slice(0, opt), ...pick.slice(opt + 1), playerId];
}
