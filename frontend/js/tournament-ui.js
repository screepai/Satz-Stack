// Small presentation pieces shared by the student and teacher tournament screens: place blocks, the round timer,
// segmented choices and the award shapes. Pure DOM; no network.
import { el } from './ui.js';
import { fmtClock, improvedPercent, secondsLeft, timerTone } from './tournament-logic.js';

export const FAIR_LINE = 'Chơi đẹp: giáo viên thấy khi bạn rời khỏi trò chơi hoặc trả lời nhanh bất thường.';
export const fairLine = () => el('p', { class: 'tn-fair', text: FAIR_LINE });

/** A place as a square block: 1st is yellow, every other place is a paper block with an ink border. */
export function placeBlock(rank, extra = '') {
  return el('span', { class: 'tn-place' + (rank === 1 ? ' is-first' : '') + (extra ? ' ' + extra : ''), text: String(rank) });
}

/** The round clock block. Call paintTimer() with the server-corrected end time as often as you like. */
export function timerBlock({ big = false } = {}) {
  return el('span', { class: 'tn-timer' + (big ? ' is-xl' : ''), role: 'timer', 'aria-label': 'Thời gian còn lại của vòng', 'data-tone': 'ok', text: '0:00' });
}
export function paintTimer(node, endsAt, nowS) {
  const left = secondsLeft(endsAt, nowS);
  const text = fmtClock(left);
  if (node.textContent !== text) node.textContent = text;
  const tone = timerTone(left);
  if (node.dataset.tone !== tone) node.dataset.tone = tone;
  return left;
}

let seg = 0;
/** Joined blocks; the chosen one is yellow. options: [{ value, label }]. onChange gets the new value. */
export function segmented({ label, options, value, onChange }) {
  const name = 'tn-seg-' + ++seg;
  const labelId = name + '-l';
  const row = el('div', { class: 'keyrow', role: 'radiogroup', 'aria-labelledby': labelId });
  for (const o of options) {
    const input = el('input', { class: 'sr-only', type: 'radio', name, value: String(o.value), checked: String(o.value) === String(value) });
    input.addEventListener('change', () => onChange?.(o.value));
    row.append(el('label', { class: 'key keyopt' }, input, el('span', { class: 'cap-top' }, el('span', { class: 'kb-label', text: o.label }))));
  }
  return el('div', { class: 'setup-group tn-seg' }, el('span', { class: 'setup-l', id: labelId, text: label }), row);
}

// ---- awards: one geometric shape each (circle, square, triangle) ----------------------------------------------------------
export const AWARDS = {
  bug_hunter: { shape: 'circle', label: 'Thợ săn lỗi', unit: (v) => `${v} lỗi đã sửa` },
  clean_run: { shape: 'square', label: 'Chuỗi sạch', unit: (v) => `${v} hàng không sai` },
  most_improved: { shape: 'triangle', label: 'Tiến bộ nhất', unit: (v) => `+${improvedPercent(v)}% so với vòng đầu` },
};

const SHAPES = {
  circle: '<circle cx="14" cy="14" r="11"/>',
  square: '<rect x="3" y="3" width="22" height="22"/>',
  triangle: '<path d="M14 3 26 25H2z"/>',
};
export function awardShape(kind) {
  const wrap = el('span', { class: 'tn-shape', 'aria-hidden': 'true' });
  wrap.innerHTML = `<svg viewBox="0 0 28 28" width="28" height="28" focusable="false">${SHAPES[AWARDS[kind]?.shape || 'circle']}</svg>`;
  return wrap;
}
