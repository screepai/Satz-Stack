// Mock of the classroom-tournament endpoints (?mock=1 only, docs/tournament.md section 10). Times are epoch seconds.
// The state lives in localStorage per room code, so a teacher tab (?mock=1&teach=DEMO1) and a student tab (?mock=1&room=DEMO1)
// of the same browser see the same tournament. Nine made-up players ("bots") finish each round on their own.
//
// QA switches (URL, read by whichever tab calls the mock):
//   ?tround=60  every round lasts 60 s whatever the teacher picked (the cut-off stays 30 s before the end)
//   ?tgrace=5   the server closes a round 5 s after ends_at instead of 30 s (the "finish window")
import { MAX_ATTEMPTS, CUTOFF_S, COUNTDOWN_S, teamProblem } from './tournament-logic.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (status, detail) => Object.assign(new Error(detail), { status });
const qs = () => new URLSearchParams(location.search);
const nowS = () => Date.now() / 1000;
const grace = () => Number(qs().get('tgrace')) || 30;

const POINTS = [10, 8, 6, 5, 4, 3, 2, 1];
const pointsFor = (rank) => POINTS[rank - 1] ?? 1;
const LATE_S = 15;

const BOTS = [
  ['Cáo Đỏ 17', 0.95], ['Gấu Tím 63', 0.88], ['Hổ Vàng 28', 0.8], ['Cú Cam 85', 0.74], ['Rùa Bạc 31', 0.66],
  ['Thỏ Hồng 56', 0.6], ['Sói Nâu 74', 0.52], ['Mèo Xanh 42', 0.45], ['Cáo Bạc 90', 0.38],
].map(([nickname, skill], i) => ({ id: 'bot' + (i + 1), nickname, skill, bot: true }));

// ---- storage (localStorage, with a memory fallback when storage is blocked) ----------------------------------------
const mem = new Map();
const read = (k) => {
  try {
    const v = localStorage.getItem(k);
    if (v != null) return JSON.parse(v);
  } catch { /* blocked or corrupt */ }
  return mem.has(k) ? JSON.parse(mem.get(k)) : null;
};
const write = (k, v) => {
  const s = JSON.stringify(v);
  mem.set(k, s);
  try { localStorage.setItem(k, s); } catch { /* blocked */ }
};
const TN = (code) => 'syntaxstack.mock.tn.' + code;
const RP = (code) => 'syntaxstack.mock.rp.' + code;

/** Room players: written when a student joins, read here for nicknames and device re-attach. */
export function findPlayerByDevice(code, device) {
  const all = read(RP(code)) || {};
  return Object.entries(all).map(([pid, p]) => ({ pid, ...p })).find((p) => p.device === device) || null;
}
export function registerPlayer(code, pid, nickname, device) {
  const all = read(RP(code)) || {};
  all[pid] = { nickname, device };
  write(RP(code), all);
}
const students = (code) => Object.entries(read(RP(code)) || {}).map(([pid, p]) => ({ pid, nickname: p.nickname }));
const pidOf = (token) => String(token || '').replace(/^mock-token-/, '');

// ---- deterministic noise -------------------------------------------------------------------------------------------
function hash(str) {
  let h = 2166136261;
  for (const ch of str) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  return h;
}
function rng(seed) {
  let h = seed >>> 0;
  return () => ((h = (Math.imul(h, 1664525) + 1013904223) >>> 0) / 4294967296);
}

function genBots(tn, n, starts, roundS, level) {
  return BOTS.map((b, i) => {
    const r = rng(hash(tn.code + b.id + n));
    const mult = level === 'standard' ? 1.25 : 1;
    const score = Math.round((260 + b.skill * (900 + r() * 500)) * mult);
    const clean = b.id === 'bot2' && n === 2; // one clean run, for the "Clean run" award
    return {
      id: b.id, nickname: b.nickname, score,
      mistakes: clean ? 0 : 1 + (r() < 0.5 ? 1 : 0),
      locks: clean ? 14 : Math.max(1, Math.round(score / 190)),
      bugs: Math.floor(r() * 4) + (b.id === 'bot5' ? 3 : 0),
      left: b.id === 'bot3' && n === 1 ? 3 : b.id === 'bot6' && n === 2 ? 1 : 0, // fair-play flags to look at
      fast: b.id === 'bot4' && n === 2 ? 4 : 0,
      late: b.id === 'bot9' && n === 1,
      finishAt: starts + (roundS - CUTOFF_S) * (0.3 + 0.6 * r()),
    };
  });
}

// ---- state ------------------------------------------------------------------------------------------------------------
function load(code) {
  const tn = read(TN(code));
  if (!tn) return null;
  tick(tn);
  if (placeNewcomers(tn)) save(tn);
  return tn;
}

// ---- teams (section 16.3): Random places everyone, Teacher picks only the late joiners after round 1 ------------------
const everyone = (tn) => [...BOTS.map((b) => ({ pid: b.id, nickname: b.nickname })), ...students(tn.code)];
function placeNewcomers(tn) {
  if (!tn.teams || (tn.pick === 'teacher' && tn.round_no === 0)) return false;
  const sizes = {};
  for (let n = 1; n <= tn.teams; n++) sizes[n] = 0;
  for (const t of Object.values(tn.members)) if (t in sizes) sizes[t]++;
  const fresh = everyone(tn).filter((p) => !(tn.members[p.pid] in sizes))
    .sort((a, b) => hash(tn.code + a.pid) - hash(tn.code + b.pid)); // a fixed "random" order
  for (const p of fresh) {
    let best = 1;
    for (let n = 2; n <= tn.teams; n++) if (sizes[n] < sizes[best]) best = n;
    tn.members[p.pid] = best;
    sizes[best]++;
  }
  return fresh.length > 0;
}
const teamsBlockOf = (tn) => (tn.teams ? {
  count: tn.teams, pick: tn.pick,
  members: everyone(tn).map((p) => ({ player_id: p.pid, nickname: p.nickname, team: tn.members[p.pid] ?? null }))
    .sort((a, b) => a.nickname.localeCompare(b.nickname)),
} : null);
function save(tn) {
  write(TN(tn.code), tn);
}
const bump = (tn) => { tn.rev += 1; };

/** The server closes a round lazily, on the first read after ends_at + the finish window. */
function tick(tn) {
  if (tn.state !== 'round') return;
  const rd = tn.rd[tn.round_no];
  if (nowS() < rd.ends_at + grace()) return;
  for (const a of tn.attempts) if (a.round_no === tn.round_no && a.status === 'open') { a.status = 'late'; a.score = 0; }
  tn.state = 'results';
  bump(tn);
  save(tn);
}

// ---- scoring -----------------------------------------------------------------------------------------------------------
const better = (a, b) => (a.score !== b.score ? a.score > b.score : a.mistakes !== b.mistakes ? a.mistakes < b.mistakes : a.t < b.t);

function rowsOfRound(tn, n, now) {
  const rd = tn.rd[n];
  if (!rd) return { ranked: [], all: [] };
  const over = now >= rd.ends_at;
  const rows = [];
  for (const b of rd.bots) {
    if (!over && b.finishAt > now) continue;
    rows.push({ pid: b.id, nickname: b.nickname, score: b.score, mistakes: b.mistakes, locks: b.locks, bugs: b.bugs, t: b.finishAt, late: b.late, left: b.left, fast: b.fast, voided: !!tn.voids[`${b.id}:${n}`] });
  }
  for (const s of students(tn.code)) {
    const mine = tn.attempts.filter((a) => a.round_no === n && a.pid === s.pid);
    const done = mine.filter((a) => a.status === 'verified');
    if (!mine.length) continue;
    const best = done.reduce((x, y) => (!x || better({ ...y, t: y.t1 }, { ...x, t: x.t1 }) ? y : x), null);
    const first = mine[0];
    rows.push({
      pid: s.pid, nickname: s.nickname, score: best?.score ?? 0, mistakes: best?.mistakes ?? 0, locks: best?.locks ?? 0, bugs: best?.bugs ?? 0, t: best?.t1 ?? 1e12,
      late: first.t0 - rd.starts_at > LATE_S, left: mine.reduce((x, a) => x + (a.left || 0), 0), fast: 0, voided: !!tn.voids[`${s.pid}:${n}`], placed: !!best,
    });
  }
  const ranked = rows.filter((r) => !r.voided && r.placed !== false)
    .sort((a, b) => b.score - a.score || a.mistakes - b.mistakes || a.t - b.t);
  ranked.forEach((r, i) => {
    const same = i && ranked[i - 1].score === r.score && ranked[i - 1].mistakes === r.mistakes && ranked[i - 1].t === r.t;
    r.rank = same ? ranked[i - 1].rank : i + 1;
    r.points = pointsFor(r.rank);
  });
  return { ranked, all: rows };
}

function finishedRounds(tn) {
  return tn.state === 'round' ? tn.round_no - 1 : tn.round_no;
}

function overall(tn, upTo, now) {
  const totals = new Map();
  for (let n = 1; n <= upTo; n++) {
    for (const r of rowsOfRound(tn, n, tn.rd[n] && n < tn.round_no ? Infinity : now).ranked) {
      const t = totals.get(r.pid) || { pid: r.pid, nickname: r.nickname, points: 0 };
      t.points += r.points;
      totals.set(r.pid, t);
    }
  }
  const list = [...totals.values()].sort((a, b) => b.points - a.points || a.nickname.localeCompare(b.nickname));
  list.forEach((r, i) => { r.rank = i && list[i - 1].points === r.points ? list[i - 1].rank : i + 1; });
  return list;
}

/** A team's round score: the average round points of its members who played (the team they had when the round started). */
function teamStandings(tn, upTo) {
  if (!tn.teams) return null;
  const rows = [];
  for (let t = 1; t <= tn.teams; t++) rows.push({ team: t, total: 0, rounds: {} });
  for (let n = 1; n <= upTo; n++) {
    const { ranked, all } = rowsOfRound(tn, n, Infinity);
    const pts = new Map(ranked.map((r) => [r.pid, r.points]));
    const sums = {};
    for (const r of all) {
      const t = tn.rd[n].teams?.[r.pid] ?? tn.members[r.pid];
      if (t) (sums[t] ||= []).push(pts.get(r.pid) || 0);
    }
    for (const [t, v] of Object.entries(sums)) {
      const avg = v.reduce((a, b) => a + b, 0) / v.length;
      rows[t - 1].total += avg;
      rows[t - 1].rounds[n] = Math.round(avg * 10) / 10;
    }
  }
  rows.sort((a, b) => b.total - a.total || a.team - b.team);
  let place = 0;
  return rows.map((r, i) => {
    if (!i || Math.abs(rows[i - 1].total - r.total) > 1e-9) place = i + 1; // equal totals share a place
    return { team: r.team, points: Math.round(r.total * 10) / 10, rounds: r.rounds, place };
  });
}

function awards(tn, upTo, now) {
  const bugs = new Map();
  let clean = { v: 0, who: [] };
  const percentile = new Map(); // pid -> [{n, p}]
  for (let n = 1; n <= upTo; n++) {
    const { ranked } = rowsOfRound(tn, n, Infinity);
    for (const r of ranked) {
      bugs.set(r.pid, (bugs.get(r.pid) || 0) + r.bugs);
      if (r.mistakes === 0 && r.locks >= 1) {
        if (r.locks > clean.v) clean = { v: r.locks, who: [r] };
        else if (r.locks === clean.v) clean.who.push(r);
      }
      if (ranked.length >= 2) (percentile.get(r.pid) || percentile.set(r.pid, []).get(r.pid)).push((ranked.length - r.rank) / (ranked.length - 1));
    }
  }
  const nick = (pid) => (pid.startsWith('bot') ? BOTS.find((b) => b.id === pid).nickname : students(tn.code).find((s) => s.pid === pid)?.nickname || pid);
  const pick = (map) => {
    const top = Math.max(0, ...map.values());
    return top > 0 ? { value: top, players: [...map].filter(([, v]) => v === top).map(([pid]) => ({ player_id: pid, nickname: nick(pid) })) } : null;
  };
  const rise = new Map();
  for (const [pid, ps] of percentile) if (ps.length >= 2 && ps.at(-1) - ps[0] > 0) rise.set(pid, Math.round((ps.at(-1) - ps[0]) * 1000) / 1000);
  return {
    bug_hunter: pick(bugs),
    clean_run: clean.v ? { value: clean.v, players: clean.who.map((r) => ({ player_id: r.pid, nickname: r.nickname })) } : null,
    most_improved: pick(rise),
  };
}

// ---- views -------------------------------------------------------------------------------------------------------------
function studentView(tn, pid) {
  const now = nowS();
  if (!tn) return { rev: 0, state: 'none', round_no: 0, rounds: 0, level: null, starts_at: null, ends_at: null, server_now: now, you: {} };
  const rd = tn.rd[tn.round_no];
  const upTo = finishedRounds(tn);
  const mine = tn.attempts.filter((a) => a.round_no === tn.round_no && a.pid === pid);
  const rows = tn.round_no ? rowsOfRound(tn, tn.round_no, now).ranked : [];
  const me = rows.find((r) => r.pid === pid);
  const total = overall(tn, upTo, now).find((r) => r.pid === pid);
  const verified = mine.filter((a) => a.status === 'verified' && !tn.voids[`${pid}:${tn.round_no}`]);
  const done = tn.state === 'done';
  const finalRank = overall(tn, upTo, now).find((r) => r.pid === pid)?.rank ?? null;
  const aw = done ? awards(tn, upTo, now) : null;
  return {
    rev: tn.rev, state: tn.state, round_no: tn.round_no, rounds: tn.rounds, level: rd?.level ?? tn.level,
    starts_at: rd?.starts_at ?? null, ends_at: rd?.ends_at ?? null, server_now: now,
    you: {
      attempts_used: mine.length, attempts_left: Math.max(0, MAX_ATTEMPTS - mine.length),
      best_score: verified.length ? Math.max(...verified.map((a) => a.score)) : null,
      round_points: tn.state === 'round' ? null : me?.points ?? 0,
      total_points: total?.points ?? 0,
      rank: me?.rank ?? null,
      overall_rank: finalRank,
      awards: aw ? Object.entries(aw).filter(([, a]) => a?.players.some((p) => p.player_id === pid)).map(([k]) => k) : [],
      team: tn.teams ? tn.members[pid] ?? null : null,
    },
    teams: tn.teams ? teamStandings(tn, upTo).map(({ team, points, place }) => ({ team, points, place })) : null,
  };
}

/** The `tournament` block of the teacher summary. */
export function teacherBlock(code, topMistakes = []) {
  const tn = load(code);
  if (!tn) return null;
  const now = nowS();
  const rd = tn.rd[tn.round_no];
  const upTo = finishedRounds(tn);
  const roundResults = [];
  for (let n = 1; n <= (tn.state === 'round' ? tn.round_no : upTo); n++) { // the live round is in round_results too
    const ranked = rowsOfRound(tn, n, n === tn.round_no && tn.state === 'round' ? now : Infinity).ranked;
    roundResults.push({ round_no: n, level: tn.rd[n].level, placed: ranked.length, top: ranked.slice(0, 10)
      .map((r) => ({ place: r.rank, player_id: r.pid, nickname: r.nickname, score: r.score, locks: r.locks, mistakes: r.mistakes, points: r.points, joined_late: !!r.late })) });
  }
  const now_ = overall(tn, upTo, now);
  const prev = upTo > 1 ? overall(tn, upTo - 1, now) : [];
  const standings = now_.slice(0, 10).map((r) => {
    const p = prev.find((x) => x.pid === r.pid);
    return { place: r.rank, player_id: r.pid, nickname: r.nickname, points: r.points, movement: p ? p.rank - r.rank : 0 };
  });
  // fair-play flags per player and round (teacher only): { player_id: { "<round_no>": { left, fast, voided } } }
  const flags = {};
  for (let n = 1; n <= (tn.state === 'round' ? tn.round_no : upTo); n++) {
    for (const r of rowsOfRound(tn, n, now).all) {
      if (!(r.left > 0 || r.fast > 0 || r.voided)) continue;
      (flags[r.pid] ||= {})[n] = { left: r.left, fast: r.fast, voided: r.voided };
    }
  }
  let playing = 0;
  let finished = 0;
  if (tn.state === 'round') {
    for (const b of rd.bots) (b.finishAt <= now ? finished++ : playing++);
    for (const s of students(code)) {
      const mine = tn.attempts.filter((a) => a.round_no === tn.round_no && a.pid === s.pid);
      if (mine.some((a) => a.status === 'open')) playing++;
      else if (mine.some((a) => a.status === 'verified')) finished++;
    }
  }
  return {
    state: tn.state, rev: tn.rev, rounds: tn.rounds, round_s: tn.round_s, round_no: tn.round_no, level: rd?.level ?? tn.level,
    starts_at: rd?.starts_at ?? null, ends_at: rd?.ends_at ?? null, server_now: now, playing, finished,
    round_results: roundResults, standings, ...(tn.state === 'done' ? { awards: awards(tn, upTo, now) } : {}), flags,
    teams: tn.teams ? { ...teamsBlockOf(tn), standings: teamStandings(tn, upTo) } : null,
    top_mistakes: topMistakes.slice(0, 3),
  };
}

// ---- student endpoints -------------------------------------------------------------------------------------------------
export async function tournamentWatch(code, token, { since, signal } = {}) {
  const t0 = Date.now();
  for (;;) {
    const tn = load(code);
    if (!tn) { await sleep(150); return studentView(null); } // no tournament: { state: 'none' }, not a 404
    if (since == null || tn.rev > since || Date.now() - t0 > 2500) { await sleep(120); return studentView(tn, pidOf(token)); }
    await sleep(250);
    if (signal?.aborted) throw Object.assign(new Error('aborted'), { name: 'AbortError' });
  }
}

export async function tournamentPlay(code, token) {
  await sleep(200);
  const tn = load(code);
  if (!tn) throw fail(404, 'Phòng này chưa có giải đấu');
  const pid = pidOf(token);
  const now = nowS();
  const rd = tn.rd[tn.round_no];
  if (tn.state !== 'round') throw fail(409, 'Chưa có vòng nào đang diễn ra');
  if (now >= rd.ends_at - CUTOFF_S) throw fail(410, 'Đã hết thời gian bắt đầu lượt mới');
  if (now < rd.starts_at - COUNTDOWN_S) throw fail(409, 'Vòng chưa bắt đầu');
  const open = tn.attempts.find((a) => a.round_no === tn.round_no && a.pid === pid && a.status === 'open');
  if (open) {
    if (!open.served) tn.attempts.splice(tn.attempts.indexOf(open), 1); // a lost response: replaced, not counted
    else { open.status = 'abandoned'; open.score = 0; } // a reload: the open attempt is gone
  }
  const used = tn.attempts.filter((a) => a.round_no === tn.round_no && a.pid === pid).length;
  if (used >= MAX_ATTEMPTS) throw fail(409, `Bạn đã dùng hết ${MAX_ATTEMPTS} lượt trong vòng này`);
  const no = used + 1;
  tn.attempts.push({ round_no: tn.round_no, pid, no, status: 'open', served: false, left: 0, t0: now });
  save(tn);
  return {
    attempt_no: no, attempts_left: MAX_ATTEMPTS - no, run_id: `mock-t:${code}:${pid}:${tn.round_no}:${no}`, run_token: 'mock-ttoken',
    seed: hash(code + tn.round_no) >>> 0, level: rd.level, starts_at: rd.starts_at, ends_at: rd.ends_at,
  };
}

const parseRun = (id) => {
  const m = /^mock-t:([^:]+):(.+):(\d+):(\d+)$/.exec(id || '');
  return m ? { code: m[1], pid: m[2], round_no: +m[3], no: +m[4] } : null;
};
export const isTournamentRun = (id) => !!parseRun(id);

/** Called for every answer of a tournament run: the attempt now has served puzzles, and `left` keeps its highest value. */
export function noteAnswer(runId, body) {
  const r = parseRun(runId);
  const tn = r && read(TN(r.code));
  const a = tn?.attempts.find((x) => x.round_no === r.round_no && x.pid === r.pid && x.no === r.no);
  if (!a) return;
  a.served = true;
  a.left = Math.max(a.left || 0, Number(body.left) || 0);
  save(tn);
}

export async function tournamentFinish(id, body) {
  await sleep(500);
  const r = parseRun(id);
  const tn = r && load(r.code);
  const a = tn?.attempts.find((x) => x.round_no === r.round_no && x.pid === r.pid && x.no === r.no);
  if (!a) throw fail(404, 'Không tìm thấy lượt chơi');
  if (a.status !== 'open') throw fail(409, 'Lượt này đã được gửi trước đó');
  const rd = tn.rd[r.round_no];
  a.left = Math.max(a.left || 0, Number(body.left) || 0);
  if (nowS() > rd.ends_at + grace()) {
    a.status = 'late';
    a.score = 0;
    save(tn);
    throw fail(410, 'Lượt này đã quá hạn nên không được tính');
  }
  const moves = body.moves || [];
  const crash = moves.some((m) => m.t === 'end' && m.reason === 'crash');
  Object.assign(a, {
    status: 'verified', score: Math.max(0, Math.round(Number(body.client_score) || 0)), locks: moves.filter((m) => m.t === 'lock').length,
    mistakes: crash ? 2 : moves.some((m) => m.t === 'lock') ? 1 : 0, bugs: moves.filter((m) => m.t === 'bugfix').length, t1: nowS(),
  });
  save(tn);
  return { status: 'verified', score: a.score, locks: a.locks, mistakes: a.mistakes, bugs_fixed: a.bugs, best_streak: Math.min(a.locks, 6), duration_s: Math.max(1, Math.round(a.t1 - a.t0)), rank: null };
}

// ---- teacher endpoints -------------------------------------------------------------------------------------------------
const needKey = (key) => { if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng'); };
const view = (code) => teacherBlock(code);

export async function tournamentCreate(code, key, body, meta) {
  await sleep(200);
  needKey(key);
  if (meta.names === 'free') throw fail(409, 'Giải đấu cần tên ngẫu nhiên: hãy tạo phòng mới');
  if (read(TN(code))) throw fail(409, 'Phòng này đã có giải đấu');
  const rounds = Math.min(5, Math.max(1, Number(body.rounds) || 3));
  const round_s = Number(qs().get('tround')) || Number(body.round_s) || 300;
  const teams = [2, 3, 4].includes(Number(body.teams)) ? Number(body.teams) : 0;
  write(TN(code), { code, state: 'lobby', rounds, round_s, round_no: 0, rev: 1, level: meta.level, rd: {}, attempts: [], voids: {},
    teams, pick: body.team_pick === 'teacher' ? 'teacher' : 'random', members: {} });
  return view(code);
}

export async function tournamentTeams(code, key, body) {
  await sleep(150);
  needKey(key);
  const tn = load(code);
  if (!tn) throw fail(404, 'Phòng này chưa có giải đấu');
  if (tn.state !== 'lobby') throw fail(409, 'Chỉ đổi cách chia đội được trước vòng 1');
  tn.teams = [2, 3, 4].includes(Number(body.teams)) ? Number(body.teams) : 0;
  tn.pick = body.team_pick === 'teacher' ? 'teacher' : 'random';
  tn.members = {};
  placeNewcomers(tn);
  bump(tn);
  save(tn);
  return view(code);
}

/** The final plays real 1v1 matches: the mock never offers it (its teacher block has no `final`). */
export async function tournamentFinal() {
  throw Object.assign(new Error('Chung kết cần máy chủ thật'), { status: 409 });
}

export async function tournamentTeam(code, key, body) {
  await sleep(120);
  needKey(key);
  const tn = load(code);
  if (!tn) throw fail(404, 'Phòng này chưa có giải đấu');
  if (!tn.teams) throw fail(409, 'Giải đấu này không chia đội');
  if (!['lobby', 'results'].includes(tn.state)) throw fail(409, 'Chỉ chuyển đội được giữa các vòng');
  const team = body.team == null ? null : Number(body.team);
  if (team == null && !(tn.pick === 'teacher' && tn.round_no === 0)) throw fail(422, 'Người chơi phải ở trong một đội');
  if (team != null && !(team >= 1 && team <= tn.teams)) throw fail(422, 'Không có đội này');
  if (!everyone(tn).some((p) => p.pid === body.player_id)) throw fail(404, 'Không tìm thấy người chơi này');
  if (team == null) delete tn.members[body.player_id];
  else tn.members[body.player_id] = team;
  bump(tn);
  save(tn);
  return view(code);
}

export async function tournamentRound(code, key, body, meta) {
  await sleep(200);
  needKey(key);
  const tn = load(code);
  if (!tn) throw fail(404, 'Phòng này chưa có giải đấu');
  if (!['lobby', 'results'].includes(tn.state) || tn.round_no >= tn.rounds) throw fail(409, 'Chưa thể bắt đầu vòng mới');
  const problem = teamProblem(teamsBlockOf(tn), tn.round_no);
  if (problem) throw fail(409, problem);
  const level = body.level || meta.level;
  const n = tn.round_no + 1;
  const starts_at = nowS() + COUNTDOWN_S;
  tn.rd[n] = { level, starts_at, ends_at: starts_at + tn.round_s, bots: genBots(tn, n, starts_at, tn.round_s, level), teams: { ...tn.members } };
  tn.round_no = n;
  tn.state = 'round';
  bump(tn);
  save(tn);
  return view(code);
}

export async function tournamentEndRound(code, key) {
  await sleep(150);
  needKey(key);
  const tn = load(code);
  if (!tn || tn.state !== 'round') throw fail(409, 'Không có vòng nào đang diễn ra');
  tn.rd[tn.round_no].ends_at = nowS();
  bump(tn);
  save(tn);
  return view(code);
}

export async function tournamentVoid(code, key, body) {
  await sleep(120);
  needKey(key);
  const tn = load(code);
  if (!tn) throw fail(404, 'Phòng này chưa có giải đấu');
  if (tn.state === 'done') throw fail(409, 'Giải đấu đã kết thúc');
  const k = `${body.player_id}:${body.round_no}`;
  if (body.undo) delete tn.voids[k];
  else tn.voids[k] = true;
  bump(tn);
  save(tn);
  return view(code);
}

export async function tournamentDone(code, key) {
  await sleep(150);
  needKey(key);
  const tn = load(code);
  if (!tn || !['lobby', 'results'].includes(tn.state)) throw fail(409, 'Chưa thể kết thúc giải đấu');
  tn.state = 'done';
  bump(tn);
  save(tn);
  return view(code);
}
