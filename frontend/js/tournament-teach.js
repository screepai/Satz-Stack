// Classroom tournament, teacher side (docs/tournament.md sections 3, 7, 12): the panel on top of the teacher dashboard.
// It reads the `tournament` block of the summary the dashboard already watches and posts the teacher actions. Flags and
// voids live only in the fair-play panel, which is never drawn in full-screen (projector) mode.
import * as api from './api.js';
import { el, toast, confirmDialog, anim, EASE, reducedMotion } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import * as L from './tournament-logic.js';
import { AWARDS, awardShape, paintTimer, placeBlock, segmented, timerBlock } from './tournament-ui.js';
import { LEVEL_NAME, LEVELS } from './rank-ui.js';
import { TOPIC_NAMES } from './pieces.js';

const $ = (id) => document.getElementById(id);

let T = null;

const levelOptions = () => LEVELS.map((v) => ({ value: v, label: LEVEL_NAME[v] }));

// ---- mount / unmount ---------------------------------------------------------------------------------------------------------
/** ctx: { code, key, names, refresh } - refresh() asks the dashboard watcher for a new snapshot. */
export function mountTeach(ctx) {
  unmountTeach();
  T = { ...ctx, tn: null, stageKey: '', refs: null, offset: 0, setup: null, level: null, fairOpen: false, fairSig: '', roomLevel: 'easy' };
  T.ticker = setInterval(tick, 250);
  $('tp-tn-body').replaceChildren();
  $('tp-tn-fair').replaceChildren();
  $('tp-tn-meta').textContent = '';
  build();
}
export function unmountTeach() {
  if (!T) return;
  clearInterval(T.ticker);
  T = null;
}
/** Full-screen = the projector: the fair-play panel disappears and nothing about flags is drawn. */
export function syncFs() {
  const w = $('tp-tn-fair');
  if (w) w.hidden = !!document.fullscreenElement;
}

/** Called with every dashboard snapshot. */
export function renderTeach(summary) {
  if (!T) return;
  if (summary.names) T.names = summary.names;
  T.roomLevel = summary.level || T.roomLevel;
  T.recent = summary.recent || [];
  T.setId = summary.set_id || '';
  const tn = normalizeBlock(summary);
  T.tn = tn;
  if (tn) T.offset = L.clockOffset(tn.server_now, Date.now());
  const stage = stageOf(tn);
  if (stage !== T.stageKey) build();
  update();
}

const stageOf = (tn) => (tn ? `${tn.state}:${tn.round_no}` : T.setup ? 'setup' : `none:${T.names}:${!!T.setId}`);

const now = () => L.serverNow(T.offset);

/** The server's `summary.tournament` block (absent without a tournament) -> the shape the views use:
 *  place -> rank, movement -> move, joined_late -> late, and flags {player_id: {round_no: {left, fast, voided}}} -> a list with nicknames. */
export function normalizeBlock(s) {
  const b = s.tournament;
  if (!b) return null;
  const names = new Map();
  for (const p of s.players || []) names.set(p.player_id, p.nickname);
  for (const r of b.round_results || []) for (const p of r.top || []) names.set(p.player_id, p.nickname);
  for (const p of b.standings || []) names.set(p.player_id, p.nickname);
  const row = (p) => ({ ...p, rank: p.place ?? p.rank, late: p.joined_late ?? p.late, move: p.movement ?? p.move });
  const fair = Object.entries(b.flags || {}).map(([pid, rounds]) => ({
    player_id: pid, nickname: names.get(pid) || pid,
    rounds: Object.entries(rounds || {}).map(([n, v]) => ({ round_no: Number(n), left: 0, fast: 0, voided: false, ...v }))
      .filter((r) => L.fairRoundShown(r, b.state, b.round_no)).sort((x, y) => x.round_no - y.round_no),
  })).filter((p) => p.rounds.length);
  return {
    ...b,
    players: s.totals?.players ?? s.players?.length ?? 0,
    round_results: (b.round_results || []).map((r) => ({ ...r, top: (r.top || []).map(row) })),
    standings: (b.standings || []).map(row),
    fair_play: fair,
  };
}

// ---- actions -------------------------------------------------------------------------------------------------------------------
async function act(btn, fn, failText) {
  if (!T || btn?.disabled) return;
  if (btn) {
    btn.disabled = true;
    btn.dataset.busy = '1';
  }
  try {
    await fn();
    T?.refresh();
  } catch (e) {
    toast(`${failText}: ${e.message}`, 4200);
  } finally {
    if (btn) delete btn.dataset.busy;
    if (btn?.isConnected) btn.disabled = false;
  }
}

const block = (label, onclick, { enter = false, disabled = false } = {}) => {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter });
  k.type = 'button';
  k.disabled = disabled;
  k.addEventListener('click', onclick);
  return k;
};

// ---- building the stage for a state ---------------------------------------------------------------------------------------
function build() {
  const body = $('tp-tn-body');
  const tn = T.tn;
  T.refs = {};
  T.fairSig = '';
  T.stageKey = stageOf(tn);
  $('tp-tn-meta').textContent = tn ? `${tn.rounds} vòng · ${Math.round(tn.round_s / 60)} phút mỗi vòng` : '';
  body.replaceChildren(!tn ? (T.setup ? setupSheet() : noneView()) : tn.state === 'lobby' ? lobbyView(tn) : tn.state === 'round' ? roundView(tn) : tn.state === 'results' ? resultsView(tn) : doneView(tn));
  $('tp-tn-fair').hidden = !tn || !!document.fullscreenElement;
  if (tn) T.refs.revealed = false;
}

function noneView() {
  const free = T.names === 'free' || !!T.setId;
  const start = block('Bắt đầu giải đấu', () => { T.setup = { rounds: 3, minutes: 5 }; build(); T.refs.first?.focus(); }, { enter: true, disabled: free });
  if (free) start.setAttribute('aria-describedby', 'tn-t-reason');
  return el('div', { class: 'tn-t-none' },
    el('p', { class: 'tn-t-lead', text: 'Nhiều vòng Wort Rescue có giờ: cả lớp chơi cùng lúc, có bảng xếp hạng sau mỗi vòng và bục vinh danh ở cuối.' }),
    el('div', { class: 'tn-t-actions' }, start),
    free ? el('p', { id: 'tn-t-reason', class: 'setup-note', text: T.names === 'free' ? 'Giải đấu cần tên ngẫu nhiên: hãy tạo phòng mới' : 'Giải đấu chỉ dùng câu đố của Wort Rescue, không dùng bộ câu đố tự tạo' }) : null);
}

function setupSheet() {
  const s = T.setup;
  const rounds = segmented({ label: 'Số vòng', options: [1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) })), value: s.rounds, onChange: (v) => { s.rounds = Number(v); } });
  const mins = segmented({ label: 'Thời lượng mỗi vòng', options: [3, 5, 7].map((n) => ({ value: n, label: `${n} phút` })), value: s.minutes, onChange: (v) => { s.minutes = Number(v); } });
  const create = block('Tạo giải đấu', () => act(create, () => api.tournamentCreate(T.code, T.key, { rounds: s.rounds, round_s: s.minutes * 60 }).then(() => { T.setup = null; }), 'Không tạo được giải đấu'), { enter: true });
  const cancel = el('button', { class: 'btn', type: 'button', text: 'Huỷ', onclick: () => { T.setup = null; build(); } });
  T.refs.first = rounds.querySelector('input:checked');
  return el('div', { class: 'tn-sheet', role: 'group', 'aria-label': 'Thiết lập giải đấu' },
    el('h3', { class: 'tn-t-h', text: 'Thiết lập giải đấu' }), rounds, mins, el('div', { class: 'tn-t-actions' }, create, cancel));
}

/** Level control before a round: defaults to the room's level, remembers the choice. */
function levelPick() {
  T.level ||= T.roomLevel;
  return segmented({ label: 'Cấp độ vòng này', options: levelOptions(), value: T.level, onChange: (v) => { T.level = v; } });
}

function endTournament(primary = false) {
  let btn;
  const go = async () => {
    const code = T?.code;
    const key = T?.key;
    if (!code) return;
    const ch = await confirmDialog({
      title: 'Kết thúc giải đấu?', text: 'Bục vinh danh sẽ hiện ra và không thể bắt đầu thêm vòng nào nữa.',
      buttons: [{ label: 'Kết thúc giải đấu', value: 'go', variant: 'primary' }, { label: 'Chưa kết thúc', value: 'no', variant: 'ghost' }],
    });
    if (ch === 'go' && T?.code === code) await act(btn, () => api.tournamentDone(code, key), 'Không kết thúc được giải đấu');
  };
  btn = primary ? block('Kết thúc giải đấu', go, { enter: true }) : el('button', { class: 'btn', type: 'button', text: 'Kết thúc giải đấu', onclick: go });
  return btn;
}

function lobbyView(tn) {
  const start = block(`Bắt đầu vòng 1`, () => act(start, () => api.tournamentRound(T.code, T.key, { level: T.level || T.roomLevel }), 'Không bắt đầu được vòng'), { enter: true });
  const end = endTournament();
  T.refs.players = el('p', { class: 'tn-t-sub' });
  return el('div', { class: 'tn-t-lobby' },
    el('p', { class: 'tn-t-big', text: 'Chưa bắt đầu' }), T.refs.players, levelPick(),
    el('div', { class: 'tn-t-actions' }, start, end));
}

function roundView(tn) {
  T.refs.timer = timerBlock({ big: true });
  T.refs.counts = el('p', { class: 'tn-t-counts', role: 'status' });
  T.refs.closing = el('p', { class: 'tn-t-sub', role: 'status', hidden: true, text: 'Đang chốt kết quả…' });
  T.refs.feed = el('ul', { class: 'tn-feed' });
  const endBtn = block('Kết thúc vòng sớm', async () => {
    const code = T?.code;
    const key = T?.key;
    if (!code) return;
    const ch = await confirmDialog({
      title: 'Kết thúc vòng sớm?', text: 'Học sinh sẽ dừng ngay và điểm được tính như hiện tại.',
      buttons: [{ label: 'Kết thúc vòng', value: 'go', variant: 'primary' }, { label: 'Chơi tiếp', value: 'no', variant: 'ghost' }],
    });
    if (ch === 'go' && T?.code === code) await act(endBtn, () => api.tournamentEndRound(code, key), 'Không kết thúc được vòng');
  });
  T.refs.endBtn = endBtn;
  return el('div', { class: 'tn-t-round' },
    el('div', { class: 'tn-t-clock' },
      el('p', { class: 'tn-t-roundno', text: `Vòng ${tn.round_no}/${tn.rounds}` }), T.refs.timer, T.refs.counts, T.refs.closing,
      el('div', { class: 'tn-t-actions' }, endBtn)),
    el('div', { class: 'tn-t-side' }, el('h3', { class: 'tn-t-h', text: 'Lỗi vừa xảy ra' }), T.refs.feed));
}

function resultsView(tn) {
  const more = tn.round_no < tn.rounds;
  T.refs.roundList = el('ol', { class: 'tn-rows' });
  T.refs.overallList = el('ol', { class: 'tn-rows' });
  T.refs.mist = el('ol', { class: 'tn-mist' });
  const next = more ? block('Bắt đầu vòng tiếp theo', () => act(next, () => api.tournamentRound(T.code, T.key, { level: T.level || T.roomLevel }), 'Không bắt đầu được vòng'), { enter: true }) : null;
  const end = endTournament(!more);
  return el('div', { class: 'tn-t-results' },
    el('section', { class: 'tn-col', 'aria-labelledby': 'tn-r-h' }, el('h3', { id: 'tn-r-h', class: 'tn-t-h', text: `Top 10 vòng ${tn.round_no}` }), T.refs.roundList),
    el('section', { class: 'tn-col', 'aria-labelledby': 'tn-o-h' }, el('h3', { id: 'tn-o-h', class: 'tn-t-h', text: 'Xếp hạng chung' }), T.refs.overallList),
    el('div', { class: 'tn-col tn-col-side' },
      el('section', { 'aria-labelledby': 'tn-m-h' }, el('h3', { id: 'tn-m-h', class: 'tn-t-h', text: 'Lỗi phổ biến nhất của vòng' }), T.refs.mist),
      el('div', { class: 'tn-t-next' }, more ? levelPick() : null, el('div', { class: 'tn-t-actions' }, next, end))));
}

function doneView(tn) {
  T.refs.podium = el('div', { class: 'tn-podium' });
  T.refs.awards = el('div', { class: 'tn-award-grid' });
  return el('div', { class: 'tn-t-done' },
    el('h3', { class: 'tn-t-h', text: 'Bục vinh danh' }), T.refs.podium,
    el('h3', { class: 'tn-t-h', text: 'Giải thưởng phụ' }), T.refs.awards);
}

// ---- keeping it current ---------------------------------------------------------------------------------------------------------
const sigOf = (k, v) => {
  const s = JSON.stringify(v);
  const sigs = (T.refs.sigs ||= {});
  if (sigs[k] === s) return false;
  sigs[k] = s;
  return true;
};

function update() {
  const tn = T.tn;
  const r = T.refs;
  if (!tn) return;
  if (tn.state === 'lobby') r.players.textContent = `${tn.players} người chơi`;
  if (tn.state === 'round') {
    r.counts.textContent = `Đang chơi ${tn.playing} · Xong ${tn.finished}`;
    if (sigOf('feedSig', T.recent.filter((x) => !x.correct).slice(0, 5))) {
      const wrong = T.recent.filter((x) => !x.correct).slice(0, 5);
      r.feed.replaceChildren(...(wrong.length
        ? wrong.map((x) => el('li', { class: 'tn-feed-i' }, el('b', { text: x.nickname }), el('span', { text: [TOPIC_NAMES[x.topic], x.mistake_label].filter(Boolean).join(' · ') })))
        : [el('li', { class: 'tp-none', text: 'Chưa có lỗi nào.' })]));
    }
  }
  if (tn.state === 'results') {
    const round = (tn.round_results || []).find((x) => x.round_no === tn.round_no);
    const animate = !r.revealed;
    if (sigOf('lists', [round, tn.standings])) {
      fillRows(r.roundList, L.projectorRows(round?.top), (p) => ({ right: String(p.score), gain: p.points ? `+${p.points}` : '', late: p.late }), animate);
      fillRows(r.overallList, L.projectorRows(tn.standings), (p) => ({ right: String(p.points), move: L.moveLabel(p.move) }), animate);
      r.revealed = true;
    }
    if (sigOf('mist', tn.top_mistakes)) {
      const list = (tn.top_mistakes || []).slice(0, 3);
      r.mist.replaceChildren(...(list.length
        ? list.map((m, i) => el('li', { class: 'tn-mist-i' }, el('span', { class: 'tn-mist-n', text: String(i + 1) }), el('span', { class: 'tn-mist-l', text: m.label }), el('b', { text: '×' + m.count })))
        : [el('li', { class: 'tp-none', text: 'Chưa có lỗi nào.' })]));
    }
  }
  if (tn.state === 'done' && sigOf('podium', [tn.standings, tn.awards])) {
    fillPodium(tn, !r.revealed);
    r.revealed = true;
  }
  fillFair(tn);
  tick();
}

function tick() {
  if (!T?.tn || !T.refs) return;
  const tn = T.tn;
  if (tn.state !== 'round' || !T.refs.timer) return;
  const n = now();
  paintTimer(T.refs.timer, tn.ends_at, n);
  const over = n >= tn.ends_at;
  T.refs.closing.hidden = !over;
  T.refs.endBtn.disabled = over || T.refs.endBtn.dataset.busy === '1';
}

// ---- results lists and the podium ---------------------------------------------------------------------------------------------
function fillRows(list, rows, cells, animate) {
  const items = rows.map((p, i) => {
    const c = cells(p);
    return el('li', { class: 'tn-row' + (p.rank === 1 ? ' is-first' : '') },
      placeBlock(p.rank),
      el('span', { class: 'tn-name' }, el('span', { class: 'tn-nick-t', text: p.nickname }), c.late ? el('span', { class: 'tn-late', text: 'vào muộn' }) : null),
      c.move ? el('span', { class: 'tn-move' + (p.move < 0 ? ' is-down' : p.move > 0 ? '' : ' is-same'), text: c.move, 'aria-label': moveWord(p.move) }) : null,
      c.gain ? el('span', { class: 'tn-gain', text: c.gain }) : null,
      el('b', { class: 'tn-pts', text: c.right }));
  });
  list.replaceChildren(...(items.length ? items : [el('li', { class: 'tp-none', text: 'Chưa có ai có điểm.' })]));
  if (animate && !reducedMotion()) {
    items.forEach((li, i) => anim(li, [{ transform: 'translateY(-28px)', opacity: 0 }, { transform: 'none', opacity: 1 }],
      { duration: 340, delay: (items.length - 1 - i) * 60, easing: EASE.out, fill: 'backwards' }));
  }
}
const moveWord = (m) => (m > 0 ? `Lên ${m} bậc` : m < 0 ? `Xuống ${-m} bậc` : 'Giữ nguyên hạng');

function fillPodium(tn, animate) {
  const groups = L.podiumGroups(L.projectorRows(tn.standings, 50));
  const step = (rank, cls) => {
    const people = groups[rank];
    return el('div', { class: `tn-step ${cls}`, 'data-rank': String(rank), 'aria-label': people.length ? undefined : 'Chưa có người ở hạng này' },
      el('ul', { class: 'tn-step-names' }, ...people.map((p) => el('li', {}, el('b', { text: p.nickname }), el('span', { text: `${p.points} điểm` })))),
      people.length ? el('div', { class: 'tn-block' }, el('span', { class: 'tn-block-n', text: String(rank) })) : null);
  };
  const steps = [step(2, 'is-2nd'), step(1, 'is-1st'), step(3, 'is-3rd')];
  T.refs.podium.replaceChildren(...steps);
  const aw = Object.entries(tn.awards || {}).filter(([k, a]) => AWARDS[k] && a?.players?.length);
  T.refs.awards.replaceChildren(...(aw.length
    ? aw.map(([k, a]) => el('div', { class: 'tn-award-card' }, awardShape(k),
      el('div', {}, el('p', { class: 'tn-award-t', text: AWARDS[k].label }), el('p', { class: 'tn-award-w', text: a.players.map((p) => p.nickname).join(', ') }), el('p', { class: 'tn-award-v', text: AWARDS[k].unit(a.value) }))))
    : [el('p', { class: 'tp-none', text: 'Chưa có giải thưởng phụ nào.' })]));
  if (animate && !reducedMotion()) {
    [steps[2], steps[0], steps[1]].forEach((s, i) => anim(s, [{ transform: 'translateY(-32px)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 380, delay: i * 260, easing: EASE.out, fill: 'backwards' }));
  }
}

// ---- fair play (teacher only) ------------------------------------------------------------------------------------------------------
function fillFair(tn) {
  const wrap = $('tp-tn-fair');
  wrap.hidden = !!document.fullscreenElement;
  const fair = tn.fair_play || [];
  const sig = JSON.stringify([fair, T.fairOpen, tn.state]);
  if (sig === T.fairSig) return;
  T.fairSig = sig;
  const n = L.flaggedCount(fair);
  const open = T.fairOpen;
  const toggle = el('button', { class: 'btn tn-fair-btn', type: 'button', 'aria-expanded': open ? 'true' : 'false', 'aria-controls': 'tp-tn-fair-panel' },
    icon(open ? 'chevron-up' : 'chevron-down', { size: 16 }), el('span', { text: `Chơi đẹp · ${n}` }));
  toggle.addEventListener('click', () => { T.fairOpen = !T.fairOpen; T.fairSig = ''; fillFair(T.tn); $('tp-tn-fair').querySelector('.tn-fair-btn')?.focus({ preventScroll: true }); });
  const panel = el('div', { id: 'tp-tn-fair-panel', class: 'tn-fair-panel', hidden: !open },
    el('p', { class: 'setup-note', text: 'Không chiếu phần này lên màn chiếu' }),
    fair.length
      ? el('ul', { class: 'tn-fair-list' }, ...fair.map((p) => el('li', { class: 'tn-fair-p' },
        el('b', { class: 'tn-fair-name', text: p.nickname }),
        el('ul', { class: 'tn-fair-rounds' }, ...p.rounds.map((r) => fairRound(p, r, tn))))))
      : el('p', { class: 'tp-none', text: 'Chưa có tín hiệu nào cần xem.' }));
  wrap.replaceChildren(toggle, panel);
}

function fairRound(p, r, tn) {
  const btn = el('button', { class: 'btn tn-fair-act', type: 'button', text: r.voided ? 'Hoàn tác' : 'Huỷ điểm vòng', disabled: tn.state === 'done' });
  btn.addEventListener('click', () => act(btn, () => api.tournamentVoid(T.code, T.key, { player_id: p.player_id, round_no: r.round_no, ...(r.voided ? { undo: true } : {}) }), 'Không cập nhật được'));
  return el('li', { class: 'tn-fair-r' + (r.voided ? ' is-voided' : '') },
    el('span', { class: 'tn-fair-rn', text: `Vòng ${r.round_no}` }),
    r.left > 0 ? el('span', { class: 'tn-flag', text: `Rời trang ×${r.left}` }) : null,
    r.fast > 0 ? el('span', { class: 'tn-flag', text: `Trả lời quá nhanh ×${r.fast}` }) : null,
    btn);
}
