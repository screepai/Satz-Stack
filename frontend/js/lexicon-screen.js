// Built-in A1-A2 German Word Dictionary & Anki-style SM-2 Spaced Repetition Deck.
import * as api from './api.js';
import { el, toast } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { genderKey } from './gender.js';
import { lang, t } from './i18n.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { isMuted, onMuteChange } from './sound.js';
import { createVoicePlayer, stopAllVoice, voiceSupported } from './misaki-voice.js';
import * as vault from './misaki-vault.js';
import { changed as syncChanged } from './sync-ui.js';
import { vaultToggleButton } from './misaki-cards.js';
import { markDailyStep } from './daily-path.js';

const $ = (id) => document.getElementById(id);

const KIND_LABELS = {
  all: 'Tất cả',
  noun: 'Danh từ',
  verb: 'Động từ',
  adjective: 'Tính từ',
  preposition: 'Giới từ',
  contraction: 'Rút gọn',
  conjunction: 'Liên từ',
  adverb: 'Trạng từ',
  other: 'Số & cụm từ',
};

const CASE_LABELS = {
  akk: 'Akkusativ',
  dat: 'Dativ',
  gen: 'Genitiv',
  wechsel: 'Wechsel (Dat / Akk)',
};

const PAGE_SIZE = 60;

let nav = { show: () => {}, home: () => {}, openMisaki: () => {} };
let catalog = null;
let loadingPromise = null;
let indexed = [];
let activeTab = 'dict'; // 'dict' | 'anki'
let query = '';
let kindFilter = 'all';
let genderFilter = '';
let caseFilter = '';
let deckOnly = false;
let shownLimit = PAGE_SIZE;
let selectedId = null;
let ankiSession = null; // { queue: [], index: 0, revealed: false, reviewed: 0, passed: 0 }

// Button labels for the deck's rating rows (vault.RATINGS); the scheduling rules live in the vault.
const RATING_LABELS = { again: 'Lại', hard: 'Khó', good: 'Tốt', easy: 'Dễ' };
// "Again" cards come back inside the session, up to twice the session size.
const REQUEUE_CAP = vault.LIMITS.sessionSize * 2;
// How many leech words go into the "practise these with Misaki" message.
const LEECH_PROMPT_WORDS = 4;
let ui = null;

const voicePlayer = createVoicePlayer(() => {});
// Muting anywhere silences the Dictionary at once and greys its Listen buttons; unmuting re-enables them.
onMuteChange((muted) => {
  if (muted) stopAllVoice();
  document.querySelectorAll('.lx-audio-btn').forEach((btn) => { btn.disabled = muted; });
});
const audioTicketCache = new Map();

function foldSearch(text) {
  return String(text || '')
    .toLowerCase()
    .replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue')
    .replace(/ß/g, 'ss').replace(/đ/g, 'd')
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .trim();
}

function foldPlain(text) {
  return String(text || '')
    .toLowerCase()
    .replace(/ß/g, 'ss').replace(/đ/g, 'd')
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .trim();
}

function indexEntry(item) {
  const parts = [
    item.word,
    item.article ? `${item.article} ${item.word}` : '',
    item.plural || '',
    item.perfekt || '',
    item.comparative || '',
    item.superlative || '',
    item.expansion || '',
    item.vi || '',
    item.en || '',
    ...(item.forms || []),
  ];
  const raw = parts.join(' ');
  return {
    item,
    folded: foldSearch(raw),
    plain: foldPlain(raw),
    wordFold: foldSearch(item.word),
    wordPlain: foldPlain(item.word),
  };
}

function glossFor(item) {
  return vault.glossOf(item, lang());
}

async function playEntryAudio(entry, btn) {
  if (!voiceSupported || isMuted()) return;
  const id = entry.id || vault.vaultKey(entry);
  if (!id) return;
  btn.disabled = true;
  try {
    let ticket = audioTicketCache.get(id);
    if (!ticket || Number(ticket.expires) * 1000 <= Date.now() + 5000) {
      const res = await api.lexiconAudio(id);
      ticket = res?.voice || null;
      if (ticket) audioTicketCache.set(id, ticket);
    }
    if (!ticket) throw new Error('unavailable');
    await voicePlayer.toggle(ticket, () => {}, () => {}, () => {});
  } catch {
    toast(t('Giọng đọc chưa sẵn sàng.'));
  } finally {
    btn.disabled = isMuted();
  }
}

function audioButton(entry) {
  if (!voiceSupported) return null;
  const btn = el('button', {
    type: 'button',
    class: 'btn lx-audio-btn',
    disabled: isMuted(),
    'aria-label': `${t('Nghe')}: ${entry.word}`,
    title: t('Nghe'),
  }, icon('volume', { size: 15 }), el('span', { text: t('Nghe') }));
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    void playEntryAudio(entry, btn);
  });
  return btn;
}

function saveToggleButton(entry, { onChange = null } = {}) {
  return vaultToggleButton(entry, {
    className: 'btn lx-save-btn', saveLabel: 'Lưu vào Sổ từ', savedLabel: 'Đã lưu trong Sổ từ', stopPropagation: true,
    onChange: () => { updateTabBadges(); onChange?.(); },
  });
}

function renderDetail(item) {
  if (!ui?.detail) return;
  if (!item) {
    ui.detail.replaceChildren(el('p', {
      class: 'lx-detail-empty',
      text: 'Chọn một từ bên danh sách để xem đầy đủ giống, số nhiều, bảng chia động từ và nghe phát âm.',
    }));
    return;
  }
  const g = item.kind === 'noun' ? genderKey(item.gender) : null;
  const badge = g
    ? el('span', { class: `mk-wc-badge g-${g}`, text: item.article || 'der' })
    : el('span', { class: 'mk-wc-badge', text: t(KIND_LABELS[item.kind] || KIND_LABELS.other) });

  const body = [];
  if (item.vi) body.push(el('p', { class: 'lx-d-gloss' }, el('b', { text: 'VI: ' }), item.vi));
  if (item.en) body.push(el('p', { class: 'lx-d-gloss' }, el('b', { text: 'EN: ' }), item.en));

  const chips = [];
  if (item.kind === 'noun') {
    if (item.plural) chips.push(`Pl. die ${item.plural}`);
    else if (item.mass) chips.push(t('Không đếm được'));
    if (item.genitive) chips.push(`Gen. ${item.genitive}`);
    if (item.dative_plural) chips.push(`Dat. Pl. den ${item.dative_plural}`);
  } else if (item.kind === 'verb') {
    if (item.perfekt) chips.push(`Perfekt: ${item.perfekt}`);
    if (item.past_ich) chips.push(`Prät.: ich ${item.past_ich}`);
    if (item.particle) chips.push(`${t('Động từ tách')}: ${item.particle}-`);
    if (item.modal) chips.push(t('Động từ khuyết thiếu'));
    if (item.reflexive) chips.push(`sich (${item.reflexive.toUpperCase()})`);
    for (const f of (item.frames || [])) chips.push(f);
  } else if (item.kind === 'adjective') {
    if (item.comparative && item.superlative) chips.push(`${item.comparative} · am ${item.superlative}en`);
    if (item.level) chips.push(item.level);
  } else if (item.kind === 'preposition' && item.case) {
    chips.push(CASE_LABELS[item.case] || item.case);
  } else if (item.kind === 'contraction' && item.expansion) {
    chips.push(`${item.expansion} (${CASE_LABELS[item.case] || item.case || ''})`);
  }

  let conjTable = null;
  if (item.kind === 'verb' && item.present) {
    const rows = Object.entries(item.present).map(([pron, form]) =>
      el('div', { class: 'lx-conj-cell' },
        el('span', { class: 'lx-conj-p', lang: 'de', translate: 'no', text: pron }),
        el('strong', { class: 'lx-conj-f', lang: 'de', translate: 'no', text: form })));
    conjTable = el('div', { class: 'lx-conj-grid', 'aria-label': t('Bảng chia động từ') }, ...rows);
  }

  const practiceBtn = el('button', { type: 'button', class: 'btn lx-misaki-btn', text: 'Luyện từ này với Misaki' });
  practiceBtn.addEventListener('click', () => {
    const label = item.kind === 'noun' && item.article ? `${item.article} ${item.word}` : item.word;
    const prompt = lang() === 'en'
      ? `Help me practice using \`${label}\` in an A1-A2 German sentence.`
      : `Giúp mình luyện đặt câu tiếng Đức với từ \`${label}\` nhé!`;
    nav.openMisaki(prompt);
  });

  ui.detail.replaceChildren(
    el('div', { class: `lx-detail-card${g ? ` is-${g}` : ''}` },
      el('div', { class: 'lx-d-head' },
        badge,
        el('h3', { class: 'lx-d-word', lang: 'de', translate: 'no', text: item.word }),
        audioButton(item),
      ),
      ...body,
      chips.length ? el('div', { class: 'mk-wc-meta' }, ...chips.map((c) => el('span', { class: 'mk-wc-chip', text: c }))) : null,
      conjTable,
      el('div', { class: 'lx-d-actions' },
        saveToggleButton(item, { onChange: renderDictList }), // the list's ★ and the saved-only filter follow at once
        practiceBtn,
      ),
    ),
  );
}

function filteredEntries() {
  const qFold = foldSearch(query);
  const qPlain = foldPlain(query);
  const savedSet = deckOnly ? new Set(Object.keys(vault.loadVault().items)) : null;

  const exact = [];
  const prefix = [];
  const rest = [];

  for (const row of indexed) {
    const it = row.item;
    if (kindFilter === 'other') {
      if (!['number', 'phrase'].includes(it.kind)) continue;
    } else if (kindFilter !== 'all' && it.kind !== kindFilter) {
      continue;
    }
    if (genderFilter && it.gender !== genderFilter) continue;
    if (caseFilter && it.case !== caseFilter) continue;
    if (savedSet && !savedSet.has(it.id)) continue;

    if (!qFold) {
      rest.push(it);
      continue;
    }
    if (row.wordFold === qFold || row.wordPlain === qPlain) exact.push(it);
    else if (row.wordFold.startsWith(qFold) || row.wordPlain.startsWith(qPlain)) prefix.push(it);
    else if (row.folded.includes(qFold) || row.plain.includes(qPlain)) rest.push(it);
  }
  return [...exact, ...prefix, ...rest];
}

function renderDictList() {
  if (!ui?.list) return;
  const matches = filteredEntries();
  ui.count.textContent = `${matches.length} ${t('từ')}`;
  if (!matches.length) {
    ui.list.replaceChildren(el('p', { class: 'lx-empty', text: 'Không tìm thấy từ nào khớp với bộ lọc hiện tại.' }));
    return;
  }
  const slice = matches.slice(0, shownLimit);
  const nodes = slice.map((item) => {
    const g = item.kind === 'noun' ? genderKey(item.gender) : null;
    const saved = vault.hasWord(item);
    const btn = el('button', {
      type: 'button',
      class: `lx-row${selectedId === item.id ? ' is-selected' : ''}${g ? ` is-${g}` : ''}`,
    },
      el('span', { class: `mk-wc-badge${g ? ` g-${g}` : ''}`, text: item.article || t(KIND_LABELS[item.kind] || KIND_LABELS.other) }),
      el('strong', { class: 'lx-row-word', lang: 'de', translate: 'no', text: item.word }),
      el('span', { class: 'lx-row-gloss', text: glossFor(item) }),
      saved ? el('span', { class: 'lx-row-saved', 'aria-label': t('Đã lưu'), text: '★' }) : null,
    );
    btn.addEventListener('click', () => {
      selectedId = item.id;
      ui.list.querySelectorAll('.lx-row.is-selected').forEach((n) => n.classList.remove('is-selected'));
      btn.classList.add('is-selected');
      renderDetail(item);
    });
    return btn;
  });

  if (matches.length > shownLimit) {
    const more = el('button', {
      type: 'button',
      class: 'btn lx-more',
      text: `${t('Xem thêm')} (${matches.length - shownLimit})`,
    });
    more.addEventListener('click', () => {
      shownLimit += PAGE_SIZE;
      renderDictList();
    });
    nodes.push(more);
  }
  ui.list.replaceChildren(...nodes);
}

// ---- Anki SM-2 Review Tab --------------------------------------------------------------------------------------------

function renderAnkiCardFront(item) {
  const gloss = glossFor(item);
  if (item.kind === 'noun') {
    return [
      el('span', { class: 'lx-anki-tag', text: t('Danh từ · Nhớ mạo từ & số nhiều') }),
      el('p', { class: 'lx-anki-prompt', text: gloss || item.word }),
      el('p', { class: 'mk-note', text: 'Hãy nhớ: der / die / das + danh từ + dạng số nhiều' }),
    ];
  }
  if (item.kind === 'verb') {
    return [
      el('span', { class: 'lx-anki-tag', text: t('Động từ · Nhớ ngôi er/sie & Perfekt') }),
      el('p', { class: 'lx-anki-prompt', lang: 'de', translate: 'no', text: item.word }),
      gloss ? el('p', { class: 'lx-anki-sub', text: gloss }) : null,
      el('p', { class: 'mk-note', text: 'Hãy nhớ: er/sie hiện tại, thì Perfekt (hat/ist) và giới từ đi kèm' }),
    ];
  }
  if (item.kind === 'preposition' || item.kind === 'contraction') {
    return [
      el('span', { class: 'lx-anki-tag', text: t('Giới từ · Nhớ cách đi kèm') }),
      el('p', { class: 'lx-anki-prompt', lang: 'de', translate: 'no', text: item.word }),
      gloss ? el('p', { class: 'lx-anki-sub', text: gloss }) : null,
    ];
  }
  if (item.kind === 'adjective') {
    return [
      el('span', { class: 'lx-anki-tag', text: t('Tính từ · Nhớ so sánh hơn / nhất') }),
      el('p', { class: 'lx-anki-prompt', lang: 'de', translate: 'no', text: item.word }),
      gloss ? el('p', { class: 'lx-anki-sub', text: gloss }) : null,
    ];
  }
  return [
    el('span', { class: 'lx-anki-tag', text: t(KIND_LABELS[item.kind] || KIND_LABELS.other) }),
    el('p', { class: 'lx-anki-prompt', lang: 'de', translate: 'no', text: item.word }),
  ];
}

function renderAnkiCardBack(item) {
  const g = item.kind === 'noun' ? genderKey(item.gender) : null;
  const headText = item.kind === 'noun' && item.article ? `${item.article} ${item.word}` : item.word;
  const lines = [];
  if (item.kind === 'noun') {
    if (item.plural) lines.push(`Pl. die ${item.plural}`);
    if (item.genitive) lines.push(`Gen. ${item.genitive}`);
  } else if (item.kind === 'verb') {
    if (item.present?.['er/sie/es']) lines.push(`er/sie ${item.present['er/sie/es']}`);
    if (item.perfekt) lines.push(`Perfekt: ${item.perfekt}`);
    if (item.frames?.length) lines.push(item.frames.join(' · '));
  } else if (item.kind === 'adjective' && item.comparative && item.superlative) {
    lines.push(`${item.comparative} · am ${item.superlative}en`);
  } else if (item.case) {
    lines.push(CASE_LABELS[item.case] || item.case);
  }
  const gloss = glossFor(item);
  return el('div', { class: `lx-anki-back${g ? ` is-${g}` : ''}` },
    el('div', { class: 'lx-anki-back-head' },
      el('strong', { class: `lx-anki-ans${g ? ` g-${g}` : ''}`, lang: 'de', translate: 'no', text: headText }),
      audioButton(item),
    ),
    lines.length ? el('p', { class: 'lx-anki-meta', lang: 'de', translate: 'no', text: lines.join(' · ') }) : null,
    gloss ? el('p', { class: 'lx-anki-gloss', text: gloss }) : null,
  );
}

function downloadAnkiTsv() {
  const tsv = vault.exportAnkiTsv(lang());
  if (!tsv) {
    toast(t('Sổ từ của bạn đang trống.'));
    return;
  }
  const blob = new Blob([tsv], { type: 'text/tab-separated-values;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'satz-stack-anki.tsv';
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// What each card state is called on the deck (one row per vault.CARD_STATES entry).
const STATE_LABELS = { new: 'Mới', learning: 'Đang học', review: 'Ôn tập', leech: 'Hay quên' };
// Overview tiles, left to right; each reads one number off vault.deckOverview().
const STAT_TILES = Object.freeze([
  { id: 'review', label: 'Cần ôn', value: (ov) => ov.due.review },
  { id: 'new', label: 'Thẻ mới', value: (ov) => ov.due.new },
  { id: 'total', label: 'Đã lưu', value: (ov) => ov.total },
]);
const STREAK_SHOW_AT = 2; // passes in a row before the streak badge appears
const BADGE_MAX = 99; // badges read "99+" past this
const MAX_TIMER_MS = 2 ** 31 - 1; // setTimeout's ceiling

function newSession(queue) {
  return {
    queue: [...queue], index: 0, revealed: false, reviewed: 0, passed: 0, dealt: false,
    tally: Object.fromEntries(vault.RATINGS.map(({ id }) => [id, 0])),
    streak: 0, best: 0, bumped: false, broke: false,
  };
}

function startAnkiSession({ all = false } = {}) {
  const queue = all ? vault.listVault().slice(0, vault.LIMITS.sessionSize) : vault.dueWords();
  if (!queue.length) {
    toast(t('Không có thẻ nào đến hạn ôn lúc này.'));
    return;
  }
  ankiSession = newSession(queue);
  renderAnkiTab();
}

function endSession() {
  ankiSession = null;
  renderAnkiTab();
}

/** Flip the current card in place (no re-render), so the flip can animate. */
function revealCard() {
  if (!ankiSession || ankiSession.revealed) return;
  ankiSession.revealed = true;
  const cardEl = ui.anki.querySelector('.lx-anki-card');
  const controls = ui.anki.querySelector('.lx-anki-controls');
  const card = ankiSession.queue[ankiSession.index];
  if (!cardEl || !controls || !card) {
    renderAnkiTab();
    return;
  }
  cardEl.classList.add('is-flipped');
  cardEl.querySelector('.lx-front').inert = true;
  cardEl.querySelector('.lx-back').inert = false;
  controls.replaceWith(gradeControls(card));
}

function gradeCurrentCard(rating) {
  if (!ankiSession || !ankiSession.revealed) return;
  const session = ankiSession;
  const card = session.queue[session.index];
  if (!card) return;
  const updated = vault.gradeWord(card.key, rating);
  markDailyStep('vocab');
  syncChanged();
  const row = vault.ratingRow(rating);
  session.reviewed++;
  session.tally[row.id]++;
  session.broke = !row.passes && session.streak >= STREAK_SHOW_AT;
  session.bumped = row.passes;
  if (row.passes) {
    session.passed++;
    session.streak++;
    session.best = Math.max(session.best, session.streak);
  } else {
    session.streak = 0;
  }
  if (row.lapse && updated && session.queue.length < REQUEUE_CAP) {
    // Re-queue "Again" cards inside the active session just like Anki!
    session.queue.push(updated);
  }
  // Deal the next card at once (it slides in with CSS), so a fast key press is never dropped.
  session.dealt = true;
  session.index++;
  session.revealed = false;
  renderAnkiTab();
}

function gradeControls(card) {
  const intervals = vault.previewIntervals(card, lang());
  return el('div', { class: 'lx-anki-grades', role: 'group', 'aria-label': t('Đánh giá mức độ nhớ') },
    ...vault.RATINGS.map(({ value, id }) => {
      const b = el('button', { type: 'button', class: `lx-grade is-${id}` },
        el('span', { class: 'lx-grade-k', text: String(value) }),
        el('strong', { text: t(RATING_LABELS[id]) }),
        el('span', { class: 'lx-grade-iv', text: intervals[value] }),
      );
      b.addEventListener('click', () => gradeCurrentCard(value));
      return b;
    }));
}

function sessionTop(card) {
  const s = ankiSession;
  const total = s.queue.length;
  const done = s.index;
  const streak = s.streak >= STREAK_SHOW_AT
    ? el('span', { class: `lx-streak${s.bumped ? ' is-bump' : ''}`, 'data-heat': s.streak >= 10 ? 'blaze' : s.streak >= 5 ? 'hot' : 'warm' },
      icon('flame', { size: 14 }), el('b', { text: `×${s.streak}` }), el('span', { class: 'sr-only', text: 'đúng liên tiếp' }))
    : s.broke ? el('span', { class: 'lx-streak is-broken', 'aria-hidden': 'true' }, icon('flame', { size: 14 }), el('b', { text: '×0' })) : null;
  return el('div', { class: 'lx-anki-top' },
    el('div', {
      class: 'lx-progress', role: 'progressbar', 'aria-label': 'Tiến độ phiên ôn',
      'aria-valuemin': '0', 'aria-valuemax': String(total), 'aria-valuenow': String(done),
    }, el('span', { class: 'lx-progress-fill', style: { '--p': String(total ? done / total : 0) } })),
    el('span', { class: 'lx-anki-count', text: `${done}/${total}` }),
    streak,
    card.state === 'leech' ? el('span', { class: 'lx-leech-badge', text: t('Từ hay quên') }) : null,
    el('button', { type: 'button', class: 'btn', text: 'Dừng ôn', onclick: endSession }),
  );
}

function renderSessionCard(card) {
  const g = card.kind === 'noun' ? genderKey(card.gender) : null;
  const front = el('div', { class: 'lx-face lx-front' }, ...renderAnkiCardFront(card));
  const back = el('div', { class: `lx-face lx-back${g ? ` is-${g}` : ''}` }, renderAnkiCardBack(card));
  front.inert = ankiSession.revealed;
  back.inert = !ankiSession.revealed;
  const cardEl = el('div', { class: `lx-anki-card${ankiSession.revealed ? ' is-flipped' : ''}${ankiSession.dealt ? ' is-dealt' : ''}` }, front, back);
  ankiSession.dealt = false;
  let controls;
  if (ankiSession.revealed) {
    controls = gradeControls(card);
  } else {
    const flip = keycap({ tag: 'button', topic: 'neutral', legend: 'Lật thẻ (Space)', legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'lx-flip-btn' });
    flip.type = 'button';
    flip.addEventListener('click', revealCard);
    controls = el('div', { class: 'lx-anki-controls' }, flip);
  }
  ui.anki.replaceChildren(sessionTop(card), el('div', { class: 'lx-anki-stage' }, cardEl), controls);
}

function renderSessionDone() {
  const s = ankiSession;
  const now = Date.now();
  const ov = vault.deckOverview(now);
  const pct = s.reviewed ? Math.round((s.passed / s.reviewed) * 100) : 0;
  const next = ov.dueTotal
    ? `Còn ${ov.dueTotal} thẻ đến hạn.`
    : ov.nextDueAt !== null ? `Thẻ tiếp theo đến hạn sau ${vault.formatInterval((ov.nextDueAt - now) / vault.DAY_MS, lang())}` : '';
  ui.anki.replaceChildren(el('div', { class: 'lx-anki-done' },
    el('h3', { text: 'Hoàn thành phiên ôn Anki!' }),
    el('p', { class: 'lx-done-pct', text: `${pct}%` }),
    el('p', { text: `${s.passed}/${s.reviewed} ${t('thẻ đạt (Khó / Tốt / Dễ)')}` }),
    el('div', { class: 'lx-done-tally' }, ...vault.RATINGS.map(({ id }) => el('div', { class: `lx-tally is-${id}` },
      el('b', { text: String(s.tally[id]) }), el('span', { text: t(RATING_LABELS[id]) })))),
    s.best >= STREAK_SHOW_AT ? el('p', { class: 'lx-done-best', text: `Chuỗi dài nhất: ×${s.best}` }) : null,
    next ? el('p', { class: 'mk-note', text: next }) : null,
    el('div', { class: 'lx-anki-actions' },
      ov.dueTotal ? el('button', { type: 'button', class: 'btn', text: `Ôn tiếp (${ov.dueTotal})`, onclick: () => startAnkiSession() }) : null,
      el('button', { type: 'button', class: 'btn', text: 'Về tổng quan Sổ từ', onclick: endSession })),
  ));
}

function deckOverviewView(ov) {
  const tiles = el('div', { class: 'lx-anki-stats' }, ...STAT_TILES.map((tile) => el('div', { class: `lx-stat is-${tile.id}` },
    el('span', { text: tile.label }), el('b', { text: String(tile.value(ov)) }))));
  if (!ov.total) return [tiles];
  const states = el('div', { class: 'lx-states' },
    el('div', { class: 'lx-state-bar', 'aria-hidden': 'true' }, ...vault.CARD_STATES.filter((s) => ov.byState[s]).map((s) =>
      el('span', { class: `lx-seg is-${s}`, style: { flexGrow: String(ov.byState[s]) } }))),
    el('ul', { class: 'lx-state-legend' }, ...vault.CARD_STATES.map((s) => el('li', { class: `is-${s}` },
      el('i', { 'aria-hidden': 'true' }), el('span', { text: STATE_LABELS[s] }), el('b', { text: String(ov.byState[s]) })))));
  const peak = Math.max(1, ...ov.forecast.map((d) => d.count));
  const weekday = new Intl.DateTimeFormat(lang() === 'en' ? 'en' : 'vi', { weekday: 'short' });
  const forecast = el('section', { class: 'lx-forecast', 'aria-label': `${ov.forecast.length} ngày tới` },
    el('h3', { class: 'lx-forecast-h', text: `${ov.forecast.length} ngày tới` }),
    el('ol', { class: 'lx-forecast-days' }, ...ov.forecast.map((d, i) => el('li', { class: [i === 0 && 'is-today', !d.count && 'is-empty'].filter(Boolean).join(' ') },
      el('b', { text: String(d.count) }),
      el('span', { class: 'lx-fc-bar', 'aria-hidden': 'true', style: { '--h': String(d.count / peak) } }),
      el('span', { class: 'lx-fc-day', text: i === 0 ? 'Hôm nay' : weekday.format(d.start) })))));
  return [tiles, el('div', { class: 'lx-overview' }, states, forecast)];
}

function renderAnkiTab() {
  if (!ui?.anki) return;
  if (ankiSession) {
    const card = ankiSession.queue[ankiSession.index];
    if (card) renderSessionCard(card);
    else renderSessionDone();
    return;
  }

  const now = Date.now();
  const allWords = vault.listVault();
  const ov = vault.deckOverview(now);
  const leeches = vault.leechWords();

  const startBtn = keycap({
    tag: 'button', topic: 'neutral',
    legend: ov.dueTotal ? `${t('Bắt đầu ôn Anki')} (${ov.dueTotal})` : t('Ôn lại toàn bộ Sổ từ'),
    legendClass: 'kb-label', variant: 'btn', enter: true,
  });
  startBtn.type = 'button';
  startBtn.disabled = !allWords.length;
  startBtn.addEventListener('click', () => startAnkiSession({ all: !ov.dueTotal }));

  const exportBtn = el('button', { type: 'button', class: 'btn', text: 'Xuất file Anki (.tsv)', disabled: !allWords.length });
  exportBtn.addEventListener('click', downloadAnkiTsv);

  const leechBtn = leeches.length
    ? el('button', {
        type: 'button', class: 'btn lx-leech-cta', text: 'Nhờ Misaki luyện từ hay quên',
        onclick: () => {
          const listStr = leeches.slice(0, LEECH_PROMPT_WORDS).join(', ');
          const msg = lang() === 'en'
            ? `I keep forgetting these words in my deck: ${listStr}. Can you make a quick practice exercise or roleplay using them?`
            : `Mình hay quên các từ này trong Sổ từ: ${listStr}. Misaki tạo bài tập hoặc đoạn luyện ngắn dùng các từ này giúp mình nhé!`;
          nav.openMisaki(msg);
        },
      })
    : null;

  const actions = el('div', { class: 'lx-anki-actions' }, startBtn, exportBtn, leechBtn);

  if (!allWords.length) {
    const empty = el('div', { class: 'lx-anki-empty' },
      el('p', { text: 'Sổ từ của bạn chưa có thẻ nào. Hãy tra từ trong Từ điển A1–A2, bấm Lưu trên thẻ từ của Misaki, hoặc lưu từ hay sai sau khi luyện der/die/das!' }),
      el('button', {
        type: 'button', class: 'btn', text: 'Mở Từ điển A1–A2',
        onclick: () => switchTab('dict'),
      }),
    );
    ui.anki.replaceChildren(...deckOverviewView(ov), empty);
    return;
  }

  const list = el('div', { class: 'lx-deck-list' }, ...allWords.map((item) => {
    const g = item.kind === 'noun' ? genderKey(item.gender) : null;
    const dueNow = vault.isDue(item, now);
    const statusText = dueNow ? t('Đến hạn') : vault.formatInterval((item.dueAt - now) / vault.DAY_MS, lang()); // under a day reads in minutes (10m)
    const del = el('button', {
      type: 'button', class: 'mk-vault-del', 'aria-label': `${t('Xóa khỏi sổ từ')}: ${item.word}`, text: '×',
    });
    del.addEventListener('click', () => {
      vault.removeWord(item.key);
      syncChanged();
      renderAnkiTab();
    });
    return el('div', { class: `lx-deck-row${g ? ` is-${g}` : ''}`, 'data-state': item.state },
      el('span', { class: `mk-wc-badge${g ? ` g-${g}` : ''}`, text: item.article || t(KIND_LABELS[item.kind] || KIND_LABELS.other) }),
      el('strong', { lang: 'de', translate: 'no', text: item.word }),
      el('span', { class: 'lx-deck-gloss', text: glossFor(item) }),
      el('span', { class: `lx-state-chip is-${item.state}`, text: STATE_LABELS[item.state] }),
      el('span', { class: `lx-deck-due${dueNow ? ' is-due' : ''}`, text: statusText }),
      audioButton(item),
      del,
    );
  }));

  ui.anki.replaceChildren(...deckOverviewView(ov), actions, list);
}

/** "12 due" on the deck tab and a count on the sidebar's Dictionary & Anki item. */
function paintDueBadges() {
  const now = Date.now();
  const { dueTotal, nextDueAt } = vault.deckOverview(now);
  const shown = dueTotal > BADGE_MAX ? `${BADGE_MAX}+` : String(dueTotal);
  const rail = $('rail-lexicon');
  if (rail) {
    let badge = rail.querySelector('.ri-badge');
    if (!badge) {
      badge = el('span', { class: 'ri-badge' });
      rail.append(badge);
    }
    badge.hidden = !dueTotal;
    badge.replaceChildren(el('b', { text: shown }), ' ', el('span', { class: 'sr-only', text: 'thẻ đến hạn' }));
  }
  if (ui?.tabAnki) {
    ui.tabAnki.replaceChildren(el('span', { text: 'Sổ từ · Anki' }),
      ...(dueTotal ? [el('span', { class: 'lx-tab-badge', text: `${shown} đến hạn` })] : []));
  }
  // Cards fall due while the app sits open: repaint the moment the next one does.
  clearTimeout(dueTimer);
  dueTimer = nextDueAt === null ? 0 : setTimeout(paintDueBadges, Math.min(MAX_TIMER_MS, Math.max(0, nextDueAt - now) + 250));
}
let dueTimer = 0;

function updateTabBadges() {
  paintDueBadges();
}

function switchTab(tab) {
  activeTab = tab;
  if (tab !== 'anki') ankiSession = null;
  ui.tabDict.setAttribute('aria-pressed', String(tab === 'dict'));
  ui.tabAnki.setAttribute('aria-pressed', String(tab === 'anki'));
  ui.dictPane.hidden = tab !== 'dict';
  ui.anki.hidden = tab !== 'anki';
  if (tab === 'anki') renderAnkiTab();
  else renderDictList();
}

function renderSubFilters() {
  if (!ui?.subFilters) return;
  const nodes = [];
  if (kindFilter === 'all' || kindFilter === 'noun') {
    for (const [g, label] of [['m', 'der'], ['f', 'die'], ['n', 'das']]) {
      const b = el('button', {
        type: 'button', class: `lx-chip g-${g}`, 'aria-pressed': String(genderFilter === g), lang: 'de', translate: 'no', text: label,
      });
      b.addEventListener('click', () => {
        genderFilter = genderFilter === g ? '' : g;
        caseFilter = '';
        shownLimit = PAGE_SIZE;
        renderSubFilters();
        renderDictList();
      });
      nodes.push(b);
    }
  }
  if (kindFilter === 'preposition' || kindFilter === 'contraction') {
    for (const [c, label] of [['akk', 'Akk'], ['dat', 'Dat'], ['gen', 'Gen'], ['wechsel', 'Wechsel']]) {
      const b = el('button', {
        type: 'button', class: 'lx-chip', 'aria-pressed': String(caseFilter === c), text: label,
      });
      b.addEventListener('click', () => {
        caseFilter = caseFilter === c ? '' : c;
        genderFilter = '';
        shownLimit = PAGE_SIZE;
        renderSubFilters();
        renderDictList();
      });
      nodes.push(b);
    }
  }
  const savedToggle = el('button', {
    type: 'button', class: 'lx-chip', 'aria-pressed': String(deckOnly), text: 'Chỉ từ đã lưu',
  });
  savedToggle.addEventListener('click', () => {
    deckOnly = !deckOnly;
    shownLimit = PAGE_SIZE;
    renderSubFilters();
    renderDictList();
  });
  nodes.push(savedToggle);
  ui.subFilters.replaceChildren(...nodes);
}

function onKeyDown(e) {
  if ($('screen-lexicon')?.hidden || activeTab !== 'anki' || !ankiSession) return;
  if (e.target.closest?.('input, textarea, select, [contenteditable]')) return;
  if (e.ctrlKey || e.altKey || e.metaKey || e.isComposing) return;
  if (!ankiSession.revealed && (e.key === ' ' || e.key === 'Enter')) {
    e.preventDefault();
    revealCard();
    return;
  }
  if (ankiSession.revealed && vault.RATINGS.some(({ value }) => String(value) === e.key)) {
    e.preventDefault();
    gradeCurrentCard(Number(e.key));
  }
}

function build() {
  const tabDict = el('button', { type: 'button', class: 'btn lx-tab', 'aria-pressed': 'true', text: 'Từ điển A1–A2' });
  const tabAnki = el('button', { type: 'button', class: 'btn lx-tab', 'aria-pressed': 'false', text: 'Sổ từ · Anki' });
  tabDict.addEventListener('click', () => switchTab('dict'));
  tabAnki.addEventListener('click', () => switchTab('anki'));
  const tabs = el('div', { class: 'lx-tabs', role: 'group', 'aria-label': 'Chế độ từ điển và thẻ Anki' }, tabDict, tabAnki);

  const search = el('input', {
    type: 'search',
    class: 'lx-search',
    placeholder: 'Tìm từ tiếng Đức, tiếng Việt hoặc tiếng Anh (ví dụ: Tisch, warten, Bücher, bàn)…',
    'aria-label': 'Tìm trong từ điển A1–A2',
    autocomplete: 'off',
  });
  search.addEventListener('input', () => {
    query = search.value;
    shownLimit = PAGE_SIZE;
    renderDictList();
  });
  const count = el('span', { class: 'lx-count', role: 'status' });
  const searchRow = el('div', { class: 'lx-search-row' }, search, count);

  const kindBar = el('div', { class: 'lx-kinds', role: 'group', 'aria-label': 'Lọc theo từ loại' });
  for (const key of ['all', 'noun', 'verb', 'adjective', 'preposition', 'contraction', 'conjunction', 'adverb', 'other']) {
    const b = el('button', {
      type: 'button', class: 'lx-chip', 'aria-pressed': String(key === kindFilter), text: t(KIND_LABELS[key]),
    });
    b.addEventListener('click', () => {
      kindFilter = key;
      if (!['all', 'noun'].includes(key)) genderFilter = '';
      if (!['preposition', 'contraction'].includes(key)) caseFilter = '';
      shownLimit = PAGE_SIZE;
      kindBar.querySelectorAll('.lx-chip').forEach((n) => n.setAttribute('aria-pressed', String(n === b)));
      renderSubFilters();
      renderDictList();
    });
    kindBar.append(b);
  }
  const subFilters = el('div', { class: 'lx-subfilters' });

  const list = el('div', { class: 'lx-list', role: 'list' });
  const detail = el('aside', { class: 'lx-detail', 'aria-live': 'polite' });
  const split = el('div', { class: 'lx-split' }, list, detail);
  const dictPane = el('div', { class: 'lx-dict-pane' }, searchRow, kindBar, subFilters, split);
  const anki = el('div', { class: 'lx-anki-pane', hidden: true });

  const root = $('lx-body');
  root.replaceChildren(tabs, dictPane, anki);
  document.addEventListener('keydown', onKeyDown);
  return { tabDict, tabAnki, search, count, subFilters, list, detail, dictPane, anki };
}

async function ensureCatalog() {
  if (catalog) return catalog;
  if (!loadingPromise) {
    loadingPromise = api.lexiconCatalog().then((data) => {
      catalog = data;
      indexed = (data.items || []).map(indexEntry);
      return data;
    }).catch((err) => {
      loadingPromise = null;
      throw err;
    });
  }
  return loadingPromise;
}

/** The deck changed (here, in a Misaki card, or by a sync): repaint the badges and an open deck overview. */
function onVaultChanged() {
  paintDueBadges();
  if (ui && activeTab === 'anki' && !ankiSession && !$('screen-lexicon')?.hidden) renderAnkiTab();
}

export function initLexicon(n) {
  nav = { ...nav, ...n };
  window.addEventListener(vault.VAULT_EVENT, onVaultChanged);
  window.addEventListener('storage', (e) => { if (e.key === vault.STORAGE_KEY) onVaultChanged(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) paintDueBadges(); });
  paintDueBadges();
}

export async function openLexicon({ tab = 'dict', initialQuery = '' } = {}) {
  nav.show('screen-lexicon');
  showStrip(true, { back: nav.home, backLabel: 'Về màn hình chính' });
  setMode('TỪ ĐIỂN & ANKI');
  setStreak(null);
  if (!ui) {
    ui = build();
    renderSubFilters();
  }
  if (initialQuery) {
    query = initialQuery;
    ui.search.value = initialQuery;
  }
  updateTabBadges();
  switchTab(tab);
  $('lx-title')?.focus({ preventScroll: true });

  if (!catalog) {
    ui.list.replaceChildren(el('p', { class: 'lx-empty', text: 'Đang tải 1.296 từ tiếng Đức A1–A2…' }));
    try {
      await ensureCatalog();
      if (activeTab === 'dict') {
        renderDictList();
        const first = filteredEntries()[0];
        if (first && !selectedId) {
          selectedId = first.id;
          renderDetail(first);
        }
      }
    } catch (err) {
      ui.list.replaceChildren(el('p', { class: 'msg-err', role: 'alert', text: err.message || t('Không tải được từ điển lúc này.') }));
    }
  } else if (activeTab === 'dict' && !selectedId) {
    const first = filteredEntries()[0];
    if (first) { selectedId = first.id; renderDetail(first); }
  }
}
