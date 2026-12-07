// Skill map ("Bản đồ kỹ năng"): 4 topics x 7 puzzle types laid out as a keyboard section.
// Reads the outcomes puzzle-modal.js records in storage. Network: the optional Satz Rows stars, the grammar point list, and the puzzles of a grammar practice run.
import * as api from './api.js';
import * as store from './storage.js';
import * as R from './rows-game.js';
import { TOPICS, TOPIC_NAMES, TOPIC_GLYPH, SKILL_TYPES, TYPE_NAMES, TYPE_SHORT } from './pieces.js';
import { el, anim, EASE, toast, confirmDialog } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { lang, t } from './i18n.js';
import { loadGrammarCards, cachedGrammarCard, openGrammarCard, isGrammarNew } from './grammar-card.js';
import { runPuzzles } from './puzzle-run.js';

const $ = (id) => document.getElementById(id);
let nav = { show: () => {}, home: () => {}, practice: () => {}, play: () => {}, level: () => 'easy' };
let sel = null; // { topic, type }
let view = null; // { map, mastered, stars }
let sampleSkills = null; // QA demo: skills shown instead of storage
let points = null; // GET /api/grammar-points of this visit (null until loaded, or when it failed)
let running = false; // a grammar practice run is open
const RUN_LENGTH = 5;
let token = 0;

const LEVEL_WORD = ['chưa có dữ liệu', 'đang học', 'khá tốt', 'thành thạo'];
const TYPE_GLYPH = { fill_blank: '___', predict_output: '?', parsons: '≡', find_bug: '!', transform: '⇄', listen: '♪', reply: '„' };

export function initSkills(n) {
  nav = { ...nav, ...n };
}

/** 0 none, 1 learning, 2 getting there, 3 mastered. `a` = { attempts, correct, recent: boolean[] }. */
export function masteryOf(a) {
  if (!a || !a.attempts) return 0;
  const r = a.recent?.length ? a.recent : [];
  const rate = r.length ? r.filter(Boolean).length / r.length : 0;
  if (a.attempts >= 3 && rate >= 0.8 && r[r.length - 1]) return 3;
  if (rate < 0.5) return 1;
  return 2;
}

/** Folds the per-template records into one record per (topic, type). Recent outcomes are merged oldest-template-first. */
export function aggregate(skills) {
  const map = {};
  for (const t of TOPICS) for (const ty of SKILL_TYPES) map[`${t}:${ty}`] = { topic: t, type: ty, attempts: 0, correct: 0, recent: [], lastWrongPrompt: '', lastWrongAt: 0 };
  const entries = Object.values(skills || {})
    .filter((e) => e && map[`${e.topic}:${e.type}`])
    .sort((a, b) => (a.updatedAt || 0) - (b.updatedAt || 0));
  for (const e of entries) {
    const m = map[`${e.topic}:${e.type}`];
    m.attempts += e.attempts || 0;
    m.correct += e.correct || 0;
    m.recent.push(...(Array.isArray(e.recent) ? e.recent : []));
    if (e.lastWrongPrompt) {
      m.lastWrongPrompt = e.lastWrongPrompt;
      m.lastWrongAt = e.updatedAt || 0;
    }
  }
  for (const m of Object.values(map)) {
    m.recent = m.recent.slice(-6);
    m.level = masteryOf(m);
  }
  return map;
}

const aria = (m) => (m.attempts
  ? `${TOPIC_NAMES[m.topic]}, ${TYPE_NAMES[m.type]}: ${LEVEL_WORD[m.level]}, ${m.correct}/${m.attempts} đúng`
  : `${TOPIC_NAMES[m.topic]}, ${TYPE_NAMES[m.type]}: chưa có dữ liệu`);

function skillKey(m) {
  let k;
  if (m.level === 0) {
    // Not started: a dashed socket showing which puzzle type goes here
    k = el('button', { class: 'skill sk-0', type: 'button' }, el('span', { class: 'sk-glyph', 'aria-hidden': 'true', text: TYPE_GLYPH[m.type] }));
  } else {
    k = keycap({ tag: 'button', topic: m.topic, legend: TYPE_GLYPH[m.type], cls: `skill sk-${m.level}${m.level === 3 ? ' is-lit is-pressed' : ''}` });
    k.type = 'button';
    if (m.level === 3) k.querySelector('.cap-top').append(el('span', { class: 'sk-badge', 'aria-hidden': 'true' }, icon('check', { size: 16 })));
  }
  k.dataset.key = `${m.topic}:${m.type}`;
  k.setAttribute('aria-label', aria(m));
  k.setAttribute('aria-controls', 'sk-detail');
  if (sel && sel.topic === m.topic && sel.type === m.type) {
    k.classList.add('sel');
    k.setAttribute('aria-current', 'true');
  }
  k.addEventListener('click', () => select(m.topic, m.type));
  return k;
}

function select(topic, type) {
  sel = { topic, type };
  for (const b of document.querySelectorAll('#sk-case .skill')) {
    const on = b.dataset.key === `${topic}:${type}`;
    b.classList.toggle('sel', on);
    if (on) b.setAttribute('aria-current', 'true');
    else b.removeAttribute('aria-current');
  }
  renderDetail();
}

function buildCase(map) {
  const grid = el('div', { class: 'sk-grid sk-map', role: 'group', 'aria-label': 'Bản đồ 28 kỹ năng: 4 chủ đề, mỗi chủ đề 7 dạng câu đố' });
  grid.append(el('span', { class: 'sk-corner', 'aria-hidden': 'true' }));
  for (const ty of SKILL_TYPES) {
    grid.append(el('span', { class: 'pv-label sk-colh', 'aria-hidden': 'true' },
      el('span', { class: 'full', text: TYPE_NAMES[ty] }), el('span', { class: 'short', text: TYPE_SHORT[ty] })));
  }
  for (const t of TOPICS) {
    const lab = keycap({ topic: t, legend: el('span', {}, el('span', { class: 'full', text: TOPIC_NAMES[t] }), el('span', { class: 'short', text: TOPIC_GLYPH[t] })), legendClass: 'sk-lab', cls: 'sk-labkey' });
    lab.setAttribute('aria-hidden', 'true');
    grid.append(lab);
    for (const ty of SKILL_TYPES) {
      const m = map[`${t}:${ty}`];
      grid.append(el('div', { class: 'sk-cell' }, skillKey(m),
        el('span', { class: 'sk-count', 'aria-hidden': 'true', text: m.attempts ? `${m.correct}/${m.attempts}` : '' })));
    }
  }
  return grid;
}

function dots(recent) {
  const wrap = el('span', { class: 'sk-dots', role: 'img', 'aria-label': recent.length ? 'Gần đây, cũ đến mới: ' + recent.map((x) => (x ? 'đúng' : 'sai')).join(', ') : 'Chưa có lượt nào' });
  for (const ok of recent) wrap.append(el('i', { class: 'sk-dot ' + (ok ? 'ok' : 'bad'), 'aria-hidden': 'true' }, icon(ok ? 'check' : 'x', { size: 12 })));
  if (!recent.length) wrap.append(el('span', { class: 'sk-none', text: '–' }));
  return wrap;
}

function renderDetail() {
  const box = $('sk-detail');
  if (!sel || !view) {
    box.replaceChildren(el('p', { class: 'sk-hint', text: 'Chạm vào một phím để xem chi tiết kỹ năng.' }));
    return;
  }
  const m = view.map[`${sel.topic}:${sel.type}`];
  const pct = m.attempts ? Math.round((m.correct / m.attempts) * 100) : null;
  const practice = keycap({ tag: 'button', topic: 'neutral', legend: 'Luyện chủ đề này', legendClass: 'kb-label', variant: 'btn', enter: true });
  practice.type = 'button';
  practice.addEventListener('click', () => nav.practice(m.topic));
  box.replaceChildren(el('section', { class: 'sk-card t-' + m.topic, 'aria-label': `${TOPIC_NAMES[m.topic]}, ${TYPE_NAMES[m.type]}` },
    el('div', { class: 'sk-card-top' },
      el('span', { class: 'chip', text: TOPIC_NAMES[m.topic] }),
      el('h2', { class: 'sk-card-h', text: TYPE_NAMES[m.type] }),
      el('span', { class: 'sk-state l' + m.level, text: LEVEL_WORD[m.level] })),
    m.attempts
      ? el('dl', { class: 'receipt sk-stats' },
          el('div', {}, el('dt', { text: 'Độ chính xác' }), el('dd', { text: pct + '%' })),
          el('div', {}, el('dt', { text: 'Lượt trả lời' }), el('dd', { text: `${m.correct}/${m.attempts}` })),
          el('div', {}, el('dt', { text: 'Gần đây' }), el('dd', {}, dots(m.recent))))
      : el('p', { class: 'cm', text: 'Chưa có lượt nào. Giải câu đố loại này trong Wort Rescue để mở khóa phím.' }),
    m.lastWrongPrompt ? el('p', { class: 'cm sk-wrong' }, el('span', { class: 'sk-wrong-l', text: 'Lần sai gần nhất: ' }), m.lastWrongPrompt) : null,
    el('div', { class: 'sk-card-act' }, practice)));
}

function renderSummary() {
  const { mastered, stars } = view;
  const p = $('sk-summary');
  p.replaceChildren(el('span', { class: 'stat' }, icon('check', { size: 14 }), el('b', { text: `${mastered}/${Object.keys(view.map).length}` }), ' kỹ năng thành thạo'));
  if (stars) p.append(el('span', { class: 'stat' }, icon('star', { size: 14, fill: true }), el('b', { text: `${stars.stars}/${stars.max}` }), ' sao Satz Rows'));
}

// ---- grammar points: one row per point with puzzles, grouped by topic colour ----
const gLabel = (p) => (lang() === 'en' ? p.en : p.vi) || p.vi || p.en || p.key;

/** What a row shows, from the last 10 outcomes stored for the point. mastery uses the same rule as the grid (masteryOf). */
function grammarStats(rec) {
  const recent = Array.isArray(rec?.recent) ? rec.recent.slice(-10).map(Boolean) : [];
  const right = recent.filter(Boolean).length;
  return { n: recent.length, right, level: masteryOf({ attempts: recent.length, recent }) };
}

function grammarRow(p, rec) {
  const st = grammarStats(rec);
  const label = gLabel(p);
  const pips = el('span', { class: 'sk-pips l' + st.level, role: 'img', 'aria-label': 'Mức: ' + LEVEL_WORD[st.level] }, el('i'), el('i'), el('i'));
  const hasPuzzles = p.count > 0;
  const go = hasPuzzles ? el('button', { class: 'btn sk-gp-go', type: 'button', 'aria-label': 'Luyện: ' + label, text: 'Luyện' }) : null;
  if (go) {
    go.disabled = running;
    go.addEventListener('click', () => practiceGrammar(p));
  }
  const card = cardButton(p.key, label);
  return el('li', { class: 'sk-gp-row', dataset: { gp: p.key } },
    el('span', { class: 'sk-gp-name', text: label }),
    el('span', { class: 'sk-gp-acc' + (st.n ? '' : ' none'), 'aria-label': st.n ? `${st.right} đúng trong ${st.n} lần gần nhất` : null, text: st.n ? `${st.right}/${st.n}` : hasPuzzles ? 'Chưa luyện' : '' }),
    el('span', { class: 'sk-gp-lv' }, hasPuzzles ? pips : null, st.level ? el('span', { class: 'sk-state l' + st.level, text: LEVEL_WORD[st.level] }) : null),
    el('span', { class: 'sk-gp-btns' }, card, go));
}

function renderGrammar() {
  const sec = $('sk-grammar');
  // a point shows when it has puzzles, or (no puzzles yet) when it has a grammar card to read
  const list = (points || []).filter((p) => p && TOPICS.includes(p.topic) && (p.count > 0 || cachedGrammarCard(p.key)));
  sec.hidden = !list.length;
  if (!list.length) return;
  const rec = store.loadGrammar();
  $('sk-grammar-list').replaceChildren(...TOPICS.filter((t) => list.some((p) => p.topic === t)).map((t) =>
    el('section', { class: 'sk-gp t-' + t, 'aria-label': TOPIC_NAMES[t] },
      el('div', { class: 'sk-gp-head' }, el('span', { class: 'chip', text: TOPIC_NAMES[t] })),
      el('ul', { class: 'sk-gp-list' }, ...list.filter((p) => p.topic === t).map((p) => grammarRow(p, rec[p.key]))))));
}

/** "Ngữ pháp" button of a row: opens the card; a dot marks a card that was never opened. No card loaded: no button. */
function cardButton(key, label) {
  if (!cachedGrammarCard(key)) return null;
  const fresh = isGrammarNew(key);
  const b = el('button', { class: 'btn sk-gp-card', type: 'button', dataset: { card: key } }, icon('book', { size: 16 }), el('span', { text: 'Ngữ pháp' }), fresh ? el('i', { class: 'gc-dot', 'aria-hidden': 'true' }) : null);
  b.setAttribute('aria-label', `${t('Xem ngữ pháp')}: ${label}${fresh ? ' · ' + t('Mới') : ''}`);
  b.addEventListener('click', async () => {
    await openGrammarCard(key, { opener: b });
    refreshDots(); // the card (and any related card opened from it) is now seen
  });
  return b;
}

/** Drops the dot from every card button whose card has been opened, without redrawing the rows (focus stays put). */
function refreshDots() {
  for (const b of document.querySelectorAll('#sk-grammar-list .sk-gp-card')) {
    if (isGrammarNew(b.dataset.card)) continue;
    b.querySelector('.gc-dot')?.remove();
    b.setAttribute('aria-label', (b.getAttribute('aria-label') || '').replace(' · ' + t('Mới'), ''));
  }
}

const rowGo = (key) => $('sk-grammar-list').querySelector(`[data-gp="${key}"] .sk-gp-go`);

/** A short practice run (5 puzzles, no penalties) on one grammar point, then a summary like the review session's. */
async function practiceGrammar(p) {
  if (running) return;
  running = true;
  renderGrammar();
  const label = gLabel(p);
  const seen = store.loadSeenPuzzles(); // shared with the games: a puzzle seen anywhere stays excluded
  let res = { asked: 0, right: 0 };
  try {
    res = await runPuzzles(Array.from({ length: RUN_LENGTH }, (_, i) => i), {
      load: async () => {
        const puzzle = await api.nextPuzzle({ kind: 'rescue', grammar: p.key, level: nav.level(), exclude_ids: seen.slice(-500) });
        seen.push(puzzle.id);
        store.recordSeenPuzzle(puzzle.id);
        return { puzzle };
      },
      onLoadError: (e) => { toast('Không tải được câu luyện: ' + e.message); return true; },
      open: (v, _step, i) => ({ puzzle: v.puzzle, topic: v.puzzle.topic || p.topic, title: label, tag: `Câu ${i + 1}/${RUN_LENGTH}`, closeLabel: 'Dừng luyện' }),
    });
  } finally {
    running = false;
  }
  if ($('screen-skills').hidden) return;
  paint({ pop: true });
  rowGo(p.key)?.focus({ preventScroll: true });
  if (!res.asked) return;
  await confirmDialog({
    title: `Xong! ${res.right}/${res.asked} đúng`,
    text: res.right === res.asked ? 'Bạn làm đúng hết. Cứ giữ nhịp này nhé.' : 'Luyện thêm một lượt để chắc hơn.',
    buttons: [{ label: 'Xong', value: 'ok' }],
  });
  rowGo(p.key)?.focus({ preventScroll: true });
}

/** Draws the grid, summary, detail card and grammar rows from storage. pop: light up keys whose mastery rose (otherwise only on the first paint of a visit). */
function paint({ pop = false } = {}) {
  const map = aggregate(sampleSkills || store.loadSkills());
  const all = Object.values(map);
  view = { map, mastered: all.filter((m) => m.level === 3).length, stars: view?.stars || null };
  const seen = sampleSkills ? {} : store.loadSkillsSeen();
  const levels = Object.fromEntries(all.map((m) => [`${m.topic}:${m.type}`, m.level]));

  $('sk-case').replaceChildren(buildCase(map));
  renderSummary();
  const empty = !all.some((m) => m.attempts);
  const slot = $('sk-empty');
  slot.hidden = !empty;
  if (empty) {
    const start = keycap({ tag: 'button', topic: 'neutral', legend: 'Bắt đầu với Mạo từ', legendClass: 'kb-label', variant: 'btn', enter: true });
    start.type = 'button';
    start.addEventListener('click', () => nav.practice(TOPICS[0]));
    const rescue = el('button', { type: 'button', class: 'btn', text: 'Chơi Wort Rescue', onclick: () => nav.play() });
    slot.replaceChildren(
      el('div', { class: 'sk-empty-copy' },
        el('h2', { class: 'sk-empty-h', text: 'Bản đồ của bạn đang trống' }),
        el('p', { class: 'sk-empty-t', text: 'Mỗi câu đố bạn giải sẽ bật sáng một phím. Bắt đầu với mạo từ der/die/das, chủ đề dễ nhất.' })),
      el('div', { class: 'sk-empty-act' }, start, rescue));
  }
  renderDetail();
  renderGrammar();

  // Keys whose mastery rose since the last view pop once (anim() already drops the transform under reduced motion).
  for (const b of document.querySelectorAll('#sk-case .skill')) {
    if ((levels[b.dataset.key] || 0) > (seen[b.dataset.key] || 0)) {
      anim(b, [
        { transform: 'scale(1)', filter: 'brightness(1)' },
        { transform: 'scale(1.18)', filter: 'brightness(1.35)', offset: 0.4 },
        { transform: 'scale(1)', filter: 'brightness(1)' },
      ], { duration: 460, easing: EASE.out });
    }
  }
  if (!sampleSkills) store.saveSkillsSeen(levels);
}

/** opts.sample: skills object shown instead of storage (QA demo; nothing is saved). */
export function openSkills({ sample = null } = {}) {
  const mine = ++token;
  nav.show('screen-skills');
  showStrip(true, { back: nav.home, backLabel: 'Về màn hình chính' });
  setMode('BẢN ĐỒ KỸ NĂNG');
  setStreak(null);
  sampleSkills = sample;
  sel = null;
  view = null;
  points = null;
  paint();
  $('sk-title').focus({ preventScroll: true });

  // Satz Rows stars and the grammar point list: never block the screen on the network.
  api.rowsLevels().then((lv) => {
    if (mine !== token || $('screen-skills').hidden) return;
    view.stars = R.totals(lv, store.loadRowsProgress());
    renderSummary();
  }).catch(() => {});
  loadGrammarCards().then(() => {
    if (mine !== token || $('screen-skills').hidden) return;
    renderGrammar();
  }).catch(() => {}); // no cards: rows simply have no card button
  api.grammarPoints().then((list) => {
    if (mine !== token || $('screen-skills').hidden || !Array.isArray(list)) return;
    points = list;
    renderGrammar();
  }).catch(() => {});
}
