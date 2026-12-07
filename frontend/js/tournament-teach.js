// Classroom tournament, teacher side (docs/tournament.md sections 3, 7, 12): the panel on top of the teacher dashboard.
// It reads the `tournament` block of the summary the dashboard already watches and posts the teacher actions. Flags and
// voids live only in the fair-play panel, which is never drawn in full-screen (projector) mode.
import * as api from './api.js';
import { el, toast, confirmDialog, anim, EASE, reducedMotion } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import * as L from './tournament-logic.js';
import { AWARDS, awardShape, paintTimer, placeBlock, segmented, teamChip, teamName, teamPoints, timerBlock } from './tournament-ui.js';
import { LEVEL_NAME, LEVELS } from './rank-ui.js';
import { TOPIC_NAMES } from './pieces.js';
import { openWatch, closeWatch } from './tournament-watch.js';

const $ = (id) => document.getElementById(id);

let T = null;

const levelOptions = () => LEVELS.map((v) => ({ value: v, label: LEVEL_NAME[v] }));

// ---- mount / unmount ---------------------------------------------------------------------------------------------------------
/** ctx: { code, key, names, refresh } - refresh() asks the dashboard watcher for a new snapshot. */
export function mountTeach(ctx) {
  unmountTeach();
  T = { ...ctx, tn: null, stageKey: '', refs: null, offset: 0, setup: null, level: null, fairOpen: false, fairSig: '', roomLevel: 'easy', picked: null, finalPick: [] };
  T.ticker = setInterval(tick, 250);
  $('tp-tn-body').replaceChildren();
  $('tp-tn-fair').replaceChildren();
  $('tp-tn-meta').textContent = '';
  build();
}
export function unmountTeach() {
  closeWatch();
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
  const start = block('Bắt đầu giải đấu', () => { T.setup = { rounds: 3, minutes: 5, teams: 0, pick: 'random' }; build(); T.refs.first?.focus(); }, { enter: true, disabled: free });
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
  const [teams, pick] = teamPickers(s, () => {});
  const create = block('Tạo giải đấu', () => act(create, () => api.tournamentCreate(T.code, T.key, { rounds: s.rounds, round_s: s.minutes * 60, teams: s.teams, team_pick: s.pick }).then(() => { T.setup = null; }), 'Không tạo được giải đấu'), { enter: true });
  const cancel = el('button', { class: 'btn', type: 'button', text: 'Huỷ', onclick: () => { T.setup = null; build(); } });
  T.refs.first = rounds.querySelector('input:checked');
  return el('div', { class: 'tn-sheet', role: 'group', 'aria-label': 'Thiết lập giải đấu' },
    el('h3', { class: 'tn-t-h', text: 'Thiết lập giải đấu' }), rounds, mins, teams, pick, el('div', { class: 'tn-t-actions' }, create, cancel));
}

/** "Chia đội" (none, 2, 3, 4) and "Cách chia đội" (random or the teacher picks); the second shows only with teams.
 *  s = { teams, pick } is updated in place, then changed() runs. */
function teamPickers(s, changed) {
  const pick = segmented({ label: 'Cách chia đội', options: [{ value: 'random', label: 'Ngẫu nhiên' }, { value: 'teacher', label: 'Giáo viên chọn' }], value: s.pick, onChange: (v) => { s.pick = v; changed(); } });
  const teams = segmented({ label: 'Chia đội', options: [0, 2, 3, 4].map((n) => ({ value: n, label: n ? `${n} đội` : 'Không chia' })), value: s.teams,
    onChange: (v) => { s.teams = Number(v); pick.hidden = !s.teams; changed(); } });
  pick.hidden = !s.teams;
  teams.classList.add('tn-seg-fit');   // "Không chia" is longer than "2 đội": size keys to their text
  pick.classList.add('tn-seg-fit');
  return [teams, pick];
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
  // the team setup can still change here; a change starts everyone over without a team
  const s = { teams: tn.teams?.count || 0, pick: tn.teams?.pick || 'random' };
  const [teamsEl, pickEl] = teamPickers(s, async () => {
    const tp = T?.refs?.teamPickers;
    if (!T || tp?.busy) return;
    setTeamPickersBusy(true);
    try {
      await api.tournamentTeams(T.code, T.key, { teams: s.teams, team_pick: s.pick });
      T?.refresh();
    } catch (e) {
      toast(`Không đổi được cách chia đội: ${e.message}`, 4200);
      syncTeamPickers(T?.tn);
    } finally {
      setTeamPickersBusy(false);
    }
  });
  T.refs.teamPickers = { teamsEl, pickEl, state: s, busy: false };
  return el('div', { class: 'tn-t-lobby' },
    el('p', { class: 'tn-t-big', text: 'Chưa bắt đầu' }), T.refs.players,
    el('div', { class: 'tn-t-pickers' }, teamsEl, pickEl), teamPanel(), levelPick(),
    el('div', { class: 'tn-t-actions' }, start, end));
}

function setTeamPickersBusy(busy) {
  const tp = T?.refs?.teamPickers;
  if (!tp) return;
  tp.busy = busy;
  for (const inp of [...tp.teamsEl.querySelectorAll('input'), ...tp.pickEl.querySelectorAll('input')]) inp.disabled = busy;
}

function syncTeamPickers(tn) {
  const tp = T?.refs?.teamPickers;
  if (!tp || tp.busy || !tn) return;
  const count = tn.teams?.count || 0;
  const pick = tn.teams?.pick || 'random';
  tp.state.teams = count;
  tp.state.pick = pick;
  tp.pickEl.hidden = !count;
  for (const inp of tp.teamsEl.querySelectorAll('input')) inp.checked = Number(inp.value) === count;
  for (const inp of tp.pickEl.querySelectorAll('input')) inp.checked = inp.value === pick;
}

/** The team board with its hint line (filled by update()). Hidden while the tournament has no teams. */
function teamPanel({ title = '' } = {}) {
  T.refs.teamBoard = el('div', { class: 'tn-teams' });
  T.refs.teamNote = el('p', { class: 'tn-t-note', role: 'status' });
  T.refs.teamPanel = el('section', { class: 'tn-teampanel', 'aria-label': title || 'Các đội', hidden: true },
    title ? el('h3', { class: 'tn-t-h', text: title }) : null, T.refs.teamNote, T.refs.teamBoard);
  return T.refs.teamPanel;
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
    tn.teams ? teamRankSection() : null,
    el('section', { class: 'tn-col', 'aria-labelledby': 'tn-r-h' }, el('h3', { id: 'tn-r-h', class: 'tn-t-h', text: `Top 10 vòng ${tn.round_no}` }), T.refs.roundList),
    el('section', { class: 'tn-col', 'aria-labelledby': 'tn-o-h' }, el('h3', { id: 'tn-o-h', class: 'tn-t-h', text: 'Xếp hạng chung' }), T.refs.overallList),
    el('div', { class: 'tn-col tn-col-side' },
      el('section', { 'aria-labelledby': 'tn-m-h' }, el('h3', { id: 'tn-m-h', class: 'tn-t-h', text: 'Lỗi phổ biến nhất của vòng' }), T.refs.mist),
      el('div', { class: 'tn-t-next' }, more ? levelPick() : null, el('div', { class: 'tn-t-actions' }, next, end))),
    tn.teams && more ? el('div', { class: 'tn-col tn-col-wide tn-teammove' }, teamPanel({ title: 'Chuyển người chơi giữa các đội' })) : null,
    !more ? finalPanel() : null);
}

/** The 1v1 final & exhibition panel (docs/tournament.md 16.4): shown after the last round and on the podium screen. */
function finalPanel() {
  T.refs.finalBody = el('div', { class: 'tn-final-body' });
  T.refs.finalPanel = el('section', { class: 'tn-col tn-col-wide tn-final', 'aria-labelledby': 'tn-f-h', hidden: true },
    el('h3', { id: 'tn-f-h', class: 'tn-t-h', text: 'Chung kết 1v1' }),
    T.refs.finalBody);
  return T.refs.finalPanel;
}

/** Team standings, above the individual lists (and on the projector). */
function teamRankSection() {
  T.refs.teamRank = el('ol', { class: 'tn-teamrank' });
  return el('section', { class: 'tn-col tn-col-wide', 'aria-labelledby': 'tn-tr-h' }, el('h3', { id: 'tn-tr-h', class: 'tn-t-h', text: 'Xếp hạng đội' }), T.refs.teamRank);
}

function doneView(tn) {
  T.refs.podium = el('div', { class: 'tn-podium' });
  T.refs.awards = el('div', { class: 'tn-award-grid' });
  return el('div', { class: 'tn-t-done' },
    tn.teams ? teamRankSection() : null,
    el('h3', { class: 'tn-t-h', text: 'Bục vinh danh' }), T.refs.podium,
    finalPanel(),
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
  if (tn.state === 'lobby') {
    r.players.textContent = `${tn.players} người chơi`;
    syncTeamPickers(tn);
  }
  if (r.teamPanel) {
    r.teamPanel.hidden = !tn.teams;
    if (tn.teams && sigOf('board', [tn.teams.members, tn.teams.count, tn.teams.pick, tn.round_no, T.picked])) fillTeams(tn);
  }
  if (r.teamRank && sigOf('teamRank', tn.teams?.standings)) fillTeamRank(r.teamRank, tn.teams?.standings || [], !r.revealed);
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
  if (r.finalPanel) fillFinal(tn);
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

// ---- teams (docs/tournament.md 16.3) ---------------------------------------------------------------------------------------------
/** Tap a student, then "Chuyển vào đây" on a team. Only between rounds; "Chưa có đội" exists while someone has no team. */
function fillTeams(tn) {
  const t = tn.teams;
  const members = t.members || [];
  if (T.picked && !members.some((m) => m.player_id === T.picked)) T.picked = null;
  const placed = (m) => m.team >= 1 && m.team <= t.count;
  const picked = members.find((m) => m.player_id === T.picked);
  const problem = L.teamProblem(t, tn.round_no);
  T.refs.teamNote.textContent = picked ? `Chọn đội cho ${picked.nickname}.` : problem || 'Chạm vào tên một học sinh rồi chọn đội để chuyển.';
  T.refs.teamNote.classList.toggle('is-warn', !picked && !!problem);
  const canUnplace = t.pick === 'teacher' && tn.round_no === 0;
  const col = (team) => {
    const list = members.filter((m) => (team ? m.team === team : !placed(m)));
    const here = picked && (team ? picked.team !== team : placed(picked) && canUnplace)
      ? el('button', { class: 'btn tn-move-here', type: 'button', text: team ? 'Chuyển vào đây' : 'Bỏ khỏi đội', 'aria-label': `Chuyển ${picked.nickname} vào ${teamName(team)}` })
      : null;
    here?.addEventListener('click', () => {
      const pid = T.picked;
      T.picked = null;
      act(here, () => api.tournamentTeam(T.code, T.key, { player_id: pid, team: team || null }), 'Không chuyển được người chơi');
    });
    return el('section', { class: 'tn-teamcol' + (team ? '' : ' is-none'), 'aria-label': `${teamName(team)}: ${list.length} người` },
      el('div', { class: 'tn-teamcol-h' }, teamChip(team), el('span', { class: 'tn-teamcol-n', text: String(list.length) })),
      el('ul', { class: 'tn-mems' }, ...(list.length ? list.map((m) => el('li', {}, memberButton(m))) : [el('li', { class: 'tp-none', text: 'Chưa có ai' })])),
      here);
  };
  const cols = [];
  if (canUnplace || members.some((m) => !placed(m))) cols.push(col(0));
  for (let n = 1; n <= t.count; n++) cols.push(col(n));
  const had = document.activeElement?.dataset?.pid;
  T.refs.teamBoard.replaceChildren(...cols);
  if (had) T.refs.teamBoard.querySelector(`[data-pid="${CSS.escape(had)}"]`)?.focus({ preventScroll: true });
}

function memberButton(m) {
  const on = m.player_id === T.picked;
  const b = el('button', { class: 'tn-mem', type: 'button', 'aria-pressed': on ? 'true' : 'false', 'data-pid': m.player_id, text: m.nickname });
  b.addEventListener('click', () => {
    T.picked = on ? null : m.player_id;
    update();
  });
  return b;
}

function fillTeamRank(list, rows, animate) {
  const items = rows.map((r) => el('li', { class: 'tn-teamrank-i' + (r.place === 1 ? ' is-first' : '') },
    placeBlock(r.place), teamChip(r.team, { size: 26 }), el('b', { class: 'tn-pts', text: teamPoints(r.points) })));
  list.replaceChildren(...items);
  if (animate && !reducedMotion()) {
    items.forEach((li, i) => anim(li, [{ transform: 'translateY(-20px)', opacity: 0 }, { transform: 'none', opacity: 1 }],
      { duration: 320, delay: (items.length - 1 - i) * 80, easing: EASE.out, fill: 'backwards' }));
  }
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

// ---- the 1v1 final & exhibition (docs/tournament.md 16.4) ----------------------------------------------------------------------
function fillFinal(tn) {
  const f = tn.final;
  const panel = T.refs.finalPanel;
  const m = f?.match;
  const sh = f?.show;
  const hasActiveOrWinner = m?.state === 'live' || sh?.state === 'live' || (m?.state === 'over' && !!m.winner);
  if (!f || (!f.possible && !hasActiveOrWinner)) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  T.finalPick = L.syncFinalPick(f.pool, f.must, T.finalPick);
  if (!sigOf('final', [f, T.finalPick])) return;
  const body = T.refs.finalBody;
  const had = document.activeElement?.dataset?.fpid;

  if (m?.state === 'live') {
    const [a, b] = m.players || [];
    const watchBtn = block('Chiếu lên màn chiếu', () => openWatch({ token: m.watch, title: 'Chung kết' }), { enter: true, disabled: !m.watch });
    const cancelBtn = el('button', { class: 'btn', type: 'button', text: 'Huỷ trận', onclick: () => act(cancelBtn, () => api.tournamentFinal(T.code, T.key, { action: 'cancel' }), 'Không huỷ được trận') });
    body.replaceChildren(
      el('p', { class: 'tn-final-vs', text: `${a?.nickname || ''} đấu với ${b?.nickname || ''}` }),
      el('p', { class: 'tn-t-note', text: 'Hai học sinh bấm "Vào trận" trên máy của mình. Mở màn hình khán giả để chiếu trực tiếp lên màn chiếu.' }),
      el('div', { class: 'tn-t-actions' }, watchBtn, cancelBtn));
    return;
  }

  if (sh?.state === 'live') {
    const winner = m?.players?.find((p) => p.player_id === m.winner);
    const watchBtn = block('Chiếu lên màn chiếu', () => openWatch({ token: sh.watch, title: 'Trận với Misaki' }), { enter: true, disabled: !sh.watch });
    const cancelBtn = el('button', { class: 'btn', type: 'button', text: 'Huỷ trận', onclick: () => act(cancelBtn, () => api.tournamentFinal(T.code, T.key, { action: 'cancel' }), 'Không huỷ được trận') });
    body.replaceChildren(
      winner ? el('p', { class: 'tn-t-note', text: `${winner.nickname} thắng chung kết` }) : null,
      el('p', { class: 'tn-final-vs', text: `${sh.player.nickname} đang đấu với Misaki` }),
      el('p', { class: 'tn-t-note', text: 'Trận giao hữu không thay đổi bục vinh danh.' }),
      el('div', { class: 'tn-t-actions' }, watchBtn, cancelBtn));
    return;
  }

  if (m?.state === 'over' && m.winner) {
    const winner = m.players.find((p) => p.player_id === m.winner);
    const loser = m.players.find((p) => p.player_id !== m.winner);
    const showLine = sh?.state === 'over'
      ? (sh.winner === 'misaki' ? 'Misaki thắng trận giao hữu' : sh.winner === 'player' ? `${sh.player.nickname} thắng Misaki!` : 'Trận với Misaki: hòa')
      : sh?.state === 'cancelled' ? 'Trận giao hữu trước đã bị huỷ.' : 'Trận giao hữu không thay đổi bục vinh danh.';
    const showBtn = sh?.state === 'over'
      ? el('button', { class: 'btn', type: 'button', text: 'Đấu lại với Misaki', onclick: () => act(showBtn, () => api.tournamentFinal(T.code, T.key, { action: 'show' }), 'Không bắt đầu được trận với Misaki') })
      : block('Đấu với Misaki', () => act(showBtn, () => api.tournamentFinal(T.code, T.key, { action: 'show' }), 'Không bắt đầu được trận với Misaki'));
    body.replaceChildren(
      el('p', { class: 'tn-final-vs', text: `${winner?.nickname || ''} thắng chung kết` }),
      loser ? el('p', { class: 'tn-t-note' }, el('span', { text: `${loser.nickname} hạng nhì` }), ' · ', el('span', { text: showLine })) : el('p', { class: 'tn-t-note', text: showLine }),
      el('div', { class: 'tn-t-actions' }, showBtn));
    return;
  }

  // Ready to start (or retry after a draw / cancel)
  const prevNote = m?.state === 'over' && !m.winner ? 'Trận chung kết trước hòa. Bạn có thể cho đấu lại.'
    : m?.state === 'cancelled' ? 'Trận chung kết trước đã bị huỷ.' : '';
  const kids = [];
  if (prevNote) kids.push(el('p', { class: 'tn-t-note is-warn', text: prevNote }));
  if (f.need_pick) {
    const locked = new Set(f.must || []);
    const mustNick = f.must?.length === 1 ? f.pool.find((p) => p.player_id === f.must[0])?.nickname : null;
    kids.push(el('p', { class: 'tn-t-note', text: mustNick ? `Có nhiều bạn bằng điểm hạng nhì: chọn thêm 1 người đấu với ${mustNick}.` : 'Có nhiều bạn bằng điểm hạng nhất: chọn 2 người cho trận chung kết.' }));
    const chips = f.pool.map((p) => {
      const on = T.finalPick.includes(p.player_id);
      const isMust = locked.has(p.player_id);
      const b = el('button', {
        class: 'tn-mem' + (isMust ? ' is-locked' : ''), type: 'button',
        'aria-pressed': on ? 'true' : 'false', 'data-fpid': p.player_id,
      }, isMust ? icon('lock', { size: 13 }) : null, el('span', { text: `#${p.place} ${p.nickname}` }));
      if (isMust) b.setAttribute('aria-disabled', 'true');
      b.addEventListener('click', () => {
        if (isMust) return;
        T.finalPick = L.toggleFinalPick(f.pool, f.must, T.finalPick, p.player_id);
        update();
      });
      return b;
    });
    kids.push(el('div', { class: 'tn-final-picks', role: 'group', 'aria-label': 'Chọn hai người chơi cho trận chung kết' }, ...chips));
    const startBtn = block('Bắt đầu chung kết', () => act(startBtn, () => api.tournamentFinal(T.code, T.key, { action: 'start', player_ids: T.finalPick }), 'Không bắt đầu được chung kết'), { disabled: T.finalPick.length !== 2 });
    kids.push(el('div', { class: 'tn-t-actions' }, startBtn));
  } else {
    const [a, b] = f.pool || [];
    kids.push(el('p', { class: 'tn-final-vs', text: `${a?.nickname || ''} đấu với ${b?.nickname || ''}` }));
    kids.push(el('p', { class: 'tn-t-note', text: 'Quyết định hạng nhất và hạng nhì; hạng ba theo bảng điểm.' }));
    const startBtn = block('Bắt đầu chung kết', () => act(startBtn, () => api.tournamentFinal(T.code, T.key, { action: 'start' }), 'Không bắt đầu được chung kết'));
    kids.push(el('div', { class: 'tn-t-actions' }, startBtn));
  }
  body.replaceChildren(...kids);
  if (had) body.querySelector(`[data-fpid="${CSS.escape(had)}"]`)?.focus({ preventScroll: true });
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
