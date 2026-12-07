// Small presentation pieces shared by the student and teacher tournament screens: place blocks, the round timer,
// segmented choices and the award shapes. Pure DOM; no network.
import { el } from './ui.js';
import { lang } from './i18n.js';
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
  bar: '<rect x="2" y="9" width="24" height="10"/>',
};
const svgShape = (shape, size) => `<svg viewBox="0 0 28 28" width="${size}" height="${size}" focusable="false">${SHAPES[shape]}</svg>`;

// ---- teams (docs/tournament.md 16.3): named and marked by shape, never by colour alone ---------------------------------
export const TEAMS = { 1: { name: 'Đội Tròn', shape: 'circle' }, 2: { name: 'Đội Vuông', shape: 'square' }, 3: { name: 'Đội Tam giác', shape: 'triangle' }, 4: { name: 'Đội Thanh', shape: 'bar' } };
export const teamName = (n) => TEAMS[n]?.name || 'Chưa có đội';
/** Team points are averages: one decimal, with the reader's decimal mark. */
export const teamPoints = (p) => (Number.isInteger(p) ? String(p) : Number(p).toFixed(1).replace('.', lang() === 'en' ? '.' : ','));
/** The team's shape and name. `n` null = no team yet. */
export function teamChip(n, { size = 18, extra = '' } = {}) {
  const mark = el('span', { class: 'tn-team-mark', 'aria-hidden': 'true' });
  if (TEAMS[n]) mark.innerHTML = svgShape(TEAMS[n].shape, size);
  return el('span', { class: 'tn-team' + (TEAMS[n] ? '' : ' is-none') + (extra ? ' ' + extra : ''), 'data-team': String(n ?? 0) }, mark, el('span', { class: 'tn-team-n', text: teamName(n) }));
}
export function awardShape(kind) {
  const wrap = el('span', { class: 'tn-shape', 'aria-hidden': 'true' });
  wrap.innerHTML = svgShape(AWARDS[kind]?.shape || 'circle', 28);
  return wrap;
}
