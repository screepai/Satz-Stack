// Panel building blocks shared by the Wort Rescue puzzle panel and the Satz Rows panel.
import { el } from './ui.js';
import { icon } from './icons.js';
import { misakiAvatar } from './misaki.js';
import { markedTiles, genderLegend } from './gender.js';

/** Title bar with a label tab (3px top border in the accent colour) and a small meta label on the right. */
export function titleBar({ label, meta, check = false }) {
  return el('div', { class: 'ed-bar' },
    el('div', { class: 'ed-tab' },
      el('span', { class: 'ed-file', text: label }),
      check ? icon('check', { size: 14, cls: 'ed-check' }) : null),
    el('span', { class: 'ed-meta', text: meta || '' }));
}

/**
 * German sentences, one per board row, in the sentence style of the German puzzles (UI face, no gutter).
 * lines: array of { text, row, cls }. A blank row keeps its slot so the list lines up with the board.
 * opts.extra(line) may return a node (e.g. a per-sentence "Nghe" button).
 */
export function sentenceList(lines, { label = 'Câu đang ghép', extra = null } = {}) {
  const wrap = el('div', { class: 'sent-list', role: 'region', 'aria-label': label, lang: 'de' });
  let marked = false;
  for (const item of lines) {
    const row = el('div', { class: 'sent-line ' + (item.cls || '') });
    if (item.marks?.size && item.parts?.length) { // passed row: noun tiles carry their gender mark
      row.append(el('span', { class: 'sent-text' }, markedTiles(item.parts, item.marks), item.end || ''));
      marked = true;
    } else row.append(el('span', { class: 'sent-text', text: item.text ? item.text + (item.end || '') : ' ' }));
    const more = extra ? extra(item) : null; // e.g. a per-sentence "Nghe" button
    if (more) row.classList.add('has-extra'), row.append(more);
    wrap.append(row);
  }
  if (marked) wrap.append(genderLegend());
  return wrap;
}

/** Small uppercase label above a block of the panel. */
export function label(text, cls = '') {
  return el('p', { class: 'lbl ' + cls, text });
}

/** Short plain-text note under a block (hints, explanations). */
export function note(text, cls = '') {
  return el('p', { class: 'cm ' + cls, text });
}

/** Text with `emphasised` German words; everything is inserted as text nodes (never innerHTML). */
export function richText(text) {
  const frag = document.createDocumentFragment();
  String(text ?? '').split(/(`[^`\n]+`)/g).forEach((part) => {
    if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) frag.append(el('em', { class: 'term', text: part.slice(1, -1) }));
    else if (part) frag.append(document.createTextNode(part));
  });
  return frag;
}

/**
 * Tutor text. source 'ai' -> a labelled .tutor block; 'canned' -> a plain note ("context: text").
 * `{ loading: true }` renders the AI shell with a "reading" state.
 */
export function tutorNote({ text = '', source = 'canned', context = '', loading = false, cls = '', named = false } = {}) {
  if (!loading && source !== 'ai' && !named) {
    const prefix = context ? `${context}: ` : '';
    return note(prefix + text, cls);
  }
  const body = loading
    ? el('p', { class: 'tutor-body tutor-loading' }, 'Misaki đang đọc',
        el('span', { class: 'tutor-dots', 'aria-hidden': 'true' }, el('i'), el('i'), el('i')))
    : el('p', { class: 'tutor-body' }, richText(text));
  return el('div', { class: 'tutor ' + cls, role: 'group', 'aria-label': named ? 'Misaki' : 'Misaki, gia sư AI' },
    el('div', { class: 'tutor-head' },
      misakiAvatar({ cls: 'tutor-badge' }),
      el('span', { class: 'tutor-label', text: named ? 'MISAKI' : 'MISAKI · GIA SƯ AI' }),
      context ? el('span', { class: 'tutor-ctx', text: context }) : null),
    body,
    !loading && source === 'ai' ? el('p', { class: 'tutor-foot', text: 'Do AI tạo, có thể chưa chính xác. Hãy tự kiểm tra bằng nút Kiểm tra.' }) : null);
}
