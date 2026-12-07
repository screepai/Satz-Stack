// The indicator strip (header): wordmark, mode label, streak, status LEDs, score.
import { icon } from './icons.js';
import { el, rollNumber, reducedMotion } from './ui.js';
import { isMuted, setMuted, sfx, onMuteChange } from './sound.js';
import { COMBO_PLACEMENTS } from './game.js';

const $ = (id) => document.getElementById(id);
let backFn = null;
let status = null;

export function initStrip() {
  const back = $('strip-back');
  back.append(icon('chevron-left', { size: 22 }));
  back.addEventListener('click', () => backFn && backFn());
  const snd = $('strip-sound');
  const paint = () => {
    const m = isMuted();
    snd.replaceChildren(icon(m ? 'volume-x' : 'volume', { size: 20 }));
    snd.setAttribute('aria-pressed', m ? 'true' : 'false');
    snd.setAttribute('aria-label', m ? 'Bật âm thanh' : 'Tắt âm thanh');
  };
  paint();
  onMuteChange(paint); // a sync can change the saved sound setting
  snd.addEventListener('click', () => {
    setMuted(!isMuted());
    paint();
    if (!isMuted()) sfx('drop', { cells: 2 });
  });
}

export function showStrip(on, { back = null, backLabel = 'Quay lại' } = {}) {
  $('strip').hidden = !on;
  backFn = back;
  const b = $('strip-back');
  b.hidden = !back;
  b.setAttribute('aria-label', backLabel);
}

export function setMode(text) {
  $('strip-mode').textContent = text;
}

export function setScore(n, { roll = true } = {}) {
  const node = $('hud-score');
  if (roll) rollNumber(node, n, 400);
  else {
    node.dataset.v = String(n);
    node.textContent = n;
  }
}

export function setStreak(n) {
  const s = $('strip-streak');
  if (n == null) {
    s.hidden = true;
    return;
  }
  s.hidden = false;
  s.classList.toggle('hot', n >= 2);
  s.textContent = '';
  s.append(icon('flame', { size: 18 }), `×${n}`);
  s.setAttribute('aria-label', `Chuỗi ${n} câu đúng liên tiếp`);
}

// How hot the combo badge burns, by combo count (first row whose min is reached).
const COMBO_HEAT = Object.freeze([
  { min: 5, heat: 'blaze' },
  { min: 3, heat: 'hot' },
  { min: 1, heat: 'warm' },
]);
// How close the combo is to running out, by placements left (0 = the clearing lock is on screen).
const COMBO_URGENCY = Object.freeze({ 0: 'lock', 1: 'last' });
const COMBO_COPY = {
  idle: () => 'Dọn một hàng để bắt đầu combo.',
  lock: () => 'Giải đố này để giữ combo.',
  live: (left) => `Dọn tiếp trong ${left} lượt`,
};

/** Restart a one-shot CSS animation class (bump, break, spend) on `node`. */
function replay(node, cls) {
  node.classList.remove(cls);
  void node.offsetWidth;
  node.classList.add(cls);
  node.addEventListener('animationend', () => node.classList.remove(cls), { once: true });
}

const comboSeen = { owner: null, count: 0 };

/**
 * Paint the clear-combo meter: a heat badge (×N), what keeps it alive, and a fuse with one segment per
 * placement left. `owner` is the run (game state or match): a combo that vanishes inside the same run
 * broke, one that vanishes because a new run began did not.
 */
export function setClearCombo(combo, owner = null) {
  const label = $('practice-combo');
  const count = combo?.count || 0;
  const left = combo ? Math.max(0, combo.left) : 0;
  const urgency = combo ? COMBO_URGENCY[left] || '' : '';
  const key = combo ? `${count}:${left}` : 'idle';
  const broke = !combo && comboSeen.count > 0 && comboSeen.owner === owner;
  const bumped = count > (comboSeen.owner === owner ? comboSeen.count : 0);
  const lostCount = comboSeen.count;
  comboSeen.owner = owner;
  comboSeen.count = count;
  label.classList.toggle('is-live', !!combo);
  label.dataset.heat = combo ? COMBO_HEAT.find((h) => count >= h.min).heat : '';
  label.dataset.urgency = urgency;
  if (label.dataset.key === key && label.firstChild) return;
  label.dataset.key = key;
  const text = !combo ? COMBO_COPY.idle() : urgency === 'lock' ? COMBO_COPY.lock() : COMBO_COPY.live(left);
  const fuse = combo && el('span', { class: 'combo-fuse', 'aria-hidden': 'true' },
    ...Array.from({ length: COMBO_PLACEMENTS }, (_, i) => el('i', { class: i < left ? 'is-lit' : '' })));
  const badge = combo
    ? el('span', { class: 'combo-badge' }, el('span', { class: 'combo-word', text: 'Combo' }), el('b', { class: 'combo-count', text: `×${count}` }))
    : broke ? el('span', { class: 'combo-badge is-ghost', 'aria-hidden': 'true' }, el('b', { class: 'combo-count', text: `×${lostCount}` })) : null;
  label.replaceChildren(...[badge, el('span', { class: 'combo-text', text }), fuse].filter(Boolean));
  if (bumped) replay(label, 'is-bump');
  if (broke) {
    replay(label, 'is-broken');
    badge.addEventListener('animationend', () => badge.remove(), { once: true });
    if (reducedMotion()) badge.remove();
  }
}

/** Paint the all-clear goal: the copy, one pip per tray slot (filled = piece still to place), and the day. */
export function setClearGoal({ left, total, day = '' }) {
  const goal = $('all-clear-goal');
  const key = `${left}:${total}:${day}`;
  if (goal.dataset.key === key) return;
  const spent = goal.dataset.left !== undefined && Number(goal.dataset.left) > left;
  goal.dataset.key = key;
  goal.dataset.left = String(left);
  const pips = el('span', { class: 'acg-pips', 'aria-hidden': 'true' },
    ...Array.from({ length: total }, (_, i) => el('i', { class: i < left ? 'is-left' : '' })));
  goal.replaceChildren(icon('trophy', { size: 18 }), el('span', { class: 'acg-text', text: `Dọn sạch bàn · Còn ${left} khối` }), pips,
    day ? el('time', { datetime: day, text: day }) : '');
  if (spent) replay(pips.children[left], 'is-spent');
}

const LED_MODES = {
  rescue: { labels: ['ỔN', 'NGUY', 'SẬP'], colors: ['var(--ok)', 'var(--warn)', 'var(--crash)'], index: { ok: 0, warn: 1, crash: 2 },
    aria: { ok: 'Trạng thái: ổn định', warn: 'Trạng thái: cảnh báo', crash: 'Trạng thái: sập' } },
  // Satz Rows: nothing lit while idle, KIỂM while a check is in flight, then SAI or ĐÚNG.
  rows: { labels: ['KIỂM', 'SAI', 'ĐÚNG'], colors: ['var(--warn)', 'var(--crash)', 'var(--ok)'], index: { run: 0, fail: 1, pass: 2 },
    aria: { run: 'Đang kiểm tra', fail: 'Lần kiểm tra gần nhất: chưa đạt', pass: 'Lần kiểm tra gần nhất: đạt' } },
};
let ledMode = 'rescue';

export function setLedMode(mode) {
  ledMode = mode;
  const cfg = LED_MODES[mode];
  document.querySelectorAll('#strip-leds .led-item').forEach((item, i) => {
    const led = item.querySelector('.led');
    led.style.setProperty('--c', cfg.colors[i]);
    led.classList.remove('on', 'blink');
    item.querySelector('.led-l').textContent = cfg.labels[i];
  });
  status = null;
}

/** rescue: 'ok' | 'warn' | 'crash'. rows: 'run' | 'fail' | 'pass' | null (none lit). The lit LED blinks when it changes. */
export function setStatus(next, { blink = true } = {}) {
  const cfg = LED_MODES[ledMode];
  const lit = next == null ? -1 : cfg.index[next];
  document.querySelectorAll('#strip-leds .led').forEach((led, i) => {
    const on = i === lit;
    led.classList.toggle('on', on);
    if (on && next !== status && blink && !reducedMotion()) {
      led.classList.remove('blink');
      void led.offsetWidth;
      led.classList.add('blink');
    }
  });
  $('strip-leds').setAttribute('aria-label', next == null ? 'Chưa kiểm tra' : cfg.aria[next]);
  status = next;
}
