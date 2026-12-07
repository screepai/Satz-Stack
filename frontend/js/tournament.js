// Classroom tournament, student side (docs/tournament.md sections 3, 5, 7, 12). Presentation and thin API glue only:
// the server owns the clock, the scores and the places. Flow: join -> waiting -> 3-2-1 -> the normal Wort Rescue game
// dealt from the server's seed -> result card (retry until the cut-off) -> round summary -> waiting -> final place.
// main.js starts the game (hooks.startRun) and calls attemptEnded() when an attempt is over. After a reload the open
// attempt carries on from this tab's save (runsave.js, hooks.resumeRun); without one, play abandons it (section 5).
import * as api from './api.js';
import { el, toast, confirmDialog, anim, EASE, reducedMotion, wait } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { showStrip, setMode, setStreak } from './strip.js';
import * as L from './tournament-logic.js';
import * as RunSave from './runsave.js';
import { AWARDS, awardShape, fairLine, paintTimer, placeBlock, teamChip, teamPoints, timerBlock } from './tournament-ui.js';

const $ = (id) => document.getElementById(id);

let hooks = { show() {}, home() {}, startRun() {}, resumeRun() {}, timeUp() {}, dropFreeGame() {}, playFinal() {}, leaveFinal() {}, getStudent: () => null };
export function initTournament(h) {
  hooks = { ...hooks, ...h };
}

let S = null; // the student's tournament session (null when not in a tournament)

const store = () => {
  try {
    return window.sessionStorage;
  } catch {
    return { getItem: () => null, setItem() {}, removeItem() {} };
  }
};

// ---- entry / exit ---------------------------------------------------------------------------------------------------
/** One GET right after joining: a view means the room has a tournament; any error means free play. */
export async function probe(code, token) {
  try {
    const v = await api.tournamentWatch(code, token);
    return v && v.state !== 'none' ? v : null; // {state: 'none'}: the room has no tournament (yet)
  } catch {
    return null;
  }
}

/** Joined a room that has a tournament: show its screens instead of free play. */
export function enter(student, view) {
  leave();
  S = {
    code: student.code, token: student.player_token, nickname: student.nickname, level: student.level,
    view: null, offset: 0, ctl: new AbortController(), stopped: false,
    scene: 'wait', // wait | count | starting | play | result
    handled: 0, // the round whose first attempt was started (or deliberately left to the student)
    attempt: null, result: null, gone: '', sig: '', timers: new Set(), countTok: 0, counter: L.createLeftCounter(), timeUpSent: false,
  };
  const mine = S;
  mine.onVis = () => { if (document.hidden && mine.scene === 'play') mine.counter.event('hidden', Date.now()); };
  mine.onBlur = () => { if (mine.scene === 'play') mine.counter.event('blur', Date.now()); };
  document.addEventListener('visibilitychange', mine.onVis);
  window.addEventListener('blur', mine.onBlur);
  mine.ticker = setInterval(tick, 250);
  applyView(view);
  void loop(mine);
}

/** Back to home / another screen: stop every loop and listener. */
export function leave() {
  stopWatchForStart();
  if (!S) return;
  const mine = S;
  S = null;
  mine.stopped = true;
  mine.ctl.abort();
  clearInterval(mine.ticker);
  document.removeEventListener('visibilitychange', mine.onVis);
  window.removeEventListener('blur', mine.onBlur);
  const bar = $('strip-round');
  if (bar) bar.hidden = true;
}

export const active = () => !!S;

// A student who joined before the teacher started a tournament plays free Wort Rescue; ask now and then whether one has begun.
let startWatch = null;
export function watchForStart(student) {
  stopWatchForStart();
  const token = student.player_token;
  let busy = false;
  startWatch = setInterval(async () => {
    const cur = hooks.getStudent();
    if (S || !cur || cur.player_token !== token) return stopWatchForStart();
    if (busy || document.hidden) return;
    busy = true;
    try {
      const view = await probe(cur.code, token);
      if (!view || S || startWatch == null) return;
      if (document.body.classList.contains('modal-open') || $('dialog-root')?.children.length) return; // not in the middle of a puzzle: next round of asking
      stopWatchForStart();
      hooks.dropFreeGame();
      enter(cur, view);
    } finally {
      busy = false;
    }
  }, 8000);
}
function stopWatchForStart() {
  clearInterval(startWatch);
  startWatch = null;
}

// ---- the long-poll ----------------------------------------------------------------------------------------------------
async function loop(mine) {
  while (S === mine && !mine.stopped) {
    const t0 = Date.now();
    try {
      const v = await api.tournamentWatch(mine.code, mine.token, { since: mine.view?.rev, signal: mine.ctl.signal });
      if (S !== mine) return;
      if (!v) { await wait(300); continue; } // 204: the client was thought gone; just ask again
      const same = v.rev === mine.view?.rev;
      applyView(v);
      if (same && Date.now() - t0 < 200) await wait(500); // an answer that came back at once with nothing new: do not spin
    } catch (e) {
      if (S !== mine) return;
      if ([403, 404, 410].includes(e.status)) {
        mine.gone = e.status === 403 ? 'Bạn không còn trong phòng này.' : 'Phòng hoặc giải đấu này không còn nữa.';
        mine.countTok++;
        if (mine.scene === 'play') {
          if (!mine.timeUpSent) {
            mine.timeUpSent = true;
            hooks.timeUp();
          }
        } else {
          if (mine.scene === 'final') hooks.leaveFinal();
          mine.scene = 'wait';
          render(true);
        }
        return;
      }
      await wait(2000);
    }
  }
}

const nowS = () => L.serverNow(S.offset);

function applyView(v) {
  if (!S || !v) return;
  S.offset = L.clockOffset(v.server_now, Date.now());
  S.view = v;
  route();
}

async function refreshView() {
  const mine = S;
  try {
    const v = await api.tournamentWatch(mine.code, mine.token, { since: 0 });
    if (S === mine) applyView(v);
  } catch {
    /* the long-poll catches up */
  }
}

// ---- deciding what to show --------------------------------------------------------------------------------------------
function route() {
  const v = S.view;
  if (!v || S.scene === 'play' || S.scene === 'count' || S.scene === 'starting' || S.scene === 'final') return; // the game, the countdown, a request or the final owns the screen
  if (v.state === 'round' && S.handled !== v.round_no) {
    S.handled = v.round_no;
    S.result = null;
    S.attempt = null;
    if (resumeSaved(S, v)) return;
    const used = v.you?.attempts_used || 0;
    if (used === 0 && L.attemptGate(v, nowS()).ok) {
      void startRound();
      return;
    }
    if (L.takeLostMarker(store(), { code: S.code, round_no: v.round_no })) {
      toast('Lượt chơi trước đã mất khi tải lại trang.', 5200);
    }
    S.scene = 'result'; // a reload mid-round (attempts used) or a late join: the card says what is possible
  } else if (v.state !== 'round') {
    if (RunSave.load()?.run?.tournament) RunSave.clear(); // the round is over: the saved attempt cannot go on
    if (v.round_no && L.takeLostMarker(store(), { code: S.code, round_no: v.round_no })) {
      toast('Lượt chơi trước đã mất khi tải lại trang.', 5200);
    }
    S.scene = 'wait';
  }
  render();
}

/** This tab was reloaded in the middle of an attempt of this round: carry the same run on (docs/tournament.md 16.2). */
function resumeSaved(mine, v) {
  const saved = RunSave.load();
  const t = saved?.run?.tournament;
  if (!t || t.code !== mine.code) return false;
  if (t.round_no !== v.round_no || !v.ends_at || nowS() >= v.ends_at) {
    RunSave.clear();
    return false;
  }
  mine.counter.reset();
  mine.timeUpSent = false;
  mine.attempt = t.attempt;
  mine.result = null;
  mine.scene = 'play';
  paintBar();
  hooks.resumeRun({ ...saved.run, extra: () => ({ left: mine.counter.count }) }, saved);
  return true;
}

async function startRound() {
  const v = S.view;
  if (nowS() < v.starts_at) return runCountdown();
  return beginAttempt(); // a late joiner starts at once: no countdown
}

// ---- screens ------------------------------------------------------------------------------------------------------------
function showScreen() {
  hooks.show('screen-tournament');
  showStrip(true, { back: confirmLeave, backLabel: 'Rời giải đấu' });
  setMode(`GIẢI ĐẤU · ${S.code}`);
  setStreak(null);
}

async function confirmLeave() {
  const ch = await confirmDialog({
    title: 'Rời giải đấu?',
    text: 'Bạn sẽ thoát khỏi phòng. Điểm đã được ghi vẫn được giữ.',
    buttons: [{ label: 'Rời phòng', value: 'go', variant: 'danger' }, { label: 'Ở lại', value: 'no', variant: 'ghost' }],
  });
  if (ch === 'go') hooks.home();
}

const nickChip = () => el('span', { class: 'tn-nick', text: S.nickname });
/** The nickname, and the student's team in team mode. */
const whoRow = () => {
  const team = S.view?.teams ? S.view.you?.team : null;
  return team ? el('div', { class: 'tn-who' }, nickChip(), teamChip(team)) : nickChip();
};
/** Team mode: where the student's team stands after the rounds played so far. */
function teamLine(v) {
  const mine = v.teams?.find((t) => t.team === v.you?.team);
  if (!mine || !v.round_no) return null;
  return el('div', { class: 'tn-sum' },
    el('p', { class: 'tn-sum-h', text: 'Đội của bạn' }),
    el('div', { class: 'tn-sum-row' }, placeBlock(mine.place, 'is-big'),
      el('dl', { class: 'tn-tiles' }, tile('Điểm đội', teamPoints(mine.points)))));
}
function timerNode() {
  const t = timerBlock();
  S.timers.add({ node: t });
  if (S.view?.ends_at) paintTimer(t, S.view.ends_at, nowS());
  return t;
}
function primary(label, onclick) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'button';
  k.dataset.autofocus = '1';
  k.addEventListener('click', onclick);
  return k;
}
const tile = (label, value) => el('div', { class: 'tn-tile' }, el('dt', { text: label }), el('dd', { text: value }));

function render(force = false) {
  if (!S || S.scene === 'play' || S.scene === 'count' || S.scene === 'starting' || S.scene === 'final') return;
  const v = S.view;
  if (!v && !S.gone) return;
  const gate = v?.state === 'round' ? L.attemptGate(v, nowS()) : null;
  const sig = JSON.stringify([S.scene, S.gone, v?.state, v?.round_no, v?.rounds, v?.you, v?.teams, v?.final, S.result && { ...S.result, retry: undefined }, gate?.reason, S.attempt?.no]);
  if (!force && sig === S.sig && !$('screen-tournament').hidden) return;
  const prev = S.sig ? JSON.parse(S.sig) : null;
  const first = !prev || prev[0] !== S.scene || prev[2] !== v?.state || !!prev[7]?.you !== !!v?.final?.you;
  S.sig = sig;
  S.timers.clear();
  const card = S.gone ? goneCard() : v.final?.you ? finalCard(v.final.you) : v.state === 'done' ? doneCard() : v.state === 'round' ? attemptCard(gate) : waitCard();
  $('tn-body').replaceChildren(card);
  if ($('screen-tournament').hidden) showScreen();
  if (first) (card.querySelector('[data-autofocus]') || card.querySelector('h1'))?.focus({ preventScroll: true });
  tick();
}

function goneCard() {
  return el('section', { class: 'tn-card' },
    el('h1', { class: 'tn-title', tabindex: '-1', text: S.gone }),
    el('div', { class: 'tn-actions' }, primary('Về màn hình chính', () => hooks.home())));
}

/** Lobby, or between rounds: the nickname block, the round, a waiting line, the round summary when there is one. */
function waitCard() {
  const v = S.view;
  const lobby = v.state === 'lobby' || !v.round_no;
  const more = v.round_no < v.rounds;
  return el('section', { class: 'tn-card', 'aria-labelledby': 'tn-h' },
    whoRow(),
    el('h1', { id: 'tn-h', class: 'tn-title', tabindex: '-1', text: lobby ? 'Chưa bắt đầu' : `Vòng ${v.round_no}/${v.rounds}` }),
    lobby ? null : roundSummary(v),
    lobby ? null : teamLine(v),
    finalLine(v),
    el('p', { class: 'tn-wait', role: 'status', text: lobby ? 'Đang chờ giáo viên…' : more ? 'Đang chờ giáo viên bắt đầu vòng tiếp theo…' : 'Đang chờ giáo viên kết thúc giải đấu…' }),
    fairLine());
}

// ---- the 1v1 final (docs/tournament.md 16.4) ---------------------------------------------------------------------------
/** What the class sees of the final: who plays, then who won (and the exhibition against Misaki). */
function finalLine(v) {
  const f = v?.final;
  if (!f) return null;
  const [a, b] = f.players;
  const text = f.state === 'live' ? `Chung kết: ${a} đấu với ${b}`
    : f.state === 'over' && f.winner ? `${f.winner} thắng chung kết`
      : f.state === 'over' ? `Chung kết ${a} – ${b}: hòa` : null;
  if (!text) return null;
  const show = f.show?.state === 'live' ? `${f.winner} đang đấu với Misaki`
    : f.show?.state === 'over' && f.show.winner ? (f.show.winner === 'misaki' ? 'Misaki thắng trận giao hữu' : `${f.winner} thắng Misaki!`)
      : f.show?.state === 'over' ? 'Trận với Misaki: hòa' : null;
  return el('div', { class: 'tn-final-line' }, el('p', { class: 'tn-sum-h', text: 'Chung kết 1v1' }), el('p', { class: 'tn-wait', text }),
    show ? el('p', { class: 'tn-note', text: show }) : null);
}

/** This student plays the final (or the exhibition against Misaki): one button into the normal 1v1 screen. */
function finalCard(you) {
  const show = you.kind === 'show';
  return el('section', { class: 'tn-card', 'aria-labelledby': 'tn-h' },
    whoRow(),
    el('h1', { id: 'tn-h', class: 'tn-title', tabindex: '-1', text: show ? 'Trận với Misaki' : 'Bạn vào chung kết!' }),
    el('p', { class: 'tn-wait', text: `Đối thủ: ${you.opponent}` }),
    el('p', { class: 'tn-note', text: show ? 'Trận giao hữu trước cả lớp: kết quả không đổi bục vinh danh.' : 'Trận đối kháng 1v1 theo luật thường. Người thắng giành hạng nhất, người thua hạng nhì.' }),
    el('div', { class: 'tn-actions' }, primary('Vào trận', () => enterFinal(you))));
}

function enterFinal(you) {
  const mine = S;
  mine.scene = 'final';
  hooks.playFinal({
    ticket: you.ticket, level: you.level, nickname: mine.nickname, misaki: you.kind === 'show' ? 1 : null, room: mine.code,
    onExit: () => {
      if (S !== mine) return;
      mine.scene = 'wait';
      mine.sig = '';
      showScreen();
      render(true);
      void refreshView();
    },
  });
}

const rankBox = (n) => el('div', { class: 'tn-rankbox' }, el('span', { class: 'tn-score-l', text: 'Hạng' }), placeBlock(n, 'is-big'));

/** After a round: points, place and the running total. */
function roundSummary(v) {
  const y = v.you || {};
  const placed = y.rank != null;
  return el('div', { class: 'tn-sum' },
    el('p', { class: 'tn-sum-h', text: `Vòng ${v.round_no} xong` }),
    placed
      ? el('div', { class: 'tn-sum-row' }, rankBox(y.rank),
        el('dl', { class: 'tn-tiles' }, tile('Điểm vòng', `+${y.round_points ?? 0}`), tile('Tổng điểm', String(y.total_points ?? 0))))
      : el('p', { class: 'tn-note', text: 'Bạn chưa có lượt hợp lệ nào ở vòng này.' }));
}

/** A round is running and the student is not in a game: the last attempt's result, or what is possible now. */
function attemptCard(gate) {
  const v = S.view;
  const y = v.you || {};
  const r = S.result;
  const left = y.attempts_left;
  const title = S.attempt ? `Lượt ${S.attempt.no}/${S.attempt.total}` : `Vòng ${v.round_no}/${v.rounds}`;
  const kids = [
    el('div', { class: 'tn-head' }, whoRow(), timerNode()),
    el('h1', { id: 'tn-h', class: 'tn-title', tabindex: '-1', text: title }),
  ];
  if (S.attempt) kids.push(el('p', { class: 'tn-round', text: `Vòng ${v.round_no}/${v.rounds}` }));
  if (r) {
    kids.push(el('div', { class: 'tn-score' },
      el('span', { class: 'tn-score-l', text: 'ĐIỂM LƯỢT NÀY' }),
      el('b', { class: 'tn-score-n', text: r.pending ? String(r.score) : r.status === 'verified' ? String(r.score) : '0' })));
    if (r.pending) kids.push(el('p', { class: 'tn-note', role: 'status', text: 'Đang xác minh lượt chơi trên máy chủ…' }));
    else if (r.error) kids.push(el('p', { class: 'tn-note', role: 'alert' }, icon('alert', { size: 16 }), el('span', { text: r.error })),
      r.retry ? el('div', { class: 'tn-actions' }, el('button', { class: 'btn', type: 'button', text: 'Thử lại', onclick: r.retry })) : null);
    else if (r.status !== 'verified') kids.push(el('p', { class: 'tn-note', role: 'status', text: r.reason === 'puzzle_skipped' ? 'Ván này đã được chơi ở hai tab, hoặc một câu đã trả lời bị hỏi lại sau khi tải trang, nên không xác minh được.' : 'Không xác minh được lượt này nên không tính điểm.' }));
  }
  kids.push(el('dl', { class: 'tn-tiles' },
    tile('Điểm tốt nhất', y.best_score != null ? String(y.best_score) : '–'),
    tile('Hạng', y.rank != null ? `#${y.rank}` : '–'),
    tile('Lượt còn lại', typeof left === 'number' ? String(left) : '–')));
  const act = el('div', { class: 'tn-actions' });
  if (gate?.ok && !(r?.pending)) act.append(primary(typeof left === 'number' ? `Chơi lại (còn ${left} lượt)` : 'Chơi', () => beginAttempt()));
  else if (gate && !gate.ok) {
    act.append(el('p', { class: 'tn-note', role: 'status', text: gate.reason === 'cap' ? 'Bạn đã dùng hết lượt chơi của vòng này.' : gate.reason === 'closed' ? 'Hết giờ. Đang chốt kết quả…' : 'Hết giờ bắt đầu lượt mới' }));
  }
  kids.push(act, fairLine());
  return el('section', { class: 'tn-card', 'aria-labelledby': 'tn-h' }, ...kids);
}

function doneCard() {
  const y = S.view.you || {};
  const placed = y.overall_rank != null && (y.total_points || 0) > 0;
  const mine = (y.awards || []).filter((k) => AWARDS[k]);
  return el('section', { class: 'tn-card', 'aria-labelledby': 'tn-h' },
    whoRow(),
    el('h1', { id: 'tn-h', class: 'tn-title', tabindex: '-1', text: 'Giải đấu đã kết thúc' }),
    teamLine(S.view),
    placed
      ? el('div', { class: 'tn-sum' },
        el('p', { class: 'tn-sum-h', text: 'Hạng chung cuộc' }),
        el('div', { class: 'tn-sum-row' }, placeBlock(y.overall_rank, 'is-big'), el('dl', { class: 'tn-tiles' }, tile('Tổng điểm', String(y.total_points)))))
      : el('p', { class: 'tn-note', text: 'Bạn chưa có điểm trong giải đấu này.' }),
    finalLine(S.view),
    mine.length
      ? el('div', { class: 'tn-awards' }, el('p', { class: 'tn-sum-h', text: 'Giải thưởng của bạn' }),
        ...mine.map((k) => el('div', { class: 'tn-award' }, awardShape(k), el('span', { text: AWARDS[k].label }))))
      : null,
    el('div', { class: 'tn-actions' }, primary('Về màn hình chính', () => hooks.home())));
}

// ---- countdown ------------------------------------------------------------------------------------------------------------
function paintStep(box, step) {
  box.dataset.step = String(step);
  box.textContent = step === 0 ? 'LOS!' : String(step);
  box.setAttribute('aria-label', step === 0 ? 'Bắt đầu' : String(step));
  if (reducedMotion()) return;
  anim(box, [{ transform: 'translateY(-36px)', opacity: 0 }, { transform: 'translateY(0)', opacity: 1 }], { duration: 280, easing: EASE.out });
}

async function runCountdown() {
  const mine = S;
  const tok = ++mine.countTok;
  const alive = () => S === mine && mine.countTok === tok;
  mine.scene = 'count';
  const v = mine.view;
  const box = el('div', { class: 'tn-count', role: 'status', 'data-step': '' });
  const card = el('section', { class: 'tn-card tn-card-count', 'aria-label': 'Đếm ngược' },
    nickChip(), el('p', { class: 'tn-round', text: `Vòng ${v.round_no}/${v.rounds}` }), box, fairLine());
  $('tn-body').replaceChildren(card);
  mine.sig = '';
  showScreen();
  let shown;
  let asked = null;
  const roundStillOpen = () => mine.view?.state === 'round' && nowS() < mine.view.ends_at;
  for (;;) {
    if (!alive()) return;
    if (!roundStillOpen()) {
      mine.scene = mine.view?.state === 'round' ? 'result' : 'wait';
      route();
      return;
    }
    const step = L.countdownStep(mine.view.starts_at, nowS());
    if (step !== shown) {
      shown = step;
      if (step !== null) paintStep(box, step);
      if (step !== null && !asked) asked = requestAttempt(mine); // the server lets a run start from 3 s before
    }
    if (step === 0) break;
    await wait(80);
  }
  const [out] = await Promise.all([asked || requestAttempt(mine), wait(650)]); // LOS! stays on screen for a beat
  if (!alive()) return;
  if (!roundStillOpen()) {
    mine.scene = mine.view?.state === 'round' ? 'result' : 'wait';
    route();
    return;
  }
  startFromRun(mine, out);
}

// ---- attempts ---------------------------------------------------------------------------------------------------------------
async function requestAttempt(mine) {
  try {
    return { r: await api.tournamentPlay(mine.code, mine.token) };
  } catch (e) {
    return { e };
  }
}

/** The "Chơi lại" button, a late join, or a reload: no countdown. */
async function beginAttempt() {
  const mine = S;
  if (!mine || mine.scene === 'starting') return;
  mine.scene = 'starting';
  const out = await requestAttempt(mine);
  if (S !== mine) return;
  startFromRun(mine, out);
}

function startFromRun(mine, { r, e }) {
  if (S !== mine || mine.gone) return;
  if (e) {
    mine.scene = 'result';
    mine.result = null;
    if (e.status === 409 || e.status === 410) toast(e.status === 410 ? 'Hết giờ bắt đầu lượt mới' : e.message);
    else toast('Không bắt đầu được lượt chơi: ' + e.message);
    void refreshView();
    render(true);
    return;
  }
  const v = mine.view;
  // a page that was reloaded in the middle of an attempt: the open attempt is gone and a new one has just started
  if (L.takeLostMarker(store(), { code: mine.code, round_no: v.round_no })) {
    toast(`Lượt chơi đã mất khi tải lại trang: bắt đầu lượt mới (còn ${r.attempts_left} lượt)`, 5200);
  }
  L.markAttemptOpen(store(), { code: mine.code, round_no: v.round_no });
  mine.counter.reset();
  mine.timeUpSent = false;
  mine.attempt = { no: r.attempt_no, ...L.attemptLabel(r.attempt_no, r.attempts_left) };
  mine.result = null;
  if (r.ends_at) mine.view = { ...v, starts_at: r.starts_at ?? v.starts_at, ends_at: r.ends_at };
  mine.scene = 'play';
  paintBar();
  hooks.startRun({
    id: r.run_id, token: r.run_token, seed: r.seed >>> 0, level: r.level || v.level || mine.level, kind: 'race', race: null,
    nickname: mine.nickname, tournament: { code: mine.code, round_no: v.round_no, attempt: mine.attempt },
    extra: () => ({ left: mine.counter.count }),
  });
}

/** The header strip: the round timer and "Lượt N/5". Visible only while the game screen is up. */
function paintBar() {
  const bar = $('strip-round');
  if (!bar || !S || S.scene !== 'play') return;
  const t = timerBlock();
  S.barTimer = t;
  bar.replaceChildren(t, el('span', { class: 'tn-att', text: `Lượt ${S.attempt.no}/${S.attempt.total}` }));
  paintTimer(t, S.view.ends_at, nowS());
  bar.hidden = false;
}
export function syncBar(screenId) {
  const bar = $('strip-round');
  if (!bar) return;
  if (S && S.scene === 'play' && screenId === 'screen-game') {
    if (bar.hidden || !bar.firstChild) paintBar();
    bar.hidden = false;
  } else bar.hidden = true;
}

/** main.js: an attempt is over (crash, no room, quit or time up). The move log is handed over here and sent to finish. */
export function attemptEnded({ run, moves, score }) {
  const mine = S;
  if (!mine) return;
  L.clearAttemptMarker(store());
  mine.scene = 'result';
  if (!run || mine.gone) { // the game or room was already gone: just show where the student stands
    mine.result = null;
    const bar = $('strip-round');
    if (bar) bar.hidden = true;
    render(true);
    showScreen();
    if (!mine.gone) void refreshView();
    return;
  }
  mine.result = { pending: true, score: score | 0 };
  mine.sig = '';
  const bar = $('strip-round');
  if (bar) bar.hidden = true;
  render(true);
  showScreen();
  void sendFinish(mine, run, moves, score | 0, mine.view?.round_no);
}

async function sendFinish(mine, run, moves, score, roundNo) {
  const stale = () => S !== mine || mine.gone || mine.view?.round_no !== roundNo;
  try {
    const res = await api.finishRun(run.id, { run_token: run.token, moves, client_score: score, left: mine.counter.count });
    if (stale()) return;
    mine.result = { score: res.score ?? score, status: res.status, reason: res.reason, locks: res.locks, mistakes: res.mistakes };
  } catch (e) {
    if (stale()) return;
    const msg = { 403: 'Mã ván chơi không hợp lệ nên không gửi được kết quả.', 409: 'Lượt này đã được gửi trước đó.', 410: 'Lượt này đã quá hạn nên không được tính.' }[e.status];
    mine.result = { score, status: 'failed', error: msg || 'Chưa gửi được kết quả: ' + e.message, retry: msg ? null : () => { if (stale()) return; mine.result = { pending: true, score }; render(true); void sendFinish(mine, run, moves, score, roundNo); } };
  }
  if (stale()) return;
  render(true);
  if (mine.result?.status !== 'failed') await refreshView();
}

// ---- the clock ---------------------------------------------------------------------------------------------------------------
function tick() {
  if (!S?.view) return;
  const v = S.view;
  const now = nowS();
  if (v.ends_at) {
    for (const t of S.timers) {
      if (!t.node.isConnected) S.timers.delete(t);
      else paintTimer(t.node, v.ends_at, now);
    }
    if (S.barTimer?.isConnected) paintTimer(S.barTimer, v.ends_at, now);
  }
  if (S.scene === 'play' && v.ends_at && now >= v.ends_at && !S.timeUpSent) {
    S.timeUpSent = true;
    hooks.timeUp(); // main ends the attempt with a "quit" move and calls attemptEnded
  }
  if (S.scene === 'result' || S.scene === 'wait') render(); // the retry button turns into "Hết giờ bắt đầu lượt mới" at the cut-off
}
