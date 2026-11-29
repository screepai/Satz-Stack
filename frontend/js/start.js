// Start screen: block wordmark (with the one-time press wave), the edge shapes and the two live mini previews.
import { el, anim, EASE } from './ui.js';
import { keycap } from './keycap.js';
import { TOPIC_GLYPH } from './pieces.js';

const ROWS = ['SATZ', 'STACK']; // 4 blocks over 5
// Bauhaus wordmark: SATZ = red, blue, paper, yellow. STACK = paper, ink (paper letter), paper, red, blue.
const WM = [['wm-red', 'wm-blue', 'wm-paper', 'wm-yellow'], ['wm-paper', 'wm-ink', 'wm-paper', 'wm-red', 'wm-blue']];
let waved = false;

export function buildTitle() {
  const keys = [];
  ROWS.forEach((word, ri) => {
    const row = document.getElementById('tk-' + (ri + 1));
    row.textContent = '';
    [...word].forEach((ch, i) => {
      const k = keycap({ topic: 'neutral', legend: ch, legendClass: 'legend legend-c', cls: WM[ri][i] });
      row.append(k);
      keys.push(k);
    });
  });
  return keys;
}

/** Keys press in a left-to-right wave: rare, once per visit (delight allowed). */
export function playWave(keys) {
  if (waved) return;
  waved = true;
  try {
    if (sessionStorage.getItem('ss.wave')) return;
    sessionStorage.setItem('ss.wave', '1');
  } catch {
    /* storage blocked: still play once per page load */
  }
  keys.forEach((k, i) => {
    anim(k.firstElementChild, [{ transform: 'translateY(0)' }, { transform: 'translateY(3px)', offset: 0.35 }, { transform: 'translateY(0)' }], { duration: 300, delay: 250 + i * 70, easing: EASE.out });
    anim(k, [{ transform: 'translateY(0)' }, { transform: 'translateY(-3px)', offset: 0.7 }, { transform: 'translateY(0)' }], { duration: 300, delay: 250 + i * 70, easing: EASE.out });
  });
}

// ---- home backdrop: four flat shapes at the page edges (hidden under 1180px in game.css) -----------------------------
export function buildBackdrop() {
  if (document.querySelector('.home-bg')) return;
  const bg = el('div', { class: 'home-bg', 'aria-hidden': 'true' });
  for (const shape of ['circle', 'quarter', 'triangle', 'bar']) bg.append(el('i', { class: 'hb hb-' + shape }));
  document.body.append(bg);
}

// ---- previews ------------------------------------------------------------------------------------------------
export function buildPreviews() {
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
