// Noun gender marks, shown only after an answer: a 4px underline bar in the gender colour plus a tiny article.
// Wort Rescue: the answer response carries `gender_marks: [{ word, gender }]`. Satz Rows: each passed sentence has
// `phrases` (tile start/end, gender, number). When the data is absent nothing is marked. Presentation only.
import { el } from './ui.js';
import { t } from './i18n.js';

const KEY = { m: 'm', masc: 'm', der: 'm', f: 'f', fem: 'f', die: 'f', n: 'n', neut: 'n', das: 'n', pl: 'pl', plural: 'pl' };
export const ARTICLE = { m: 'der', f: 'die', n: 'das', pl: 'Pl.' };
export const genderKey = (g) => KEY[String(g ?? '').toLowerCase()] || null;

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function markSpan(text, key) {
  return el('span', { class: `g g-${key}`, 'data-art': ARTICLE[key], text });
}

/** Text with each `marks` word wrapped in order (first match after the previous one). Returns a DocumentFragment. */
export function markedText(text, marks) {
  const frag = document.createDocumentFragment();
  const list = Array.isArray(marks) ? marks.map((m) => ({ word: m?.word, key: genderKey(m?.gender) })).filter((m) => m.word && m.key) : [];
  let rest = String(text ?? '');
  for (const { word, key } of list) {
    const find = (flags) => new RegExp(`(^|[^\\p{L}])(${esc(word)})(?![\\p{L}])`, flags).exec(rest);
    const m = find('u') || find('iu');
    if (!m) continue;
    const at = m.index + m[1].length;
    if (at > 0) frag.append(document.createTextNode(rest.slice(0, at)));
    frag.append(markSpan(rest.slice(at, at + word.length), key));
    rest = rest.slice(at + word.length);
  }
  if (rest) frag.append(document.createTextNode(rest));
  return frag;
}

/** Satz Rows: which tile of a passed row is a noun, and its gender. Map<tileIndex, 'm'|'f'|'n'|'pl'>. */
export function rowMarks(parts, phrases) {
  const out = new Map();
  if (!Array.isArray(parts) || !Array.isArray(phrases)) return out;
  for (const p of phrases) {
    const key = p?.number === 'pl' || p?.number === 'plural' ? 'pl' : genderKey(p?.gender);
    const i = Number.isInteger(p?.end) ? p.end - 1 : -1;
    const tile = parts[i];
    if (!key || !tile || !/^\p{Lu}/u.test(tile)) continue;      // German nouns are capitalised
    if (p.lemma && !/^\p{Lu}/u.test(p.lemma)) continue;         // pronouns (er, sie) are not nouns
    out.set(i, key);
  }
  return out;
}

/** One sentence row as nodes: tiles joined by spaces, the marked noun tiles wrapped (last word of a multi-word tile). */
export function markedTiles(parts, marks) {
  const frag = document.createDocumentFragment();
  parts.forEach((tile, i) => {
    if (i && !/^[,.;:!?]$/.test(tile)) frag.append(document.createTextNode(' ')); // a comma tile hugs the word before it
    const key = marks.get(i);
    if (!key) { frag.append(document.createTextNode(tile)); return; }
    const at = tile.lastIndexOf(' ') + 1;
    if (at) frag.append(document.createTextNode(tile.slice(0, at)));
    frag.append(markSpan(tile.slice(at), key));
  });
  return frag;
}

/** Small legend, shown once under a result: ■ der ■ die ■ das ■ Pl. */
export function genderLegend() {
  return el('ul', { class: 'g-legend', 'aria-label': t('Giống danh từ') },
    ...['m', 'f', 'n', 'pl'].map((k) => el('li', { class: `g-${k}`, text: ARTICLE[k] })));
}
