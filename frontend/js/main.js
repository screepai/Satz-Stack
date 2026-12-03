// Boot, screens and the Wort Rescue controller (glue between game.js, board.js, the puzzle panel and the API).
import { lang, t } from './i18n.js'; // first: sets <html lang> and translates the static page before anything renders
import './theme.js'; // wires the light/dark switch (theme-init.js set the theme before first paint)
import * as Game from './game.js';
import * as api from './api.js';
import { isMock } from './api.js';
import * as store from './storage.js';
import { Board } from './board.js';
import { openPuzzle } from './puzzle-modal.js';
import { TOPICS, TOPIC_NAMES, TOPIC_GLYPH } from './pieces.js';
import { el, toast, confirmDialog, wait } from './ui.js';
import { tutorNote } from './editor.js';
import { icon } from './icons.js';
import { isMuted, sfx } from './sound.js';
import { keycap } from './keycap.js';
import { initFitLegends } from './fit-legends.js';
import { initStrip, showStrip, setMode, setScore, setStatus, setStreak, setClearCombo, setLedMode } from './strip.js';
import { buildTitle, playWave, buildPreviews, buildBackdrop } from './start.js';
import { initRows, lockedLevelReferral, openPracticeRows, openSelect, openLevel, runDemo } from './rows-screen.js';
import { setScreenTitle } from './title.js';
import { initSkills, openSkills } from './skills.js';
import { initCustom, openCustom } from './custom.js';
import { initDrill, openDrill } from './drill.js';
import { isListening, setListening, speak } from './speech.js';
import { sentenceListen } from './sentence-voice.js';
import { markedText } from './gender.js';
import * as Rooms from './rooms.js';
import { mulberry } from './rng.js';
import * as RunLog from './runlog.js';
import * as Ranked from './ranked.js';
import { initLeaderboard, openLeaderboard } from './leaderboard.js';
import { LEVEL_NAME, normLevel } from './rank-ui.js';
import { copyText, initRace, openRace } from './race.js';
import { dailyBoard, dailyDate, validDailyDate } from './daily-clear.js';
import * as Pvp from './pvp-screen.js';
import { initMisakiChat, openMisakiChat, openMisakiFromAnswer } from './misaki-chat.js';
import { initReviews, syncBadge, startReviewSession } from './review-session.js';
import { seedDemo } from './reviews.js';
import { initSync, openSync, start as startSync, changed as syncChanged } from './sync-ui.js';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);

// Diagnostics for headless checks (?diag=1): collect runtime errors into the DOM.
if (params.get('diag') === '1') {
  const log = el('pre', { id: 'errlog', hidden: true });
  document.body.append(log);
  window.addEventListener('error', (e) => (log.textContent += 'ERR ' + e.message + '\n'));
  window.addEventListener('unhandledrejection', (e) => (log.textContent += 'REJ ' + (e.reason?.message || e.reason) + '\n'));
  const origErr = console.error;
  console.error = (...a) => { log.textContent += 'CON ' + a.join(' ') + '\n'; origErr(...a); };
  setTimeout(() => (log.textContent += `W ${document.documentElement.scrollWidth}/${innerWidth}\n`), 3500);
}

let G = null;
let board = null;
let busy = false;
let closeInlinePuzzle = null;
let ui = { selected: null, bomb: false };
const prefs = { mode: 'rescue', level: 'beginner', ...store.loadPrefs() };
prefs.level = normLevel(prefs.level);
const LEVEL_NOTE = { beginner: 'Dễ: 3 đáp án, gợi ý đầu miễn phí.', intermediate: 'Chuẩn: 4 đáp án, không có gợi ý miễn phí.' };

function show(id) {
  setScreenTitle(id);
  for (const s of document.querySelectorAll('.screen')) s.hidden = s.id !== id;
  if (['screen-start', 'screen-end', 'screen-pvp-end', 'screen-pvp-replay'].includes(id)) showStrip(false);
  $('strip').classList.toggle('strip-plain', ['screen-practice', 'screen-skills', 'screen-custom', 'screen-leaderboard', 'screen-race-new', 'screen-race', 'screen-pvp', 'screen-misaki', 'screen-drill'].includes(id));
  Rooms.syncChip(id);
  syncChanged(); // progress may have changed (a game, a rows level, a drill ended): a linked device pushes it soon
  window.scrollTo(0, 0);
}

function enterKey(label, onclick, { id } = {}) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'button';
  if (id) k.id = id;
  k.addEventListener('click', onclick);
  return k;
}

// ---- start screen -----------------------------------------------------------------------------
function goHome() {
  closeInlinePuzzle?.();
  closeInlinePuzzle = null;
  G = null;
  Ranked.detach();
  Rooms.leaveAll();
  Pvp.leaveAll();
  show('screen-start');
  const hs = store.getHighScore();
  $('hs-line').textContent = hs ? `Điểm cao nhất (Rescue): ${hs}` : '';
  syncBadge();
}

function syncLevelNote() {
  $('level-note').textContent = LEVEL_NOTE[prefs.level] || '';
}

function initStart() {
  for (const k of ['mode', 'level']) {
    const r = document.querySelector(`input[name=${k}][value=${prefs[k]}]`);
    if (r) r.checked = true;
    document.querySelectorAll(`input[name=${k}]`).forEach((i) =>
      i.addEventListener('change', () => {
        prefs[k] = i.value;
        store.savePrefs({ mode: prefs.mode, level: prefs.level });
        if (k === 'level') syncLevelNote();
      }),
    );
  }
  syncLevelNote();
  $('btn-play').addEventListener('click', () => playPrefs());
  $('btn-all-clear').addEventListener('click', () => startAllClear(prefs.level));
  $('btn-daily-clear').addEventListener('click', () => startDailyClear(dailyDate()));
  const syncRankedNote = () => { $('ranked-note').hidden = prefs.mode !== 'ranked'; };
  document.querySelectorAll('input[name=mode]').forEach((i) => i.addEventListener('change', syncRankedNote));
  syncRankedNote();
  $('btn-rows').addEventListener('click', () => openSelect());
  $('btn-practice-tray').addEventListener('click', () => showPractice());
  $('btn-skills').addEventListener('click', () => openSkills());
  $('btn-custom').addEventListener('click', () => openCustom());
  $('btn-misaki').addEventListener('click', () => openMisakiChat());
  $('btn-drill').addEventListener('click', () => openDrill());
  $('btn-sync').addEventListener('click', () => openSync());
  $('practice-home').addEventListener('click', goHome);
  for (const [card, btn] of [['card-rescue', 'btn-play'], ['card-rows', 'btn-rows']]) {
    $(card).addEventListener('click', (e) => {
      if (!e.target.closest('button')) $(btn).click();
    });
  }
  const hs = store.getHighScore();
  $('hs-line').textContent = hs ? `Điểm cao nhất (Rescue): ${hs}` : '';
  buildPreviews();
  buildBackdrop();
  playWave(buildTitle());
  document.addEventListener('keydown', onPresenterShortcut);
}

// Prepare real screens from home: Ctrl+Alt+1 opens the classroom form, Ctrl+Alt+2 the make-puzzles screen, Ctrl+Alt+4 a practice duel with Misaki.
async function onPresenterShortcut(e) {
  if (!e.ctrlKey || !e.altKey || e.shiftKey || e.metaKey || e.repeat || e.isComposing || e.defaultPrevented) return;
  if ($('screen-start').hidden || e.target.closest?.('input, textarea, select, [contenteditable]')) return;
  const open = {
    Digit1: () => Rooms.openRoomNew(),
    Digit2: () => openCustom(),
    Digit4: () => Pvp.openMisakiTraining(),
  }[e.code];
  if (!open) return;
  e.preventDefault();
  try {
    await open();
  } catch (err) {
    toast('Không mở được: ' + err.message);
  }
}

const PRACTICE_LEVEL = { variables: 'd2', conditions: 'd3', loops: 'd1', functions: 'd5' };

function showPractice() {
  const saved = store.practiceFocus(TOPICS);
  const topic = saved.topic || 'loops';
  const level = /^d\d+$/.test(saved.levelId || '') ? saved.levelId : PRACTICE_LEVEL[topic];
  const back = () => showPractice();
  const title = $('practice-title');
  title.textContent = 'Luyện theo lỗi';
  $('practice-focus').textContent = saved.count ? `${TOPIC_NAMES[topic]} · ${saved.count} lần sai gần đây` : 'Bắt đầu với động từ.';
  const items = [['Phân tích câu', () => openPracticeRows(level, 'trace', back), 'search', 'Xem từng thành phần của câu, hàng này sang hàng khác'],
    ['Sửa lỗi trên bàn', () => openPracticeRows(level, 'repair', back, level === saved.levelId ? saved.rows : null), 'alert', 'Bàn có sẵn một câu sai, tìm và sửa']];
  items.push(['Thử lại Wort Rescue', async () => {
    const seed = saved.puzzleId || (await api.nextPuzzle({
      topic, level: 'beginner', tier: 1, kind: 'rescue',
    })).id;
    const result = await api.rematch(seed, 'beginner');
    if ($('screen-practice').hidden) return;
    await openPuzzle({ puzzle: result.puzzle, topic, title: 'Thử lại Wort Rescue',
      tag: 'luyện tập', penalties: false, standalone: true, intro: result.text, introSource: result.source, closeLabel: 'Về bài luyện' });
  }, 'rotate', 'Một câu cùng khái niệm, có gia sư giải thích']);
  let opening = false;
  $('practice-items').replaceChildren(...items.map(([label, open, ic, desc]) => {
    const button = keycap({ tag: 'button', topic: 'neutral', legendClass: 'practice-body', cls: 'practice-key',
      legend: el('span', { class: 'practice-in' }, icon(ic, { size: 22, cls: 'practice-ico' }),
        el('span', { class: 'practice-text' }, el('span', { class: 'practice-label', text: label }), el('span', { class: 'practice-desc', text: desc })),
        icon('chevron-right', { size: 20, cls: 'practice-go' })) });
    button.type = 'button';
    button.addEventListener('click', async () => {
      if (opening) return;
      opening = true;
      button.disabled = true;
      try {
        await open();
      } catch (e) {
        toast('Không mở được bài luyện: ' + e.message);
      } finally {
        opening = false;
        button.disabled = false;
        if (!$('screen-practice').hidden) button.focus({ preventScroll: true });
      }
    });
    return el('li', { class: 'practice-item' }, button);
  }));
  show('screen-practice');
  showStrip(true, { back: goHome, backLabel: 'Về màn hình chính' });
  setMode('LUYỆN TẬP');
  setStreak(null);
  title.focus({ preventScroll: true });
}

// ---- game setup -------------------------------------------------------------------------------
function ensureBoard() {
  if (board) return;
  const legend = $('legend');
  for (const t of TOPICS) {
    legend.append(el('li', {}, keycap({ topic: t, legend: TOPIC_GLYPH[t], legendClass: 'legend' }), TOPIC_NAMES[t]));
  }
  board = new Board({
    boardEl: $('board'),
    trayEl: $('tray'),
    itemsEl: $('items'),
    handlers: {
      getState: () => G,
      getUi: () => ui,
      onPlace,
      onBomb,
      onBugTap,
      onHint: (t) => toast(t, 1800),
      onSelect: (i, focusBoard, force) => {
        if (!G || G.phase !== 'play' || !G.tray[i]) return;
        ui.bomb = false;
        ui.selected = force ? i : ui.selected === i ? null : i;
        render();
        if (focusBoard && ui.selected != null) $('board').focus();
      },
      onItem,
    },
  });
}

async function exitGame() {
  if (busy && !closeInlinePuzzle) return;
  if (RunLog.active()) {
    // a ranked / race run ends with a "quit" move and is scored as it stands
    const ch = await confirmDialog({
      title: 'Kết thúc ván này?',
      text: 'Ván sẽ kết thúc ngay và được tính theo điểm hiện tại.',
      buttons: [{ label: 'Kết thúc ván', value: 'go', variant: 'danger' }, { label: 'Chơi tiếp', value: 'no', variant: 'ghost' }],
    });
    if (ch === 'go' && !busy && G && G.phase !== 'over') {
      busy = true;
      await finish('quit');
    }
    return;
  }
  const game = G;
  const ch = await confirmDialog({
    title: 'Thoát ván chơi?',
    text: 'Tiến trình ván này sẽ mất.',
    buttons: [{ label: 'Thoát', value: 'go', variant: 'danger' }, { label: 'Chơi tiếp', value: 'no', variant: 'ghost' }],
  });
  if (ch === 'go' && G === game && (!busy || closeInlinePuzzle)) goHome();
}

/** Plays what the home setup says: a ranked run (server seed, move log) or a normal game. */
function playPrefs() {
  if (prefs.mode === 'ranked') return playRun('ranked', prefs.level);
  startGame({ mode: prefs.mode, level: prefs.level });
}

let runStarting = false;
/** Ranked / race run: nickname + POST /api/runs, then a rescue game dealt from the server seed. */
async function playRun(kind, level, race = null) {
  if (runStarting) return;
  runStarting = true;
  try {
    const res = await Ranked.beginRun({ kind, level, race });
    if (!res) return;
    if (res.unranked) startGame({ mode: 'rescue', level });
    else startGame({ mode: 'rescue', level: normLevel(res.run.level) }, null, res.run);
  } finally {
    runStarting = false;
  }
}

/** run (optional) = ranked/race run from Ranked.beginRun: the game is dealt from mulberry(run.seed) and every move is logged. */
function startGame({ crossClearDemo = false, day = null, ...opts }, setup, run = null) {
  ensureBoard();
  Rooms.resetProgress();
  Ranked.attach(run);
  const rng = run ? mulberry(run.seed) : params.get('demo') ? mulberry(7) : Math.random;
  G = Game.newGame({ ...opts, rng });
  G.seenIds = store.loadSeenPuzzles(); // puzzles from earlier games stay excluded
  ui = { selected: null, bomb: false, crossClearDemo, day };
  $('screen-game').classList.toggle('cross-clear-demo', crossClearDemo);
  $('screen-game').classList.toggle('is-one-tray', !!G.oneTray);
  $('rescue-question').hidden = true;
  $('rescue-answer').hidden = true;
  $('rescue-answer').replaceChildren();
  busy = false;
  if (setup) setup(G);
  showRescueBoard(run);
  if (G.lock) {
    G.phase = 'locked';
    render();
  }
}

function showRescueBoard(run = null) {
  show('screen-game');
  showStrip(true, { back: exitGame, backLabel: 'Thoát ván chơi' });
  setLedMode('rescue');
  const modeWord = run ? (run.kind === 'race' ? 'Đấu tốc độ' : 'Xếp hạng') : ui.day ? 'Dọn sạch hằng ngày' : G.oneTray ? 'Dọn sạch bàn' : G.mode === 'rescue' ? 'Rescue' : 'Luyện tập';
  setMode(`WORT RESCUE · ${LEVEL_NAME[G.level]} · ${modeWord}`);
  render();
}

const canReviewRescue = () => !ui.crossClearDemo && !api.inCompetition();

function askAboutRescue(attempt) {
  if (!attempt || !canReviewRescue()) return;
  const ended = !$('screen-end').hidden;
  openMisakiFromAnswer(attempt, () => {
    if (ended) show('screen-end');
    else {
      showRescueBoard();
      $('board').focus({ preventScroll: true });
    }
  });
}

function render(extra = {}) {
  board.render(G, { ...ui, ...extra });
  $('cross-clear-hint').hidden = !ui.crossClearDemo || G.placements !== 0;
  hud();
  banner();
}

function hud() {
  Rooms.reportProgress(G);
  setScore(G.score);
  setStreak(G.streak);
  setStatus(G.status);
  paintPracticeStatus();
}

function paintPracticeStatus() {
  const panel = $('practice-status');
  panel.hidden = G.mode !== 'practice';
  if (panel.hidden) return;
  const goal = $('all-clear-goal');
  goal.hidden = !G.oneTray;
  if (G.oneTray) {
    goal.replaceChildren(icon('trophy', { size: 18 }), `Dọn sạch bàn · Còn ${G.tray.filter(Boolean).length} khối`);
    if (ui.day) goal.append(el('time', { datetime: ui.day, text: ui.day }));
  }
  setClearCombo(Game.clearCombo(G));
  const repair = $('practice-repair');
  const row = G.phase === 'play' ? G.bugLines.findLast((b) => b.grammar) : null;
  repair.hidden = !row;
  repair.onclick = row ? () => onBugTap(row.id) : null;
  if (row) repair.textContent = G.oneTray ? 'Sửa hàng lỗi' : 'Sửa hàng lỗi để nhận lượt xáo';
}

function banner() {
  const b = $('lock-banner');
  const locked = G.phase === 'locked' && G.lock;
  $('tray-zone').classList.toggle('is-locked', !!locked);
  b.hidden = !locked;
  if (!locked) return;
  const L = G.lock;
  const tierText = L.boss ? 'Boss · 2 câu' : `Mức ${L.tier}`;
  b.className = 'lock-banner t-' + L.topic;
  b.textContent = '';
  b.append(
    el('div', { class: 'lb-title' }, icon('lock', { size: 22 }), `${L.count >= 4 ? '4+' : L.count} hàng bị khóa`),
    el('div', { class: 'lb-sub' }, el('span', { class: 'chip', text: TOPIC_NAMES[L.topic] }), `${tierText} · ${Game.baseFor(L)} điểm gốc`),
    el('div', { class: 'lb-actions' },
      enterKey('Giải đố', () => runLock(), { id: 'btn-solve' }),
      listenAllowed() ? listenToggle() : null,
      G.items.undo > 0 && G.snapshot
        ? el('button', { class: 'btn', type: 'button', onclick: doUndo }, icon('undo', { size: 16 }), 'Hoàn tác')
        : null),
  );
}

/** Listening practice is for plain Wort Rescue practice only: never ranked, race, PvP or a classroom. */
const listenAllowed = () => G.mode === 'practice' && !RunLog.active() && !Rooms.getStudent();

/** "Nghe" switch next to "Giải đố": sentence-ordering puzzles then come with their German sentence to listen to (saved on this device). */
function listenToggle() {
  const on = isListening();
  const k = keycap({ tag: 'button', topic: 'neutral', legend: el('span', { class: 'ls-in' }, icon('volume', { size: 18 }), el('span', { text: 'Nghe câu' })), legendClass: 'kb-label', variant: 'btn', cls: 'ls-toggle' });
  k.type = 'button';
  k.setAttribute('aria-pressed', on ? 'true' : 'false');
  k.setAttribute('aria-label', 'Nghe câu tiếng Đức khi gặp câu đố sắp xếp câu');
  k.addEventListener('click', () => {
    setListening(!on);
    banner();
    $('lock-banner').querySelector('.ls-toggle')?.focus({ preventScroll: true });
  });
  return k;
}

// ---- input handlers ---------------------------------------------------------------------------
async function onPlace(idx, r, c) {
  if (busy || G.phase !== 'play') return;
  busy = true;
  const res = Game.place(G, idx, r, c);
  if (!res) {
    busy = false;
    return;
  }
  RunLog.place(idx, r, c);
  ui.selected = null;
  if ((ui.crossClearDemo || G.oneTray) && res.lock && !res.lock.boss) {
    G.phase = 'locked';
    busy = false;
    sfx('lock');
    return runLock({ dropped: res.placed, lock: true });
  }
  render({ dropped: res.placed, lock: !!res.lock });
  if (res.expired.length) toast('Hàng lỗi đã tự biến mất.');
  if (res.lock) {
    setTimeout(() => sfx('lock'), 70);
    G.phase = 'locked';
    render();
    busy = false;
    return;
  }
  await afterResolution();
  busy = false;
}

function onItem(key) {
  if (busy || G.phase !== 'play') return;
  if (key === 'bomb') {
    ui.bomb = !ui.bomb;
    ui.selected = null;
    render();
    if (ui.bomb) toast('Chạm vào một ô để nổ vùng 3×3.', 2200);
  } else if (key === 'shuffle' && Game.shuffle(G)) {
    RunLog.shuffle();
    ui.selected = null;
    render();
    toast('Đã xáo khay khối.');
    busy = true;
    afterResolution().then(() => (busy = false));
  }
}

async function onBomb(r, c) {
  if (busy) return;
  const cleared = Game.bomb(G, r, c);
  ui.bomb = false;
  if (!cleared) {
    toast('Không có ô nào để xóa ở đây (ô lỗi không bị bom xóa).');
    render();
    return;
  }
  RunLog.bomb(r, c);
  busy = true;
  board.lastPlaced = [[r, c]];
  sfx('bomb');
  render();
  await board.animateClear(cleared);
  render();
  await afterResolution();
  busy = false;
}

function doUndo() {
  if (busy || !Game.undo(G)) return;
  RunLog.undo();
  ui.selected = null;
  render();
  toast('Đã hoàn tác lần đặt khối.');
}

// ---- puzzle flow ------------------------------------------------------------------------------
// Demo hook against the real API: keep asking until the requested puzzle type shows up.
let demoType = !isMock && (params.get('demo') || '').startsWith('puzzle-') ? params.get('demo').slice(7).replace(/-/g, '_') : null;
let demoTries = 0;

async function fetchPuzzle(p) {
  for (;;) {
    try {
      const puzzle = await api.nextPuzzle({
        topic: p.topic,
        tier: p.tier,
        level: G.level,
        kind: p.kind,
        template_id: p.template_id ?? null,
        exclude_ids: G.seenIds.slice(-500), // the server caps this list at 1000
        exclude_templates: G.recentTemplates.slice(-3),
        ...(listenAllowed() && isListening() ? { listen: true } : {}), // the answer comes back as `speech` on sentence-ordering puzzles
      });
      Game.noteSeen(G, puzzle);
      if (!ui.crossClearDemo) store.recordSeenPuzzle(puzzle.id);
      if (demoType && puzzle.type !== demoType && ++demoTries < 80) continue;
      demoType = null;
      return puzzle;
    } catch (e) {
      if (e.status === 404 && Rooms.getStudent()?.set_id) { // a classroom with a custom set: the set is used up
        await confirmDialog({ title: 'Bạn đã giải hết bộ câu đố của lớp', text: 'Cảm ơn bạn! Hãy báo cho giáo viên.',
          buttons: [{ label: 'Về màn hình chính', value: 'home', variant: 'primary' }] });
        goHome();
        return new Promise(() => {}); // the game is gone; nothing is left to resume
      }
      await confirmDialog({
        title: 'Không tải được câu đố',
        text: e.message + '. Kiểm tra kết nối rồi thử lại.',
        buttons: [{ label: 'Thử lại', value: 'retry', variant: 'primary' }],
      });
    }
  }
}

const attemptsFor = () => (G.mode === 'rescue' ? 1 : 3);

function recordCorrect(puzzle, kind, answer, result) {
  if (!result.correct) return;
  G.rightLog.push({ puzzle_id: puzzle.id, kind, ...answer });
  if (G.rightLog.length > 12) G.rightLog.shift();
}

async function runLock(placement) {
  if (busy || G.phase !== 'locked') return;
  const game = G;
  busy = true;
  G.phase = 'puzzle';
  const L = G.lock;
  const inlineHost = (ui.crossClearDemo || G.oneTray) && !L.boss ? $('rescue-question') : null;
  if (inlineHost) {
    $('rescue-answer').hidden = true;
    $('rescue-answer').replaceChildren();
    inlineHost.hidden = false;
    inlineHost.replaceChildren(el('p', { class: 'inline-puzzle-loading', role: 'status', text: 'Đang tải câu đố…' }));
  }
  render(placement);
  const useDbg = G.items.debugger > 0;
  if (useDbg) G.items.debugger--;
  const free = Game.freeHintLevel(G, useDbg);
  const parts = L.boss ? 2 : 1;
  const base = Game.baseFor(L);
  let maxHint = 0;
  let failed = null;
  let solved = null;
  let askedAttempt = null;
  const served = [];

  for (let i = 0; i < parts; i++) {
    let template_id = null;
    if (isMock && inlineHost) {
      if ((G.placements === 1 || G.oneTray) && L.rows.length === 1 && L.cols.length === 1) template_id = 'de_bus_pred';
      else if (G.oneTray && L.count === 1) template_id = 'de_train_fill';
    }
    const puzzle = await fetchPuzzle({ topic: L.topic, tier: L.boss ? 3 : L.tier, kind: 'rescue', template_id });
    served.push(puzzle.id);
    const countText = L.boss ? 'Boss' : `${L.count} hàng`;
    const closeOn = inlineHost ? new Promise((resolve) => { closeInlinePuzzle = resolve; }) : null;
    inlineHost?.replaceChildren();
    const res = await openPuzzle({
      puzzle,
      topic: L.topic,
      title: inlineHost ? `${L.count} hàng bị khóa` : `${TOPIC_NAMES[L.topic]} · ${countText}`,
      boss: L.boss ? `Boss ${i + 1}/2` : null,
      maxAttempts: attemptsFor(),
      free,
      coachLevel: G.level,
      listenToggle: listenAllowed(),
      inlineHost,
      closeOn,
      track: !ui.crossClearDemo,
      noReview: ui.crossClearDemo,
      misakiReview: canReviewRescue(),
      onAttempt: (answer, result, shown) => recordCorrect(shown || puzzle, 'rescue', answer, result),
      onResult: (r) => { if (!r.correct && G.mode === 'rescue' && G.mistakes >= 1) setStatus('crash'); },
      awardText: (h) => {
        if (i < parts - 1) return 'Đúng câu 1/2. Còn một câu nữa.';
        const r = Game.reward(G, { base, maxHint: Math.max(maxHint, h), free });
        return `+${r.points} điểm`;
      },
    });
    if (G !== game) return;
    if (res.askMisaki) askedAttempt = res.misakiAttempt;
    closeInlinePuzzle = null;
    maxHint = Math.max(maxHint, res.maxHint);
    if (res.puzzle && res.puzzle !== puzzle) Game.noteSeen(G, res.puzzle); // a Listen puzzle was swapped for this one (no penalty)
    if (!res.correct) {
      failed = { puzzle: res.puzzle || puzzle, response: res.response, answer: res.answer };
      break;
    }
    solved = res;
  }

  RunLog.lock(served, useDbg);
  if (inlineHost) inlineHost.hidden = true;
  if (!failed) {
    const allClear = Game.allClearOnLock(G);
    const r = Game.applyCorrect(G, { base, maxHint, free, lines: L.count });
    if (inlineHost) {
      showClearAnswer(L, solved, r, allClear);
      // A short screen may have scrolled to the check button. Bring the whole board back for the clear.
      if ($('board').parentElement.getBoundingClientRect().top < $('strip').getBoundingClientRect().bottom) {
        window.scrollTo({ top: 0, behavior: 'instant' });
      }
    }
    sfx('clear', { streak: G.streak, combo: G.combo?.count, lines: L.count, allClear });
    const cross = L.rows.length === 1 && L.cols.length === 1 ? [L.rows[0], L.cols[0]] : null;
    await board.animateClear(L.cells, { points: inlineHost ? 0 : r.points, color: `var(--cap-${L.topic})`, cross, lines: L.count, allClear });
    Game.finishLock(G);
    render();
    if (!inlineHost) toast(allClear ? `Dọn sạch bàn! · +${r.points} điểm` : `+${r.points} điểm${r.clean ? '' : ' (đã dùng gợi ý)'}`);
    for (const it of r.newItems) toast(`Nhận vật phẩm: ${it}`, 3200);
    await afterResolution();
  } else {
    const w = Game.applyWrong(G, failed);
    if (w.result === 'crash') {
      await finish('crash');
    } else {
      sfx('wrong');
      await board.animateBug(L.cells);
      render();
      toast(G.mode === 'rescue' ? 'Hàng này thành hàng lỗi. Trạng thái: Cảnh báo.' : 'Hàng này thành hàng lỗi, sẽ tự biến mất sau 5 lượt.', 3400);
      await afterResolution();
    }
  }
  if (inlineHost && document.activeElement === document.body) $('board').focus({ preventScroll: true });
  busy = false;
  if (G === game && (!$('screen-game').hidden || !$('screen-end').hidden)) askAboutRescue(askedAttempt);
}

function showClearAnswer(lock, { response, sentence, misakiAttempt }, { points, clean }, allClear) {
  const host = $('rescue-answer');
  const status = el('span', { class: 'sv-status', role: 'status' });
  const listen = (!isMock && sentenceListen(response.sentence_voice, sentence)) || el('button', {
    class: 'btn', type: 'button', text: 'Nghe', onclick: async () => {
      if (isMuted()) {
        status.textContent = 'Âm thanh đang tắt';
        return;
      }
      status.textContent = '';
      if (!await speak(sentence)) status.textContent = 'Chưa nghe được, thử lại sau.';
    },
  });
  host.replaceChildren(
    el('div', { class: 'clear-summary', role: 'status' }, icon('check', { size: 18 }),
      el('strong', { text: allClear ? 'Dọn sạch bàn!' : `Đã xóa ${lock.count} hàng/cột` }),
      el('span', { text: `+${points} điểm${clean ? '' : ' (đã dùng gợi ý)'}` })),
    el('div', { class: 'clear-sentence' },
      el('span', { lang: 'de' }, markedText(sentence, response.gender_marks || [])), listen, status),
    misakiAttempt ? el('button', { class: 'btn', type: 'button', text: 'Hỏi Misaki về câu này',
      onclick: () => { if (!busy) askAboutRescue(misakiAttempt); } }) : null);
  host.hidden = false;
}

async function fetchComebackPuzzle(row) {
  for (const tier of new Set([row.tier, 1, 2, 3])) {
    try {
      const puzzle = await api.nextPuzzle({
        topic: row.topic, grammar: row.grammar, tier, level: G.level, kind: 'rescue', listen_disabled: true,
        different_from: row.puzzleId, exclude_ids: G.seenIds.slice(-500), exclude_templates: G.recentTemplates.slice(-3),
      });
      if (puzzle.id !== row.puzzleId && puzzle.grammar === row.grammar) {
        Game.noteSeen(G, puzzle);
        if (!ui.crossClearDemo) store.recordSeenPuzzle(puzzle.id);
        return puzzle;
      }
    } catch (e) {
      if (e.status !== 404) throw e;
    }
  }
  return null;
}

async function onBugTap(bugId) {
  if (busy || G.phase !== 'play') return;
  const bl = G.bugLines.find((b) => b.id === bugId);
  if (!bl) return;
  const rescue = G.mode === 'rescue';
  const comeback = G.mode === 'practice' && bl.grammar;
  busy = true;
  try {
    const ch = await confirmDialog({
      title: 'Sửa lỗi?',
      text: comeback ? 'Giải một câu mới cùng điểm ngữ pháp để xóa hàng lỗi.'
        : rescue ? 'Trả lời sai là thua ván.' : 'Giải câu đố Sửa lỗi để xóa hàng lỗi này.',
      buttons: [
        { label: 'Sửa lỗi', value: 'go', variant: rescue ? 'danger' : 'primary' },
        { label: 'Để sau', value: 'no', variant: 'ghost' },
      ],
    });
    if (ch !== 'go') return;
    let puzzle;
    if (comeback) {
      try {
        puzzle = await fetchComebackPuzzle(bl);
      } catch {
        toast('Không tải được câu đố sửa lỗi. Hãy thử lại.');
        return;
      }
      if (!puzzle) {
        toast('Chưa có câu đố khác cho điểm ngữ pháp này.');
        return;
      }
    } else {
      puzzle = await fetchPuzzle({ topic: bl.topic, tier: 1, kind: 'debug', template_id: bl.templateId });
    }
    const topic = puzzle.topic || bl.topic;
    const res = await openPuzzle({
      puzzle,
      topic,
      title: `Sửa lỗi · ${TOPIC_NAMES[topic]}`,
      tag: 'SỬA LỖI',
      maxAttempts: attemptsFor(),
      penalties: false,
      coachLevel: G.level,
      track: !ui.crossClearDemo,
      noReview: ui.crossClearDemo,
      misakiReview: canReviewRescue(),
      onAttempt: (answer, result, shown) => recordCorrect(shown || puzzle, 'debug', answer, result),
      onResult: (r) => { if (!r.correct && rescue) setStatus('crash'); },
      awardText: () => `+${Game.BUG_FIX_POINTS} điểm Redemption`,
    });
    RunLog.bugfix(bugId, puzzle.id);
    if (res.correct) {
      const fx = Game.fixBug(G, bugId, res.puzzle || puzzle);
      sfx('crack');
      await board.animateCrack(fx.cells);
      render();
      toast(comeback ? `Đã sửa hàng lỗi! +${fx.points} điểm` : `Đã sửa lỗi! +${fx.points} điểm. Trạng thái: Ổn định.`);
      for (const it of fx.newItems) toast(`Nhận vật phẩm: ${it}`, 3200);
      await afterResolution();
    } else {
      const w = Game.applyDebugWrong(G, { puzzle: res.puzzle || puzzle, response: res.response, answer: res.answer });
      if (w.result === 'crash') await finish('crash');
      else toast('Chưa sửa được hàng lỗi.');
    }
    if (res.askMisaki) askAboutRescue(res.misakiAttempt);
  } finally {
    busy = false;
  }
}

// ---- stuck handling ---------------------------------------------------------------------------
async function afterResolution() {
  if (G.oneTray) {
    if (G.grid.every((row) => row.every((cell) => !cell))) return finish('all_clear');
    if (!Game.anyFit(G)) return finish('one_tray');
    render();
    return;
  }
  let tries = 0;
  while (G.phase !== 'over' && !Game.anyFit(G)) {
    if (G.mode === 'practice') {
      tries++;
      if (tries === 1) {
        const rows = Game.fullestRows(G);
        const cells = Game.cellsOfRows(G, rows);
        await board.animateClear(cells);
        Game.clearCells(G, cells);
        toast('Hết chỗ đặt khối: đã tự động dọn 3 hàng đầy nhất.', 3400);
      } else {
        Game.clearEverything(G);
        toast('Đã dọn lưới để bạn chơi tiếp.', 3000);
      }
      render();
      continue;
    }
    if (G.lastCommitUsed) {
      await finish('nofit');
      return;
    }
    const ch = await confirmDialog({
      title: 'Hết chỗ đặt khối',
      text: 'Cơ hội cuối (1 lần mỗi ván): giải đúng một câu đố mức 3 để dọn 3 hàng đầy nhất và chơi tiếp. Sai hoặc bỏ qua là kết thúc ván.',
      buttons: [
        { label: 'Cơ hội cuối', value: 'go', variant: 'primary' },
        { label: 'Bỏ qua', value: 'skip', variant: 'ghost' },
      ],
    });
    if (ch !== 'go') {
      await finish('nofit');
      return;
    }
    G.lastCommitUsed = true;
    const topic = Game.lastCommitTopic(G);
    const puzzle = await fetchPuzzle({ topic, tier: 3, kind: 'last_commit' });
    const res = await openPuzzle({
      puzzle,
      topic: puzzle.topic || topic,
      title: `Cơ hội cuối · ${TOPIC_NAMES[puzzle.topic || topic]}`,
      tag: 'CƠ HỘI CUỐI',
      maxAttempts: 1,
      penalties: false,
      coachLevel: G.level,
      misakiReview: canReviewRescue(),
      onAttempt: (answer, result, shown) => recordCorrect(shown || puzzle, 'last_commit', answer, result),
      awardText: () => 'Dọn 3 hàng đầy nhất!',
    });
    RunLog.lastCommit(puzzle.id);
    if (!res.correct) {
      Game.failLastCommit(G, { puzzle: res.puzzle || puzzle, response: res.response, answer: res.answer });
      await finish('nofit', true);
      if (res.askMisaki) askAboutRescue(res.misakiAttempt);
      return;
    }
    const cells = Game.cellsOfRows(G, Game.fullestRows(G));
    await board.animateClear(cells);
    Game.clearCells(G, cells);
    render();
    toast('Cơ hội cuối thành công! Ván chơi tiếp tục.');
    if (res.askMisaki) askAboutRescue(res.misakiAttempt);
  }
  render();
}

async function finish(reason, alreadyOver) {
  if (!alreadyOver) Game.endGame(G, reason);
  RunLog.end(reason);
  render();
  if (reason === 'crash') await board.animateCrash();
  else await wait(500);
  if (G.mode === 'rescue' && !Ranked.isRun()) store.setHighScore(G.score);
  showEnd();
}

// ---- end screen -------------------------------------------------------------------------------
function rematchButton(wrong) {
  const game = G;
  const button = el('button', { class: 'btn', type: 'button', text: 'Thử lại lỗi này' });
  button.addEventListener('click', async () => {
    if (game.rematchBusy) return;
    game.rematchBusy = true;
    button.disabled = true;
    button.textContent = 'Đang tải câu đố…';
    try {
      const result = await api.rematch(wrong.puzzleId, game.level);
      if (G !== game || $('screen-end').hidden) return;
      await openPuzzle({
        puzzle: result.puzzle, topic: result.puzzle.topic, title: 'Thử lại lỗi này',
        tag: 'luyện tập', penalties: false, standalone: true,
        intro: result.text, introSource: result.source,
      });
    } catch (e) {
      toast('Không tải được câu đố: ' + e.message);
    } finally {
      game.rematchBusy = false;
      button.disabled = false;
      button.textContent = 'Thử lại lỗi này';
      if (!$('screen-end').hidden) button.focus({ preventScroll: true });
    }
  });
  return button;
}

function showEnd() {
  const crash = G.endReason === 'crash';
  const allClear = G.endReason === 'all_clear';
  const badge = $('end-badge');
  badge.className = 'end-badge';
  badge.textContent = '';
  if (allClear) badge.append(icon('trophy', { size: 16 }), 'HOÀN THÀNH');
  else badge.append(el('i', { class: 'led on', style: { '--c': crash ? 'var(--crash)' : 'var(--warn)' } }), crash ? 'SẬP' : 'HẾT VÁN');
  const quit = G.endReason === 'quit';
  $('end-title').textContent = crash ? 'Bàn đã sập' : quit ? 'Ván đã kết thúc' : 'Hết chỗ đặt khối';
  $('end-sub').textContent = crash ? 'Bạn đã sai lần thứ hai trong ván này.' : quit ? 'Bạn đã chọn kết thúc ván.' : 'Không còn khối nào đặt vừa lưới.';
  if (G.oneTray) {
    $('end-title').textContent = allClear ? 'Dọn sạch bàn!' : 'Còn ô trên bàn';
    $('end-sub').textContent = allClear ? `Bạn đã dọn sạch bàn trong ${G.placements} lượt đặt.` : 'Thử lại với cùng khay để tìm cách dọn hết các ô.';
  }
  $('btn-share-daily').hidden = !ui.day;
  $('daily-share-text').hidden = true;
  $('end-score').textContent = G.score;
  $('end-score').dataset.v = String(G.score);
  $('end-streak').textContent = G.bestStreak;
  $('end-bugs').textContent = G.bugsFixed;
  $('end-mist').textContent = G.wrongLog.length;
  const hs = store.getHighScore();
  $('end-hs').textContent = Ranked.isRun() ? '' : G.mode === 'rescue' ? (G.score >= hs && G.score > 0 ? 'Kỷ lục mới!' : `Điểm cao nhất: ${hs}`) : 'Chế độ Luyện tập không tính điểm xếp hạng.';

  const ul = $('end-report');
  ul.textContent = '';
  if (!G.wrongLog.length) ul.append(el('li', { class: 'empty', text: 'Không có câu trả lời sai nào trong ván này.' }));
  for (const w of G.wrongLog) {
    ul.append(
      el('li', { class: 'rep t-' + w.topic },
        el('div', { class: 'rep-top' },
          el('span', { class: 'chip', text: TOPIC_NAMES[w.topic] }),
          w.kind === 'debug' || w.kind === 'last_commit' ? el('span', { class: 'cm', text: w.kind === 'debug' ? 'Sửa lỗi' : 'Cơ hội cuối' }) : null),
        el('p', { class: 'rep-prompt', text: w.prompt }),
        w.explanation ? el('p', { class: 'rep-explain', text: w.explanation }) : null,
        w.puzzleId ? rematchButton(w) : null),
    );
  }

  const topics = [...new Set(G.wrongLog.map((w) => w.topic))];
  const pr = $('end-practice');
  pr.textContent = '';
  pr.append(el('div', { class: 'pv-label', text: topics.length ? 'Luyện lại chủ đề này' : 'Luyện tập theo chủ đề' }));
  const row = el('div', { class: 'row' });
  for (const t of topics.length ? topics : TOPICS) {
    const k = keycap({ tag: 'button', topic: t, legend: `Luyện lại: ${TOPIC_NAMES[t]}`, legendClass: 'kb-label', variant: 'btn' });
    k.type = 'button';
    k.dataset.topic = t;
    k.addEventListener('click', () => startGame({ mode: 'practice', level: G.level, focusTopic: t }));
    row.append(k);
  }
  pr.append(row);
  show('screen-end');
  $('end-title').focus({ preventScroll: true });
  Ranked.afterEnd(G);
  loadDebrief();
}

/** Tutor summary between the receipt and the error report. Silent on failure; never writes into a stale screen. */
function loadDebrief() {
  const game = G;
  document.getElementById('end-debrief')?.remove();
  const wrong = game.wrongLog.filter((w) => w.puzzleId).slice(-12);
  if (!wrong.length && !game.rightLog.length) return;
  const slot = el('div', { id: 'end-debrief', class: 'end-debrief' },
    el('h2', { class: 'report-h', text: 'Tổng kết' }), tutorNote({ loading: true, named: true }));
  $('end-report').previousElementSibling.before(slot);
  const body = {
    level: game.level,
    mode: game.mode,
    end_reason: game.endReason === 'crash' ? 'crash' : 'nofit',
    wrong: wrong.map((w) => ({ puzzle_id: w.puzzleId, kind: w.kind, ...w.attempt })),
    right: game.rightLog,
  };
  api.debrief(body).then((r) => {
    if (G !== game || $('screen-end').hidden || !slot.isConnected) return;
    slot.replaceChildren(el('h2', { class: 'report-h', text: 'Tổng kết' }),
      tutorNote({ text: r.text, source: r.source, context: 'tổng kết', named: true }));
    const k = r.focus_topic && $('end-practice').querySelector(`[data-topic="${r.focus_topic}"]`);
    if (k) {
      k.classList.add('enter-key');
      const ret = el('span', { class: 'ret', 'aria-hidden': 'true' }, icon('enter', { size: 14 }));
      k.querySelector('.cap-top').append(ret);
      slot.append(k);
    }
  }).catch(() => {
    if (slot.isConnected) slot.remove();
  });
}

$('btn-again').addEventListener('click', () => {
  const run = Ranked.lastRun(); // ranked: a fresh ranked run; race: a new run of the same race code
  if (run) playRun(run.kind, run.level, run.race);
  else if (ui.day) startDailyClear(ui.day);
  else if (G.oneTray) startAllClear(G.level);
  else startGame({ mode: G.mode, level: G.level });
});
$('btn-share-daily').addEventListener('click', async () => {
  if (!ui.day) return;
  const name = t('Dọn sạch hằng ngày');
  const result = t(G.endReason === 'all_clear' ? `Bạn đã dọn sạch bàn trong ${G.placements} lượt đặt.` : 'Còn ô trên bàn');
  const url = new URL(location.pathname, location.origin);
  url.searchParams.set('daily', ui.day);
  if (isMock) url.searchParams.set('mock', '1');
  if (lang() === 'en') url.searchParams.set('lang', 'en');
  const text = `Satz Stack · ${name} · ${ui.day}\n${result}`;
  try {
    if (navigator.share) {
      await navigator.share({ title: `Satz Stack · ${name}`, text, url: url.href });
      return;
    }
  } catch (error) {
    if (error.name === 'AbortError') return;
  }
  const field = $('daily-share-text');
  field.value = `${text}\n${url.href}`;
  field.hidden = false;
  if (await copyText(field.value, field)) {
    field.hidden = true;
    $('btn-share-daily').focus({ preventScroll: true });
    toast('Đã sao chép kết quả.');
  }
});
$('btn-menu').addEventListener('click', goHome);
$('btn-end-skills').addEventListener('click', () => openSkills());

// ---- demo hooks (?mock=1&demo=board | lock | puzzle-<type> | rows-select | rows-3 | rows-3-fail | rows-pass | end) ----
function demoSetup(s) {
  const map = { v: 'variables', c: 'conditions', l: 'loops', f: 'functions' };
  const rows = ['........', '..vv....', '.vvvcc..', 'llvvccf.', 'lllc.fff', 'llccfff.', '........', 'BBBBBBBB'];
  rows.forEach((str, r) =>
    [...str].forEach((ch, c) => {
      if (ch === '.') return;
      s.grid[r][c] = ch === 'B' ? { topic: 'conditions', bug: true, bugId: 1 } : { topic: map[ch], bug: false, bugId: null };
    }),
  );
  s.bugLines = [{ id: 1, cells: [...Array(8)].map((_, c) => [7, c]), topic: 'conditions', templateId: isMock ? 'de_buy_bug' : 'conditions_bug', placementsLeft: 5 }];
  s.nextBugId = 2;
  s.mistakes = 1;
  s.score = 1240;
  s.streak = 3;
  s.bestStreak = 3;
  s.items.bomb = 1;
  s.items.undo = 1;
  s.seenIds = [];
  Game.refreshStatus(s);
  const demo = params.get('demo');
  if (demo === 'lock' || demo.startsWith('puzzle-')) {
    // complete row 5 (loops/functions majority) to create a lock
    s.grid[5][7] = { topic: 'loops', bug: false, bugId: null };
    s.snapshot = { grid: s.grid.map((r) => r.map((c) => (c ? { ...c } : null))), tray: s.tray.slice(), score: s.score, placements: 0, bugLines: s.bugLines.map((b) => ({ ...b })) };
    s.lock = Game.findLock(s);
    s.lock.topic = 'loops';
  }
}

function crossClearSetup(s) {
  const intersection = 3;
  const block = (topic) => ({ topic, bug: false, bugId: null });
  for (let i = 0; i < Game.SIZE; i++) {
    if (i === intersection) continue;
    s.grid[intersection][i] = block('conditions');
    s.grid[i][intersection] = block('conditions');
  }
  // One obstacle per quadrant keeps the square out until the cross opens the center.
  [[1, 1], [1, 6], [6, 1], [6, 6]].forEach(([r, c], i) => { s.grid[r][c] = block(TOPICS[i]); });
  s.tray = [
    { id: 'demo-dot', topic: 'conditions', cells: [[0, 0]], w: 1, h: 1 },
    { id: 'demo-square', topic: 'loops', cells: Array.from({ length: 9 }, (_, i) => [Math.floor(i / 3), i % 3]), w: 3, h: 3 },
    { id: 'demo-elbow', topic: 'functions', cells: [[0, 0], [1, 0], [1, 1]], w: 2, h: 2 },
  ];
  s.seenIds = [];
  s.streak = s.bestStreak = 2;
}

function startAllClear(level) {
  startGame({ mode: 'practice', level, oneTray: true }, (s) => {
    const topic = 'conditions';
    const block = (t = topic) => ({ topic: t, bug: false, bugId: null });
    // The cross consumes (4, 3), leaving a five-cell gap for the remaining two pieces.
    for (let i = 0; i < Game.SIZE; i++) {
      if (i !== 3) s.grid[i][3] = block();
      if (i !== 3 && i !== 4) s.grid[3][i] = block();
    }
    for (let c = 0; c < 3; c++) s.grid[4][c] = block('variables');
    s.tray = [2, 3, 2].map((w, i) => ({
      id: `all-clear-${i}`, topic: i === 2 ? 'loops' : topic,
      cells: Array.from({ length: w }, (_, c) => [0, c]), w, h: 1,
    }));
    if (isMock) s.seenIds = [];
  });
}

function startDailyClear(day) {
  startGame({ mode: 'practice', level: 'beginner', oneTray: true, day }, (s) => {
    Object.assign(s, dailyBoard(day));
    if (isMock) s.seenIds = [];
  });
}

// Sample skill data for ?demo=skills (shown only, never saved).
function demoSkills() {
  const now = Date.now();
  const mk = (topic, type, recent, wrong = '') => ({ topic, type, attempts: recent.length + 2, correct: recent.filter(Boolean).length + 2, recent, lastWrongPrompt: wrong, updatedAt: now });
  return {
    loops_range_fill: mk('loops', 'fill_blank', [true, true, true, true, true, true]),
    loops_x_bug: mk('loops', 'find_bug', [true, false, true, true, true], 'Tìm từ sai: Ich kaufen einen Apfel.'),
    loops_y_predict: mk('loops', 'predict_output', [false, false, true]),
    vars_a_fill: mk('variables', 'fill_blank', [true, true, true, true]),
    vars_a_parsons: mk('variables', 'parsons', [true, false, true, false]),
    cond_a_bug: mk('conditions', 'find_bug', [false, true], 'Với chủ ngữ ich, động từ kết thúc bằng -e.'),
    func_a_fill: mk('functions', 'fill_blank', [true, true, true]),
    func_a_transform: mk('functions', 'transform', [false, true, true]),
    loops_a_listen: mk('loops', 'listen', [true, true, true]),
    cond_a_reply: mk('conditions', 'reply', [true, false, false]),
  };
}

async function boot() {
  initFitLegends();
  initStrip();
  initRows({ show, home: goHome, askMisaki: openMisakiFromAnswer });
  initSkills({
    show,
    home: goHome,
    practice: (focusTopic) => startGame({ mode: 'practice', level: prefs.level, focusTopic }),
    play: () => playPrefs(),
    level: () => prefs.level,
  });
  initDrill({ show, home: goHome, level: () => prefs.level });
  initCustom({ show, home: goHome, level: () => prefs.level, room: (setId) => Rooms.openRoomNew({ set: setId }) });
  initMisakiChat({
    show,
    home: goHome,
    level: () => prefs.level,
    lockedLevelReferral,
    // what her action keycaps do (they only run on a click); "make a puzzle" is handled inside misaki-chat.js
    run: {
      rescue: ({ mode, level, focus_topic }) => startGame({ mode, level, focusTopic: focus_topic || undefined }),
      rows: ({ level_id }) => openLevel(level_id),
      practice_tray: () => showPractice(),
      skills: () => openSkills(),
      article_drill: () => openDrill(),
      pvp_training: ({ misaki }) => Pvp.startMisakiTraining(misaki),
      review: () => { goHome(); startReviewSession(); },
    },
  });
  if (isMock && params.get('reviews') === 'demo') seedDemo((await import('./mock-api.js')).demoReviewPuzzles());
  initStart();
  initReviews({ level: () => prefs.level });
  initSync({
    show,
    home: goHome,
    onApplied: () => { // a sync merged progress from another device
      syncBadge();
      const hs = store.getHighScore();
      if (!$('screen-start').hidden) $('hs-line').textContent = hs ? `Điểm cao nhất (Rescue): ${hs}` : '';
    },
  });
  startSync();
  Ranked.initRanked({ openBoard: (level) => openLeaderboard({ level }) });
  initLeaderboard({ show, home: goHome, level: () => prefs.level, playRun });
  initRace({ show, home: goHome, level: () => prefs.level, playRun });
  Pvp.initPvp({ show, home: goHome, level: () => prefs.level, getBoard: () => { ensureBoard(); return board; } });
  Rooms.initRooms({ show, home: goHome, level: () => prefs.level, play: (level) => startGame({ mode: 'rescue', level: LEVEL_NAME[level] ? normLevel(level) : prefs.level }) });
  if (Pvp.resumeIfAny()) return;
  const duelCode = params.get('duel');
  if (duelCode) return Pvp.openDuel(duelCode);
  const teach = params.get('teach');
  if (teach) return Rooms.openTeach(teach);
  const roomCode = params.get('room');
  if (roomCode) return Rooms.openJoin(roomCode);
  const raceCode = params.get('race');
  if (raceCode) return openRace(raceCode);
  const setId = params.get('set');
  if (setId) return openCustom({ shared: setId });
  if (params.has('daily')) {
    const day = params.get('daily');
    return startDailyClear(validDailyDate(day) ? day : dailyDate());
  }
  const demo = params.get('demo');
  if (!demo) return;
  if (demo === 'all-clear') return startAllClear(normLevel(params.get('level') || 'beginner'));
  if (demo === 'cross-clear') return startGame({ mode: 'practice', level: 'beginner', crossClearDemo: true }, crossClearSetup);
  if (demo === 'skills') return openSkills({ sample: demoSkills() });
  if (demo === 'custom') return openCustom();
  if (demo === 'misaki') return openMisakiChat();
  if (demo === 'drill') return openDrill();
  if (demo === 'judge') return showPractice(); // legacy URL: ordinary practice, without a separate judge flow
  if (demo.startsWith('rows-')) return runDemo(demo);
  const mode = params.get('mode') || 'rescue';
  if (demo === 'end') {
    // ?mock=1&demo=end&run=ranked|race[&rcode=DEMO1] shows the ranked / race end screen (needs a saved nickname)
    const kind = params.get('run');
    const begun = kind ? await Ranked.beginRun({ kind, level: normLevel(params.get('level') || 'beginner'), race: kind === 'race' ? params.get('rcode') || 'DEMO1' : null }) : null;
    startGame({ mode, level: normLevel(params.get('level') || 'beginner') }, (s) => {
      demoSetup(s);
      s.grid = s.grid.map((r) => r.map(() => null));
      s.bugLines = [];
      s.wrongLog = [
        { topic: 'variables', prompt: 'Điền mạo từ đúng vào chỗ trống: Ich suche ___ Hund.', explanation: 'Suchen đi với Akkusativ. Danh từ giống đực ở Akkusativ dùng "den".', kind: 'rescue' },
        { topic: 'loops', prompt: 'Tìm từ sai trong câu: Ich kaufen einen Apfel.', explanation: 'Với chủ ngữ "ich", động từ kết thúc bằng -e: ich kaufe.', kind: 'debug' },
      ];
      s.bugsFixed = 1;
      s.bestStreak = 5;
      s.score = 2180;
    }, begun?.run || null);
    Game.endGame(G, 'crash');
    RunLog.end('crash');
    store.setHighScore(1500);
    return showEnd();
  }
  startGame({ mode, level: normLevel(params.get('level') || 'beginner') }, demoSetup);
  if (demo.startsWith('puzzle-')) await runLock();
}
boot();
