// Start screen: block wordmark (shuffled Bauhaus palette + choreographed wave jump on each load),
// icons, and the two live mini previews.
import { el, anim, EASE, reducedMotion } from './ui.js';
import { keycap } from './keycap.js';
import { icon } from './icons.js';
import { misakiAvatar } from './misaki.js';
import { TOPIC_GLYPH } from './pieces.js';

const ROWS = ['SATZ', 'STACK'];
const WM_CLASSES = ['wm-red', 'wm-blue', 'wm-yellow', 'wm-paper', 'wm-ink'];
// Non-uniform organic stagger (shrinking gaps + subtle word pause between SATZ and STACK).
const WAVE_DELAYS = [0, 56, 108, 156, 226, 272, 314, 352, 386];
const running = new WeakMap();

/** Pick a fresh, balanced Bauhaus color layout across the 9 tiles: all 3 primary accents present, never identical twins touching. */
function pickWordmarkColors() {
  const pool = ['wm-red', 'wm-blue', 'wm-yellow', 'wm-ink', 'wm-ink', 'wm-paper', 'wm-paper', 'wm-paper', Math.random() < 0.5 ? 'wm-ink' : 'wm-paper'];
  for (let attempt = 0; attempt < 24; attempt++) {
    const a = pool.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    const touchesAccent = a.some((cls, i) => i > 0 && cls !== 'wm-paper' && cls !== 'wm-ink' && a[i - 1] === cls);
    const satzHasAccent = a.slice(0, 4).some((cls) => cls !== 'wm-paper' && cls !== 'wm-ink');
    const stackHasAccent = a.slice(4).some((cls) => cls !== 'wm-paper' && cls !== 'wm-ink');
    if (!touchesAccent && satzHasAccent && stackHasAccent) return [a.slice(0, 4), a.slice(4)];
  }
  return [['wm-red', 'wm-paper', 'wm-blue', 'wm-paper'], ['wm-ink', 'wm-paper', 'wm-yellow', 'wm-ink', 'wm-paper']];
}

function applyColors(keys) {
  const [r1, r2] = pickWordmarkColors();
  const colors = [...r1, ...r2];
  keys.forEach((k, i) => {
    k.classList.remove(...WM_CLASSES);
    k.classList.add(colors[i]);
  });
}

export function buildTitle() {
  const keys = [];
  const [r1, r2] = pickWordmarkColors();
  const rows = [r1, r2];
  ROWS.forEach((word, ri) => {
    const row = document.getElementById('tk-' + (ri + 1));
    row.textContent = '';
    [...word].forEach((ch, i) => {
      const k = keycap({ topic: 'neutral', legend: ch, legendClass: 'legend legend-c', cls: rows[ri][i] });
      row.append(k);
      keys.push(k);
    });
  });
  const titleEl = document.querySelector('.title-keys');
  if (titleEl && !titleEl.dataset.wired) {
    titleEl.dataset.wired = '1';
    titleEl.addEventListener('click', () => {
      applyColors(keys);
      playWave(keys, { initialDelay: 0 });
    });
  }
  return keys;
}

/** Choreographed keycap wave jump on load (and when the wordmark is clicked). Survives interruption. */
export function playWave(keys, { initialDelay = 160 } = {}) {
  if (reducedMotion()) return;
  keys.forEach((k, i) => {
    const prev = running.get(k);
    if (prev) prev.forEach((a) => a.cancel());
    const delay = initialDelay + (WAVE_DELAYS[i] ?? i * 48);
    const cap = k.firstElementChild;
    const a1 = anim(cap, [
      { transform: 'translateY(0)' },
      { transform: 'translateY(3px)', offset: 0.28 },
      { transform: 'translateY(-1px)', offset: 0.65 },
      { transform: 'translateY(0)' },
    ], { duration: 340, delay, easing: EASE.out });
    const a2 = anim(k, [
      { transform: 'translateY(0)' },
      { transform: 'translateY(1px)', offset: 0.22 },
      { transform: 'translateY(-6px)', offset: 0.56 },
      { transform: 'translateY(0)' },
    ], { duration: 360, delay, easing: EASE.out });
    running.set(k, [a1, a2].filter(Boolean));
  });
}

// ---- home backdrop: clean warm paper ground (no competing edge shapes) ---------------------------------------
export function buildBackdrop() {
  if (document.querySelector('.home-bg')) return;
  document.body.append(el('div', { class: 'home-bg', 'aria-hidden': 'true' }));
}

// ---- previews ------------------------------------------------------------------------------------------------
export function buildPreviews() {
  // Hydrate home icons and Misaki's Kontakt avatar once.
  document.querySelectorAll('#screen-start [data-home-icon]').forEach((slot) => {
    if (!slot.childElementCount) slot.append(icon(slot.dataset.homeIcon, { size: Number(slot.dataset.iconSize) || 18 }));
  });
  const misakiSlot = document.getElementById('home-misaki-av');
  if (misakiSlot && !misakiSlot.childElementCount) misakiSlot.append(misakiAvatar({ cls: 'hk-av' }));

  // Wort Rescue: 4x4 mini plate with a few caps
  const map = { v: 'variables', c: 'conditions', l: 'loops', f: 'functions' };
  const pattern = ['.vv.', 'cvvl', 'cc.l', 'f.ll'];
  const grid = el('div', { class: 'mp-grid' });
  for (const rowStr of pattern) {
    for (const ch of rowStr) {
      const cell = el('div', { class: 'cell' + (ch === '.' ? ' empty' : '') });
      const t = map[ch] || 'neutral';
      cell.append(keycap({ topic: t, legend: map[ch] ? TOPIC_GLYPH[map[ch]] : '' }));
      grid.append(cell);
    }
  }
  document.getElementById('pv-rescue').replaceChildren(grid);

  // Satz Rows: two sentence rows of German word caps
  const mk = (n, items) => {
    const place = (node, col, span = 1) => {
      node.style.gridRow = '1';
      node.style.gridColumn = `${col + 2} / span ${span}`;
      return node;
    };
    const num = el('span', { class: 'mp-n', text: n });
    num.style.gridRow = '1';
    num.style.gridColumn = '1';
    const row = el('div', { class: 'mp-row' }, num);
    let col = 0;
    for (const [text, w, topic] of items) {
      row.append(place(keycap({ topic, legend: text, legendClass: 'legend legend-c' }), col, w));
      col += w;
    }
    for (; col < 10; col++) row.append(place(el('i', { class: 'sock' }), col));
    return row;
  };
  document.getElementById('pv-rows').replaceChildren(el('div', { class: 'mp-code' },
    mk('1', [['Ich', 1, 'variables'], ['warte', 2, 'loops'], ['auf', 1, 'conditions'], ['den', 1, 'neutral'], ['Bus', 1, 'variables']]),
    mk('2', [['Er', 1, 'variables'], ['denkt', 2, 'loops'], ['an', 1, 'conditions'], ['die', 1, 'neutral'], ['Prüfung', 2, 'variables']])));
}
