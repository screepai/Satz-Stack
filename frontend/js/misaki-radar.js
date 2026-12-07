// Visible "Misaki Study Radar" (Levels 1 & 2 mastery + strategy insights) and the saved Word Vault list.
import { el } from './ui.js';
import { lang, t } from './i18n.js';
import { genderKey } from './gender.js';
import * as reinforcement from './misaki-reinforcement.js';
import * as vault from './misaki-vault.js';
import { changed as syncChanged } from './sync-ui.js';

// How many rows each Radar list shows before pointing to the full Lexicon.
const SHOW = Object.freeze({ regressed: 3, transferDue: 3, mastered: 4, words: 12 });

const STRATEGY_LABELS = {
  contrast_pair: 'So sánh cặp đúng / sai',
  hint_first: 'Gợi ý trước khi giải thích',
  step_by_step: 'Giải thích từng bước',
  vi_analogy: 'Liên hệ tiếng Việt',
  inline_drill: 'Câu luyện nhanh trong khung chat',
  word_anchor: 'Neo từ vựng kèm thẻ từ',
};

const GRAMMAR_LABELS = {
  genus: 'Giống danh từ (der/die/das)',
  plural: 'Số nhiều',
  possessiv: 'Từ sở hữu',
  akkusativ: 'Cách 4 (Akkusativ)',
  dativ: 'Cách 3 (Dativ)',
  genitiv: 'Sở hữu cách (Genitiv)',
  wechselpraepositionen: 'Giới từ hai cách',
  verb_praeposition: 'Động từ + giới từ',
  pronomen: 'Đại từ theo cách',
  konjugation: 'Chia động từ',
  trennbare_verben: 'Động từ tách',
  modalverben: 'Động từ khuyết thiếu',
  perfekt: 'Thì Perfekt',
  praeteritum: 'Thì Präteritum',
  imperativ: 'Câu mệnh lệnh',
  hoeflichkeit: 'Nói lịch sự',
  adjektivendungen: 'Đuôi tính từ',
  komparation: 'So sánh hơn / nhất',
  v2: 'Động từ vị trí thứ 2 (V2)',
  fragen: 'Câu hỏi',
  negation: 'Phủ định (nicht / kein)',
  konjunktionen: 'Liên từ nối câu',
  nebensaetze: 'Mệnh đề phụ',
  weil_dass: 'Mệnh đề weil / dass',
  relativsaetze: 'Mệnh đề quan hệ',
  zu_infinitiv: 'Cấu trúc zu-Infinitiv',
};

function grammarLabel(key) {
  return t(GRAMMAR_LABELS[key] || key.replace(/_/g, ' '));
}

export function mountStudyRadar(host, { onPracticeGrammar, onStartClinic, onOpenLexicon, onCloseSheet } = {}) {
  const radarBox = el('div', { class: 'mk-sheet-sec mk-radar' });
  const vaultBox = el('div', { class: 'mk-sheet-sec mk-vault' });
  host.append(radarBox, vaultBox);

  function renderRadar() {
    const snap = reinforcement.buildSnapshot();
    const skills = snap?.transfer_skills || [];
    const regressed = skills.filter((s) => s.stage === 'regressed');
    const transferDue = skills.filter((s) => s.stage === 'transfer_due');
    const mastered = skills.filter((s) => s.stage === 'mastered');
    const bestStrat = snap?.preferred_strategies?.[0] || null;

    radarBox.replaceChildren(
      el('h4', { class: 'mk-sheet-sh', text: 'Bản đồ tiến độ của Misaki' }),
    );
    if (!skills.length && !bestStrat) {
      radarBox.append(el('p', {
        class: 'mk-note',
        text: 'Làm vài câu luyện nhanh, Sửa câu hoặc Nhập vai để Misaki nhận ra điểm mạnh và cách học hợp nhất với bạn.',
      }));
      return;
    }

    if (bestStrat && STRATEGY_LABELS[bestStrat]) {
      radarBox.append(el('p', {
        class: 'mk-radar-strat',
        text: `${t('Cách giải thích hợp nhất với bạn')}: ${t(STRATEGY_LABELS[bestStrat])}`,
      }));
    }

    const pills = el('div', { class: 'mk-radar-pills' });
    for (const item of regressed.slice(0, SHOW.regressed)) {
      const btn = el('button', {
        type: 'button',
        class: 'mk-radar-pill is-regressed',
        text: `${grammarLabel(item.grammar)} · ${t('Cần ôn gấp')}`,
      });
      btn.addEventListener('click', () => {
        onCloseSheet?.();
        onPracticeGrammar?.(item.grammar);
      });
      pills.append(btn);
    }
    for (const item of transferDue.slice(0, SHOW.transferDue)) {
      const btn = el('button', {
        type: 'button',
        class: 'mk-radar-pill is-transfer',
        text: `${grammarLabel(item.grammar)} · ${t('Thử tự viết câu')}`,
      });
      btn.addEventListener('click', () => {
        onCloseSheet?.();
        onStartClinic?.(item.grammar);
      });
      pills.append(btn);
    }
    for (const item of mastered.slice(0, SHOW.mastered)) {
      pills.append(el('span', {
        class: 'mk-radar-pill is-mastered',
        text: `✓ ${grammarLabel(item.grammar)}`,
      }));
    }
    if (pills.childElementCount) radarBox.append(pills);
  }

  function renderVault() {
    const words = vault.listVault();
    vaultBox.replaceChildren(
      el('h4', { class: 'mk-sheet-sh', text: `${t('Sổ từ vựng đã lưu')} (${words.length})` }),
    );
    if (!words.length) {
      vaultBox.append(el('p', {
        class: 'mk-note',
        text: 'Bấm Lưu trên thẻ từ vựng trong cuộc trò chuyện để gom từ cần nhớ và ôn lại tại đây.',
      }));
      return;
    }

    // Reviews happen in the dictionary's Anki deck, which only grades cards that are due (one SM-2 schedule, one place).
    const openFull = typeof onOpenLexicon === 'function'
      ? el('button', {
          type: 'button', class: 'btn', text: 'Mở Từ điển & Anki đầy đủ',
          onclick: () => { onCloseSheet?.(); onOpenLexicon('anki'); },
        })
      : null;
    if (openFull) vaultBox.append(el('div', { class: 'mk-vault-actions' }, openFull));

    const list = el('div', { class: 'mk-vault-list' });
    for (const item of words.slice(0, SHOW.words)) {
      const g = item.kind === 'noun' ? genderKey(item.gender) : null;
      const gloss = vault.glossOf(item, lang());
      const del = el('button', {
        type: 'button',
        class: 'mk-vault-del',
        'aria-label': `${t('Xóa khỏi sổ từ')}: ${item.word}`,
        text: '×',
      });
      del.addEventListener('click', () => {
        vault.removeWord(item.key);
        syncChanged();
        renderVault();
      });
      list.append(el('div', { class: `mk-vault-row${g ? ` is-${g}` : ''}` },
        el('span', { class: `mk-wc-badge${g ? ` g-${g}` : ''}`, text: item.article || item.kind }),
        el('strong', { lang: 'de', translate: 'no', text: item.word }),
        gloss ? el('span', { class: 'mk-vault-gloss', text: gloss }) : null,
        del,
      ));
    }
    vaultBox.append(list);
  }

  function refresh() {
    renderRadar();
    renderVault();
  }

  refresh();
  return { refresh };
}
