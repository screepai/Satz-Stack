// Rich interactive cards rendered inside Misaki's chat messages:
// 1) Authoritative lexicon Word Cards, 2) Deterministic Sentence Check Cards, 3) Inline Quick-Puzzles.
import * as api from './api.js';
import * as store from './storage.js';
import { el, toast } from './ui.js';
import { keycap } from './keycap.js';
import { sentenceListen } from './sentence-voice.js';
import { genderKey, markedText } from './gender.js';
import { lang, t } from './i18n.js';
import { noteGrammarMiss } from './reviews.js';
import { changed as syncChanged } from './sync-ui.js';

const KIND_LABELS = {
  noun: 'Danh từ',
  verb: 'Động từ',
  adjective: 'Tính từ',
  preposition: 'Giới từ',
  contraction: 'Rút gọn',
  conjunction: 'Liên từ',
  adverb: 'Trạng từ',
  phrase: 'Cụm từ',
  number: 'Số từ',
};

const CASE_LABELS = {
  akk: 'Akkusativ',
  dat: 'Dativ',
  gen: 'Genitiv',
  wechsel: 'Wechsel (Dativ / Akkusativ)',
};

function glossFor(card) {
  return lang() === 'en' ? (card.en || card.vi || '') : (card.vi || card.en || '');
}

function renderWordCard(card) {
  if (!card || typeof card !== 'object' || typeof card.word !== 'string') return null;
  const g = card.kind === 'noun' ? genderKey(card.gender) : null;
  const badge = g
    ? el('span', { class: `mk-wc-badge g-${g}`, text: card.article || 'der' })
    : el('span', { class: 'mk-wc-badge', text: t(KIND_LABELS[card.kind] || 'Từ vựng') });

  const head = el('div', { class: 'mk-wc-head' },
    badge,
    el('strong', { class: 'mk-wc-word', lang: 'de', translate: 'no', text: card.word }),
    glossFor(card) ? el('span', { class: 'mk-wc-gloss', text: glossFor(card) }) : null,
    sentenceListen(card.voice, card.word),
  );

  const meta = [];
  if (card.kind === 'noun') {
    if (card.plural) meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: `Pl. die ${card.plural}` }));
    else if (card.mass) meta.push(el('span', { class: 'mk-wc-chip', text: t('Không đếm được') }));
    if (card.genitive) meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: `Gen. ${card.genitive}` }));
  } else if (card.kind === 'verb') {
    if (card.present?.['er/sie/es']) {
      meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: `er/sie ${card.present['er/sie/es']}` }));
    }
    if (card.perfekt) {
      meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: `Perfekt: ${card.perfekt}` }));
    }
    if (card.past_ich) {
      meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: `Prät.: ich ${card.past_ich}` }));
    }
    for (const frame of (card.frames || []).slice(0, 3)) {
      meta.push(el('span', { class: 'mk-wc-chip mk-wc-frame', lang: 'de', translate: 'no', text: frame }));
    }
  } else if (card.kind === 'adjective') {
    if (card.comparative && card.superlative) {
      meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: `${card.comparative} · am ${card.superlative}en` }));
    }
  } else if (card.kind === 'preposition' && card.case) {
    meta.push(el('span', { class: 'mk-wc-chip', text: CASE_LABELS[card.case] || card.case }));
  } else if (card.kind === 'contraction' && card.expansion) {
    meta.push(el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: card.expansion }));
  }

  return el('div', { class: `mk-word-card${g ? ` is-${g}` : ''}` },
    head,
    meta.length ? el('div', { class: 'mk-wc-meta' }, ...meta) : null,
  );
}

export function wordCardList(cards) {
  if (!Array.isArray(cards) || !cards.length) return null;
  const nodes = cards.slice(0, 2).map(renderWordCard).filter(Boolean);
  return nodes.length ? el('div', { class: 'mk-cards', role: 'group', 'aria-label': t('Thẻ từ vựng') }, ...nodes) : null;
}

export function sentenceCheckList(checks, { onEdit } = {}) {
  if (!Array.isArray(checks) || !checks.length) return null;
  const rows = checks.slice(0, 4).map((item) => {
    if (!item || typeof item.sentence !== 'string') return null;
    const ok = !!(item.checked && item.ok);
    const unknown = Array.isArray(item.unknown_words) && item.unknown_words.length > 0;
    const statusText = ok ? t('Đúng') : unknown ? t('Ngoài từ điển A1–A2') : t('Cần sửa');
    const detailText = unknown
      ? `${t('Chưa có trong từ điển')}: ${item.unknown_words.join(', ')}`
      : (item.message || '');
    const editBtn = !ok && typeof onEdit === 'function'
      ? el('button', { type: 'button', class: 'btn mk-check-edit', text: t('Sửa lại') })
      : null;
    if (editBtn) editBtn.addEventListener('click', () => onEdit(item.sentence));

    return el('div', { class: `mk-check-item ${ok ? 'is-ok' : unknown ? 'is-unknown' : 'is-bad'}` },
      el('div', { class: 'mk-check-head' },
        el('span', { class: 'mk-check-badge', role: 'img', text: ok ? '✓' : unknown ? '?' : '✕', 'aria-label': statusText }),
        el('span', { class: 'mk-check-de', lang: 'de', translate: 'no', text: item.sentence }),
        ok ? sentenceListen(item.voice, item.sentence) : null,
        editBtn,
      ),
      !ok && detailText ? el('p', { class: 'mk-check-msg', text: detailText }) : null,
    );
  }).filter(Boolean);
  return rows.length ? el('div', { class: 'mk-checks', role: 'group', 'aria-label': t('Kết quả kiểm tra câu') }, ...rows) : null;
}

export function inlinePuzzleCard(puzzle, { initialResult = null, isBusy = null, onAnswer, onOpenModal } = {}) {
  if (!puzzle || typeof puzzle.id !== 'string') return null;
  const canInline = ['fill_blank', 'predict_output', 'reply', 'transform'].includes(puzzle.type)
    && Array.isArray(puzzle.options) && puzzle.options.length > 0;
  if (!canInline) {
    const btn = keycap({ tag: 'button', topic: 'neutral', legend: 'Thử nhanh câu này', legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'mk-action' });
    btn.type = 'button';
    btn.addEventListener('click', () => onOpenModal?.(puzzle));
    return btn;
  }

  let settled = Boolean(initialResult);
  const verdict = el('div', { class: 'mk-iq-verdict', hidden: true, role: 'status' });
  const optionsWrap = el('div', { class: 'mk-iq-opts' });
  const buttons = [];

  const renderVerdict = (res) => {
    const solutionLine = res.solution_code
      ? el('p', { class: 'mk-iq-sol', lang: 'de', translate: 'no' },
        res.gender_marks?.length ? markedText(res.solution_code, res.gender_marks) : res.solution_code,
        sentenceListen(res.sentence_voice, res.solution_code))
      : null;
    const note = [res.message, res.explanation].filter(Boolean).join(' ');
    verdict.replaceChildren(
      el('strong', { class: res.correct ? 'is-ok' : 'is-bad', text: res.correct ? t('Chính xác!') : t('Chưa đúng rồi') }),
      solutionLine,
      note ? el('p', { class: 'mk-iq-note', text: note }) : null,
    );
    verdict.hidden = false;
  };

  for (const opt of puzzle.options) {
    const b = el('button', { type: 'button', class: 'btn mk-iq-opt', lang: 'de', translate: 'no', text: opt.text });
    if (initialResult) {
      b.disabled = true;
      if (initialResult.option_id === opt.id) {
        b.classList.add('is-picked', initialResult.correct ? 'is-right' : 'is-wrong');
      }
    }
    b.addEventListener('click', async () => {
      if (settled || isBusy?.()) return;
      settled = true;
      for (const other of buttons) other.disabled = true;
      b.classList.add('is-picked');
      try {
        const res = await api.submitAnswer(puzzle.id, { option_id: opt.id, reveal: true });
        b.classList.add(res.correct ? 'is-right' : 'is-wrong');
        if (puzzle.grammar) {
          store.recordGrammar(puzzle.grammar, res.correct);
          if (!res.correct && res.review_focus) noteGrammarMiss(res.review_focus, { puzzle_id: puzzle.id });
          syncChanged();
        }
        renderVerdict(res);
        onAnswer?.({ ...res, option_id: opt.id });
      } catch (err) {
        settled = false;
        for (const other of buttons) other.disabled = false;
        b.classList.remove('is-picked');
        toast(err.message);
      }
    });
    buttons.push(b);
    optionsWrap.append(b);
  }
  if (initialResult) renderVerdict(initialResult);

  return el('div', { class: 'mk-inline-puzzle' },
    el('div', { class: 'mk-iq-head' },
      el('span', { class: 'mk-iq-tag', text: t('Luyện nhanh') }),
      puzzle.prompt ? el('span', { class: 'mk-iq-prompt', text: puzzle.prompt }) : null,
    ),
    puzzle.type === 'fill_blank' && puzzle.code
      ? el('p', { class: 'mk-iq-code', lang: 'de', translate: 'no', text: puzzle.code })
      : null,
    optionsWrap,
    verdict,
  );
}
