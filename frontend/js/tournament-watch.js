// The projector view of a tournament final (docs/tournament.md 16.4): both boards, live, read-only.
// The server pushes `watch` messages over GET /api/pvp/watch?token=… (pvp.serve_watch) at most four times a second;
// this page only draws them. The mini boards reuse the 1v1 opponent board cells (.po-mini / .mc in pvp.css).
import * as api from './api.js';
import { el } from './ui.js';
import { icon } from './icons.js';

const SIZE = 8;
const RETRY_MS = 2000;
const MAX_RETRIES = 5;
const FATAL_CLOSE = new Set([4400, 4401, 4403, 4404, 4409, 4410]);

let W = null; // the open view

const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const watchHost = () => (document.fullscreenElement && document.fullscreenElement !== document.documentElement
  ? document.fullscreenElement : document.body);

/** Opens the view over the page (or over the fullscreen projector stage). `title`: "Chung kết" or "Trận với Misaki". */
export function openWatch({ token, title }) {
  closeWatch();
  const sides = [0, 1].map(sideNodes);
  const clock = el('b', { class: 'tw-clock', 'aria-hidden': 'true' });
  const status = el('p', { class: 'tw-status', role: 'status' });
  const close = el('button', { class: 'btn tw-close', type: 'button', 'aria-label': 'Đóng màn hình khán giả' }, icon('x', { size: 18 }), el('span', { text: 'Đóng' }));
  const root = el('div', { class: 'tw', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'tw-h' },
    el('header', { class: 'tw-head' }, el('h2', { id: 'tw-h', class: 'tw-title', text: title }), clock, close),
    el('div', { class: 'tw-boards' }, sides[0].root, el('span', { class: 'tw-vs', 'aria-hidden': 'true', text: 'VS' }), sides[1].root),
    status);
  const onKey = (e) => {
    if (e.key === 'Escape') closeWatch();
    else if (e.key === 'Tab') {
      e.preventDefault();
      close.focus({ preventScroll: true });
    }
  };
  const onFs = () => {
    if (!W) return;
    const host = watchHost();
    if (W.root.parentElement !== host) host.append(W.root);
  };
  const prevFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const app = document.getElementById('app');
  const setInert = !!(app && !app.inert);
  if (setInert) app.inert = true;
  document.body.classList.add('tw-open');
  close.addEventListener('click', () => closeWatch());
  document.addEventListener('keydown', onKey);
  document.addEventListener('fullscreenchange', onFs);
  watchHost().append(root);
  close.focus({ preventScroll: true });
  W = { token, root, sides, clock, status, onKey, onFs, prevFocus, setInert, ws: null, msg: null, at: 0, tries: 0, closed: false, gone: false, failed: false, timer: setInterval(paintClock, 250) };
  connect(W);
}

export function closeWatch() {
  const w = W;
  W = null;
  if (!w) return;
  w.closed = true;
  clearInterval(w.timer);
  clearTimeout(w.retry);
  document.removeEventListener('keydown', w.onKey);
  document.removeEventListener('fullscreenchange', w.onFs);
  try { w.ws?.close(); } catch { /* already closed */ }
  w.root.remove();
  document.body.classList.remove('tw-open');
  if (w.setInert) {
    const app = document.getElementById('app');
    if (app) app.inert = false;
  }
  if (w.prevFocus?.isConnected) w.prevFocus.focus({ preventScroll: true });
}

function sideNodes() {
  const cells = [];
  const mini = el('div', { class: 'po-mini tw-mini', role: 'img' });
  for (let i = 0; i < SIZE * SIZE; i++) {
    const c = el('i', { class: 'mc' });
    cells.push(c);
    mini.append(c);
  }
  const name = el('h3', { class: 'tw-name' });
  const score = el('b', { class: 'tw-score' });
  const note = el('p', { class: 'tw-note' });
  const tag = el('span', { class: 'tw-tag', hidden: true });
  const root = el('section', { class: 'tw-side' }, el('div', { class: 'tw-side-h' }, name, tag), score, mini, note);
  return { root, cells, mini, name, score, note, tag };
}

function connect(w) {
  clearTimeout(w.retry);
  w.retry = null;
  if (w.ws) {
    try { w.ws.close(); } catch { /* ignore */ }
    w.ws = null;
  }
  let ws;
  try {
    ws = api.openWatchSocket(w.token);
  } catch {
    return retry(w);
  }
  w.ws = ws;
  ws.onmessage = (ev) => {
    if (W !== w || w.ws !== ws) return;
    let m;
    try { m = JSON.parse(ev.data); } catch { return; }
    if (m.t === 'watch') {
      w.tries = 0;
      w.msg = m;
      w.at = performance.now();
      paint(w, m);
    } else if (m.t === 'error') {
      w.gone = true;
      clearInterval(w.timer);
      w.status.textContent = m.message || 'Trận này không còn để xem.';
    }
  };
  ws.onclose = (ev) => {
    if (W !== w || w.ws !== ws || w.closed || w.gone || w.msg?.phase === 'over') return;
    if (FATAL_CLOSE.has(ev?.code)) {
      w.gone = true;
      clearInterval(w.timer);
      w.status.textContent = 'Trận này không còn để xem.';
      return;
    }
    retry(w);
  };
}

function retry(w) {
  if (++w.tries > MAX_RETRIES) {
    w.failed = true;
    clearInterval(w.timer);
    w.status.textContent = 'Mất kết nối với trận đấu.';
    return;
  }
  w.status.textContent = 'Đang kết nối lại…';
  w.retry = setTimeout(() => { if (W === w) connect(w); }, RETRY_MS);
}

function sideNote(s, phase) {
  if (!s) return '';
  if (phase === 'lobby') return s.bot ? 'Sẵn sàng' : !s.connected ? 'Chưa vào trận' : s.ready ? 'Sẵn sàng' : 'Đã vào trận';
  if (phase === 'playing' && !s.connected) return s.grace_s != null ? `Mất kết nối · còn ${Math.ceil(s.grace_s)} giây` : 'Mất kết nối';
  if (s.lock) return 'Đang giải khoá';
  if (s.pending) return `${s.pending} hàng lỗi đang chờ`;
  return '';
}

function paint(w, m) {
  m.sides.forEach((s, i) => {
    const n = w.sides[i];
    if (!s) return;
    n.name.textContent = s.misaki ? 'Misaki' : s.nickname;
    n.score.textContent = String(s.score ?? 0);
    n.note.textContent = sideNote(s, m.phase);
    let filled = 0;
    for (let r = 0; r < SIZE; r++)
      for (let c = 0; c < SIZE; c++) {
        const g = s.grid?.[r]?.[c];
        const k = !g ? '' : g.bug ? 'bug' : g.topic;
        if (k) filled++;
        const node = n.cells[r * SIZE + c];
        if (node.dataset.k !== k) node.dataset.k = k;
      }
    n.mini.setAttribute('aria-label', `Bàn của ${n.name.textContent}: ${filled} ô đã đặt, ${s.score ?? 0} điểm`);
    const won = m.phase === 'over' && m.winner === i;
    n.root.classList.toggle('is-won', won);
    n.root.classList.toggle('is-away', m.phase === 'playing' && !s.connected);
    n.tag.hidden = !won;
    n.tag.textContent = won ? 'Thắng' : '';
  });
  const names = m.sides.map((s) => (s?.misaki ? 'Misaki' : s?.nickname || ''));
  const hasBot = m.sides.some((s) => s?.bot);
  const cancelled = m.reason === 'cancelled' || m.reason === 'lobby_timeout' || m.reason === 'server_restart' || m.reason === 'expired';
  w.status.textContent = m.phase === 'lobby' ? (m.starts_in != null ? `Bắt đầu sau ${m.starts_in}…` : hasBot ? 'Đang chờ người chơi vào trận…' : 'Đang chờ hai bạn vào trận…')
    : m.phase === 'playing' ? (m.elapsed >= m.overtime_at_s ? 'Hiệp phụ: mỗi 20 giây cả hai nhận thêm một hàng lỗi' : '')
      : cancelled ? 'Trận đã bị huỷ.'
        : m.winner == null ? 'Hòa!' : `${names[m.winner]} thắng!`;
  paintClock();
}

function paintClock() {
  const w = W;
  const m = w?.msg;
  if (!m || w.gone || w.failed) return;
  const t = m.phase === 'playing' ? m.elapsed + (performance.now() - w.at) / 1000 : m.elapsed;
  w.clock.textContent = m.phase === 'lobby' ? (m.starts_in != null ? String(m.starts_in) : '–') : fmt(Math.max(0, t));
}
