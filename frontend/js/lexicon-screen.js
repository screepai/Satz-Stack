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

function startAnkiSession({ all = false } = {}) {
  const queue = all ? vault.listVault().slice(0, vault.LIMITS.sessionSize) : vault.dueWords();
  if (!queue.length) {
    toast(t('Không có thẻ nào đến hạn ôn lúc này.'));
    return;
  }
  ankiSession = { queue: [...queue], index: 0, revealed: false, reviewed: 0, passed: 0 };
  renderAnkiTab();
}

function gradeCurrentCard(rating) {
  if (!ankiSession || !ankiSession.revealed) return;
  const card = ankiSession.queue[ankiSession.index];
  if (!card) return;
  const updated = vault.gradeWord(card.key, rating);
  syncChanged();
  ankiSession.reviewed++;
  const row = vault.ratingRow(rating);
  if (row.passes) ankiSession.passed++;
  if (row.lapse && updated && ankiSession.queue.length < REQUEUE_CAP) {
    // Re-queue "Again" cards inside the active session just like Anki!
    ankiSession.queue.push(updated);
  }
  ankiSession.index++;
  ankiSession.revealed = false;
  updateTabBadges();
  renderAnkiTab();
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

function renderAnkiTab() {
  if (!ui?.anki) return;
  const allWords = vault.listVault();
  const due = vault.dueWords();
  const leeches = vault.leechWords();

  if (ankiSession) {
    const card = ankiSession.queue[ankiSession.index];
    if (!card) {
      const doneBox = el('div', { class: 'lx-anki-done' },
        el('h3', { text: 'Hoàn thành phiên ôn Anki!' }),
        el('p', { text: `${ankiSession.passed}/${ankiSession.reviewed} ${t('thẻ đạt (Khó / Tốt / Dễ)')}` }),
        el('button', {
          type: 'button',
          class: 'btn',
          text: 'Về tổng quan Sổ từ',
          onclick: () => { ankiSession = null; renderAnkiTab(); },
        }),
      );
      ui.anki.replaceChildren(doneBox);
      return;
    }
    const intervals = vault.previewIntervals(card, lang());
    const remaining = ankiSession.queue.length - ankiSession.index;
    const progressLine = el('div', { class: 'lx-anki-top' },
      el('span', { text: `${t('Còn lại')}: ${remaining}` }),
      card.state === 'leech' ? el('span', { class: 'lx-leech-badge', text: t('Từ hay quên') }) : null,
      el('button', {
        type: 'button', class: 'btn', text: 'Dừng ôn',
        onclick: () => { ankiSession = null; renderAnkiTab(); },
      }),
    );

    const cardBox = el('div', { class: 'lx-anki-card' },
      ...renderAnkiCardFront(card),
      ankiSession.revealed ? renderAnkiCardBack(card) : null,
    );

    let controls;
    if (!ankiSession.revealed) {
      const flip = keycap({ tag: 'button', topic: 'neutral', legend: 'Lật thẻ (Space)', legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'lx-flip-btn' });
      flip.type = 'button';
      flip.addEventListener('click', () => { ankiSession.revealed = true; renderAnkiTab(); });
      controls = el('div', { class: 'lx-anki-controls' }, flip);
    } else {
      controls = el('div', { class: 'lx-anki-grades', role: 'group', 'aria-label': t('Đánh giá mức độ nhớ') },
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

    ui.anki.replaceChildren(progressLine, cardBox, controls);
    return;
  }

  const stats = el('div', { class: 'lx-anki-stats' },
    el('div', { class: 'lx-stat' }, el('span', { text: 'Đã lưu' }), el('b', { text: String(allWords.length) })),
    el('div', { class: 'lx-stat' }, el('span', { text: 'Đến hạn hôm nay' }), el('b', { text: String(due.length) })),
    el('div', { class: 'lx-stat' }, el('span', { text: 'Từ hay quên' }), el('b', { text: String(leeches.length) })),
  );

  const startBtn = keycap({
    tag: 'button', topic: 'neutral',
    legend: due.length ? `${t('Bắt đầu ôn Anki')} (${due.length})` : t('Ôn lại toàn bộ Sổ từ'),
    legendClass: 'kb-label', variant: 'btn', enter: true,
  });
  startBtn.type = 'button';
  startBtn.disabled = !allWords.length;
  startBtn.addEventListener('click', () => startAnkiSession({ all: !due.length }));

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
    ui.anki.replaceChildren(stats, empty);
    return;
  }

  const now = Date.now();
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
      updateTabBadges();
      renderAnkiTab();
    });
    return el('div', { class: `lx-deck-row${g ? ` is-${g}` : ''}`, 'data-state': item.state },
      el('span', { class: `mk-wc-badge${g ? ` g-${g}` : ''}`, text: item.article || t(KIND_LABELS[item.kind] || KIND_LABELS.other) }),
      el('strong', { lang: 'de', translate: 'no', text: item.word }),
      el('span', { class: 'lx-deck-gloss', text: glossFor(item) }),
      item.state === 'leech' ? el('span', { class: 'lx-leech-badge', text: t('Hay quên') }) : null,
      el('span', { class: `lx-deck-due${dueNow ? ' is-due' : ''}`, text: statusText }),
      audioButton(item),
      del,
    );
  }));

  ui.anki.replaceChildren(stats, actions, list);
}

function updateTabBadges() {
  if (!ui) return;
  const due = vault.dueCount();
  const total = vault.listVault().length;
  ui.tabAnki.textContent = due ? `${t('Sổ từ · Anki')} (${due})` : total ? `${t('Sổ từ · Anki')} (${total})` : t('Sổ từ · Anki');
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
    ankiSession.revealed = true;
    renderAnkiTab();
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

export function initLexicon(n) {
  nav = { ...nav, ...n };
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
