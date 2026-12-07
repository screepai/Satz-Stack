// Article drill: a 60-second round of der / die / das. Practice only: nothing is posted, no ranking.
// The noun comes from GET /api/drill/articles (api.articleDrill) in batches; a new batch is fetched before the last one runs out.
import * as api from './api.js';
import { el, reducedMotion } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { lang } from './i18n.js';
import { vaultToggleButton } from './misaki-cards.js';
import { markDailyStep } from './daily-path.js';
import { createMachine } from './state-machine.js';

const DRILL_TRANSITIONS = Object.freeze({
  idle: ['play', 'error'],
  play: ['error', 'result', 'idle'],
  error: ['play', 'idle'],
  result: ['play', 'idle'],
});

const $ = (id) => document.getElementById(id);
const ROUND_S = 60;
const BATCH = 20;
const REFILL_AT = 4; // fetch the next batch when this many nouns are left
const RIGHT_MS = 1100; // feedback stays long enough to read the verdict and plural; the clock pauses during feedback
const WRONG_MS = 2800;
const SKIP_GUARD_MS = 180;
const ART = { m: 'der', f: 'die', n: 'das' };
const HOTKEY = { 1: 'm', d: 'm', 2: 'f', i: 'f', 3: 'n', a: 'n' };
const KEYLABEL = { m: '1 · D', f: '2 · I', n: '3 · A' };

let nav = { show: () => {}, home: () => {}, level: () => 'easy' };
let rd = null; // the DOM of the round in play (null on the other views)
let st = freshRound();
let roundId = 0; // bumped on every open / restart: late async work of an old round is dropped

function freshRound(queue = []) {
  return { fsm: createMachine({ name: 'drill', initial: 'idle', transitions: DRILL_TRANSITIONS }),
    queue, seen: new Set(queue.map((n) => n.lemma)), fill: null, fillErr: null, cur: null, answered: false, skippable: false,
    score: 0, streak: 0, best: 0, correct: 0, total: 0, missed: [], deadline: 0, pausedAt: 0, timer: 0, fb: 0, skipTimer: 0 };
}
const clearRoundTimers = () => { clearTimeout(st.fb); clearTimeout(st.skipTimer); st.fb = 0; st.skipTimer = 0; };

export function initDrill(n) {
  nav = { ...nav, ...n };
  document.addEventListener('keydown', onKey);
}

const gloss = (n) => (lang() === 'en' ? n.en : n.vi) || n.vi || n.en || '';
const validNoun = (n) => n && typeof n.lemma === 'string' && n.lemma && ART[n.gender];
/** "die Bücher": the API sends the plural form, with or without its article. */
const pluralText = (n) => (n.plural ? 'die ' + String(n.plural).replace(/^die\s+/i, '') : '');

function enterKey(label, onclick, id) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'button';
  if (id) k.id = id;
  k.addEventListener('click', onclick);
  return k;
}

// ---- batches ---------------------------------------------------------------------------------------------------------
function refill() {
  if (st.fill) return st.fill;
  const mine = st;
  st.fill = api.articleDrill(nav.level(), BATCH)
    .then((res) => {
      const all = (Array.isArray(res?.nouns) ? res.nouns : []).filter(validNoun);
      const fresh = all.filter((n) => !mine.seen.has(n.lemma));
      for (const n of fresh.length >= 3 ? fresh : all) {
        mine.seen.add(n.lemma);
        mine.queue.push(n);
      }
      mine.fillErr = all.length ? null : new Error('Không có danh từ nào.');
    })
    .catch((e) => { mine.fillErr = e; })
    .finally(() => { mine.fill = null; });
  return st.fill;
}

// ---- screen ----------------------------------------------------------------------------------------------------------
function frame() {
  nav.show('screen-drill');
  showStrip(true, { back: nav.home, backLabel: 'Về màn hình chính' });
  setMode('LUYỆN DER/DIE/DAS');
  setStreak(null);
  $('dr-title').textContent = 'Luyện der/die/das';
}

export async function openDrill() {
  stopTimer();
  clearRoundTimers();
  const mine = ++roundId;
  st = freshRound();
  frame();
  $('dr-title').focus({ preventScroll: true });
  viewIntro(true);
  await refill();
  if (mine !== roundId) return;
  if (!st.queue.length) viewError(false);
  else viewIntro(false);
}

function head(sub) {
  $('dr-sub').textContent = sub;
}

function viewError(midRound = false) {
  stopTimer();
  clearRoundTimers();
  st.fsm.tryTo('error');
  rd = null;
  head('');
  $('dr-body').replaceChildren(el('div', { class: 'dr-state' },
    el('p', { class: 'msg-err', role: 'alert' }, icon('x', { size: 14 }), 'Không tải được danh từ: ' + (st.fillErr?.message || 'thử lại sau') + '.'),
    el('div', { class: 'dr-actions' }, enterKey('Thử lại', () => (midRound ? resumeAfterError() : openDrill()), 'dr-retry'),
      el('button', { class: 'btn', type: 'button', text: 'Về màn hình chính', onclick: () => nav.home() }))));
  $('dr-retry').focus({ preventScroll: true });
}

function viewIntro(loading) {
  rd = null;
  head('Chọn đúng mạo từ cho từng danh từ trong 60 giây.');
  const rules = el('ul', { class: 'dr-rules' },
    el('li', {}, el('b', { text: '60 giây.' }), ' Danh từ hiện lên, bạn chọn der, die hoặc das.'),
    el('li', {}, el('b', { text: 'Phím tắt:' }), ' 1 / 2 / 3, hoặc D / I / A.'),
    el('li', {}, el('b', { text: 'Chuỗi đúng' }), ' liên tiếp cho thêm điểm.'),
    el('li', {}, 'Chỉ để luyện tập: không tính điểm xếp hạng.'));
  const legend = el('ul', { class: 'g-legend', 'aria-label': 'Giống danh từ' },
    ...['m', 'f', 'n'].map((g) => el('li', { class: 'g-' + g, text: ART[g] })));
  const go = enterKey(loading ? 'Đang tải danh từ…' : 'Bắt đầu', start, 'dr-start');
  go.disabled = loading;
  $('dr-body').replaceChildren(el('div', { class: 'dr-intro' }, rules, legend,
    el('div', { class: 'dr-actions' }, go, el('button', { class: 'btn', type: 'button', text: 'Về màn hình chính', onclick: () => nav.home() }))));
  if (!loading) go.focus({ preventScroll: true });
}

// ---- the round -------------------------------------------------------------------------------------------------------
function buildPlay() {
  const time = el('b', { class: 'dr-n', text: String(ROUND_S) });
  const bar = el('i');
  const score = el('b', { class: 'dr-n', text: '0' });
  const streak = el('b', { class: 'dr-n', text: '0' });
  const cell = (label, node) => el('div', { class: 'dr-stat' }, el('span', { class: 'dr-l', text: label }), node);
  const hud = el('div', { class: 'dr-top' },
    el('div', { class: 'dr-hud' }, cell('GIÂY', time), cell('ĐIỂM', score), cell('CHUỖI', streak)),
    el('div', { class: 'dr-bar', 'aria-hidden': 'true' }, bar));

  const noun = el('div', { class: 'dr-noun', lang: 'de' });
  const glossEl = el('p', { class: 'dr-gloss' });
  const fb = el('div', { class: 'dr-fb', 'aria-live': 'polite' });
  const card = el('div', { class: 'dr-card' },
    el('div', { class: 'dr-noun-wrap' }, noun), glossEl, fb);
  card.addEventListener('click', (e) => {
    if (st.skippable && !e.target.closest('button')) advance();
  });

  const keys = {};
  const row = el('div', { class: 'dr-keys', role: 'group', 'aria-label': 'Chọn mạo từ' });
  for (const g of ['m', 'f', 'n']) {
    const k = keycap({ tag: 'button', topic: 'neutral', variant: 'btn', legendClass: 'kb-label', cls: 'dr-key dr-g-' + g,
      legend: el('span', { class: 'dr-k' }, el('span', { class: 'dr-art', lang: 'de', translate: 'no', text: ART[g] }), el('span', { class: 'dr-kh', 'aria-hidden': 'true', text: KEYLABEL[g] })) });
    k.type = 'button';
    k.setAttribute('aria-label', `${ART[g]} (phím ${KEYLABEL[g].replace(' · ', ' hoặc ')})`);
    k.setAttribute('aria-keyshortcuts', KEYLABEL[g].replace(' · ', ' '));
    k.addEventListener('click', () => answer(g));
    keys[g] = k;
    row.append(k);
  }
  const root = el('div', { class: 'dr-play' }, hud, card, row);
  $('dr-body').replaceChildren(root);
  rd = { root, time, bar, score, streak, noun, gloss: glossEl, fb, keys, card };
}

function start() {
  if (st.fsm.is('play')) return;
  const leftover = st.queue;
  clearRoundTimers();
  const mine = ++roundId;
  st = freshRound(leftover);
  st.fsm.to('play');
  head('');
  $('dr-title').textContent = 'Luyện der/die/das';
  buildPlay();
  st.deadline = performance.now() + ROUND_S * 1000;
  startTimer();
  next(mine);
}

function startTimer() {
  stopTimer();
  st.timer = setInterval(tick, 200);
  tick();
}
function stopTimer() {
  clearInterval(st.timer);
  st.timer = 0;
}
const pause = () => { if (!st.pausedAt) st.pausedAt = performance.now(); };
const resume = () => {
  if (!st.pausedAt) return;
  st.deadline += performance.now() - st.pausedAt;
  st.pausedAt = 0;
};

function tick() {
  if (!st.fsm.is('play') || !rd) return stopTimer();
  if ($('screen-drill').hidden) { // left through the back button: drop the round
    st.fsm.tryTo('idle');
    clearRoundTimers();
    return stopTimer();
  }
  if (st.pausedAt) return;
  const left = Math.max(0, st.deadline - performance.now());
  const whole = Math.ceil(left / 1000);
  if (rd.time.textContent !== String(whole)) rd.time.textContent = String(whole);
  rd.bar.style.transform = `scaleX(${left / (ROUND_S * 1000)})`;
  rd.root.classList.toggle('is-low', whole <= 10);
  if (left <= 0) endRound();
}

async function next(mine) {
  if (mine !== roundId || !st.fsm.is('play')) return;
  if (st.queue.length <= REFILL_AT) refill();
  while (!st.queue.length) { // out of nouns: wait for the batch (the clock waits too)
    pause();
    rd.noun.textContent = '';
    rd.gloss.textContent = 'Đang tải danh từ…';
    await (st.fill || refill());
    if (mine !== roundId || !st.fsm.is('play')) return;
    if (!st.queue.length) return viewError(true);
  }
  resume();
  st.cur = st.queue.shift();
  st.answered = false;
  st.skippable = false;
  paintNoun();
}

/** The round stopped on a failed batch: keep the score, restart the clock, and try the fetch again. */
async function resumeAfterError() {
  if (!st.fsm.is('error')) return;
  const mine = roundId;
  st.fsm.to('play');
  buildPlay();
  paintHud();
  startTimer();
  next(mine);
}

function paintNoun() {
  const n = st.cur;
  rd.noun.className = 'dr-noun';
  rd.noun.removeAttribute('data-art');
  rd.noun.textContent = n.lemma;
  rd.noun.style.setProperty('--n', String(Math.max(n.lemma.length, 4)));
  rd.gloss.textContent = gloss(n);
  rd.fb.replaceChildren();
  rd.fb.className = 'dr-fb';
  rd.card.classList.remove('is-right', 'is-wrong');
  for (const k of Object.values(rd.keys)) {
    k.classList.remove('is-dim', 'is-right', 'is-wrong');
    k.querySelector('.dr-mark')?.remove();
    k.removeAttribute('aria-disabled');
  }
}

function paintHud() {
  rd.score.textContent = String(st.score);
  rd.streak.textContent = String(st.streak);
  rd.streak.parentElement.classList.toggle('is-hot', st.streak >= 3);
}

function mark(key, name) {
  key.classList.add('is-' + name);
  key.querySelector('.cap-top').append(el('span', { class: 'dr-mark', 'aria-hidden': 'true' }, icon(name === 'right' ? 'check' : 'x', { size: 18 })));
}

function answer(g) {
  if (!st.fsm.is('play') || !st.cur || st.answered || st.pausedAt) return;
  const n = st.cur;
  const ok = g === n.gender;
  st.answered = true;
  pause(); // comfortable reading time should never eat into the 60-second clock
  st.total++;
  if (ok) {
    st.correct++;
    st.streak++;
    st.best = Math.max(st.best, st.streak);
    st.score += 10 + Math.min(st.streak - 1, 5) * 2; // 10 points, +2 for each step of the streak (up to +10)
  } else {
    st.streak = 0;
    if (!st.missed.some((m) => m.noun.lemma === n.lemma)) st.missed.push({ noun: n, said: g });
  }
  paintHud();
  // right turns solid green with a check; a wrong pick turns solid red with a cross; the rest dim
  for (const [key, k] of Object.entries(rd.keys)) {
    k.setAttribute('aria-disabled', 'true');
    if (key === n.gender) mark(k, 'right');
    else if (key === g) mark(k, 'wrong');
    else k.classList.add('is-dim');
  }
  rd.noun.classList.add('g', 'g-' + n.gender);
  rd.noun.dataset.art = ART[n.gender];
  rd.card.classList.add(ok ? 'is-right' : 'is-wrong');
  const plural = pluralText(n);
  rd.fb.className = 'dr-fb' + (ok ? ' is-right' : ' is-wrong');
  rd.fb.replaceChildren(
    el('div', { class: 'dr-fb-main' },
      el('span', { class: 'dr-verdict' }, icon(ok ? 'check' : 'x', { size: 15 }), el('span', { text: ok ? 'Đúng!' : 'Chưa đúng' })),
      el('span', { class: 'dr-fb-ans', lang: 'de', translate: 'no' },
        el('span', { class: 'dr-fb-pill g-' + n.gender, text: ART[n.gender] }),
        ' ' + n.lemma)),
    el('p', { class: 'dr-fb-pl' }, plural ? [el('span', { text: 'Số nhiều: ' }), el('b', { lang: 'de', translate: 'no', text: plural })] : 'Không dùng số nhiều.'),
    ...(ok ? [] : [el('button', { class: 'btn dr-skip', type: 'button', onclick: () => advance(), text: 'Tiếp' })]));
  const mine = roundId;
  clearRoundTimers();
  st.skipTimer = setTimeout(() => { if (mine === roundId && st.answered) st.skippable = true; }, SKIP_GUARD_MS);
  st.fb = setTimeout(() => advance(mine), ok ? RIGHT_MS : WRONG_MS);
}

function advance(mine = roundId) {
  if (mine !== roundId || !st.fsm.is('play') || !st.answered) return;
  clearRoundTimers();
  next(mine);
}

function onKey(e) {
  if (!st.fsm.is('play') || !rd || $('screen-drill').hidden || e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return;
  if (e.target.closest?.('input, textarea, select, [contenteditable]')) return;
  const g = HOTKEY[e.key.toLowerCase()];
  if (g) {
    e.preventDefault();
    answer(g);
  } else if (st.skippable && (e.key === 'Enter' || e.key === ' ') && !e.target.closest?.('button')) {
    e.preventDefault();
    advance();
  }
}

// ---- result ----------------------------------------------------------------------------------------------------------
function endRound() {
  if (!st.fsm.is('play')) return;
  st.fsm.to('result');
  if (st.total > 0) markDailyStep('vocab');
  stopTimer();
  clearRoundTimers();
  rd = null;
  head('');
  $('dr-title').textContent = 'Hết giờ!';
  const pct = st.total ? Math.round((st.correct / st.total) * 100) : 0;
  const out = [];
  out.push(el('div', { class: 'end-score' }, el('span', { class: 'es-l', text: 'ĐIỂM' }), el('b', { class: 'es-n', text: String(st.score) })));
  out.push(el('dl', { class: 'receipt', 'aria-label': 'Kết quả lượt luyện' },
    el('div', {}, el('dt', { text: 'Trả lời đúng' }), el('dd', { text: `${st.correct}/${st.total}` })),
    el('div', {}, el('dt', { text: 'Chuỗi dài nhất' }), el('dd', { text: String(st.best) })),
    el('div', {}, el('dt', { text: 'Chính xác' }), el('dd', { text: st.total ? pct + '%' : '–' }))));
  out.push(el('h2', { class: 'report-h', text: 'Những từ bạn chọn sai' }));
  if (!st.missed.length) {
    out.push(el('p', { class: 'dr-none', text: st.total ? 'Không sai từ nào. Làm tốt lắm!' : 'Bạn chưa trả lời từ nào. Thử lại nhé.' }));
  } else {
    out.push(el('ul', { class: 'dr-missed' }, st.missed.map(({ noun, said }) => {
      const plural = pluralText(noun);
      const card = {
        kind: 'noun',
        word: noun.lemma,
        article: ART[noun.gender],
        gender: noun.gender,
        ...(noun.plural ? { plural: noun.plural } : {}),
        ...(noun.vi ? { vi: noun.vi } : {}),
        ...(noun.en ? { en: noun.en } : {}),
      };
      const saveBtn = vaultToggleButton(card, { saveLabel: 'Lưu vào Sổ từ' });
      return el('li', { class: 'dr-miss g-' + noun.gender },
        el('span', { class: 'dr-miss-art', lang: 'de', translate: 'no', text: ART[noun.gender] }),
        el('span', { class: 'dr-miss-body' },
          el('b', { class: 'dr-miss-w', lang: 'de', translate: 'no', text: noun.lemma }),
          el('span', { class: 'dr-miss-g', text: gloss(noun) }),
          el('span', { class: 'dr-miss-pl' }, plural ? [el('span', { text: 'Số nhiều: ' }), el('span', { lang: 'de', translate: 'no', text: plural })] : 'Không dùng số nhiều'),
          el('span', { class: 'dr-miss-said' }, 'Bạn đã chọn ', el('s', { lang: 'de', translate: 'no', text: ART[said] }))),
        saveBtn);
    })));
  }
  out.push(el('div', { class: 'dr-actions' },
    enterKey('Chơi lại', start, 'dr-again'),
    el('button', { class: 'btn', type: 'button', text: 'Về màn hình chính', onclick: () => nav.home() })));
  $('dr-body').replaceChildren(el('div', { class: 'dr-result' }, ...out));
  $('dr-title').focus({ preventScroll: true });
  if (!reducedMotion()) $('dr-body').firstChild.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 160 });
}
