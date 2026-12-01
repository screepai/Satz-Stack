// Grammar card: one short card per grammar point (GET /api/grammar), opened from anywhere with openGrammarCard(key).
// Phone: bottom sheet. Desktop: centred modal. Entry points: grammarLink() under wrong-answer feedback and Satz Rows hints,
// the Skills rows (skills.js), and Misaki's open_grammar_card action (misaki-chat.js).
// Example audio: the server voice (GET /api/grammar/{key}/audio/{index} -> { speech_audio }) played through speech.js, the same player the
// listening puzzles use. The browser's own German voice reads the example only when that request or the clip fails.
import * as api from './api.js';
import * as store from './storage.js';
import { lang, t } from './i18n.js';
import { el, anim, EASE, reducedMotion, toast } from './ui.js';
import { icon } from './icons.js';
import { speak, stopSpeaking, releaseAudio } from './speech.js';
import { isMuted } from './sound.js';

// ---- data: fetched once per session, kept in memory ----
let cards = null; // Map key -> card
let loading = null;

const validCard = (c) => c && typeof c.key === 'string' && c.title && c.rule && Array.isArray(c.examples) && c.mistake;

/** Resolves with Map key -> card. A failed fetch is not cached, so the next call tries again. */
export function loadGrammarCards() {
  if (cards) return Promise.resolve(cards);
  if (!loading) {
    loading = api.grammarCards().then((list) => {
      cards = new Map((Array.isArray(list) ? list : []).filter(validCard).map((c) => [c.key, c]));
      return cards;
    }).catch((e) => {
      loading = null;
      throw e;
    });
  }
  return loading;
}

/** The card when it has already been loaded, else null (never fetches). */
export const cachedGrammarCard = (key) => cards?.get(key) || null;

const tx = (o) => (o && (o[lang()] || o.vi || o.en)) || '';
const phone = () => window.matchMedia('(max-width: 719.98px)').matches;

/** True when the card was never opened and storage can be read (blocked storage: false, so no dots). */
export function isGrammarNew(key) {
  const seen = store.loadGrammarSeen();
  return !!seen && !seen.has(key);
}

// ---- small pieces ----
// src: { key, index, alt } names the example on the server (alt: the second correct order).
function speakButton(text, src) {
  let playing = false;
  let gen = 0; // a tap while the clip is loading or playing stops it
  const b = el('button', { class: 'gc-say', type: 'button', title: t('Nghe'), 'aria-label': `${t('Nghe')}: ${text}`, 'aria-pressed': 'false' }, icon('volume', { size: 18 }));
  b.addEventListener('click', async () => {
    if (playing) {
      gen++;
      stopSpeaking(); // the pending speak() settles below
      return;
    }
    if (isMuted()) {
      toast(t('Âm thanh đang tắt'));
      return;
    }
    const mine = ++gen;
    playing = true;
    b.setAttribute('aria-pressed', 'true');
    b.classList.add('is-on');
    let url = null;
    try {
      url = (await api.grammarExampleAudio(src.key, src.index, src.alt ? 1 : 0))?.speech_audio || null;
    } catch {
      /* 404 / 503 / offline: the browser voice reads it below */
    }
    const ok = mine === gen ? await speak(text, { audio: url }) : true; // true: stopped on purpose while loading
    if (url) releaseAudio(url);
    playing = false;
    b.setAttribute('aria-pressed', 'false');
    b.classList.remove('is-on');
    if (!ok && mine === gen) toast(t('Máy này chưa có giọng đọc tiếng Đức.'));
  });
  return b;
}

const order = (text, src, extra = null, alt = false) => el('div', { class: 'gc-order' + (alt ? ' gc-order-alt' : '') },
  extra, el('div', { class: 'gc-line' }, el('p', { class: 'gc-de', lang: 'de', translate: 'no', text }), speakButton(text, src)));

function example(ex, key, index) {
  const li = el('li', { class: 'gc-ex' + (ex.alt ? ' has-alt' : '') });
  if (ex.alt) {
    li.append(el('div', { class: 'gc-orders' },
      order(ex.de, { key, index, alt: false }, el('span', { class: 'gc-alt-l gc-alt-spacer', 'aria-hidden': 'true', text: ' ' })),
      el('div', { class: 'gc-or' }, el('span', { text: 'hoặc — cũng đúng' })), // phone: one divider carries the label; desktop shows the label above the second order
      order(ex.alt, { key, index, alt: true }, el('span', { class: 'gc-alt-l', text: 'Cách khác cũng đúng' }), true)));
  } else {
    li.append(order(ex.de, { key, index, alt: false }));
  }
  li.append(el('p', { class: 'gc-gloss', text: tx(ex) }));
  return li;
}

function mistake(m) {
  return el('section', { class: 'gc-mistake', 'aria-labelledby': 'gc-mistake-h' },
    el('h3', { id: 'gc-mistake-h', class: 'lbl gc-h', text: 'Lỗi hay gặp' }),
    el('div', { class: 'gc-diff' },
      el('p', { class: 'gc-wrong' }, icon('x', { size: 16 }), el('span', { class: 'sr-only', text: 'Sai:' }), el('s', { lang: 'de', translate: 'no', text: m.wrong })),
      el('p', { class: 'gc-right' }, icon('check', { size: 16 }), el('span', { class: 'sr-only', text: 'Đúng:' }), el('span', { lang: 'de', translate: 'no', text: m.right }))),
    el('p', { class: 'gc-note', text: tx(m.note) }));
}

// ---- the dialog (one at a time) ----
let active = null;

/**
 * Opens the card for `key` (a bottom sheet on phones, a modal on desktop). Resolves when it closes.
 * opts.opener: the element that gets focus back (defaults to the focused element when called).
 */
export async function openGrammarCard(key, { opener = null } = {}) {
  if (active) {
    active.show(key);
    return active.done;
  }
  const from = opener || (document.activeElement !== document.body ? document.activeElement : null);
  let map;
  try {
    map = await loadGrammarCards();
  } catch {
    toast(t('Không tải được thẻ ngữ pháp.'));
    return undefined;
  }
  if (!map.has(key)) {
    toast(t('Không tải được thẻ ngữ pháp.'));
    return undefined;
  }
  if (active) { // a second call raced the fetch
    active.show(key);
    return active.done;
  }
  return mount(key, map, from);
}

function mount(startKey, map, from) {
  const root = document.getElementById('modal-root');
  const app = document.getElementById('app');
  const titleId = 'gc-title';
  const body = el('div', { class: 'gc-body' });
  // two close buttons, one per layout (CSS shows one): the header bar on desktop, the title row on phones
  const closeBtn = el('button', { class: 'icon-btn gc-close', type: 'button', 'aria-label': 'Đóng' }, icon('x', { size: 20 }));
  const closeInline = el('button', { class: 'gc-close-inline', type: 'button', 'aria-label': 'Đóng' }, icon('x', { size: 20 }));
  const bar = el('div', { class: 'ed-bar gc-bar' },
    el('div', { class: 'ed-tab' }, icon('book', { size: 16 }), el('span', { class: 'ed-file', text: 'Ngữ pháp' })), closeBtn);
  const panel = el('div', { class: 'gc-panel editor', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': titleId, tabindex: '-1' },
    el('div', { class: 'gc-grab', 'aria-hidden': 'true' }, el('i')), bar, body);
  const scrim = el('div', { class: 'gc-scrim', 'aria-hidden': 'true' });
  const layer = el('div', { class: 'gc-layer' }, scrim, panel);

  // everything behind the card is inert (the puzzle panel and the app); put each back the way it was
  const behind = [...root.children].map((n) => [n, n.inert]);
  const appWas = app ? app.inert : false;
  let closing = false;
  let finish = () => {};
  const done = new Promise((resolve) => { finish = resolve; });

  function show(key, { focusTitle = true } = {}) {
    const c = map.get(key);
    if (!c) return;
    store.markGrammarSeen(key);
    const related = (c.related || []).map((k) => map.get(k)).filter(Boolean);
    body.replaceChildren(...[
      el('div', { class: 'gc-head' },
        el('div', { class: 'gc-head-t' }, el('span', { class: 'lbl gc-eyebrow', text: 'Ngữ pháp' }),
          el('h2', { id: titleId, class: 'gc-title', tabindex: '-1', text: tx(c.title) })),
        closeInline),
      el('p', { class: 'gc-rule', text: tx(c.rule) }),
      el('p', { class: 'gc-pattern', lang: 'de', translate: 'no', text: c.pattern }),
      el('ul', { class: 'gc-examples' }, ...c.examples.map((ex, i) => example(ex, c.key, i))),
      mistake(c.mistake),
      c.compare_vi ? el('p', { class: 'gc-compare' }, el('b', { text: 'So với tiếng Việt' }), ': ', tx(c.compare_vi)) : null,
      related.length
        ? el('nav', { class: 'gc-related', 'aria-labelledby': 'gc-related-h' },
            el('h3', { id: 'gc-related-h', class: 'lbl gc-h', text: 'Liên quan' }),
            el('div', { class: 'gc-chips' }, ...related.map((r) => el('button', { class: 'gc-chip', type: 'button', onclick: () => show(r.key), text: tx(r.title) }))))
        : null].filter(Boolean)); // an absent block must not become the text "null"
    body.scrollTop = 0;
    stopSpeaking();
    if (focusTitle) body.querySelector('.gc-title').focus({ preventScroll: true });
  }

  const focusables = () => [...panel.querySelectorAll('button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])')]
    .filter((n) => n.getClientRects().length);

  function onKey(e) {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close();
      return;
    }
    if (e.key !== 'Tab') return;
    const items = focusables();
    if (!items.length) {
      e.preventDefault();
      panel.focus();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const at = document.activeElement;
    if (!panel.contains(at) || at === panel) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    } else if (e.shiftKey && at === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && at === last) {
      e.preventDefault();
      first.focus();
    }
  }

  function close() {
    if (closing) return;
    closing = true;
    document.removeEventListener('keydown', onKey, true);
    stopSpeaking();
    for (const [n, was] of behind) n.inert = was;
    if (app) app.inert = appWas;
    active = null;
    if (from?.isConnected) from.focus({ preventScroll: true });
    layer.style.pointerEvents = 'none';
    const sheet = phone();
    anim(scrim, [{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: EASE.out, fill: 'forwards' });
    const out = anim(panel, sheet ? [{ transform: 'translateY(0)' }, { transform: 'translateY(100%)' }] : [{ opacity: 1 }, { opacity: 0 }],
      { duration: sheet ? 180 : 140, easing: EASE.out, fill: 'forwards' });
    const end = () => { layer.remove(); finish(); };
    if (reducedMotion()) end();
    else out.finished.then(end, end);
  }

  closeBtn.addEventListener('click', close);
  closeInline.addEventListener('click', close);
  scrim.addEventListener('click', close);
  document.addEventListener('keydown', onKey, true);

  for (const [n] of behind) n.inert = true;
  if (app) app.inert = true;
  root.append(layer);
  show(startKey, { focusTitle: false });
  panel.focus({ preventScroll: true });

  // slide up (phone) / fade in (desktop); nothing moves under prefers-reduced-motion
  if (!reducedMotion()) {
    anim(scrim, [{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: EASE.out, fill: 'backwards' });
    anim(panel, phone() ? [{ transform: 'translateY(100%)' }, { transform: 'translateY(0)' }] : [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }],
      { duration: phone() ? 220 : 180, easing: EASE.out, fill: 'backwards' });
  }

  active = { show, done };
  return done;
}

/** A small "Xem ngữ pháp" link for feedback areas. */
export function grammarLink(key, { cls = '' } = {}) {
  if (!key || typeof key !== 'string') return null;
  loadGrammarCards().catch(() => {}); // warm the cache so the card opens at once
  const b = el('button', { class: 'btn gc-link' + (cls ? ' ' + cls : ''), type: 'button' }, icon('book', { size: 16 }), el('span', { text: 'Xem ngữ pháp' }));
  b.addEventListener('click', () => { openGrammarCard(key, { opener: b }); });
  return b;
}
