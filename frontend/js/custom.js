// "Tạo câu đố từ câu": paste up to 5 German sentences, get 4 verified puzzles each, share them by link.
// Playing reuses the puzzle panel as a standalone, no-penalty practice (3 tries, explanation on the last miss).
import * as api from './api.js';
import { openPuzzle } from './puzzle-modal.js';
import { TOPICS, TOPIC_NAMES, TYPE_NAMES } from './pieces.js';
import { el, wait, reducedMotion } from './ui.js';
import { activityUrl, copyLink } from './browser-links.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { openLevel } from './rows-screen.js';
import { showStrip, setMode, setStreak } from './strip.js';

const $ = (id) => document.getElementById(id);
const MAX_LEN = 600;
const MAX_SENTENCES = 5;
const HELP = 'Mỗi câu một dòng. Ctrl+Enter để tạo.';
const EXPLAIN = 'Câu tiếng Đức trình độ A1–A2, dùng các từ có trong trò chơi.';
const ROWS_ID = 'rows'; // card id of the Satz Rows scene (never collides with c-<set>-<n> puzzle ids)
const ROWS_LABEL = 'SATZ ROWS';
const ROWS_TEXT = 'Ghép câu trên bàn, có mảnh gây nhiễu.';
const rowsText = (n) => (n > 1 ? `Ghép ${n} câu trên bàn, có mảnh gây nhiễu.` : ROWS_TEXT);
const EXAMPLES = ['Wir rufen die Oma an.', 'Ich warte auf den Bus.', 'Der Mann gibt dem Kind einen Apfel.'];

let nav = { show: () => {}, home: () => {}, level: () => 'easy' };
let ed = null; // form nodes, built once so the typed sentence survives leaving and re-entering the screen
let st = { view: null, set: null, preset: null, done: new Set(), playing: false, busy: false, token: 0 };

export function initCustom(n) {
  nav = { ...nav, ...n };
}

function enterKey(label, onclick, { id } = {}) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'button';
  if (id) k.id = id;
  k.addEventListener('click', onclick);
  return k;
}

function buildForm() {
  const input = el('textarea', {
    id: 'cu-text', class: 'room-input cu-input', rows: '3', lang: 'de', spellcheck: 'false', autocomplete: 'off',
    autocapitalize: 'off', autocorrect: 'off', maxlength: String(MAX_LEN), enterkeyhint: 'enter',
    placeholder: 'Wir rufen die Oma an.\nDas Buch liegt im Regal.', 'aria-describedby': 'cu-help cu-err',
  });
  const grow = () => { // grows with the text; CSS max-height caps it at ~6 lines, then it scrolls
    input.style.height = 'auto';
    input.style.height = input.scrollHeight + 2 + 'px';
  };
  input.addEventListener('input', grow);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      generate();
    }
  });
  const err = el('p', { id: 'cu-err', class: 'msg-err cu-err', role: 'alert', hidden: true });
  const go = keycap({ tag: 'button', topic: 'neutral', legend: 'Tạo câu đố', legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'cu-go' });
  go.type = 'submit';
  go.id = 'cu-go';
  const setErr = (msg) => {
    err.hidden = !msg;
    err.replaceChildren(...(msg ? [icon('x', { size: 14 }), el('span', { text: msg })] : []));
  };

  const chips = el('div', { class: 'cu-chips', role: 'group', 'aria-label': 'Ví dụ có sẵn' });
  for (const text of EXAMPLES) {
    const c = el('button', { class: 'cu-chip', type: 'button', lang: 'de', text });
    c.addEventListener('click', () => {
      const lines = input.value.split('\n').map((x) => x.trim()).filter(Boolean);
      if (lines.length >= MAX_SENTENCES) {
        setErr('Tối đa 5 câu. Hãy xóa bớt một dòng trước.');
      } else {
        input.value = [...lines, text].join('\n');
        setErr('');
        grow();
      }
      input.focus();
    });
    chips.append(c);
  }

  const root = el('form', { class: 'cu-form', novalidate: true, onsubmit: (e) => { e.preventDefault(); generate(); } },
    el('div', { class: 'cu-card-box' },
      el('label', { class: 'pv-label', for: 'cu-text', text: 'Câu tiếng Đức của bạn (tối đa 5 câu)' }),
      input,
      err,
      el('div', { class: 'cu-foot-row' },
        el('p', { id: 'cu-help', class: 'cu-help' }, el('span', { text: EXPLAIN }), ' ', el('span', { text: HELP })),
        go)),
    el('div', { class: 'cu-chips-wrap' }, el('span', { class: 'pv-label', text: 'Thử ví dụ' }), chips));
  return { root, input, go, setErr, grow };
}

function topicOf(set, p) {
  if (TOPICS.includes(p?.topic)) return p.topic;
  return TOPICS.includes(set?.topic) ? set.topic : 'variables';
}

function resetGo() {
  ed.go.disabled = false;
  ed.go.removeAttribute('aria-busy');
  ed.go.querySelector('.kb-label').textContent = 'Tạo câu đố';
}

async function generate() {
  if (st.busy) return;
  const text = ed.input.value.trim();
  if (!text) {
    ed.setErr('Hãy nhập một câu tiếng Đức trước.');
    ed.input.focus();
    return;
  }
  const mine = ++st.token;
  st.busy = true;
  ed.go.disabled = true;
  ed.go.setAttribute('aria-busy', 'true');
  ed.go.querySelector('.kb-label').textContent = 'Đang kiểm tra…';
  ed.setErr('');
  $('cu-result').replaceChildren(el('p', { class: 'cu-loading', role: 'status' }, icon('search', { size: 16 }), 'Đang kiểm tra câu và tạo câu đố…'));
  try {
    const set = await api.createCustomSet({ text, level: nav.level() });
    if (mine !== st.token) return;
    st.set = set;
    st.done = new Set();
    renderResult(set);
    $('cu-result').scrollIntoView({ block: 'start', behavior: reducedMotion() ? 'auto' : 'smooth' });
  } catch (e) {
    if (mine !== st.token) return;
    $('cu-result').replaceChildren();
    st.set = null;
    ed.setErr(e.message); // 422 / 429: the server's learner-facing message; the typed sentence stays
  } finally {
    if (mine === st.token) {
      st.busy = false;
      resetGo();
    }
  }
}

// ---- result ------------------------------------------------------------------------------------------
function shareRow(set) {
  const url = activityUrl({ set: set.id, ...(api.isMock && { mock: '1' }) }, { keepIndex: true }).href;
  const input = el('input', { class: 'room-input cu-link', type: 'text', readonly: true, value: url, id: 'cu-link', 'aria-label': 'Liên kết chia sẻ' });
  input.addEventListener('focus', () => input.select());
  const copy = el('button', { class: 'btn cu-copy', type: 'button', text: 'Sao chép liên kết' });
  copy.addEventListener('click', () => copyLink(url, input));
  return el('div', { class: 'cu-share' },
    el('label', { class: 'pv-label', for: 'cu-link', text: 'Liên kết chia sẻ' }),
    el('div', { class: 'cu-share-row' }, input, copy));
}

/** The cards of a set: its puzzles, then the Satz Rows scene when the backend made one. */
function itemsOf(set) {
  const items = [...(set?.puzzles || [])];
  if (set?.rows_level) items.push({ id: ROWS_ID, type: 'rows', prompt: rowsText(sentenceCount(set)) });
  return items;
}

/** Number of sentences in a set (the Satz Rows scene has one row per sentence). */
function sentenceCount(set) {
  const n = Math.max(0, ...(set?.puzzles || []).map((p) => Number(p.sentence) || 0));
  return Math.max(n, set?.sentences?.length || 0, 1);
}

function cardNode(p, set) {
  const isRows = p.type === 'rows';
  const name = isRows ? ROWS_LABEL : TYPE_NAMES[p.type] || p.type;
  const done = st.done.has(p.id);
  const play = keycap({ tag: 'button', topic: topicOf(set, p), legend: done ? 'Chơi lại' : 'Chơi', legendClass: 'kb-label', variant: 'btn', cls: 'cu-play' });
  play.type = 'button';
  play.setAttribute('aria-label', `${done ? 'Chơi lại' : 'Chơi'}: ${name}`);
  play.addEventListener('click', () => (isRows ? playRows() : playOne(p)));
  return el('li', { class: 'cu-card t-' + topicOf(set, p) + (done ? ' is-done' : ''), dataset: { id: p.id } },
    el('div', { class: 'cu-card-body' },
      el('div', { class: 'cu-card-top' },
        el('span', { class: 'chip', text: name }),
        done ? el('span', { class: 'cu-done' }, icon('check', { size: 14 }), 'Đã giải') : null),
      el('p', { class: 'cu-prompt', text: p.prompt })),
    play);
}

/** One list for a single-sentence set; several sentences get a headed group each, with the Satz Rows card last. */
function listNodes(set, items) {
  const many = sentenceCount(set) > 1;
  const puzzles = items.filter((p) => p.type !== 'rows');
  const rows = items.filter((p) => p.type === 'rows');
  if (!many) return el('ol', { class: 'cu-list' }, items.map((p) => cardNode(p, set)));
  const groups = [];
  for (let s = 1; s <= sentenceCount(set); s++) {
    const mine = puzzles.filter((p) => (Number(p.sentence) || 1) === s);
    if (!mine.length) continue;
    const text = set.sentences?.[s - 1];
    groups.push(el('section', { class: 'cu-group', 'aria-labelledby': `cu-g${s}` },
      el('h3', { class: 'cu-group-h', id: `cu-g${s}` }, el('span', { class: 'cu-group-n', text: `Câu ${s}` }),
        text ? el('span', { class: 'cu-group-s', lang: 'de', text }) : null),
      el('ol', { class: 'cu-list' }, mine.map((p) => cardNode(p, set)))));
  }
  return el('div', { class: 'cu-groups' }, groups, rows.length ? el('ol', { class: 'cu-list cu-list-rows' }, rows.map((p) => cardNode(p, set))) : null);
}

function refreshCard(id) {
  const old = document.querySelector(`#cu-result .cu-card[data-id="${CSS.escape(id)}"]`);
  const p = itemsOf(st.set).find((x) => x.id === id);
  if (old && p) old.replaceWith(cardNode(p, st.set));
}

function renderResult(set, { shared = false } = {}) {
  const topic = topicOf(set);
  const out = [];
  out.push(el('div', { class: 'cu-res-head t-' + topic },
    el('span', { class: 'chip', text: TOPIC_NAMES[topic] }),
    el('h2', { class: 'cu-res-h', text: shared ? 'Sẵn sàng để giải' : 'Câu đố đã sẵn sàng' })));
  out.push(shareRow(set));
  if (nav.room && set.id) { // teachers: run this set as a live class (room creation opens with the set pre-filled)
    out.push(el('div', { class: 'cu-class' },
      enterKey('Mở lớp với bộ này', () => nav.room(set.id), { id: 'cu-room' }),
      el('p', { class: 'cu-help', text: 'Học sinh quét mã QR và giải lần lượt từng câu đố của bộ này.' })));
  }

  const items = itemsOf(set);
  if (items.length) {
    out.push(el('div', { class: 'cu-list-head' },
      el('h2', { class: 'report-h', text: `${items.length} câu đố` }),
      enterKey('Chơi lần lượt', playAll, { id: 'cu-all' })));
    if (st.preset?.onReview) { // a set Misaki wrote: once something was tried, she can look over the attempts
      const review = enterKey('Nhờ Misaki xem lại', st.preset.onReview, { id: 'cu-misaki-review' });
      review.hidden = !st.preset.attempted;
      out.push(review);
    }
    out.push(listNodes(set, items));
  } else {
    out.push(el('p', { class: 'cm', text: 'Chưa tạo được câu đố nào từ câu này. Hãy thử một câu khác.' }));
  }
  if (set.skipped?.length) {
    out.push(el('p', { class: 'cu-skipped' }, 'Không tạo được: ',
      set.skipped.map((s, i) => `${i ? '; ' : ''}${s.sentence && sentenceCount(set) > 1 ? `Câu ${s.sentence} · ` : ''}${TYPE_NAMES[s.type] || s.type}${s.reason ? ` (${s.reason})` : ''}`).join('')));
  }
  $('cu-result').replaceChildren(...out);
}

// ---- playing -----------------------------------------------------------------------------------------
function playOne(p) {
  return openOne(p, 'Về bộ câu đố').then((res) => {
    document.querySelector(`#cu-result .cu-card[data-id="${CSS.escape(p.id)}"] .cu-play`)?.focus({ preventScroll: true });
    return res;
  });
}

async function openOne(p, closeLabel) {
  if (st.playing) return { response: null };
  const { set, preset } = st;
  st.playing = true;
  try {
    const res = await openPuzzle({
      puzzle: p, topic: topicOf(set, p), title: preset ? 'Câu đố từ Misaki' : 'Câu đố của bạn', tag: preset ? 'TỪ MISAKI' : 'TỰ TẠO',
      maxAttempts: 3, penalties: false, standalone: true, closeLabel, track: false,
      onAttempt: preset?.onAttempt ? (answer, result) => {
        if (st.set !== set) return;
        preset.attempted = true;
        preset.onAttempt(p.id, answer, result);
        const review = $('cu-misaki-review');
        if (review) review.hidden = false;
      } : null,
    });
    if (res.correct && st.set === set) {
      st.done.add(p.id);
      refreshCard(p.id);
    }
    return res;
  } finally {
    st.playing = false;
  }
}

/** Opens the Satz Rows scene; the set stays in hand, and "back" re-shows it with the cards as they were. */
async function playRows() {
  const set = st.set;
  if (!set?.rows_level || st.playing) return;
  st.playing = true;
  const back = () => {
    if (st.set !== set) return openCustom();
    if (st.view === 'preset') frame(true, st.preset);
    else if (st.view === 'shared') frame(true);
    else openCustom(); // view is already 'make': keeps the set and the rendered cards
    refreshCard(ROWS_ID);
    document.querySelector(`#cu-result .cu-card[data-id="${ROWS_ID}"] .cu-play`)?.focus({ preventScroll: true });
  };
  try {
    return await openLevel(set.rows_level, {
      returnTo: back,
      onPass: () => { if (st.set === set) st.done.add(ROWS_ID); },
    });
  } finally {
    st.playing = false;
  }
}

let queueRunning = false;

async function playAll() {
  if (queueRunning || st.playing) return;
  const set = st.set;
  const items = itemsOf(set);
  if (!items.length) return;
  queueRunning = true;
  try {
    let queue = items.filter((p) => !st.done.has(p.id));
    if (!queue.length) queue = items.slice();
    for (let i = 0; i < queue.length; i++) {
      if ($('screen-custom').hidden || st.set !== set) return;
      if (queue[i].type === 'rows') { // always last: it takes over the screen and returns to the set when done
        await playRows();
        return;
      }
      const res = await openOne(queue[i], `Dừng (${i + 1}/${queue.length})`);
      if (!res.response) break; // closed before answering: stop the run
      await wait(220); // let the closing panel finish before the next one mounts
    }
    if (!$('screen-custom').hidden) $('cu-all')?.focus({ preventScroll: true });
  } finally {
    queueRunning = false;
  }
}

// ---- screen entry ------------------------------------------------------------------------------------
function frame(shared, preset = null) {
  nav.show('screen-custom');
  showStrip(true, { back: preset?.back || nav.home, backLabel: preset?.backLabel || 'Về màn hình chính' });
  setMode(preset ? 'CÂU ĐỐ TỪ MISAKI' : shared ? 'BỘ CÂU ĐỐ CHIA SẺ' : 'TẠO CÂU ĐỐ');
  setStreak(null);
  $('cu-title').textContent = preset ? 'Câu đố từ Misaki' : shared ? 'Bộ câu đố được chia sẻ' : 'Tạo câu đố từ câu';
  $('cu-sub').replaceChildren(preset ? preset.noteContent || preset.note || '' : shared
    ? 'Một bộ câu đố được tạo từ câu tiếng Đức của người khác. Giải thử và xem bạn đúng được mấy câu.'
    : 'Dán tối đa 5 câu tiếng Đức, hệ thống kiểm tra từng từ và tạo câu đố đã kiểm chứng cho mỗi câu, kèm một màn Satz Rows.');
  $('cu-title').focus({ preventScroll: true });
}

/**
 * Opens the custom-puzzle screen. `shared`: the id of a set to load from a share link. `preset`: a set already in hand
 * ({ set, note, noteContent, back, backLabel, onAttempt, onReview }), as made by "Chat with Misaki".
 */
export function openCustom({ shared = null, preset = null } = {}) {
  st.token++;
  st.busy = false;
  st.preset = preset;
  const formSlot = $('cu-form');
  const result = $('cu-result');
  if (preset) {
    st.view = 'preset';
    frame(true, preset);
    formSlot.replaceChildren();
    st.set = preset.set;
    st.done = new Set();
    renderResult(preset.set, { shared: true });
    return Promise.resolve();
  }
  if (shared) {
    st.view = 'shared';
    frame(true);
    formSlot.replaceChildren();
    return loadShared(shared);
  }
  ed = ed || buildForm();
  if (st.view !== 'make') {
    st.set = null;
    st.done = new Set();
    result.replaceChildren();
  }
  st.view = 'make';
  frame(false);
  formSlot.replaceChildren(ed.root);
  resetGo();
  return Promise.resolve();
}

async function loadShared(id) {
  const mine = ++st.token;
  const result = $('cu-result');
  st.set = null;
  st.done = new Set();
  result.replaceChildren(el('p', { class: 'cu-loading', role: 'status' }, icon('search', { size: 16 }), 'Đang tải bộ câu đố…'));
  try {
    const set = await api.getCustomSet(id, nav.level());
    if (mine !== st.token) return;
    st.set = set;
    renderResult(set, { shared: true });
  } catch (e) {
    if (mine !== st.token) return;
    const mk = enterKey('Tạo câu đố của riêng bạn', () => openCustom());
    if (e.status === 404) {
      result.replaceChildren(el('div', { class: 'cu-missing' },
        el('h2', { class: 'cu-res-h', text: 'Không tìm thấy bộ câu đố này' }),
        el('p', { class: 'cu-missing-p', text: 'Liên kết có thể đã hết hạn hoặc bị gõ sai. Bạn có thể tự tạo một bộ câu đố từ câu tiếng Đức của mình.' }), mk));
    } else {
      result.replaceChildren(el('div', { class: 'cu-missing' },
        el('p', { class: 'msg-err', role: 'alert' }, icon('x', { size: 14 }), 'Không tải được bộ câu đố: ' + e.message),
        el('button', { class: 'btn', type: 'button', text: 'Thử lại', onclick: () => loadShared(id) }), mk));
    }
  }
}
