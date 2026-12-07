// Device sync ("Đồng bộ thiết bị"): the screen, and the automatic pull / push while a code is linked.
// The merge rules and the allowlist of keys are in sync.js (pure, tested under node). Nothing here blocks play: every
// network call is in the background and a failure only changes the small status line.
import * as api from './api.js';
import { el, toast, confirmDialog } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { setMuted } from './sound.js';
import { setListening } from './speech.js';
import { lang } from './i18n.js';
import { agoText } from './rooms.js';
import { buildBlob, applyBlob, mergeBlobs, sameBlob, normalizeCode, formatCode } from './sync.js';

const $ = (id) => document.getElementById(id);
const LINK_KEY = 'syntaxstack.sync'; // { code: 'XXXX-XXXX-XXXX', version, at } this device's link (never part of the synced blob)
const PUSH_DELAY_MS = 5000;
const WARNING = 'Ai có mã này đều xem và sửa được tiến độ của bạn. Đừng đăng mã công khai.';

let nav = { show: () => {}, home: () => {}, onApplied: () => {} };
let link = loadLink();
let linkEpoch = 0;
let synced = null; // the blob the server is known to hold (this session)
let status = { kind: 'idle', text: '' }; // idle | busy | ok | bad
let busy = false;
let dirty = false;
let timer = 0;
let revealed = false;
let formError = '';
let linkAction = null; // creating | joining | deleting
let lastToastAt = 0;

// ---- link state (localStorage) ----
function loadLink() {
  try {
    const v = JSON.parse(localStorage.getItem(LINK_KEY));
    const code = normalizeCode(v?.code);
    return code && Number.isInteger(v.version) && v.version > 0 ? { code: formatCode(code), version: v.version, at: Number(v.at) || 0 } : null;
  } catch {
    return null;
  }
}
function setLink(v) {
  if (link?.code !== v?.code) linkEpoch++;
  link = v;
  try {
    if (v) localStorage.setItem(LINK_KEY, JSON.stringify(v));
    else localStorage.removeItem(LINK_KEY);
  } catch { /* storage blocked: the link lasts for this page load */ }
}
export const isLinked = () => !!link;

// ---- merging a server copy into this device ----
/** Build, merge and write in one synchronous step, so nothing played in between is overwritten. */
function absorb(remote) {
  const keys = applyBlob(mergeBlobs(buildBlob(), remote));
  if (!keys.length) return;
  try {
    if (keys.includes('satz-theme')) window.__satzTheme?.set(localStorage.getItem('satz-theme'));
    if (keys.includes('syntaxstack.sound')) setMuted(localStorage.getItem('syntaxstack.sound') === 'off');
    if (keys.includes('syntaxstack.practice.listen')) setListening(localStorage.getItem('syntaxstack.practice.listen') === '1');
  } catch { /* storage blocked */ }
  nav.onApplied(keys);
}

/** PUT the local blob. On 409, merge the returned server copy and try again with its version. */
async function pushLoop(ownsLink) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const blob = buildBlob();
    try {
      const r = await api.syncPut(link.code, blob, link.version);
      if (!ownsLink()) return;
      synced = blob;
      setLink({ ...link, version: r.version, at: Date.now() });
      return;
    } catch (e) {
      if (!ownsLink()) return;
      if (e.status !== 409 || !e.body?.data) throw e;
      absorb(e.body.data);
      setLink({ ...link, version: e.body.version });
      if (sameBlob(buildBlob(), e.body.data)) { // nothing of ours to add: no need to bump the version
        synced = buildBlob();
        setLink({ ...link, at: Date.now() });
        return;
      }
    }
  }
  throw new Error('Máy chủ đang bận');
}

async function pullAndPush(ownsLink) {
  const r = await api.syncGet(link.code);
  if (!ownsLink()) return;
  absorb(r.data);
  setLink({ ...link, version: r.version });
  const local = buildBlob();
  if (sameBlob(local, r.data)) {
    synced = local;
    setLink({ ...link, at: Date.now() });
    return;
  }
  await pushLoop(ownsLink);
}

// ---- running one background operation ----
function say(kind, text = '') {
  status = { kind, text };
  paintStatus();
}

function failed(e) {
  if (e.status === 404) {
    clearTimeout(timer);
    timer = 0;
    dirty = false;
    setLink(null);
    synced = null;
    toast('Mã đồng bộ không còn tồn tại, đã ngắt trên máy này.', 4200);
    say('idle');
    paint();
    return;
  }
  const msg = e.status === 429 ? 'Đồng bộ quá nhiều lần. Hãy thử lại sau ít phút.' : 'Chưa đồng bộ được: ' + e.message + '. Sẽ thử lại.';
  if (e.status === 429 && Date.now() - lastToastAt > 60000) {
    lastToastAt = Date.now();
    toast(msg, 4200);
  }
  say('bad', msg);
}

async function run(fn) {
  if (!link || linkAction === 'deleting') return false;
  if (busy) {
    dirty = true;
    return false;
  }
  const epoch = linkEpoch;
  // An unlink or relink can happen while a request is in flight.
  const ownsLink = () => epoch === linkEpoch && linkAction !== 'deleting';
  busy = true;
  say('busy', 'Đang đồng bộ…');
  let ok = false;
  try {
    await fn(ownsLink);
    ok = ownsLink();
    if (ok) say('ok', 'Đã đồng bộ');
  } catch (e) {
    if (ownsLink()) failed(e);
  } finally {
    busy = false;
    if (dirty && link) changed();
    dirty = false;
  }
  return ok;
}

const push = () => {
  if (!link || (synced && sameBlob(buildBlob(), synced))) return Promise.resolve(false);
  return run(pushLoop);
};

/** Progress may have changed (end of a game, a review or practice run, a drill, a rows level): push in ~5 s, once per burst. */
export function changed() {
  if (!link || timer) return;
  timer = setTimeout(() => {
    timer = 0;
    push();
  }, PUSH_DELAY_MS);
}

export function initSync(n) {
  nav = { ...nav, ...n };
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden || !link) return;
    clearTimeout(timer);
    timer = 0;
    push();
  });
}

/** App start: pull and merge the server copy (quietly) when a code is linked. */
export function start() {
  if (link) run(pullAndPush);
}

// ---- the screen ----
function enterKey(label, onclick, { id } = {}) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'button';
  if (id) k.id = id;
  k.addEventListener('click', onclick);
  return k;
}

function lastText() {
  if (!link?.at) return 'Chưa đồng bộ lần nào trên máy này';
  const s = (Date.now() - link.at) / 1000;
  return s < 86400 ? agoText(s) : new Date(link.at).toLocaleDateString(lang() === 'en' ? 'en-GB' : 'vi-VN');
}

function paintStatus() {
  const t = $('sy-status-t');
  if (!t) return;
  const bad = status.kind === 'bad';
  const led = $('sy-status-led');
  led.style.setProperty('--c', bad ? 'var(--crash)' : status.kind === 'busy' ? 'var(--warn)' : 'var(--ok)');
  led.classList.toggle('on', status.kind !== 'idle');
  t.textContent = status.text;
  $('sy-status').classList.toggle('is-bad', bad);
  $('sy-status').hidden = !status.text;
  const last = $('sy-last');
  if (last) last.replaceChildren('Đồng bộ lần cuối: ' + lastText());
  const now = $('sy-now');
  if (now) now.disabled = busy || linkAction !== null;
}

async function copyCode() {
  const text = link.code;
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch {
    const ta = el('textarea', { readonly: true, class: 'sr-only', 'aria-hidden': 'true', tabindex: '-1' });
    ta.value = text;
    document.body.append(ta);
    ta.select();
    try { ok = document.execCommand('copy'); } catch { /* not allowed */ }
    ta.remove();
  }
  toast(ok ? 'Đã chép mã đồng bộ.' : 'Không chép được. Hãy chọn mã rồi chép thủ công.');
}

function warning() {
  return el('p', { class: 'sy-warn', role: 'note' }, icon('alert', { size: 18 }), el('span', { text: WARNING }));
}

function viewLinked() {
  const code = el('p', { id: 'sy-code', class: 'sy-code' + (revealed ? '' : ' is-masked'), tabindex: '-1', translate: 'no',
    'aria-label': revealed ? 'Mã đồng bộ ' + link.code.replace(/-/g, ' ').split('').join(' ') : 'Mã đồng bộ đang ẩn', text: revealed ? link.code : '••••-••••-••••' });
  const reveal = el('button', { class: 'btn', type: 'button', 'aria-pressed': revealed ? 'true' : 'false' }, icon(revealed ? 'eye-off' : 'eye', { size: 18 }), el('span', { text: revealed ? 'Ẩn mã' : 'Hiện mã' }));
  reveal.addEventListener('click', () => {
    revealed = !revealed;
    paint();
    $('sy-body').querySelector('.sy-reveal')?.focus({ preventScroll: true });
  });
  reveal.classList.add('sy-reveal');
  const copy = el('button', { class: 'btn', type: 'button' }, icon('copy', { size: 18 }), el('span', { text: 'Chép mã' }));
  copy.addEventListener('click', copyCode);
  const now = enterKey('Đồng bộ ngay', () => { run(pullAndPush); }, { id: 'sy-now' });
  now.disabled = busy || linkAction !== null;
  const unlink = el('button', { class: 'btn', type: 'button', text: 'Ngắt trên thiết bị này' });
  unlink.addEventListener('click', onUnlink);
  unlink.disabled = linkAction !== null;
  const del = el('button', { class: 'btn btn-danger', type: 'button', text: 'Xoá dữ liệu trên máy chủ' });
  del.addEventListener('click', onDelete);
  del.disabled = linkAction !== null;
  return [
    el('section', { class: 'panel sy-card', 'aria-labelledby': 'sy-code-h' },
      el('h2', { id: 'sy-code-h', class: 'panel-h', text: 'Mã đồng bộ của bạn' }), code,
      el('div', { class: 'sy-row' }, reveal, copy), warning()),
    el('section', { class: 'panel sy-card', 'aria-labelledby': 'sy-state-h' },
      el('h2', { id: 'sy-state-h', class: 'panel-h', text: 'Trạng thái' }),
      el('p', { id: 'sy-status', class: 'sy-status', role: 'status' }, el('i', { id: 'sy-status-led', class: 'led', 'aria-hidden': 'true' }), el('span', { id: 'sy-status-t' })),
      el('p', { id: 'sy-last', class: 'sy-last' }),
      el('div', { class: 'sy-act' }, now),
      el('div', { class: 'sy-row sy-row-end' }, unlink, del)),
  ];
}

function viewUnlinked() {
  const create = enterKey(linkAction === 'creating' ? 'Đang tạo mã…' : 'Tạo mã đồng bộ', onCreate, { id: 'sy-create' });
  create.disabled = linkAction !== null;
  const input = el('input', { id: 'sy-input', class: 'room-input sy-input', type: 'text', autocapitalize: 'characters', autocomplete: 'off', spellcheck: 'false',
    maxlength: '24', placeholder: 'XXXX-XXXX-XXXX', 'aria-describedby': 'sy-err', 'aria-label': 'Mã đồng bộ từ thiết bị khác', translate: 'no' });
  const go = keycap({ tag: 'button', topic: 'neutral', legend: linkAction === 'joining' ? 'Đang đồng bộ…' : 'Đồng bộ', legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'sy-join-btn' });
  go.type = 'submit';
  go.disabled = linkAction !== null;
  const form = el('form', { class: 'sy-form', autocomplete: 'off', novalidate: true }, input, go);
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    onJoin(input.value);
  });
  const err = el('p', { id: 'sy-err', class: 'msg-err sy-err', role: 'alert', hidden: !formError }, icon('alert', { size: 16 }), el('span', { text: formError }));
  return [
    el('section', { class: 'panel sy-card', 'aria-labelledby': 'sy-new-h' },
      el('h2', { id: 'sy-new-h', class: 'panel-h', text: 'Thiết bị này' }),
      el('p', { class: 'sy-lead', text: 'Tạo một mã, rồi nhập mã đó trên thiết bị khác. Tiến độ ở hai máy sẽ được gộp lại.' }),
      el('div', { class: 'sy-act' }, create)),
    el('section', { class: 'panel sy-card', 'aria-labelledby': 'sy-join-h' },
      el('h2', { id: 'sy-join-h', class: 'panel-h', text: 'Nhập mã từ thiết bị khác' }), form, err),
  ];
}

function paint() {
  const body = $('sy-body');
  if (!body) return;
  body.replaceChildren(...(link ? viewLinked() : viewUnlinked()));
  paintStatus();
}

export function openSync() {
  nav.show('screen-sync');
  showStrip(true, { back: nav.home, backLabel: 'Về màn hình chính' });
  setMode('ĐỒNG BỘ');
  setStreak(null);
  revealed = false;
  formError = '';
  paint();
  $('sy-title').focus({ preventScroll: true });
}

// ---- actions ----
const JOIN_ERR = { 404: 'Không tìm thấy mã này. Hãy kiểm tra lại từng ký tự.', 429: 'Bạn nhập mã sai quá nhiều lần. Hãy đợi một lát rồi thử lại.' };

async function onCreate() {
  if (link || linkAction) return;
  linkAction = 'creating';
  formError = '';
  paint();
  try {
    const blob = buildBlob();
    const r = await api.syncCreate(blob);
    synced = blob;
    setLink({ code: formatCode(r.code), version: r.version, at: Date.now() });
    status = { kind: 'ok', text: 'Đã đồng bộ' };
    revealed = true;
  } catch (e) {
    formError = e.status === 429 ? 'Bạn tạo mã quá nhiều lần. Hãy thử lại sau.' : 'Không tạo được mã: ' + e.message;
  } finally {
    linkAction = null;
  }
  paint();
  if (!$('screen-sync')?.hidden) {
    if (link) $('sy-code')?.focus({ preventScroll: true });
    else $('sy-create')?.focus({ preventScroll: true });
  }
}

async function onJoin(text) {
  if (link || linkAction) return;
  const c = normalizeCode(text);
  if (!c) {
    formError = 'Mã gồm 12 ký tự (chữ và số). Hãy kiểm tra lại.';
    paint();
    $('sy-input').value = text;
    $('sy-input').focus();
    return;
  }
  linkAction = 'joining';
  formError = '';
  paint();
  $('sy-input').value = text;
  const code = formatCode(c);
  try {
    let r = await api.syncGet(code);
    let version = 0;
    for (let attempt = 0; attempt < 3 && !version; attempt++) {
      absorb(r.data);
      const local = buildBlob();
      if (sameBlob(local, r.data)) {
        synced = local;
        version = r.version;
        break;
      }
      try {
        version = (await api.syncPut(code, local, r.version)).version;
        synced = local;
      } catch (e) {
        if (e.status !== 409 || !e.body?.data) throw e;
        r = e.body;
      }
    }
    if (!version) throw new Error('Máy chủ đang bận');
    setLink({ code, version, at: Date.now() });
    status = { kind: 'ok', text: 'Đã đồng bộ' };
    revealed = true;
    toast('Đã nối với mã đồng bộ.');
  } catch (e) {
    formError = JOIN_ERR[e.status] || 'Không đồng bộ được: ' + e.message;
  } finally {
    linkAction = null;
  }
  paint();
  if (link) {
    if (!$('screen-sync')?.hidden) $('sy-code')?.focus({ preventScroll: true });
  } else {
    const input = $('sy-input');
    if (input) {
      input.value = text;
      if (!$('screen-sync')?.hidden) input.focus({ preventScroll: true });
    }
  }
}

async function onUnlink() {
  const epoch = linkEpoch;
  const ch = await confirmDialog({
    title: 'Ngắt đồng bộ trên thiết bị này?',
    text: 'Thiết bị này sẽ không gửi hay nhận tiến độ nữa. Tiến độ đã có vẫn được giữ, và mã vẫn dùng được trên thiết bị khác. Muốn nối lại, bạn cần nhập mã.',
    buttons: [{ label: 'Ngắt', value: 'go', variant: 'primary' }, { label: 'Giữ nguyên', value: 'no', variant: 'ghost' }],
  });
  if (ch !== 'go' || !link || linkAction || epoch !== linkEpoch) return;
  clearTimeout(timer);
  timer = 0;
  setLink(null);
  synced = null;
  status = { kind: 'idle', text: '' };
  paint();
  $('sy-create')?.focus({ preventScroll: true });
  toast('Đã ngắt đồng bộ trên thiết bị này.');
}

async function onDelete() {
  const epoch = linkEpoch;
  const ch = await confirmDialog({
    title: 'Xoá dữ liệu trên máy chủ?',
    text: 'Bản sao tiến độ trên máy chủ sẽ bị xoá và mã này không dùng được nữa trên mọi thiết bị. Tiến độ trên máy này vẫn được giữ.',
    buttons: [{ label: 'Xoá dữ liệu', value: 'go', variant: 'danger' }, { label: 'Giữ lại', value: 'no', variant: 'ghost' }],
  });
  if (ch !== 'go' || !link || linkAction || epoch !== linkEpoch) return;
  linkAction = 'deleting';
  paint();
  try {
    await api.syncDelete(link.code);
  } catch (e) {
    if (e.status !== 404) {
      toast('Không xoá được: ' + e.message);
      linkAction = null;
      paint();
      return;
    }
  }
  clearTimeout(timer);
  timer = 0;
  linkAction = null;
  setLink(null);
  synced = null;
  status = { kind: 'idle', text: '' };
  paint();
  $('sy-create')?.focus({ preventScroll: true });
  toast('Đã xoá dữ liệu đồng bộ trên máy chủ.');
}
