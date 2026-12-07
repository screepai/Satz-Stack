// Boot, screens and the Wort Rescue controller (glue between game.js, board.js, the puzzle panel and the API).
import { lang, t } from './i18n.js'; // first: sets <html lang> and translates the static page before anything renders
import './theme.js'; // wires the light/dark switch (theme-init.js set the theme before first paint)
import * as Game from './game.js';
import * as api from './api.js';
import { isMock } from './api.js';
import * as store from './storage.js';
import { Board } from './board.js';
import { openPuzzle } from './puzzle-modal.js';
import { TOPICS, TOPIC_NAMES, TOPIC_GLYPH, reserveIds } from './pieces.js';
import { el, toast, confirmDialog, wait } from './ui.js';
import { tutorNote } from './editor.js';
import { icon } from './icons.js';
import { isMuted, sfx } from './sound.js';
import { keycap } from './keycap.js';
import { initFitLegends } from './fit-legends.js';
import { initStrip, showStrip, setMode, setScore, setStatus, setStreak, setClearCombo, setClearGoal, setLedMode } from './strip.js';
import { buildTitle, playWave, buildPreviews, buildBackdrop, refreshHomeStats, setDailyPathRunner } from './start.js';
import { initRows, lockedLevelReferral, openPracticeRows, openSelect, openLevel, runDemo } from './rows-screen.js';
import { setScreenTitle } from './title.js';
import { initSkills, openSkills } from './skills.js';
import { initCustom, openCustom } from './custom.js';
import { initDrill, openDrill } from './drill.js';
import { isListening, setListening, speak } from './speech.js';
import { sentenceListen } from './sentence-voice.js';
import { markedText } from './gender.js';
import * as Rooms from './rooms.js';
import * as Tournament from './tournament.js';
import { mulberry } from './rng.js';
import * as RunLog from './runlog.js';
import * as RunSave from './runsave.js';
import * as Ranked from './ranked.js';
import { initLeaderboard, openLeaderboard } from './leaderboard.js';
import { LEVEL_NAME, validLevel } from './rank-ui.js';
import { initRace, openRace } from './race.js';
import { activityUrl, copyText } from './browser-links.js';
import { crossClearSetup, demoEndSetup, demoPuzzleSelector, demoSetup, demoSkills } from './rescue-demo.js';
import { dailyBoard, dailyDate, validDailyDate } from './daily-clear.js';
import * as Pvp from './pvp-screen.js';
import { initMisakiChat, openMisakiChat, openMisakiFromAnswer } from './misaki-chat.js';
import { initLexicon, openLexicon } from './lexicon-screen.js';
import { initStories, openStories } from './stories-screen.js';
import { markDailyStep } from './daily-path.js';
import * as reinforcement from './misaki-reinforcement.js';
import { noteGrammarMiss } from './reviews.js';
import { STORAGE_KEY as VAULT_KEY, announceChange as announceVaultChange } from './misaki-vault.js';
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
let prefs = loadRescuePrefs();
const LEVEL_NOTE = { easy: 'Dễ: 3 đáp án, gợi ý đầu miễn phí.', standard: 'Chuẩn: 4 đáp án, không có gợi ý miễn phí.' };

const RAIL_SCREENS = new Set([
  'screen-start', 'screen-skills', 'screen-rows-select', 'screen-practice',
  'screen-leaderboard', 'screen-pvp', 'screen-race-new', 'screen-race',
  'screen-room-new', 'screen-room-join', 'screen-custom', 'screen-sync', 'screen-lexicon', 'screen-stories',
]);

function syncShell(id) {
  const hasRail = RAIL_SCREENS.has(id);
  document.body.classList.toggle('with-rail', hasRail);
  document.body.classList.toggle('on-start', id === 'screen-start');
  const tabbar = $('mob-tabbar');
  if (tabbar) tabbar.hidden = !hasRail;
  for (const btn of document.querySelectorAll('#app-rail .rail-item[data-screen], #mob-tabbar .mob-tab[data-screen]')) {
    const active = (btn.dataset.screen || '').split(' ').includes(id);
    btn.classList.toggle('is-active', active);
    if (active) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  }
}

function show(id) {
  setScreenTitle(id);
  for (const s of document.querySelectorAll('.screen')) s.hidden = s.id !== id;
  if (['screen-start', 'screen-end', 'screen-pvp-end', 'screen-pvp-replay'].includes(id)) showStrip(false);
  $('strip').classList.toggle('strip-plain', [
    'screen-practice', 'screen-skills', 'screen-custom', 'screen-leaderboard', 'screen-race-new', 'screen-race',
    'screen-pvp', 'screen-misaki', 'screen-drill', 'screen-sync', 'screen-room-new', 'screen-room-join', 'screen-rows-select', 'screen-lexicon', 'screen-stories',
    'screen-tournament',
  ].includes(id));
  syncShell(id);
  Rooms.syncChip(id);
  Tournament.syncBar(id);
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
  ui.abort?.abort();
  closeInlinePuzzle?.();
  closeInlinePuzzle = null;
  G = null;
  busy = false;
  RunSave.clear();
  Ranked.detach();
  Rooms.leaveAll();
  Pvp.leaveAll();
  show('screen-start');
  const hs = store.getHighScore();
  $('hs-line').textContent = hs ? `Điểm cao nhất (Rescue): ${hs}` : '';
  refreshHomeStats();
  syncBadge();
}

function loadRescuePrefs() {
  const saved = store.loadPrefs();
  return { mode: saved.mode || 'rescue', level: validLevel(saved.level || 'easy') };
}

function paintRescuePrefs() {
  for (const input of document.querySelectorAll('input[name=mode], input[name=level]')) {
    input.checked = input.value === prefs[input.name];
  }
  $('level-note').textContent = LEVEL_NOTE[prefs.level] || '';
  $('ranked-note').hidden = prefs.mode !== 'ranked';
}

function initStart() {
  for (const input of document.querySelectorAll('input[name=mode], input[name=level]')) {
    input.addEventListener('change', () => {
      prefs[input.name] = input.value;
      store.savePrefs(prefs);
      paintRescuePrefs();
      syncChanged();
    });
  }
  paintRescuePrefs();
  $('btn-play').addEventListener('click', () => playPrefs());
  $('btn-all-clear').addEventListener('click', () => startAllClear(prefs.level));
  $('btn-daily-clear').addEventListener('click', () => startDailyClear(dailyDate()));
  $('btn-rows').addEventListener('click', () => openSelect());
  $('btn-practice-tray').addEventListener('click', () => showPractice());
  $('btn-skills').addEventListener('click', () => openSkills());
  $('btn-custom').addEventListener('click', () => openCustom());
  $('btn-misaki').addEventListener('click', () => openMisakiChat());
  $('btn-drill').addEventListener('click', () => openDrill());
  $('btn-sync').addEventListener('click', () => openSync());
  $('practice-home').addEventListener('click', goHome);
  // Persistent desktop rail + mobile bottom tabbar navigation
  $('app-rail')?.addEventListener('click', (e) => {
    const btn = e.target.closest('.rail-item[data-screen]');
    if (!btn || btn.classList.contains('is-active')) return;
    Rooms.leaveAll();
    Pvp.leaveAll();
  }, true);
  $('rail-home')?.addEventListener('click', () => goHome());
  $('rail-rows')?.addEventListener('click', () => openSelect());
  $('rail-skills')?.addEventListener('click', () => openSkills());
  $('rail-misaki')?.addEventListener('click', () => openMisakiChat());
  $('rail-lexicon')?.addEventListener('click', () => openLexicon());
  $('rail-stories')?.addEventListener('click', () => openStories());
  const mobActions = {
    home: () => goHome(),
    skills: () => openSkills(),
    misaki: () => openMisakiChat(),
    pvp: () => $('btn-pvp')?.click(),
    leaderboard: () => $('btn-leaderboard')?.click(),
  };
  for (const tab of document.querySelectorAll('#mob-tabbar [data-mob-nav]')) {
    tab.addEventListener('click', () => {
      if (tab.classList.contains('is-active')) return;
      Rooms.leaveAll();
      Pvp.leaveAll();
      mobActions[tab.dataset.mobNav]?.();
    });
  }
  for (const [card, btn] of [['card-rescue', 'btn-play'], ['card-rows', 'btn-rows']]) {
    $(card).addEventListener('click', (e) => {
      if (!e.target.closest('button')) $(btn).click();
    });
  }
  const hs = store.getHighScore();
  $('hs-line').textContent = hs ? `Điểm cao nhất (Rescue): ${hs}` : '';
  syncShell('screen-start');
  buildPreviews();
  buildBackdrop();
  playWave(buildTitle({ onHome: goHome }));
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
      topic, level: 'easy', tier: 1, kind: 'rescue',
    })).id;
    const result = await api.rematch(seed, 'easy');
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
      closeOn: ui.timeUpSignal,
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
    else startGame({ mode: 'rescue', level: validLevel(res.run.level) }, null, res.run);
  } finally {
    runStarting = false;
  }
}

/** A ranked or race run that was open when this tab reloaded. */
function resumeRun(saved) {
  startGame({ mode: 'rescue', level: validLevel(saved.run.level) }, null, saved.run, saved);
}

/** run (optional) = ranked/race run from Ranked.beginRun: the game is dealt from mulberry(run.seed) and every move is logged. */
function startGame({ crossClearDemo = false, day = null, ...opts }, setup, run = null, resume = null) {
  ui.abort?.abort();
  closeInlinePuzzle?.();
  closeInlinePuzzle = null;
  ensureBoard();
  Rooms.resetProgress();
  Ranked.attach(run);
  if (resume) {
    // a reloaded page: the same run, its moves so far and the last settled game (runsave.js)
    RunLog.resume(run, resume.moves);
    G = { ...resume.game, rng: RunSave.countedRng(mulberry, run.seed, resume.rngCalls | 0) };
    reserveIds([...G.tray, ...(G.snapshot?.tray || [])]);
  } else {
    RunSave.clear();
    const rng = run ? RunSave.countedRng(mulberry, run.seed) : params.get('demo') ? mulberry(7) : Math.random;
    G = Game.newGame({ ...opts, rng });
    G.seenIds = store.loadSeenPuzzles(); // puzzles from earlier games stay excluded
  }
  // a tournament run carries both the run and the room credentials; a plain ranked / race run carries only the run
  const room = run && !run.tournament ? null : Rooms.getStudent();
  const puzzleApi = api.createPuzzleSession({ run, room, extra: run?.extra, onRoundOver: run?.tournament ? () => tournamentTimeUp() : undefined });
  let timeUp = () => {};
  const timeUpSignal = run?.tournament ? new Promise((resolve) => { timeUp = resolve; }) : null; // settles when the round clock runs out: closes an open puzzle panel
  ui = { selected: null, bomb: false, crossClearDemo, day, room, puzzleApi, abort: new AbortController(), tournament: !!run?.tournament, timeUp, timeUpSignal, replay: null };
  $('screen-game').classList.toggle('cross-clear-demo', crossClearDemo);
  $('screen-game').classList.toggle('is-one-tray', !!G.oneTray);
  $('rescue-question').hidden = true;
  $('rescue-answer').hidden = true;
  $('rescue-answer').replaceChildren();
  busy = false;
  if (setup) setup(G);
  showRescueBoard(run);
  if (resume) return continueResumed(resume.pending);
  if (G.lock) {
    G.phase = 'locked';
    render();
  }
  checkpoint();
}

/** Run games only: saves the settled game so a reload can carry the run on. `force` = a step in the middle of an action
 *  whose game state is already consistent (the Last Commit offer). */
function checkpoint(force = false) {
  if (!G || (busy && !force) || G.finishing || !RunLog.active() || !G.rng?.calls) return;
  if (G.phase !== 'play' && G.phase !== 'locked') return;
  RunSave.checkpoint({ run: RunLog.current(), moves: RunLog.moves(), game: G, rngCalls: G.rng.calls() });
}

/** busy ends: the game is settled again. */
function release(game) {
  if (G !== game) return;
  busy = false;
  checkpoint();
}

/** After a reload: pick the interrupted step up again with the same puzzles (and answers already given). */
function continueResumed(pending) {
  const game = G;
  const action = pending?.action || null;
  ui.replay = pending?.puzzles?.length ? pending.puzzles.slice() : null;
  toast('Đã khôi phục ván đang chơi.', 2600);
  if (G.phase === 'locked') {
    ui.lockAuto = action?.t === 'lock' || lockAutoOpens();
    render();
    if (ui.lockAuto) void runLock();
    return;
  }
  if (action?.t === 'bugfix') return void onBugTap(action.bug, { resumed: true });
  ui.resumeLastCommit = action?.t === 'last_commit';
  busy = true;
  void afterResolution().finally(() => release(game));
}

function showRescueBoard(run = null) {
  show('screen-game');
  showStrip(true, { back: exitGame, backLabel: 'Thoát ván chơi' });
  setLedMode('rescue');
  const modeWord = run ? (run.tournament ? 'Giải đấu' : run.kind === 'race' ? 'Đấu tốc độ' : 'Xếp hạng') : ui.day ? 'Dọn sạch hằng ngày' : G.oneTray ? 'Dọn sạch bàn' : G.mode === 'rescue' ? 'Rescue' : 'Luyện tập';
  setMode(`WORT RESCUE · ${LEVEL_NAME[G.level]} · ${modeWord}`);
  render();
}

const canReviewRescue = () => !ui.crossClearDemo && !ui.puzzleApi.inCompetition;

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
  if (G.oneTray) setClearGoal({ left: G.tray.filter(Boolean).length, total: G.tray.length, day: ui.day || '' });
  setClearCombo(Game.clearCombo(G), G);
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
  b.hidden = !locked || !!ui.lockAuto; // a lock that opens its puzzle by itself never shows the banner
  if (!locked || ui.lockAuto) return;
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
const listenAllowed = () => G.mode === 'practice' && !ui.puzzleApi.inCompetition;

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
  const game = G;
  busy = true;
  let handedToLock = false;
  try {
    const res = Game.place(G, idx, r, c);
    if (!res) return;
    RunLog.place(idx, r, c);
    ui.selected = null;
    if ((ui.crossClearDemo || G.oneTray) && res.lock && !res.lock.boss) {
      G.phase = 'locked';
      busy = false;
      handedToLock = true;
      sfx('lock');
      return await runLock({ dropped: res.placed, lock: true });
    }
    render({ dropped: res.placed, lock: !!res.lock });
    if (res.expired.length) toast('Hàng lỗi đã tự biến mất.');
    if (res.lock) {
      setTimeout(() => sfx('lock'), 70);
      G.phase = 'locked';
      ui.lockAuto = lockAutoOpens();
      render();
      busy = false;
      checkpoint();
      handedToLock = true;
      if (ui.lockAuto) {
        await runLock();
        if (G === game && G.phase === 'locked') { // it did not open (should not happen): fall back to the banner
          ui.lockAuto = false;
          render();
        }
      }
      return;
    }
    await afterResolution();
  } finally {
    if (!handedToLock) release(game);
  }
}

function onItem(key) {
  if (busy || G.phase !== 'play') return;
  if (key === 'bomb') {
    ui.bomb = !ui.bomb;
    ui.selected = null;
    render();
    if (ui.bomb) toast('Chạm vào một ô để nổ vùng 3×3.', 2200);
  } else if (key === 'shuffle' && Game.shuffle(G)) {
    const game = G;
    RunLog.shuffle();
    ui.selected = null;
    render();
    toast('Đã xáo khay khối.');
    busy = true;
    afterResolution().then(() => release(game));
  }
}

async function onBomb(r, c) {
  if (busy) return;
  const game = G;
  const cleared = Game.bomb(G, r, c);
  ui.bomb = false;
  if (!cleared) {
    toast('Không có ô nào để xóa ở đây (ô lỗi không bị bom xóa).');
    render();
    return;
  }
  RunLog.bomb(r, c);
  busy = true;
  try {
    board.lastPlaced = [[r, c]];
    sfx('bomb');
    render();
    await board.animateClear(cleared);
    if (G !== game) return;
    render();
    await afterResolution();
  } finally {
    release(game);
  }
}

function doUndo() {
  if (busy || !Game.undo(G)) return;
  RunLog.undo();
  ui.selected = null;
  render();
  checkpoint();
  toast('Đã hoàn tác lần đặt khối.');
}

// ---- puzzle flow ------------------------------------------------------------------------------
// Demo hook against the real API: keep asking until the requested puzzle type shows up.
const matchDemoPuzzle = demoPuzzleSelector(params.get('demo'), isMock);

async function fetchPuzzle(p) {
  const { abort: { signal }, puzzleApi, room, crossClearDemo } = ui;
  const game = G;
  const kept = ui.replay?.[0];
  if (kept) { // a reloaded step: the puzzle the server already served for it
    Game.noteSeen(game, kept.puzzle);
    RunSave.servedPuzzle(kept.puzzle);
    return kept.puzzle;
  }
  while (!signal.aborted) {
    try {
      const puzzle = await puzzleApi.nextPuzzle({
        topic: p.topic,
        tier: p.tier,
        level: game.level,
        kind: p.kind,
        template_id: p.template_id ?? null,
        exclude_ids: game.seenIds.slice(-500), // the server caps this list at 1000
        exclude_templates: game.recentTemplates.slice(-3),
        ...(listenAllowed() && isListening() ? { listen: true } : {}), // the answer comes back as `speech` on sentence-ordering puzzles
      }, { signal });
      if (signal.aborted) return null;
      Game.noteSeen(game, puzzle);
      RunSave.servedPuzzle(puzzle);
      if (!crossClearDemo && !api.isPuzzleAlias(puzzle.id)) store.recordSeenPuzzle(puzzle.id); // a scored run's alias means nothing to later practice
      if (!matchDemoPuzzle(puzzle)) continue;
      return puzzle;
    } catch (e) {
      if (signal.aborted) return null;
      if (e.status === 404 && room?.set_id) { // a classroom with a custom set: the set is used up
        await confirmDialog({ title: 'Bạn đã giải hết bộ câu đố của lớp', text: 'Cảm ơn bạn! Hãy báo cho giáo viên.',
          buttons: [{ label: 'Về màn hình chính', value: 'home', variant: 'primary' }] });
        if (!signal.aborted) goHome();
        return null;
      }
      if (ui.tournament && [403, 409, 410].includes(e.status)) { // past the deadline: the attempt is over, not the whole room
        tournamentTimeUp();
        return null;
      }
      if (room && (e.status === 410 || e.status === 403)) {
        await confirmDialog({ title: 'Không thể tiếp tục trong phòng này', text: e.message,
          buttons: [{ label: 'Về màn hình chính', value: 'home', variant: 'primary' }] });
        if (!signal.aborted) goHome();
        return null;
      }
      const retry = await confirmDialog({
        title: 'Không tải được câu đố',
        text: e.message + '. Kiểm tra kết nối rồi thử lại.',
        buttons: [{ label: 'Thử lại', value: 'retry', variant: 'primary' }],
        closeOn: ui.timeUpSignal,
      });
      if (retry !== 'retry' || signal.aborted || G !== game || game.phase === 'over') return null;
    }
  }
  return null;
}

const attemptsFor = () => (G.mode === 'rescue' ? 1 : 3);

/** openPuzzle, kept for a reload: a reloaded step that was already answered gets the same answer back without asking. */
async function askPuzzle(opts) {
  const kept = ui.replay?.shift();
  if (!ui.replay?.length) ui.replay = null;
  if (kept?.res) {
    RunSave.answered(kept.res);
    return kept.res;
  }
  const initialHints = Array.isArray(kept?.hints) ? kept.hints : [];
  const startHint = Math.max(opts.startHint || 0, kept?.hint || 0, initialHints.length);
  if (startHint) {
    if (initialHints.length) for (let i = 0; i < initialHints.length; i++) RunSave.hinted(i + 1, initialHints[i]);
    else RunSave.hinted(startHint);
  }
  // saved as soon as the answer is checked, not when the panel closes: a reload on the feedback keeps that answer
  const res = await openPuzzle({ ...opts, startHint, initialHints,
    onHint: (lv, h) => {
      opts.onHint?.(lv, h);
      RunSave.hinted(lv, h);
    },
    onResult: (r, meta) => {
      opts.onResult?.(r);
      RunSave.answered({ correct: r.correct, maxHint: meta?.maxHint, response: r, answer: meta?.answer, puzzle: opts.puzzle });
    } });
  if (res && 'correct' in res && !res.timedOut) RunSave.answered(res);
  return res;
}

/** Tournament play only: with no Undo to choose, the lock opens its puzzle at once (the banner exists for the Undo choice). */
const lockAutoOpens = () => ui.tournament && !(G.items.undo > 0 && G.snapshot);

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
  ui.lockAuto = false; // the puzzle is open now: the banner (if it ever showed) is done
  RunSave.beginStep({ t: 'lock' });
  const inlineHost = (ui.crossClearDemo || G.oneTray) && !L.boss ? $('rescue-question') : null;
  let askedAttempt = null;
  let resolved = false;
  try {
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
    const served = [];

    for (let i = 0; i < parts; i++) {
      let template_id = null;
      if (isMock && inlineHost) {
        if ((G.placements === 1 || G.oneTray) && L.rows.length === 1 && L.cols.length === 1) template_id = 'de_bus_pred';
        else if (G.oneTray && L.count === 1) template_id = 'de_train_fill';
      }
      const puzzle = await fetchPuzzle({ topic: L.topic, tier: L.boss ? 3 : L.tier, kind: 'rescue', template_id });
      if (!puzzle || G !== game || game.phase === 'over') return;
      served.push(puzzle.id);
      const countText = L.boss ? 'Boss' : `${L.count} hàng`;
      const closeOn = inlineHost ? new Promise((resolve) => { closeInlinePuzzle = resolve; }) : ui.timeUpSignal;
      inlineHost?.replaceChildren();
      const res = await askPuzzle({
        puzzle,
        puzzleApi: ui.puzzleApi,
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
      if (G !== game || game.phase === 'over') return; // over: the tournament round ran out under the open puzzle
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
    resolved = true;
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
      if (G !== game || game.phase === 'over') return;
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
        if (G !== game || game.phase === 'over') return;
        render();
        toast(G.mode === 'rescue' ? 'Hàng này thành hàng lỗi. Trạng thái: Cảnh báo.' : 'Hàng này thành hàng lỗi, sẽ tự biến mất sau 5 lượt.', 3400);
        await afterResolution();
      }
    }
    if (G === game && inlineHost && document.activeElement === document.body) $('board').focus({ preventScroll: true });
    if (G === game && (!$('screen-game').hidden || !$('screen-end').hidden)) askAboutRescue(askedAttempt);
  } finally {
    if (G === game) {
      closeInlinePuzzle = null;
      if (!resolved && game.phase === 'puzzle') game.phase = 'locked';
      release(game);
    }
  }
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
  const { abort: { signal }, puzzleApi, crossClearDemo } = ui;
  const game = G;
  for (const tier of new Set([row.tier, 1, 2, 3])) {
    try {
      const puzzle = await puzzleApi.nextPuzzle({
        topic: row.topic, grammar: row.grammar, tier, level: game.level, kind: 'rescue', listen_disabled: true,
        different_from: row.puzzleId, exclude_ids: game.seenIds.slice(-500), exclude_templates: game.recentTemplates.slice(-3),
      }, { signal });
      if (signal.aborted) return null;
      if (puzzle.id !== row.puzzleId && puzzle.grammar === row.grammar) {
        Game.noteSeen(game, puzzle);
        if (!crossClearDemo) store.recordSeenPuzzle(puzzle.id);
        return puzzle;
      }
    } catch (e) {
      if (signal.aborted) return null;
      if (e.status !== 404) throw e;
    }
  }
  return null;
}

async function onBugTap(bugId, { resumed = false } = {}) {
  if (busy || G.phase !== 'play') return;
  const game = G;
  const bl = G.bugLines.find((b) => b.id === bugId);
  if (!bl) return;
  const rescue = G.mode === 'rescue';
  const comeback = G.mode === 'practice' && bl.grammar;
  busy = true;
  try {
    const ch = resumed ? 'go' : await confirmDialog({
      title: 'Sửa lỗi?',
      text: comeback ? 'Giải một câu mới cùng điểm ngữ pháp để xóa hàng lỗi.'
        : rescue ? 'Trả lời sai là thua ván.' : 'Giải câu đố Sửa lỗi để xóa hàng lỗi này.',
      buttons: [
        { label: 'Sửa lỗi', value: 'go', variant: rescue ? 'danger' : 'primary' },
        { label: 'Để sau', value: 'no', variant: 'ghost' },
      ],
      closeOn: ui.timeUpSignal,
    });
    if (ch !== 'go' || G !== game || game.phase === 'over') return;
    RunSave.beginStep({ t: 'bugfix', bug: bugId });
    let puzzle;
    if (comeback) {
      try {
        puzzle = await fetchComebackPuzzle(bl);
      } catch {
        toast('Không tải được câu đố sửa lỗi. Hãy thử lại.');
        return;
      }
      if (G !== game || game.phase === 'over') return;
      if (!puzzle) {
        toast('Chưa có câu đố khác cho điểm ngữ pháp này.');
        return;
      }
    } else {
      puzzle = await fetchPuzzle({ topic: bl.topic, tier: 1, kind: 'debug', template_id: bl.templateId });
    }
    if (!puzzle || G !== game || game.phase === 'over') return;
    const topic = puzzle.topic || bl.topic;
    const res = await askPuzzle({
      puzzle,
      puzzleApi: ui.puzzleApi,
      topic,
      title: `Sửa lỗi · ${TOPIC_NAMES[topic]}`,
      tag: 'SỬA LỖI',
      maxAttempts: attemptsFor(),
      penalties: false,
      coachLevel: G.level,
      closeOn: ui.timeUpSignal,
      track: !ui.crossClearDemo,
      noReview: ui.crossClearDemo,
      misakiReview: canReviewRescue(),
      onAttempt: (answer, result, shown) => recordCorrect(shown || puzzle, 'debug', answer, result),
      onResult: (r) => { if (!r.correct && rescue) setStatus('crash'); },
      awardText: () => `+${Game.BUG_FIX_POINTS} điểm Redemption`,
    });
    if (G !== game || game.phase === 'over') return;
    RunLog.bugfix(bugId, puzzle.id);
    if (res.correct) {
      const fx = Game.fixBug(G, bugId, res.puzzle || puzzle);
      sfx('crack');
      await board.animateCrack(fx.cells);
      if (G !== game || game.phase === 'over') return;
      render();
      toast(comeback ? `Đã sửa hàng lỗi! +${fx.points} điểm` : `Đã sửa lỗi! +${fx.points} điểm. Trạng thái: Ổn định.`);
      for (const it of fx.newItems) toast(`Nhận vật phẩm: ${it}`, 3200);
      await afterResolution();
    } else {
      const w = Game.applyDebugWrong(G, { puzzle: res.puzzle || puzzle, response: res.response, answer: res.answer });
      if (w.result === 'crash') await finish('crash');
      else toast('Chưa sửa được hàng lỗi.');
    }
    if (G === game && res.askMisaki) askAboutRescue(res.misakiAttempt);
  } finally {
    release(game);
  }
}

// ---- stuck handling ---------------------------------------------------------------------------
async function afterResolution() {
  const game = G;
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
        if (G !== game) return;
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
    checkpoint(true); // the offer below waits on the player: a reload here comes back to it
    const resumed = ui.resumeLastCommit;
    ui.resumeLastCommit = false;
    const ch = resumed ? 'go' : await confirmDialog({
      title: 'Hết chỗ đặt khối',
      text: 'Cơ hội cuối (1 lần mỗi ván): giải đúng một câu đố mức 3 để dọn 3 hàng đầy nhất và chơi tiếp. Sai hoặc bỏ qua là kết thúc ván.',
      buttons: [
        { label: 'Cơ hội cuối', value: 'go', variant: 'primary' },
        { label: 'Bỏ qua', value: 'skip', variant: 'ghost' },
      ],
      closeOn: ui.timeUpSignal,
    });
    if (G !== game || game.phase === 'over') return;
    if (ch !== 'go') {
      await finish('nofit');
      return;
    }
    RunSave.beginStep({ t: 'last_commit' });
    G.lastCommitUsed = true;
    const topic = Game.lastCommitTopic(G);
    const puzzle = await fetchPuzzle({ topic, tier: 3, kind: 'last_commit' });
    if (!puzzle || G !== game || game.phase === 'over') return;
    const res = await askPuzzle({
      puzzle,
      puzzleApi: ui.puzzleApi,
      topic: puzzle.topic || topic,
      title: `Cơ hội cuối · ${TOPIC_NAMES[puzzle.topic || topic]}`,
      tag: 'CƠ HỘI CUỐI',
      maxAttempts: 1,
      penalties: false,
      coachLevel: G.level,
      closeOn: ui.timeUpSignal,
      misakiReview: canReviewRescue(),
      onAttempt: (answer, result, shown) => recordCorrect(shown || puzzle, 'last_commit', answer, result),
      awardText: () => 'Dọn 3 hàng đầy nhất!',
    });
    if (G !== game || game.phase === 'over') return;
    RunLog.lastCommit(puzzle.id);
    if (!res.correct) {
      Game.failLastCommit(G, { puzzle: res.puzzle || puzzle, response: res.response, answer: res.answer });
      await finish('nofit', true);
      if (G === game && res.askMisaki) askAboutRescue(res.misakiAttempt);
      return;
    }
    const cells = Game.cellsOfRows(G, Game.fullestRows(G));
    await board.animateClear(cells);
    if (G !== game || game.phase === 'over') return;
    Game.clearCells(G, cells);
    render();
    toast('Cơ hội cuối thành công! Ván chơi tiếp tục.');
    if (res.askMisaki) askAboutRescue(res.misakiAttempt);
  }
  render();
}

async function finish(reason, alreadyOver) {
  const game = G;
  if (game.finishing) return; // the round clock and the game can both end an attempt: only the first counts
  game.finishing = true;
  if (!alreadyOver) Game.endGame(game, reason);
  RunLog.end(reason);
  RunSave.clear(); // over: nothing left to resume
  if (game.mode === 'rescue' && !Ranked.isRun()) store.setHighScore(game.score);
  render();
  if (reason === 'crash') await board.animateCrash();
  else if (!ui.tournament) await wait(500);
  if (G !== game) return;
  if (ui.tournament) endTournamentAttempt(game);
  else showEnd();
}

// ---- classroom tournament -------------------------------------------------------------------------------------------------
/** The attempt is over: the move log goes to tournament.js (it sends finish and shows the result card), not to the end screen. */
function endTournamentAttempt(game) {
  const run = RunLog.current();
  const moves = RunLog.moves();
  Ranked.detach();
  Tournament.attemptEnded({ run, moves, score: game.score | 0 });
}

/** The round clock ran out (or the server refused the next request): quit the attempt, whatever is open. */
function tournamentTimeUp() {
  const game = G;
  if (!game || !ui.tournament || game.finishing || game.phase === 'over' || !RunLog.active()) {
    if (!game || !RunLog.active()) Tournament.attemptEnded({ run: null, moves: [], score: 0 });
    return;
  }
  ui.abort?.abort(); // cancels any in-flight puzzle fetch so it cannot pop a retry dialog after time-up
  ui.timeUp(); // settles timeUpSignal: closes any open puzzle modal or confirmDialog cleanly
  closeInlinePuzzle?.();
  busy = true;
  void finish('quit');
}

/** A free game was running when a tournament started: drop it, the tournament screens take over. */
function dropFreeGame() {
  ui.abort?.abort();
  closeInlinePuzzle?.();
  closeInlinePuzzle = null;
  G = null;
  busy = false;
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
  const url = activityUrl({ daily: ui.day, ...(isMock && { mock: '1' }), ...(lang() === 'en' && { lang: 'en' }) }, { keepIndex: true });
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
  startGame({ mode: 'practice', level: 'easy', oneTray: true, day }, (s) => {
    Object.assign(s, dailyBoard(day));
    if (isMock) s.seenIds = [];
  });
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
    openLexicon: (opts) => openLexicon(opts),
    // what her action keycaps do (they only run on a click); "make a puzzle" is handled inside misaki-chat.js
    run: {
      rescue: ({ mode, level, focus_topic }) => startGame({ mode, level, focusTopic: focus_topic || undefined }),
      rows: ({ level_id }) => openLevel(level_id),
      practice_tray: () => showPractice(),
      skills: () => openSkills(),
      article_drill: () => openDrill(),
      stories: ({ story_id }) => openStories({ storyId: story_id || null }),
      pvp_training: ({ misaki }) => Pvp.startMisakiTraining(misaki),
      review: () => { goHome(); startReviewSession(); },
    },
  });
  if (isMock && params.get('reviews') === 'demo') seedDemo((await import('./mock-api.js')).demoReviewPuzzles());
  setDailyPathRunner(async (step) => {
    const target = step?.target;
    if (!target) return;
    if (target.type === 'anki') return openLexicon({ tab: 'anki' });
    if (target.type === 'drill') return openDrill();
    if (target.type === 'review') return startReviewSession();
    if (target.type === 'rows') return openLevel(target.levelId);
    if (target.type === 'grammar_puzzle') {
      try {
        const puzzle = await api.nextPuzzle({ kind: 'rescue', grammar: target.grammar, level: prefs.level });
        let recorded = false;
        await openPuzzle({
          puzzle, topic: puzzle.topic, title: 'Củng cố ngữ pháp vừa nhầm', closeLabel: 'Về màn hình chính',
          standalone: true, maxAttempts: 3, penalties: false, noReview: true, track: true,
          onAttempt: (_answer, result) => {
            if (recorded) return;
            recorded = true;
            if (puzzle.grammar) store.recordGrammar(puzzle.grammar, result.correct);
            if (!result.correct) noteGrammarMiss(result.review_focus, { puzzle_id: puzzle.id });
            reinforcement.recordVerifiedOutcome({
              grammar: puzzle.grammar || target.grammar,
              errorGroup: result.error_group || null,
              mode: 'puzzle',
              passed: !!result.correct,
            });
            markDailyStep('grammar');
            syncChanged();
            refreshHomeStats();
          },
        });
      } catch (err) {
        toast(err?.message || t('Không tải được câu luyện.'));
      }
      return;
    }
    if (target.type === 'story') return openStories({ storyId: target.storyId, mode: 'listen' });
    if (target.type === 'misaki_clinic') return openMisakiChat({ activity: 'clinic', grammar: target.grammar });
    if (target.type === 'misaki_leeches') {
      const words = (target.leeches || []).join(', ');
      const prompt = lang() === 'en'
        ? `I keep forgetting these words in my deck: ${words}. Can you make a quick practice exercise or roleplay using them?`
        : `Mình hay quên các từ này trong Sổ từ: ${words}. Misaki tạo bài tập hoặc đoạn luyện ngắn dùng các từ này giúp mình nhé!`;
      return openMisakiChat({ prompt });
    }
    return openMisakiChat({ activity: 'roleplay' });
  });
  initStart();
  initLexicon({ show, home: goHome, openMisaki: (prompt) => openMisakiChat({ prompt }) });
  initStories({ show, home: goHome, openMisaki: (opts) => openMisakiChat(typeof opts === 'string' ? { prompt: opts } : opts) });
  initReviews({ level: () => prefs.level, onDone: refreshHomeStats });
  initSync({
    show,
    home: goHome,
    onApplied: (keys) => { // a sync merged progress from another device
      if (keys.includes(VAULT_KEY)) announceVaultChange();
      if (keys.includes(store.RESCUE_PREFS_KEY)) {
        prefs = loadRescuePrefs();
        paintRescuePrefs();
      }
      syncBadge();
      const hs = store.getHighScore();
      if (!$('screen-start').hidden) {
        $('hs-line').textContent = hs ? `Điểm cao nhất (Rescue): ${hs}` : '';
        refreshHomeStats();
      }
    },
  });
  startSync();
  Ranked.initRanked({ openBoard: (level) => openLeaderboard({ level }) });
  initLeaderboard({ show, home: goHome, level: () => prefs.level, playRun });
  initRace({ show, home: goHome, level: () => prefs.level, playRun, duel: () => Pvp.openPvp() });
  Pvp.initPvp({
    show,
    home: goHome,
    level: () => prefs.level,
    getBoard: () => { ensureBoard(); return board; },
    returnToTournament: (code) => {
      const c = code || new URLSearchParams(location.search).get('room') || Rooms.getStudent()?.code;
      if (c) Rooms.openJoin(c);
      else goHome();
    },
  });
  Tournament.initTournament({
    show,
    home: goHome,
    getStudent: () => Rooms.getStudent(),
    dropFreeGame,
    timeUp: tournamentTimeUp,
    startRun: (run) => startGame({ mode: 'rescue', level: validLevel(run.level) }, null, run),
    resumeRun: (run, saved) => startGame({ mode: 'rescue', level: validLevel(run.level) }, null, run, saved),
    playFinal: (opts) => Pvp.playTicket(opts),
    leaveFinal: () => Pvp.leaveAll(),
  });
  Rooms.initRooms({ show, home: goHome, level: () => prefs.level, play: (level) => startGame({ mode: 'rescue', level: LEVEL_NAME[level] ? validLevel(level) : prefs.level }) });
  if (Pvp.resumeIfAny()) return;
  const saved = RunSave.load();
  const explicitNav = ['duel', 'teach', 'room', 'set', 'daily', 'demo'].some((k) => params.has(k))
    || (params.has('race') && params.get('race') !== saved?.run?.race);
  if (saved && !saved.run.tournament && !explicitNav) return resumeRun(saved); // a tournament attempt resumes from its room (tournament.js)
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
  if (demo === 'all-clear') return startAllClear(validLevel(params.get('level') || 'easy'));
  if (demo === 'cross-clear') return startGame({ mode: 'practice', level: 'easy', crossClearDemo: true }, crossClearSetup);
  if (demo === 'skills') return openSkills({ sample: demoSkills() });
  if (demo === 'custom') return openCustom();
  if (demo === 'misaki') return openMisakiChat();
  if (demo === 'lexicon') return openLexicon();
  if (demo === 'stories') return openStories();
  if (demo === 'drill') return openDrill();
  if (demo === 'judge') return showPractice(); // legacy URL: ordinary practice, without a separate judge flow
  if (demo.startsWith('rows-')) return runDemo(demo);
  const mode = params.get('mode') || 'rescue';
  if (demo === 'end') {
    // ?mock=1&demo=end&run=ranked|race[&rcode=DEMO1] shows the ranked / race end screen (needs a saved nickname)
    const kind = params.get('run');
    const begun = kind ? await Ranked.beginRun({ kind, level: validLevel(params.get('level') || 'easy'), race: kind === 'race' ? params.get('rcode') || 'DEMO1' : null }) : null;
    startGame({ mode, level: validLevel(params.get('level') || 'easy') }, (s) => demoEndSetup(s, isMock), begun?.run || null);
    Game.endGame(G, 'crash');
    RunLog.end('crash');
    RunSave.clear();
    store.setHighScore(1500);
    return showEnd();
  }
  startGame({ mode, level: validLevel(params.get('level') || 'easy') }, (s) => demoSetup(s, demo, isMock));
  if (demo.startsWith('puzzle-')) await runLock();
}
boot();
