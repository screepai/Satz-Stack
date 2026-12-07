// Satz Rows screens: level select + game. Glue between rows-game.js (rules), rows-board.js (board), the API and the strip.
import * as api from './api.js';
import * as store from './storage.js';
import { getReinforcementState, recordVerifiedOutcome } from './misaki-reinforcement.js';
import * as R from './rows-game.js';
import { habitGroups } from './step-feedback.js';
import { RowsBoard } from './rows-board.js';
import { el, anim, EASE, toast, reducedMotion } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { titleBar, sentenceList, note, tutorNote } from './editor.js';
import { showStrip, setMode, setScore, setStatus, setStreak, setLedMode } from './strip.js';
import { setLevelTitle } from './title.js';
import { sfx } from './sound.js';
import { sentenceListen } from './sentence-voice.js';
import { rowMarks } from './gender.js';
import { grammarLink } from './grammar-card.js';
import { noteGrammarMiss } from './reviews.js';
import { changed as syncChanged } from './sync-ui.js';
import { markDailyStep } from './daily-path.js';
import { getDeviceId } from './identity-store.js';

const $ = (id) => document.getElementById(id);
let nav = { show: () => {}, home: () => {} };
let levels = null;
let progress = {};
let board = null;
let G = null; // current game { state, concept, busy, view, resp }

export function initRows(n) {
  nav = n;
  document.addEventListener('keydown', onTraceKey);
}

/** Left/right step through an open trace. Never steals arrows from inputs, the board or the tray. */
function onTraceKey(e) {
  if (!G?.parts?.trace || G.parts.trace.hidden || !G.parts.trace.open) return;
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || document.querySelector('.dialog-backdrop')) return;
  const t = e.target;
  if (t.closest?.('textarea, input, select, [contenteditable], .rows-board, .rows-tray')) return;
  if (t !== document.body && !t.closest?.('#rg-side')) return;
  e.preventDefault();
  moveTrace(e.key === 'ArrowLeft' ? -1 : 1);
}

function disclosure(label, ...children) {
  return el('details', { class: 'rg-trace' },
    el('summary', {}, icon('chevron-right', { size: 16, cls: 'chev' }), el('span', { text: label })), ...children);
}

function stepKey(name, label, onclick) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: icon(name, { size: 18 }), legendClass: 'legend legend-c', cls: 'sk' });
  k.type = 'button';
  k.setAttribute('aria-label', label);
  k.addEventListener('click', onclick);
  return k;
}

// ---- helpers ------------------------------------------------------------------------------------------
function enterKey(label, onclick, { disabled = false, id } = {}) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'button';
  if (id) k.id = id;
  k.disabled = disabled;
  k.addEventListener('click', onclick);
  return k;
}

function starIcons(n, size, cls = '') {
  const wrap = [];
  for (let i = 0; i < 3; i++) wrap.push(icon('star', { size, fill: i < n, cls: (i < n ? 'on ' : '') + cls }));
  return wrap;
}

async function loadLevels() {
  levels = await api.rowsLevels();
  levels.sort((a, b) => a.order - b.order);
  progress = store.loadRowsProgress();
  return levels;
}

/** Find the immediate prerequisite and the earlier level the player can open now. */
export async function lockedLevelReferral(id) {
  if (!levels) await loadLevels();
  const saved = store.loadRowsProgress();
  const target = levels.findIndex((level) => level.id === id);
  if (target <= 0 || R.isUnlocked(levels, saved, id)) return null;
  let playable = target - 1;
  while (!R.isUnlocked(levels, saved, levels[playable].id)) playable--;
  return { target: levels[target], previous: levels[target - 1], playable: levels[playable] };
}

// ---- level select -----------------------------------------------------------------------------------------
let loadGen = 0;

export async function openSelect() {
  const mine = ++loadGen;
  G = null;
  nav.show('screen-rows-select');
  showStrip(true, { back: nav.home, backLabel: 'Về màn hình chính' });
  setMode('SATZ ROWS');
  setLedMode('rows');
  setStreak(null);
  const err = $('rs-error');
  err.hidden = true;
  const list = $('rs-levels');
  try {
    await loadLevels();
  } catch (e) {
    if (mine !== loadGen || $('screen-rows-select').hidden) return;
    list.textContent = '';
    err.hidden = false;
    err.textContent = '';
    err.append(icon('x', { size: 16 }), 'Không tải được danh sách màn: ' + e.message, el('button', { class: 'btn', type: 'button', text: 'Thử lại', onclick: openSelect }));
    return;
  }
  if (mine !== loadGen || $('screen-rows-select').hidden) return;
  const t = R.totals(levels, progress);
  setScore(t.score, { roll: false });
  $('rs-progress').replaceChildren(
    el('span', { class: 'stat' }, icon('check', { size: 14 }), el('b', { text: `${t.done}/${levels.length}` }), ' màn'),
    el('span', { class: 'stat' }, icon('star', { size: 14, fill: true }), el('b', { text: `${t.stars}/${t.max}` }), ' sao'),
    el('span', { class: 'stat', text: `${t.score} điểm` }),
  );
  for (const li of document.querySelectorAll('#rs-stars li:not(.ready)')) {
    li.classList.add('ready');
    li.prepend(el('span', { class: 'st', 'aria-label': li.dataset.n + ' sao' }, starIcons(+li.dataset.n, 14)));
  }
  list.textContent = '';
  // The first open level without stars is where you carry on
  const nextId = levels.find((lv) => R.isUnlocked(levels, progress, lv.id) && !(progress[lv.id]?.stars > 0))?.id;
  for (const lv of levels) {
    const p = progress[lv.id];
    const open = R.isUnlocked(levels, progress, lv.id);
    const isNext = lv.id === nextId;
    const k = keycap({ tag: 'button', topic: lv.concept, legend: '', legendClass: 'lvl-body', cls: 'lvl-key' });
    k.type = 'button';
    k.disabled = !open;
    const body = k.querySelector('.lvl-body');
    body.append(
      el('div', { class: 'lvl-top' },
        el('span', { class: 'lvl-n', text: String(lv.order).padStart(2, '0') }),
        isNext ? el('span', { class: 'lvl-next', text: 'Màn kế tiếp' })
          : open ? el('div', { class: 'lvl-stars', 'aria-hidden': 'true' }, starIcons(p?.stars || 0, 15)) : null),
      el('span', { class: 'lvl-t', text: lv.title }));
    if (!open) k.firstElementChild.append(icon('lock', { size: 18, cls: 'lvl-lock' }));
    k.setAttribute('aria-label', open ? `Màn ${lv.order}: ${lv.title}. ${p?.stars || 0} trên 3 sao.` : `Màn ${lv.order}: ${lv.title}. Đang khóa, hoàn thành màn trước để mở.`);
    k.addEventListener('click', () => openLevel(lv.id));
    const li = el('li', { class: 'lvl' + (open ? '' : ' is-locked') + (isNext ? ' is-next' : '') }, k);
    list.append(li);
  }
}

// ---- game -----------------------------------------------------------------------------------------------------
function ensureBoard() {
  if (board) return;
  board = new RowsBoard({
    boardEl: $('rows-board'),
    trayEl: $('rows-tray'),
    trayWrapEl: document.querySelector('.rows-tray-wrap'),
    countEl: $('rows-tray-count'),
    handlers: {
      getState: () => G.state,
      getErrorRow: () => G.state.errorRow,
      onPlace: (id, row, col) => edit(() => R.place(G.state, id, row, col)),
      onRemove: (id) => edit(() => R.remove(G.state, id)),
      onHint: (t) => toast(t, 2600),
    },
  });
}

/** Any board edit: apply, clear the red marks (the message stays until the next run), refresh. */
function edit(fn) {
  if (!G || G.busy || G.hintBusy || G.revealBusy || G.state.passed || G.run?.finished || G.run?.finishing) return;
  fn();
  const traceWasOpen = G.parts.trace.open;
  setTrace(null);
  if (traceWasOpen) {
    renderPane();
    renderActions();
  }
  G.state.errorRow = null;
  board.render(G.state, { errorRow: null });
  board.setErrorTile(null);
  board.setPassedRows([]);
  renderCode();
  G.parts.pane.classList.toggle('stale', G.view === 'fail');
}

const isCustom = (id) => String(id).startsWith('c-'); // a custom puzzle-set scene: not in the level list, nothing recorded

/** `onPass` (optional): called once when the scene is passed (used by the custom puzzle set to mark its card solved).
 *  `run` (optional): a verified run (docs/syntax-rows.md#8-verified-satz-rows-runs), `{ id, token, moves, index, count, scene, localScore }`.
 *  The scene then comes from the run, and every move, check and hint is part of it. */
export async function openLevel(id, { startingRows = [], returnTo = null, onPass = null, run = null } = {}) {
  const mine = ++loadGen;
  ensureBoard();
  if (!levels && !run) {
    try {
      await loadLevels();
    } catch (e) {
      if (mine !== loadGen) return;
      toast('Không tải được màn chơi: ' + e.message);
      return openSelect();
    }
  }
  if (mine !== loadGen) return;
  let level = run?.scene || null;
  try {
    level = level || (await api.rowsLevel(id));
  } catch (e) {
    if (mine !== loadGen) return;
    toast('Không tải được màn chơi: ' + e.message);
    return;
  }
  if (mine !== loadGen) return;
  const custom = isCustom(id);
  const at = levels ? levels.findIndex((l) => l.id === id) : -1;
  const meta = (at >= 0 ? levels[at] : null) || { concept: level.concept || 'variables', order: level.order };
  G = {
    state: R.newState(level, { log: run ? run.moves : null }), concept: meta.concept, busy: false, view: 'idle', resp: null, custom, onPass, run,
    parts: {}, returnTo, next: at >= 0 ? levels[at + 1] || null : null,
  };
  for (const row of startingRows) {
    for (const token of row.tokens) R.place(G.state, token.id, row.row, token.col);
  }
  nav.show('screen-rows');
  $('screen-rows').className = 'screen rows-screen t-' + meta.concept;
  showStrip(true, { back: returnTo || openSelect, backLabel: returnTo ? (custom ? 'Về bộ câu đố' : 'Về bài luyện') : 'Về danh sách màn' });
  setMode(custom ? 'SATZ ROWS · CÂU ĐỐ CỦA BẠN' : `SATZ ROWS · MÀN ${meta.order}`);
  setLedMode('rows');
  setStreak(null);
  setScore(run ? run.localScore : R.totals(levels || [], progress).score, { roll: false });
  const chip = $('rg-num');
  chip.className = 'chip t-' + meta.concept;
  chip.textContent = custom ? 'TỰ TẠO' : `MÀN ${meta.order}`;
  $('rg-title').textContent = level.title;
  if (custom) document.title = `Satz Rows · ${level.title} — Satz Stack`;
  else setLevelTitle(meta.order, level.title);
  $('rg-goal').textContent = level.goal;
  renderSentenceGoals(level);
  board.setLevel(G.state);
  buildSide();
  return G;
}

/** One goal per row, listed under the intro paragraph. */
function renderSentenceGoals(level) {
  $('rg-sentence-goals')?.remove();
  if (!level.sentence_goals?.length) return;
  const ol = el('ol', { class: 'rg-sentence-goals', id: 'rg-sentence-goals' },
    level.sentence_goals.map((g) => el('li', { text: g })));
  $('rg-goal').after(ol);
}

export async function openPracticeRows(id, mode, returnTo, previousRows = null) {
  try {
    const startingRows = previousRows || (await api.rowsPractice(id)).rows;
    const game = await openLevel(id, { startingRows, returnTo });
    if (!game) return;
    if (mode === 'trace') {
      await run();
      if (G === game && game.trace?.steps.length) game.parts.trace.open = true;
    }
  } catch (e) {
    toast('Không tải được bài luyện: ' + e.message);
  }
}

// ---- editor side panel ------------------------------------------------------------------------------------------
function buildSide() {
  const p = (G.parts = {
    bar: el('div'),
    vwrap: el('div'),
    code: el('div'),
    trace: null,
    traceStep: el('div', { class: 'rg-trace-step', 'aria-live': 'polite' }),
    tracePrev: stepKey('chevron-left', 'Bước trước', () => moveTrace(-1)),
    traceNext: stepKey('chevron-right', 'Bước tiếp', () => moveTrace(1)),
    traceTrack: el('div', { class: 'rg-track' }),
    pane: el('div', { class: 'rg-pane' }),
    actions: el('div', { class: 'rg-actions' }),
    result: el('div'),
  });
  p.trace = disclosure('Phân tích câu',
    el('div', { class: 'rg-trace-body' }, p.traceStep,
      el('div', { class: 'rg-stepper' }, p.tracePrev, p.traceTrack, p.traceNext)));
  p.trace.hidden = true;
  p.trace.addEventListener('toggle', () => {
    if (G?.parts !== p || p.trace.hidden) return;
    renderTrace();
    renderCode();
    renderPane();
    renderActions();
  });
  const editor = el('div', { class: 'editor rg-editor' }, p.bar, p.vwrap, p.code, p.trace, p.pane);
  $('rg-side').replaceChildren(editor, p.actions, p.result);
  renderBar();
  renderCode();
  renderPane();
  renderActions();
}

function renderBar() {
  const s = G.state;
  G.parts.bar.replaceChildren(titleBar({ label: 'Câu của bạn', meta: s.passed ? 'đã đúng' : `lần kiểm tra ${s.runs}`, check: s.passed }));
}

function renderCode(passed = G.state.passed) {
  const active = G.parts.trace.open ? G.trace?.steps[G.traceIndex]?.row : null;
  board.setTraceRow(active);
  const byRow = passed && G.sentences?.length ? new Map(G.sentences.map((x, i) => [x?.row ?? i, x])) : null;
  const lines = R.previewLines(G.state).map((l) => {
    const sent = byRow?.get(l.row);
    return {
      ...l,
      marks: sent && sent.passed !== false ? rowMarks(l.parts, sent.phrases) : null, // gender marks: passed rows only, never before an answer
      cls: l.row === active ? 'trace-active' : l.row === G.state.errorRow ? 'err' : passed && l.text ? 'ok' : '',
    };
  });
  const extra = byRow ? (l) => { const x = byRow.get(l.row); return x ? sentenceListen(x.sentence_voice, x.sentence || x.text || l.text) : null; } : null;
  G.parts.code.replaceChildren(sentenceList(lines, { label: 'Câu đang ghép', extra }));
}

function setTrace(trace) {
  const panel = G.parts.trace;
  G.trace = trace;
  G.traceIndex = 0;
  panel.open = false;
  panel.hidden = !trace?.steps.length;
  if (!panel.hidden) renderTrace();
}

function moveTrace(delta) {
  const index = G.traceIndex + delta;
  if (!G.trace?.steps[index]) return;
  G.traceIndex = index;
  renderTrace();
  renderCode();
}

function renderTrace() {
  const { parts, trace, traceIndex: index } = G;
  const step = trace?.steps[index];
  if (!step) return;
  const bindings = Object.entries(step.bindings).map(([name, value]) =>
    el('span', { class: 'rg-bind' }, el('span', { class: 'bn', text: name }), el('span', { class: 'bv', text: String(value) })));
  const last = index === trace.steps.length - 1;
  parts.tracePrev.disabled = index === 0;
  parts.traceNext.disabled = last;
  const total = trace.steps.length;
  parts.traceTrack.setAttribute('role', 'img');
  parts.traceTrack.setAttribute('aria-label', `Bước ${index + 1} trên ${total}`);
  parts.traceTrack.replaceChildren(
    el('span', { class: 'rg-dots', 'aria-hidden': 'true' }, trace.steps.map((_, i) => el('i', { class: i === index ? 'cur' : i < index ? 'past' : '' }))),
    el('span', { class: 'rg-count', 'aria-hidden': 'true', text: `${index + 1}/${total}` }));
  const snapshot = [
    el('p', { class: 'rg-trace-position', text: `Hàng ${step.row + 1}` }),
    step.code ? el('p', { class: 'rg-trace-code', lang: 'de', text: step.code }) : null,
    bindings.length ? el('div', { class: 'rg-trace-bindings', 'aria-label': 'Thành phần câu' }, ...bindings) : null,
    last && trace.truncated ? note('Bản ghi dừng ở bước này.') : null,
  ];
  parts.traceStep.replaceChildren(...snapshot.filter(Boolean));
}

function renderPane() {
  const { state: s, parts } = G;
  const nodes = [];
  if (s.hintsShown.length && G.view !== 'pass') {
    const hl = el('div', { class: 'hints', 'aria-live': 'polite' });
    s.hintsShown.forEach((h, i) => {
      const ai = h.source === 'ai';
      const context = ai ? `gợi ý ${i + 1}${h.step ? ` · bước ${h.step}` : ''}` : `Gợi ý ${i + 1}${h.step ? ` (bước ${h.step})` : ''}`;
      hl.append(tutorNote({ text: h.text, source: h.source, context, named: true }));
      if (h.grammar) hl.append(grammarLink(h.grammar)); // the hint is about a checker group that has a card
    });
    nodes.push(hl);
  }
  if (G.note) nodes.push(el('p', { class: 'msg-err', role: 'alert' }, icon('x', { size: 14 }), G.note));
  parts.pane.replaceChildren(...nodes);
  parts.pane.classList.remove('stale');
}

function renderActions() {
  const { state: s, parts } = G;
  if (s.passed) {
    parts.actions.hidden = true;
    return;
  }
  parts.actions.hidden = false;
  const n = s.hintsShown.length + 1;
  // A custom scene's hints are static (no Misaki) and it awards no stars, so it shows neither.
  const hintLabel = parts.trace.open ? `Gợi ý bước này · ${n}/3` : G.custom ? `Gợi ý ${n}/3` : 'Hỏi Misaki';
  const hint = n <= 3
    ? el('button', { class: 'btn', type: 'button', disabled: G.busy || G.hintBusy, onclick: showHint },
        icon('bulb', { size: 18 }), G.hintBusy ? 'Đang tải gợi ý…' : hintLabel,
        G.custom ? null : el('span', { class: 'pen', text: ` · tối đa ${n === 1 ? 2 : 1} sao` }))
    : el('span', { class: 'hint-done', text: 'Đã xem hết gợi ý' });
  parts.actions.replaceChildren(...[hint, enterKey(G.busy ? 'Đang kiểm tra…' : 'Kiểm tra', run,
    { disabled: G.busy || G.hintBusy, id: 'rows-run' })].filter(Boolean));
}

async function showHint() {
  const game = G;
  const s = game.state;
  const n = s.hintsShown.length + 1;
  if (n > 3 || game.busy || game.hintBusy || game.revealBusy || game.run?.finished || game.run?.finishing) return;
  game.hintBusy = true;
  game.note = '';
  renderActions();
  const step = game.parts.trace.open ? game.traceIndex + 1 : null;
  const current = R.payload(s);
  const attempt = { ...(step ? { ...game.lastAttempt, trace_step: step - 1 }
    : { ...current, preview: JSON.stringify(current.rows) !== JSON.stringify(game.lastAttempt?.rows) }), ...runFields(game) };
  try {
    const h = await api.rowsHint(s.level.id, n, s.lastGroup, attempt);
    if (game !== G || game.run?.finished || game.run?.finishing) return;
    // the hint names the error group of the last failed run: that run's grammar card goes with it
    R.addHint(s, { ...h, step, grammar: h.grammar || (s.lastGroup ? game.resp?.grammar : null) || null });
  } catch (e) {
    if (game === G) game.note = 'Không tải được gợi ý: ' + e.message;
  } finally {
    game.hintBusy = false;
  }
  if (game !== G) return;
  renderPane();
  renderActions();
}

// ---- run ------------------------------------------------------------------------------------------------------------------
/** The stepped line under the board: hint (the authored hint), rule (rule text + card link), show answer (a button, never automatic). */
function showValidator(resp) {
  const fb = resp.feedback || null;
  const row = resp.row != null ? `Hàng ${resp.row + 1}` : '';
  const message = fb && resp.error_group !== 'empty' ? fb.text : resp.message; // an empty row keeps its own message: the hint is about the verb frame
  const grammar = fb ? fb.grammar : resp.grammar; // the card link starts at the rule step
  const offer = canReveal(resp);
  const line = el('div', { class: 'vline', role: 'alert' },
    el('span', { class: 'chip', text: R.GROUP_LABEL[resp.error_group] || 'Lỗi' }),
    el('span', { text: row ? row + ' · ' + message : message }),
    grammar ? grammarLink(grammar) : null,
    offer ? el('button', { class: 'btn rg-reveal', type: 'button', onclick: () => revealRow(resp.row) },
      icon('eye', { size: 16 }), el('span', { text: `Xem đáp án hàng ${resp.row + 1}` })) : null);
  if (grammar) line.classList.add('has-grammar');
  if (offer) line.classList.add('has-reveal');
  G.parts.vwrap.replaceChildren(line);
  if (!G.custom && !G.run && G.resp && resp.error_group !== 'empty') {
    G.parts.vwrap.append(reviewButton(G));
  }
  anim(line, [
    { transform: 'translateY(-10px)', opacity: 0, clipPath: 'inset(0 0 100% 0)' },
    { transform: 'translateY(0)', opacity: 1, clipPath: 'inset(0 0 0 0)' },
  ], { duration: 200, easing: EASE.out });
}

/** The answer step is solo only: never in ranked, races, duels or a classroom (the server refuses there as well). */
const canReveal = (resp) => !G?.run && !!resp.feedback?.show_answer && resp.row != null;

/** The revealed sentence, written out under the board (the tiles go into the row as well). */
function revealedBlock(ans) {
  return el('div', { class: 'vreveal-ans', role: 'status' },
    el('span', { class: 'lbl', text: `Đáp án hàng ${ans.row + 1}` }),
    el('p', { class: 'vreveal-de', lang: 'de', translate: 'no', text: ans.sentence }),
    el('p', { class: 'vreveal-note', text: 'Các mảnh đã vào hàng. Bấm Kiểm tra để đi tiếp. Màn này chỉ tính 1 sao.' }));
}

/** "Show answer": the same check again with reveal_row. Nothing is passed or scored by it. */
async function revealRow(row) {
  const game = G;
  if (!game || game.busy || game.hintBusy || game.state.passed || game.revealBusy) return;
  game.revealBusy = true;
  const button = game.parts.vwrap.querySelector('.rg-reveal');
  if (button) button.disabled = true;
  let resp;
  try {
    resp = await api.rowsRun(game.state.level.id, { ...(game.lastAttempt || R.payload(game.state)), mistake_counts: game.sentCounts || {}, reveal_row: row });
  } catch (e) {
    game.revealBusy = false;
    if (game !== G) return;
    if (button) button.disabled = false;
    game.note = 'Không lấy được đáp án: ' + e.message + '. Hãy thử lại.';
    renderPane();
    return;
  }
  game.revealBusy = false;
  if (game !== G || game.state.passed) return;
  const ans = resp.revealed_answer;
  if (!ans || !Array.isArray(ans.tokens)) {
    if (button) button.disabled = false;
    game.note = 'Không lấy được đáp án. Hãy thử lại.';
    renderPane();
    return;
  }
  const s = game.state;
  s.revealed = true;
  R.placeRevealed(s, ans);
  s.errorRow = null;
  game.lastAttempt = R.payload(s);
  setTrace(null);
  board.render(s, { errorRow: null });
  board.setErrorTile(null);
  board.setPassedRows([]);
  renderCode();
  game.parts.vwrap.replaceChildren(revealedBlock(ans)); // the old error line goes: that row now holds the answer
  renderPane();
  renderActions();
  game.parts.vwrap.querySelector('.vreveal-ans')?.scrollIntoView({ block: 'nearest', behavior: reducedMotion() ? 'auto' : 'smooth' });
}

function onFail(resp, { local = false } = {}) {
  const s = G.state;
  G.view = 'fail';
  G.resp = local ? null : resp;
  G.sentences = local ? null : resp.sentences || null;
  setTrace(resp.trace);
  if (!G.returnTo && !G.run && !api.isMock && resp.error_group !== 'empty') {
    store.recordMistake({ topic: G.concept, levelId: s.level.id, errorGroup: resp.error_group,
      rows: local ? null : G.lastAttempt?.rows });
  }
  if (!local && !G.custom && !G.run && noteGrammarMiss(resp.review_focus, { level_id: s.level.id, row: resp.row })) {
    syncChanged();
  }
  s.errorRow = resp.row ?? null;
  s.lastGroup = resp.error_group;
  R.noteMistake(s, resp.row, resp.error_group); // stepped feedback: only this row's diagnosed group goes up
  R.setHintContext(s, resp.error_group);
  board.render(s, { errorRow: s.errorRow });
  board.flagError(s.errorRow);
  if (!local) {
    board.setErrorTile(resp.tile ?? null);
    board.setPassedRows(resp.rows_passed || []);
  }
  if (!local) sfx('bzzt');
  renderBar();
  renderCode();
  showValidator(resp);
  renderPane();
  setStatus('fail');
  $('rg-side').scrollIntoView({ block: 'nearest', behavior: reducedMotion() ? 'auto' : 'smooth' });
}

async function onPass(resp) {
  const game = G;
  const s = game.state;
  const stars = R.starsFor(s.runs, s.revealed ? 3 : s.hintsMax); // a shown answer counts like the last hint: one star
  const score = R.scoreFor(stars, resp.unused_distractors || 0);
  if (!game.returnTo && !game.custom && !game.run) progress = store.recordRowsResult(s.level.id, stars, score);
  if (game.run) game.run.localScore += score; // only sent as client_score: the server scores the run itself
  markDailyStep('grammar');
  s.passed = true;
  s.errorRow = null;
  s.result = { stars, score, unused: resp.unused_distractors || 0, runs: s.runs, hints: s.hintsMax, revealed: s.revealed };
  G.view = 'pass';
  try { game.onPass?.(); } catch { /* a caller hook must not break the result */ }
  G.sentences = resp.sentences || null;
  setTrace(resp.trace);
  G.parts.vwrap.replaceChildren();
  renderBar();
  renderCode(true);
  renderActions();
  setStatus('pass');
  if (s.runs > 1) sfx('resolve');
  renderPane();
  await board.animateCompile(R.lines(s));
  if (G !== game) return;
  showResult();
  setScore(game.run ? game.run.localScore : R.totals(levels || [], progress).score, { roll: true });
}

function reviewButton(game) {
  const button = el('button', { class: 'btn', type: 'button', text: 'Hỏi Misaki về câu này', onclick: () => {
    if (game !== G || game.busy || !game.lastAttempt) return;
    const { state, returnTo } = game;
    nav.askMisaki({ rows_review: { level_id: state.level.id, rows: game.lastAttempt.rows,
      previous_rows: state.passed ? game.previousFailed?.rows : undefined } }, () => {
      nav.show('screen-rows');
      showStrip(true, { back: returnTo || openSelect, backLabel: returnTo ? 'Về bài luyện' : 'Về danh sách màn' });
      setMode(`SATZ ROWS · MÀN ${state.level.order}`);
      setLevelTitle(state.level.order, state.level.title);
      setLedMode('rows');
      setStreak(null);
      setScore(game.run ? game.run.localScore : R.totals(levels || [], progress).score);
      setStatus(state.passed ? 'pass' : 'fail');
      button.focus();
    });
  } });
  return button;
}

function showResult() {
  const game = G;
  const { state: s } = game;
  if (game.run) return showRunResult(game);
  if (game.returnTo) {
    G.parts.result.replaceChildren(el('div', { class: 'rg-result' },
      el('h2', { text: game.custom ? 'Bạn đã ghép đúng!' : 'Hoàn thành bài luyện!' }),
      game.custom ? null : reviewButton(game),
      el('div', { class: 'res-actions' }, el('div', { class: 'res-keys' },
        enterKey(game.custom ? 'Về bộ câu đố' : 'Về bài luyện', game.returnTo)))));
    return;
  }
  const r = s.result;
  const receiptRows = [['Sao', `${r.stars}/3`], ['Lần kiểm tra', r.runs], ['Gợi ý đã dùng', r.hints], ['Từ gây nhiễu chưa dùng', r.unused], ...(r.revealed ? [['Đã xem đáp án', 'có']] : []), ['Điểm màn', r.score]];
  const stars = el('div', { class: 'rg-stars', role: 'img', 'aria-label': `${r.stars} trên 3 sao` }, starIcons(r.stars, 34));
  const next = G.next;
  const reveal = el('div', { class: 'rg-result' },
    stars,
    el('h2', { text: r.stars === 3 ? 'Hoàn hảo!' : 'Hoàn thành!' }),
    el('dl', { class: 'receipt', 'aria-label': 'Kết quả màn chơi' },
      ...receiptRows.map(([k, v]) => el('div', {}, el('dt', { text: k }), el('dd', { text: String(v) })))),
    r.stars < 3 ? note('Chơi lại để lấy thêm sao: đạt ngay lần kiểm tra đầu, không dùng gợi ý.') : null,
    reviewButton(game),
    el('div', { class: 'res-actions' },
      el('div', { class: 'res-keys' },
        next ? enterKey('Màn tiếp theo', () => openLevel(next.id), { id: 'rows-next' }) : enterKey('Chọn màn', openSelect, { id: 'rows-next' })),
      el('div', { class: 'res-links' },
        el('button', { class: 'btn', type: 'button', text: 'Chơi lại màn', onclick: () => openLevel(s.level.id) }),
        next ? el('button', { class: 'btn', type: 'button', text: 'Chọn màn', onclick: openSelect }) : null)));
  G.parts.result.replaceChildren(reveal);
  anim(reveal, [{ transform: 'translateY(8px)', opacity: 0 }, { transform: 'none', opacity: 1 }], { duration: 240, easing: EASE.out });
  const icons = [...stars.querySelectorAll('.ico.on')];
  icons.forEach((ic, i) => {
    starSfx(i, r.stars);
    anim(ic, [{ transform: 'scale(.9)', opacity: 0.2 }, { transform: 'scale(1.15)', opacity: 1, offset: 0.6 }, { transform: 'scale(1)', opacity: 1 }], { duration: 320, delay: 120 + i * 140, easing: EASE.out, fill: 'backwards' });
  });
  reveal.scrollIntoView({ block: 'nearest', behavior: reducedMotion() ? 'auto' : 'smooth' });
}

function starSfx(i, total) {
  const at = 120 + i * 140;
  setTimeout(() => sfx('star', { i }), at);
  if (total === 3 && i === 2) setTimeout(() => sfx('perfect'), at + 160);
}

async function run() {
  if (!G || G.busy || G.hintBusy || G.revealBusy || G.state.passed || G.run?.finished || G.run?.finishing) return;
  const game = G;
  const s = game.state;
  sfx('enter');
  G.busy = true;
  G.note = '';
  setStatus('run', { blink: false });
  renderActions();
  const attempt = R.payload(s);
  const habits = habitGroups(store.practiceHistory(), getReinforcementState().skills);
  const counts = R.mistakeCountsPayload(s, habits);
  try {
    let resp;
    try {
      resp = await api.rowsRun(s.level.id, { ...attempt, trace: true, mistake_counts: counts, habit_groups: habits, ...runFields(game) });
    } catch (e) {
      if (game !== G || game.run?.finished || game.run?.finishing) return;
      setStatus(null);
      G.note = 'Không kiểm tra được: ' + e.message + '. Hãy thử lại.';
      renderPane();
      return;
    }
    if (game !== G || game.run?.finished || game.run?.finishing) return;
    game.lastAttempt = attempt;
    game.sentCounts = counts;
    if (!resp.passed) game.previousFailed = attempt;
    recordVerifiedOutcome({
      grammar: resp.review_focus?.grammar || s.level.grammar || null,
      errorGroup: resp.passed ? null : (resp.error_group || null),
      mode: 'rows',
      passed: !!resp.passed,
    });
    R.recordRun(s);
    if (resp.passed) await onPass(resp);
    else onFail(resp);
  } finally {
    game.busy = false;
    if (game === G) renderActions();
  }
}

// ---- verified runs (docs/syntax-rows.md#8-verified-satz-rows-runs) ---------------------------------------------------------
// No UI entry point yet: a later caller (the tournament) starts one with openRowsRun and may end it with finishRowsRun.
const runFields = (game) => (game.run ? { run_id: game.run.id, run_token: game.run.token } : {});

/** Start a verified run over `scenes` (authored ids, played in this order). Resolves to the open game, or null. */
export async function openRowsRun(scenes, { returnTo = null, onFinish = null } = {}) {
  let r;
  try {
    r = await api.rowsRunCreate({ device_id: getDeviceId(), scenes });
  } catch (e) {
    toast('Không bắt đầu được ván: ' + e.message);
    return null;
  }
  const run = { id: r.run_id, token: r.run_token, moves: [], index: r.index, count: r.count, scene: r.scene,
    localScore: 0, onFinish, returnTo, finished: null, advancing: false, finishing: null };
  return openLevel(r.scene.id, { run, returnTo });
}

async function nextRunScene(game) {
  const run = game.run;
  if (!run || run.advancing || run.finished) return;
  run.advancing = true;
  const btn = $('rows-next');
  if (btn) btn.disabled = true;
  let r;
  try {
    r = await api.rowsRunNext(run.id, run.token);
  } catch (e) {
    toast('Không tải được cảnh tiếp theo: ' + e.message);
    if (btn?.isConnected) btn.disabled = false;
    run.advancing = false;
    return;
  }
  run.advancing = false;
  if (G !== game || run.finished || run.finishing) return;
  run.moves.push({ t: 'next' }); // the fresh board starts from this served scene
  Object.assign(run, { index: r.index, scene: r.scene });
  await openLevel(r.scene.id, { run, returnTo: run.returnTo });
}

/** Send the move log and let the server score the run. Resolves to the server's verdict (also given to `onFinish`). */
export async function finishRowsRun(game = G) {
  const run = game?.run;
  if (!run) return null;
  if (run.finished) return run.finished;
  if (run.finishing) return run.finishing;
  const moves = run.moves.slice();
  const clientScore = run.localScore;
  run.finishing = (async () => {
    try {
      const verdict = await api.rowsRunFinish(run.id, { run_token: run.token, moves, client_score: clientScore });
      run.finished = verdict;
      try { run.onFinish?.(verdict); } catch { /* a caller hook must not break the result */ }
      return verdict;
    } finally {
      run.finishing = null;
    }
  })();
  return run.finishing;
}

function showRunResult(game) {
  const { state: s, run } = game;
  const r = s.result;
  const last = run.index + 1 >= run.count;
  const send = async () => {
    const btn = $('rows-next');
    if (btn) btn.disabled = true;
    try {
      const v = await finishRowsRun(game);
      toast(v.status === 'verified' ? `Đã xác nhận: ${v.score} điểm` : 'Kết quả không được xác nhận.', 3200);
    } catch (e) {
      toast('Không gửi được kết quả: ' + e.message);
      if (btn?.isConnected && !run.finished) btn.disabled = false;
    }
  };
  G.parts.result.replaceChildren(el('div', { class: 'rg-result' },
    el('div', { class: 'rg-stars', role: 'img', 'aria-label': `${r.stars} trên 3 sao` }, starIcons(r.stars, 34)),
    el('h2', { text: `Cảnh ${run.index + 1}/${run.count}` }),
    el('div', { class: 'res-actions' }, el('div', { class: 'res-keys' },
      last ? enterKey('Gửi kết quả', send, { id: 'rows-next' }) : enterKey('Cảnh tiếp theo', () => nextRunScene(game), { id: 'rows-next' })))));
}

// ---- demo hooks ---------------------------------------------------------------------------------------------------------------
// ?demo=rows-select | rows-partial | rows-fail | rows-trace | rows-pass
function demoPlace(list) {
  for (const [text, row, col] of list) {
    const t = G.state.level.tokens.find((x) => x.text === text && !G.state.placed[x.id]);
    if (t) R.place(G.state, t.id, row, col);
  }
  board.render(G.state, { animate: false });
  renderCode();
}

const DEMO_ROW_1 = [['Ich', 0, 0], ['auf', 0, 3], ['den', 0, 4], ['Bus', 0, 5]];
const DEMO_ALL = [...DEMO_ROW_1, ['Er', 1, 0], ['an', 1, 3], ['die', 1, 4], ['Prüfung', 1, 5], ['Wir', 2, 0], ['mit', 2, 4], ['der', 2, 5], ['Lehrerin', 2, 6]];

export async function runDemo(name) {
  if (name === 'rows-select') {
    store.saveRowsProgress({ d1: { stars: 2, score: 200 } });
    return openSelect();
  }
  await openLevel('d1');
  if (name === 'rows-partial') {
    demoPlace(DEMO_ROW_1);
  } else if (name === 'rows-fail') {
    demoPlace([['Ich', 0, 0], ['auf', 0, 3], ['dem', 0, 4], ['Bus', 0, 5], ['Er', 1, 0], ['an', 1, 3], ['die', 1, 4]]);
    await run();
    await showHint();
  } else if (name === 'rows-trace') {
    demoPlace(DEMO_ROW_1);
    await run();
    if (G?.trace?.steps.length) G.parts.trace.open = true;
  } else if (name === 'rows-pass') {
    demoPlace(DEMO_ALL);
    await run();
  }
}
