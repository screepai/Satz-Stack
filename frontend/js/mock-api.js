// Mock of the real API (docs/api-contract.md). Used ONLY with ?mock=1.
// Answers live here and are checked client-side for the mock only; the real client never sees them.

import { pvpRepairFilter, pvpServed, pvpAnswered, pvpHinted } from './mock-pvp.js';
import { lang, t } from './i18n.js';
import { rowsRun } from './mock-rows.js';
import { LEVELS } from './rank-ui.js';

// ---- German bank (?mock=1): one puzzle per type, public shape of the "lang": "de" contract ----
const dePub = (o) => ({ lang: 'de', tier: 1, code: null, expected_output: null, lines: null, options: null, grammar: null, ...o });
const DE_BANK = [
  { pub: dePub({ id: 'de_acc_fill__001', template_id: 'de_acc_fill', topic: 'variables', type: 'fill_blank', grammar: 'akkusativ',
      prompt: 'Điền mạo từ đúng vào chỗ trống. (Hund là danh từ giống đực, đứng sau suchen nên ở cách 4.)',
      code: 'Ich suche ___ Hund.', options: [{ id: 'a', text: 'den' }, { id: 'b', text: 'der' }, { id: 'c', text: 'dem' }] }),
    priv: { gender_marks: [{ word: 'Hund', gender: 'm' }], answer: 'a', group: 'wrong_case', solution: 'Ich suche den Hund.', explain: 'Suchen đi với Akkusativ. Danh từ giống đực ở Akkusativ dùng "den".',
      hints: ['Suchen đòi hỏi Akkusativ.', 'Der Hund (Nominativ) đổi thế nào ở Akkusativ?', 'der → den.'] } },
  { pub: dePub({ id: 'de_bus_pred__001', template_id: 'de_bus_pred', topic: 'conditions', type: 'predict_output', tier: 2, grammar: 'dativ',
      prompt: 'Chọn câu đúng cho nghĩa: "Tôi đi làm bằng xe buýt."',
      options: [{ id: 'a', text: 'Ich fahre mit dem Bus zur Arbeit.' }, { id: 'b', text: 'Ich fahre mit der Bus zur Arbeit.' },
        { id: 'c', text: 'Ich fahre mit den Bus zur Arbeit.' }, { id: 'd', text: 'Ich fahre mit Bus zur Arbeit dem.' }] }),
    priv: { gender_marks: [{ word: 'Bus', gender: 'm' }, { word: 'Arbeit', gender: 'f' }], answer: 'a', group: 'wrong_case', solution: 'Ich fahre mit dem Bus zur Arbeit.', explain: 'Giới từ "mit" luôn đi với Dativ. Der Bus (giống đực) ở Dativ là "dem Bus".',
      hints: ['"mit" là giới từ đi với một cách cố định.', 'mit + Dativ.', 'Giống đực ở Dativ: dem.'] } },
  { grammarOnly: true,
    pub: dePub({ id: 'de_train_fill__001', template_id: 'de_train_fill', topic: 'conditions', type: 'fill_blank', grammar: 'dativ',
      prompt: 'Điền mạo từ đúng vào chỗ trống.', code: 'Ich fahre mit ___ Zug nach Berlin.',
      options: [{ id: 'a', text: 'dem' }, { id: 'b', text: 'den' }, { id: 'c', text: 'der' }] }),
    priv: { gender_marks: [{ word: 'Zug', gender: 'm' }], answer: 'a', group: 'wrong_case', solution: 'Ich fahre mit dem Zug nach Berlin.',
      explain: 'Giới từ "mit" luôn đi với Dativ.', hints: ['mit + Dativ.', 'Giống đực ở Dativ: dem.', 'der → dem.'] } },
  { pub: dePub({ id: 'de_buy_parsons__001', template_id: 'de_buy_parsons', topic: 'functions', type: 'parsons', tier: 2, grammar: 'v2',
      prompt: 'Sắp xếp các từ thành câu đúng: "Hôm nay tôi mua một quả táo."',
      lines: [{ id: 'l4', text: 'einen' }, { id: 'l1', text: 'heute' }, { id: 'l5', text: 'Apfel' }, { id: 'l3', text: 'ich' }, { id: 'l2', text: 'kaufe' }] }),
    priv: { gender_marks: [{ word: 'Apfel', gender: 'm' }], accept: ['heute kaufe ich einen apfel', 'ich kaufe heute einen apfel', 'ich kaufe einen apfel heute'], group: 'verb_position',
      solution: 'Heute kaufe ich einen Apfel.', explain: 'Động từ chia luôn đứng ở vị trí thứ hai. Nếu "heute" đứng đầu thì chủ ngữ "ich" đi sau động từ.',
      hints: ['Câu có thể bắt đầu bằng heute hoặc ich.', 'Động từ chia đứng ở vị trí thứ hai.', 'Heute kaufe ich einen Apfel.'] } },
  { pub: dePub({ id: 'de_buy_bug__001', template_id: 'de_buy_bug', topic: 'loops', type: 'find_bug', grammar: 'konjugation',
      prompt: 'Câu này có một lỗi. Chạm vào từ sai rồi chọn cách sửa: "Tôi mua một quả táo."',
      code: 'Ich kaufen einen Apfel.',
      lines: [{ id: 'l1', text: 'Ich', indent: 0 }, { id: 'l2', text: 'kaufen', indent: 0 }, { id: 'l3', text: 'einen', indent: 0 }, { id: 'l4', text: 'Apfel.', indent: 0 }],
      options: [{ id: 'a', line_id: 'l3', text: 'ein' }, { id: 'b', line_id: 'l2', text: 'kaufe' }, { id: 'c', line_id: 'l2', text: 'kaufst' }, { id: 'd', line_id: 'l2', text: 'kauft' }] }),
    priv: { gender_marks: [{ word: 'Apfel', gender: 'm' }], answer: 'b', lineId: 'l2', group: 'wrong_conjugation', solution: 'Ich kaufe einen Apfel.', explain: 'Với chủ ngữ "ich", động từ kết thúc bằng -e: ich kaufe.',
      hints: ['Lỗi nằm ở động từ.', 'Chủ ngữ là "ich".', 'ich kaufe.'] } },
  // The newer types: transform (question + imperative with "!"), reply (a chat bubble) and listen (audio only, no text before the answer). Tiles: the answer may use a subset.
  { pub: dePub({ id: 'de_ask_transform__001', template_id: 'de_ask_transform', topic: 'functions', type: 'transform', tier: 2, grammar: 'fragen', question: true,
      prompt: { vi: 'Bạn đến hôm nay không?', en: 'Are you coming today?' }, source: 'Du kommst heute.',
      instruction: { vi: 'Đổi thành câu hỏi có/không.', en: 'Make it a yes/no question.' },
      lines: [{ id: 'l1', text: 'heute' }, { id: 'l2', text: 'kommst' }, { id: 'l3', text: 'du' }, { id: 'l4', text: 'kommt' }, { id: 'l5', text: 'ihr' }] }),
    priv: { gender_marks: [], accept: ['kommst du heute'], unchanged: 'du kommst heute', group: 'verb_position', message: 'Câu hỏi có/không: động từ chia đứng đầu câu.',
      solution: 'Kommst du heute?', explain: 'Câu hỏi có/không bắt đầu bằng động từ chia: Kommst du heute? Trò chơi tự thêm dấu hỏi.',
      hints: ['Câu hỏi có/không bắt đầu bằng động từ.', 'Dùng kommst với du.', 'Kommst du heute?'] } },
  { pub: dePub({ id: 'de_imp_transform__001', template_id: 'de_imp_transform', topic: 'loops', type: 'transform', tier: 2, grammar: 'imperativ', exclamation: true,
      prompt: { vi: 'Bảo bạn của bạn đến hôm nay.', en: 'Tell your friend to come today.' }, source: 'Du kommst bitte heute.',
      instruction: { vi: 'Bảo bạn của bạn làm việc đó (dạng mệnh lệnh).', en: 'Tell your friend to do it (imperative).' },
      lines: [{ id: 'l1', text: 'kommst' }, { id: 'l2', text: 'heute' }, { id: 'l3', text: 'du' }, { id: 'l4', text: 'komm' }, { id: 'l5', text: 'bitte' }] }),
    priv: { gender_marks: [], accept: ['komm bitte heute', 'komm heute bitte'], unchanged: 'du kommst bitte heute', group: 'imperative_form', message: 'Câu mệnh lệnh du: bỏ du và dùng gốc động từ (komm).',
      solution: 'Komm bitte heute!', explain: 'Mệnh lệnh với du: động từ đứng đầu, không có du. Trò chơi tự thêm dấu chấm than.',
      hints: ['Bỏ du.', 'Dùng komm, không phải kommst.', 'Komm bitte heute!'] } },
  { pub: dePub({ id: 'de_buy_reply__001', template_id: 'de_buy_reply', topic: 'conditions', type: 'reply', tier: 1, grammar: 'akkusativ',
      prompt: { vi: 'Tôi mua một quả táo.', en: 'I am buying an apple.' }, bubble: 'Was kaufst du?', bubble_translation: { vi: 'Bạn mua gì?', en: 'What are you buying?' },
      lines: [{ id: 'l1', text: 'ein Buch' }, { id: 'l2', text: 'kaufe' }, { id: 'l3', text: 'einen Apfel' }, { id: 'l4', text: 'ich' }, { id: 'l5', text: 'kauft' }] }),
    priv: { gender_marks: [{ word: 'Apfel', gender: 'm' }], accept: ['ich kaufe einen apfel'], group: 'wrong_meaning', message: 'Câu đúng ngữ pháp nhưng chưa trả lời đúng ý.',
      solution: 'Ich kaufe einen Apfel.', explain: 'Trả lời: chủ ngữ ich, động từ kaufe, tân ngữ einen Apfel ở Akkusativ.',
      hints: ['Bắt đầu bằng ich.', 'ich kaufe …', 'Ich kaufe einen Apfel.'] } },
  { pub: dePub({ id: 'de_bike_listen__001', template_id: 'de_bike_listen', topic: 'variables', type: 'listen', tier: 1, grammar: 'genus',
      prompt: { vi: 'Nghe và xếp câu.', en: 'Listen and build the sentence.' },
      lines: [{ id: 'l6', text: 'den' }, { id: 'l5', text: 'der' }, { id: 'l2', text: 'hier' }, { id: 'l3', text: 'Fahrrad' }, { id: 'l4', text: 'das' }, { id: 'l1', text: 'ist' }] }),
    priv: { gender_marks: [{ word: 'Fahrrad', gender: 'n' }], accept: ['das fahrrad ist hier'], group: 'wrong_article', message: 'Fahrrad là giống trung: das Fahrrad.',
      solution: 'Das Fahrrad ist hier.', gloss: { vi: 'Xếp các mảnh thành câu: "xe đạp ở đây."', en: 'Put the pieces in order: "The bike is here."' },
      explain: 'Fahrrad là giống trung nên dùng das. Động từ đứng thứ hai.',
      hints: ['Nghe lại chậm hơn.', 'Số từ: 4.', 'Từ đầu tiên: Das.', 'Động từ: ist.'] } },
  // The three entries below serve only a grammar point (questions, joining, zu-infinitives); topic and demo pools skip them.
  { grammarOnly: true,
    pub: dePub({ id: 'de_ask_parsons__001', template_id: 'de_ask_parsons', topic: 'functions', type: 'parsons', tier: 2, grammar: 'fragen', question: 'w',
      prompt: 'Sắp xếp các từ thành câu hỏi đúng: "Chú của bạn sống ở đâu?"',
      lines: [{ id: 'l2', text: 'wohnt' }, { id: 'l3', text: 'dein Onkel' }, { id: 'l1', text: 'wo' }] }),
    priv: { gender_marks: [{ word: 'Onkel', gender: 'm' }], accept: ['wo wohnt dein onkel'], group: 'verb_position',
      message: 'Câu hỏi W: từ hỏi đứng đầu, động từ chia đứng ngay sau từ hỏi.', solution: 'Wo wohnt dein Onkel?',
      explain: 'Câu hỏi W có thứ tự: từ hỏi, động từ, chủ ngữ. Trò chơi tự thêm dấu hỏi.',
      hints: ['Câu hỏi bắt đầu bằng từ hỏi.', 'Động từ chia đứng ngay sau từ hỏi.', 'Wo wohnt dein Onkel?'] } },
  { grammarOnly: true,
    pub: dePub({ id: 'de_join_fill__001', template_id: 'de_join_fill', topic: 'functions', type: 'fill_blank', tier: 2, grammar: 'konjunktionen',
      prompt: 'Điền từ nối thích hợp: "Anh ấy nấu ăn, nhưng tôi ăn."',
      code: 'Er kocht, ___ ich esse.', options: [{ id: 'a', text: 'aber' }, { id: 'b', text: 'denn' }, { id: 'c', text: 'und' }] }),
    priv: { gender_marks: [], answer: 'a', group: 'wrong_conjunction', solution: 'Er kocht, aber ich esse.',
      explain: 'aber = nhưng, nêu sự tương phản và cần dấu phẩy phía trước.',
      hints: ['Hai ý đối lập nhau.', 'nhưng = aber.', 'aber.'] } },
  { grammarOnly: true,
    pub: dePub({ id: 'de_zu_fill__001', template_id: 'de_zu_fill', topic: 'functions', type: 'fill_blank', tier: 2, grammar: 'zu_infinitiv',
      prompt: 'Điền chỗ trống: "Tôi cố gắng dậy sớm."',
      code: 'Ich versuche, früh ___.', options: [{ id: 'a', text: 'aufzustehen' }, { id: 'b', text: 'aufstehen' }, { id: 'c', text: 'zu aufstehen' }] }),
    priv: { gender_marks: [], answer: 'a', group: 'zu_infinitive', solution: 'Ich versuche, früh aufzustehen.',
      explain: 'aufstehen là động từ tách: zu chèn giữa auf và stehen thành aufzustehen.',
      hints: ['Sau versuchen cần zu.', 'Động từ tách chèn zu vào giữa.', 'aufzustehen.'] } },
  { grammarOnly: true,
    pub: dePub({ id: 'de_neg_parsons__001', template_id: 'de_neg_parsons', topic: 'functions', type: 'parsons', tier: 1, grammar: 'negation',
      prompt: 'Sắp xếp các từ thành câu đúng: "Tôi không có thời gian."',
      lines: [{ id: 'l1', text: 'habe' }, { id: 'l2', text: 'keine Zeit' }, { id: 'l3', text: 'ich' }] }),
    priv: { gender_marks: [{ word: 'Zeit', gender: 'f' }], accept: ['ich habe keine zeit'], group: 'negation',
      message: 'Danh từ không có mạo từ thì phủ định bằng kein: keine Zeit. Nicht không đứng trước danh từ.',
      solution: 'Ich habe keine Zeit.', explain: 'Danh từ không có mạo từ (Zeit) được phủ định bằng kein, không dùng nicht. Động từ chia vẫn đứng thứ hai.',
      hints: ['Xem từ phủ định.', 'Kein phủ định danh từ có ein hoặc không có mạo từ.', 'Ich habe keine Zeit.'] } },
  { grammarOnly: true, pub: dePub({ id: 'de_bike_dativ__001', template_id: 'de_bike_dativ',
      topic: 'conditions', type: 'fill_blank', grammar: 'dativ', prompt: t('Chọn từ đúng để điền vào chỗ trống.'),
      code: 'Ich fahre mit ___ Fahrrad.', options: [{ id: 'a', text: 'dem' }, { id: 'b', text: 'der' }, { id: 'c', text: 'den' }] }),
    priv: { answer: 'a', group: 'wrong_case', solution: 'Ich fahre mit dem Fahrrad.',
      explain: t('Mit đi với Dativ.'), hints: ['Mit + Dativ.'] } },
];
const GENERAL_BANK = DE_BANK.filter((b) => !b.grammarOnly);
const DE_ALL = DE_BANK; // nextPuzzleBase shadows the two banks with the listen_disabled view
const GENERAL_ALL = GENERAL_BANK;
const CLASSIC = GENERAL_BANK.filter((b) => ['fill_blank', 'predict_output', 'parsons', 'find_bug'].includes(b.pub.type)); // custom sets and the review demo keep the original four types
const deVoice = (transcript) => ({ ticket: 'mock-ticket', expires: Math.floor(Date.now() / 1000) + 14400, transcript, lang: 'de' });
// custom-set puzzles are served as c-<set>-<n>; n picks the bank entry they were copied from
const byId = (id) => {
  const m = /^c-[a-z0-9]+-(?:s\d+-)?(\d+)$/.exec(String(id));
  return m ? DE_BANK[Number(m[1]) - 1] : DE_BANK.find((b) => b.pub.id === id);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
let firstCall = true;

// ---- grammar points (GET /api/grammar-points): the real catalogue; counts are made up, weil_dass has no puzzles yet ----
const GRAMMAR = [
  ['genus', 'variables', 'Giống danh từ', 'Noun gender', 24], ['plural', 'variables', 'Số nhiều', 'Plural', 18], ['possessiv', 'variables', 'Từ sở hữu', 'Possessives', 12],
  ['adjektivendungen', 'variables', 'Đuôi tính từ', 'Adjective endings', 0], ['komparation', 'variables', 'So sánh hơn và nhất', 'Comparatives and superlatives', 0],
  ['akkusativ', 'conditions', 'Đối cách', 'Accusative', 30], ['dativ', 'conditions', 'Tặng cách', 'Dative', 26], ['wechselpraepositionen', 'conditions', 'Giới từ hai cách', 'Two-way prepositions', 16],
  ['pronomen', 'conditions', 'Đại từ nhân xưng theo cách', 'Personal pronouns by case', 10], ['genitiv', 'conditions', 'Sở hữu cách (Genitiv)', 'Genitive', 12], ['konjugation', 'loops', 'Chia động từ', 'Conjugation', 28], ['trennbare_verben', 'loops', 'Động từ tách', 'Separable verbs', 14],
  ['modalverben', 'loops', 'Động từ khuyết thiếu', 'Modal verbs', 15], ['perfekt', 'loops', 'Thì Perfekt', 'Perfect tense', 20], ['verb_praeposition', 'loops', 'Động từ và giới từ', 'Verb prepositions', 9],
  ['v2', 'functions', 'Động từ vị trí thứ hai', 'Verb second', 22], ['weil_dass', 'functions', 'Mệnh đề weil và dass', 'Weil and dass clauses', 0],
  ['nebensaetze', 'functions', 'Mệnh đề phụ: wenn, ob, als, obwohl, damit, bevor', 'Subordinate clauses', 14], ['relativsaetze', 'functions', 'Mệnh đề quan hệ', 'Relative clauses', 12],
  ['zu_infinitiv', 'functions', 'Động từ nguyên mẫu với zu: um … zu', 'zu-infinitives', 12], ['konjunktionen', 'functions', 'Nối câu: und, aber, oder, denn, sondern', 'Joining clauses', 10], ['fragen', 'functions', 'Câu hỏi', 'Questions', 15],
  ['imperativ', 'loops', 'Câu mệnh lệnh', 'Imperative', 7], ['praeteritum', 'loops', 'Quá khứ: war, hatte, musste, es gab', 'Past: war, hatte, modals, es gab', 7],
  ['hoeflichkeit', 'loops', 'Nói lịch sự: hätte gern, würde, könnte', 'Polite forms', 9],
  ['negation', 'functions', 'Phủ định: nicht và kein', 'Negation', 25],
];

export async function grammarPoints() {
  await sleep(120);
  if (new URLSearchParams(location.search).get('grammarerr') === '1') throw new Error('Mock failure');
  return GRAMMAR.map(([key, topic, vi, en, count]) => ({ key, topic, vi, en, count }));
}

// ---- listening: `speech_audio` is a same-origin WAV in the real API; here a generated blob (a short two-tone clip). ?audio=none: no clip; ?audio=fail: a URL that 404s ----
let clipUrl = null;
function mockClip() {
  const mode = new URLSearchParams(location.search).get('audio');
  if (mode === 'none') return null;
  if (mode === 'fail') return '/api/listen/mock-missing.wav';
  if (clipUrl) return clipUrl;
  const rate = 8000;
  const n = rate * 1.6;
  const buf = new ArrayBuffer(44 + n * 2);
  const v = new DataView(buf);
  const str = (o, t) => { for (let i = 0; i < t.length; i++) v.setUint8(o + i, t.charCodeAt(i)); };
  str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    const f = t < 0.8 ? 220 : 330;
    v.setInt16(44 + i * 2, Math.round(Math.sin(2 * Math.PI * f * t) * 0.15 * 32767 * Math.min(1, (1.6 - t) * 4)), true);
  }
  clipUrl = URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
  return clipUrl;
}

function publicCopy(entry, level) {
  const p = JSON.parse(JSON.stringify(entry.pub));
  if (p.options && level === 'easy') p.options = p.options.slice(0, 3);
  for (const k of ['prompt', 'instruction', 'bubble_translation']) if (p[k] && typeof p[k] === 'object') p[k] = p[k][lang()] || p[k].vi; // text the server localizes by X-Lang
  return p;
}

export async function nextPuzzle(req) {
  const repair = pvpRepairFilter(req);
  let puzzle;
  if (repair) {
    try { puzzle = await nextPuzzleBase({ ...req, ...repair }); }
    catch (e) { if (e.status !== 404) throw e; }
  }
  puzzle ??= await nextPuzzleBase(req);
  // like the server: `speech` only when asked for (listen), only for sentence ordering, never in a ranked run, match or classroom
  if (req.listen && puzzle.type === 'parsons' && !req.match_id && !req.run_id && !req.room) {
    puzzle.speech = byId(puzzle.id)?.priv.solution;
    const audio = mockClip();
    if (audio) puzzle.speech_audio = audio;
  }
  if (puzzle.type === 'listen') { // the real server sends only the ticket: no sentence, no gloss
    const audio = mockClip();
    if (audio) puzzle.speech_audio = audio; // ?audio=none: no clip -> the panel swaps the puzzle on its own
  }
  if (req.grammar) puzzle.grammar = req.grammar; // a puzzle served for a grammar point carries that point
  if (req.match_id) pvpServed(req, puzzle);
  return puzzle;
}

async function nextPuzzleBase(req) {
  await sleep(150);
  const ex = new Set(req.exclude_ids || []);
  const off = (b) => !(req.listen_disabled && b.pub.type === 'listen'); // "I can't listen now": no Listen puzzles for the session
  const DE_BANK = DE_ALL.filter(off);
  const GENERAL_BANK = GENERAL_ALL.filter(off);
  let pool;

  const demo = new URLSearchParams(location.search).get('demo') || '';
  if (firstCall && demo.startsWith('puzzle-')) {
    const type = demo.slice(7).replace(/-/g, '_');
    const c = GENERAL_BANK.filter((b) => b.pub.type === type);
    firstCall = false;
    if (c.length) return publicCopy(pick(c), req.level);
  }
  firstCall = false;

  if (req.grammar) {
    const matching = DE_BANK.filter((b) => b.pub.grammar === req.grammar && b.pub.id !== req.different_from);
    pool = matching.filter((b) => !ex.has(b.pub.id));
    if (req.different_from) {
      if (!matching.length) throw mockFail(404, 'No other puzzle matches this grammar point.');
      return publicCopy(pick(pool.length ? pool : matching), req.level);
    }
    if (!pool.length) pool = GENERAL_BANK.filter((b) => !ex.has(b.pub.id));
    if (!pool.length) pool = GENERAL_BANK;
    return publicCopy(pick(pool), req.level);
  }

  // tiny German bank: match the topic when there is one, otherwise (or when the topic has none) serve any German puzzle
  if (req.template_id) pool = DE_BANK.filter((b) => b.pub.template_id === req.template_id && !ex.has(b.pub.id));
  if (!pool?.length) pool = GENERAL_BANK.filter((b) => (req.kind === 'debug' ? b.pub.type === 'find_bug' : b.pub.topic === req.topic) && !ex.has(b.pub.id));
  if (!pool.length) pool = GENERAL_BANK.filter((b) => !ex.has(b.pub.id));
  if (!pool.length) pool = GENERAL_BANK;
  if (!pool.length) throw new Error('Không có câu đố phù hợp');
  return publicCopy(pick(pool), req.level);
}

function checkDe(entry, body) {
  const { pub, priv } = entry;
  if (pub.type === 'parsons' || pub.type === 'transform' || pub.type === 'reply' || pub.type === 'listen') {
    const text = (body.order || []).map((g) => pub.lines.find((l) => l.id === g.line_id)?.text ?? '').join(' ').toLowerCase().replace(/\s+/g, ' ').trim();
    if (priv.unchanged && text === priv.unchanged) return { ok: false, group: 'unchanged_transform', message: 'Bạn chưa thay đổi câu. Hãy làm theo yêu cầu ở trên.' };
    return priv.accept.includes(text) ? { ok: true } : { ok: false, group: priv.group, message: priv.message || 'Thứ tự các từ chưa đúng. Động từ chia phải đứng ở vị trí thứ hai.' };
  }
  if (body.option_id === priv.answer) return { ok: true };
  if (pub.type === 'find_bug') {
    const picked = pub.options.find((o) => o.id === body.option_id);
    return picked && picked.line_id !== priv.lineId
      ? { ok: false, group: 'wrong_line', message: 'Cách sửa này nằm ở từ không sai.' }
      : { ok: false, group: 'wrong_fix', message: 'Đúng từ sai, nhưng cách sửa chưa đúng.' };
  }
  return { ok: false, group: priv.group || 'wrong_meaning', message: 'Câu trả lời chưa đúng.' };
}

export async function submitAnswer(id, body) {
  if (body.run_id) noteAnswer(body.run_id, body);
  const result = await submitAnswerBase(id, body);
  if (body.match_id) pvpAnswered(id, body, result);
  return result;
}

// Stepped feedback (docs/api-contract.md): `mistake_counts` holds the counts from before this attempt. 1 -> the authored hint, 2 -> the rule line plus the card,
// 3 -> the answer is on offer. A run, race or match never gets the answer step or a reveal.
const scoredBody = (body) => !!(body.run_id || body.run_token || body.match_id || body.match_token);
function stepped(entry, r, body) {
  const count = Math.min(((body.mistake_counts || {})[r.group] || 0) + 1, 3);
  const scored = scoredBody(body);
  return { count, stage: count === 1 ? 'hint' : count === 2 || scored ? 'rule' : 'offer_answer', text: count === 1 ? entry.priv.hints[0] : r.message,
    grammar: count >= 2 ? entry.pub.grammar || null : null, show_answer: count >= 3 && !scored };
}

async function submitAnswerBase(id, body) {
  await sleep(200);
  const entry = byId(id);
  if (!entry) throw new Error('Không tìm thấy câu đố');
  const r = checkDe(entry, body);
  const reveal = !!body.reveal && !scoredBody(body);
  const listen = entry.pub.type === 'listen'
    ? { listened_text: entry.priv.solution, gloss: entry.priv.gloss[lang()] || entry.priv.gloss.vi, speech_audio: mockClip() } // after any answer, like the real server
    : {};
  const voice = entry.pub.lang === 'de' ? deVoice(entry.priv.solution) : null; // fake ticket: playback fails in the mock, the error text is expected
  if (r.ok) {
    return { correct: true, error_group: null, feedback: null, message: 'Chính xác!', actual_output: null, solution_code: null, explanation: null,
      gender_marks: entry.priv.gender_marks, ...listen,
      ...(voice ? { sentence_voice: voice } : {}) };
  }
  return {
    ...(reveal ? { gender_marks: entry.priv.gender_marks } : {}),
    ...(voice && reveal ? { sentence_voice: voice } : {}),
    ...listen,
    correct: false,
    error_group: r.group,
    feedback: stepped(entry, r, body),
    grammar: entry.pub.grammar || null, // the real server sends the card of the mistake group; the mock uses the puzzle's own point
    ...(entry.pub.grammar === 'dativ' ? { review_focus: { grammar: 'dativ', prep: 'mit' } } : {}),

    message: r.message,
    actual_output: null,
    solution_code: reveal ? entry.priv.solution : null,
    explanation: reveal ? entry.priv.explain : null,
  };
}

/** POST /api/puzzle/{id}/cant-listen: another puzzle of the same topic, never a Listen one. */
export async function cantListen(id, body) {
  await sleep(150);
  const entry = byId(id);
  if (!entry || entry.pub.type !== 'listen') throw mockFail(422, 'Chỉ đổi được câu đố nghe chưa chấm điểm.');
  const puzzle = await nextPuzzle({ ...body, topic: entry.pub.topic, tier: entry.pub.tier, kind: 'rescue', template_id: null, listen_disabled: true, exclude_ids: [...(body.exclude_ids || []), id] });
  return { puzzle, listen_disabled: true, no_penalty: true };
}

/** GET /api/grammar/{key}/audio/{index}: the mock has no voice, so the caller falls back to the browser's. */
export async function grammarExampleAudio() {
  await sleep(60);
  throw mockFail(503, 'Listening audio unavailable');
}

export async function coachChoice(id, body, level) {
  const result = await submitAnswerBase(id, body);
  const puzzle = byId(id)?.pub;
  const follow = (result.correct || body.reveal) && GENERAL_BANK.find(({ pub }) =>
    pub.id !== id && pub.topic === puzzle.topic && pub.type === 'predict_output');
  return { text: result.explanation || result.message, source: 'canned',
    ...(follow ? { follow_up: publicCopy(follow, level) } : {}) };
}

export async function getHint(id, level, match = null) {
  await sleep(100);
  const entry = byId(id);
  if (!entry) throw new Error('Không tìm thấy câu đố');
  if (match) pvpHinted(match, Number(level));
  return { level: Number(level), text: entry.priv.hints[Number(level) - 1], source: 'canned' };
}

/** ?reviews=demo: puzzles the demo review items are made from (5 items from the 4-puzzle bank). */
export const demoReviewPuzzles = () => [...CLASSIC.map((b) => b.pub), { ...DE_BANK[0].pub, id: 'de_acc_fill__002' }];

export async function rematch(id, level) {
  const entry = byId(id);
  if (!entry) throw new Error('Không tìm thấy câu đố');
  const { topic, tier } = entry.pub;
  const puzzle = await nextPuzzle({ topic, tier, level, exclude_ids: [id] });
  return { puzzle, text: 'Thử áp dụng lại quy tắc vừa gặp vào câu đố mới này.', source: 'canned' };
}

export async function debrief(body) {
  await sleep(300);
  const counts = {};
  for (const w of body.wrong || []) {
    const topic = byId(w.puzzle_id)?.pub.topic;
    if (topic) counts[topic] = (counts[topic] || 0) + 1;
  }
  const top = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
  const strengths = (body.right || []).filter((a) => {
    const entry = byId(a.puzzle_id);
    return entry && checkDe(entry, a).ok;
  });
  const focus = top ? top[0] : byId(strengths.at(-1)?.puzzle_id)?.pub.topic ?? null;
  return {
    text: lang() === 'en'
      ? `${strengths.length} correct, ${(body.wrong || []).length} incorrect. Try one targeted practice round next.`
      : `Bạn đúng ${strengths.length} câu, sai ${(body.wrong || []).length} câu. Hãy thử thêm một lượt luyện tập theo chủ đề.`,
    source: 'canned',
    focus_topic: focus,
  };
}

const mockFail = (status, detail) => Object.assign(new Error(detail), { status });

// ---- Chat with Misaki: canned keyword rules (docs/misaki.md; Vietnamese; i18n-en.js translates) ----------------------
const MK_TOPICS = ['variables', 'conditions', 'loops', 'functions'];
const MK_TOPIC_RX = {
  variables: /\b(akkusativ|nominativ|mao tu|artikel|der die das|den dem)\b/,
  conditions: /\b(dativ|wechsel\w*|im ins|im|ins|gioi tu|mit)\b/,
  loops: /\b(chia dong tu|dong tu|verb\w*|conjugat\w*|ich kaufe)\b/,
  functions: /\b(trat tu|vi tri|word order|satz)\b/,
};
const MK_EXPLAIN = {
  variables: 'Akkusativ là cách 4, dùng cho tân ngữ trực tiếp: mạo từ giống đực đổi der thành den (Ich suche den Hund). Dativ là cách 3, dùng cho tân ngữ gián tiếp và sau mit, nach, bei, von, zu: der thành dem (mit dem Bus). Mình mở luyện tập mạo từ cho bạn nhé.',
  conditions: 'Giới từ hai chiều (in, an, auf…) dùng Akkusativ khi có chuyển động tới một nơi (Ich gehe ins Kino), dùng Dativ khi chỉ vị trí (Ich bin im Kino). Im là in dem, ins là in das. Mình mở luyện tập cách và giới từ nhé.',
  loops: 'Động từ chia theo chủ ngữ: ich kaufe, du kaufst, er kauft. Chủ ngữ ich thì động từ kết thúc bằng -e. Mình mở luyện tập chia động từ cho bạn nhé.',
  functions: 'Trong câu kể tiếng Đức, động từ chia luôn đứng ở vị trí thứ hai: Ich kaufe heute einen Apfel, Heute kaufe ich einen Apfel. Mình mở luyện tập trật tự câu nhé.',
};
const MK_MISTAKES = /\b(on lai loi|loi sai cua minh|lam lai loi|my mistakes|practi[sc]e my|review my|retry my)\b/;
const MK_DRILL = /\b(article drill|artikel drill|der die das drill|luyen der|luyen mao tu|gioi tinh|giong danh tu|gender|drill)\b/;
const MK_MAKE = /\b(make me a puzzle|write me a puzzle|a puzzle (about|on|for)|viet cau do|tao cau do|cau do rieng)\b/;
const MK_SUGGEST = /\b(goi y|nen choi|choi gi|suggest|play next|what should i play)\b/;
const MK_PRACTICE = /\b(luyen tap|luyen|practice|practise|drill|choi)\b/;
const MK_BORED = /\b(chan|buon chan|nham chan|bored|boring)\b/;
const MK_STUCK = /\b(kho|sai hoai|sai mai|khong hieu|khong lam duoc|bi ket|stuck|hard|difficult|confus\w*|keep (failing|getting)|dont (get|understand)|cant (do|solve|get))\b/;
const MK_CRISIS = /\b(tu sat|muon chet|chet di|khong muon song|tu lam dau|tu hai ban than|suicid\w*|kill myself|want to die|self harm\w*|hurt myself|bi danh dap|bi bao hanh)\b/;
const fold = (t) => String(t).toLowerCase().replace(/đ/g, 'd').replace(/['’]/g, '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();

export async function misakiChat(body) {
  await sleep(650);
  const last = [...(body?.messages || [])].reverse().find((m) => m.role === 'user');
  if (!last) throw mockFail(422, 'Thiếu tin nhắn của bạn.');
  const f = fold(last.text);
  const level = LEVELS.includes(body?.context?.level) ? body.context.level : 'standard';
  if (MK_CRISIS.test(f)) {
    return {
      text: 'Mình rất vui vì bạn đã nói với mình. Chuyện này quan trọng lắm, nhưng mình chỉ là một nhân vật trong trò chơi nên không giúp bạn đủ được. Bạn hãy nói ngay với một người lớn bạn tin tưởng hoặc thầy cô nhé. Bạn cũng có thể gọi Tổng đài quốc gia bảo vệ trẻ em 111 (miễn phí, 24/7).',
      source: 'safety', mood: 'worried', action: null,
    };
  }
  if (body.context?.activity) {
    const activity = body.context.activity;
    const catalog = await misakiActivities();
    const scenario = catalog.roleplays.find((item) => item.id === activity.scenario);
    const card = catalog.cards.find((item) => item.key === activity.grammar);
    const step = scenario?.steps[activity.step || 0];
    return { text: step ? `${step.cue} ${step.example}` : card?.rule || 'Was machst du heute?',
      mood: 'thinking', action: null, source: 'canned' };
  }
  const rowReview = body.context?.rows_review;
  if (rowReview && body.context?.puzzle_request === 'review') {
    const checked = await rowsRun(rowReview.level_id, { rows: rowReview.rows });
    const choice = checked.sentences?.[checked.row ?? 0]?.sentence;
    return { text: [choice && `\`${choice}\``, t(checked.message)].filter(Boolean).join(' '), source: 'canned',
      mood: checked.passed ? 'happy' : 'thinking', action: null };
  }
  const review = body.context?.puzzle_review;
  if (review && body.context?.puzzle_request === 'review') {
    const checked = review.attempts.flatMap((attempt) => {
      const entry = byId(attempt.puzzle_id);
      return entry ? [{ ...checkDe(entry, attempt), entry }] : [];
    });
    if (checked.length) {
      const right = checked.filter((r) => r.ok).length;
      const wrong = checked.length - right;
      const detail = checked.filter((r) => !r.ok).at(-1);
      const summary = lang() === 'en' ? `Recent attempts: ${right} correct, ${wrong} incorrect.`
        : `Các lượt gần đây: ${right} đúng, ${wrong} sai.`;
      const target = detail && DE_BANK.find((b) => b !== detail.entry && b.pub.grammar === detail.entry.pub.grammar
        && b.priv.solution !== detail.entry.priv.solution && ['fill_blank', 'parsons', 'predict_output', 'find_bug'].includes(b.pub.type));
      return { text: `${summary} ${t(detail?.message || 'Chính xác!')}`, source: 'canned', mood: wrong ? 'thinking' : 'happy',
        action: target ? { type: 'retry_puzzle', puzzle: publicCopy(target, level),
          ...(target.pub.grammar === 'dativ' ? { focus: { grammar: 'dativ', prep: 'mit' } } : {}) } : null };
    }
  }
  if (MK_MISTAKES.test(f) && body.context?.recent_mistakes) {
    return { text: 'Mình thấy bạn vừa sai vài câu. Mình viết một bộ câu đố mới từ chính những lỗi đó nhé. Bấm nút bên dưới để mình bắt đầu.', source: 'canned', mood: 'happy',
      action: { type: 'make_puzzle', topic: 'variables', idea: '', from_mistakes: true } };
  }
  if (/\b(weil|dass)\b/.test(f)) {
    return { text: 'Sau weil và dass, động từ chia đứng ở cuối mệnh đề. Mình mở thẻ ngữ pháp cho bạn xem nhé.', source: 'canned', mood: 'happy',
      action: { type: 'open_grammar_card', key: 'weil_dass' } };
  }
  if (MK_DRILL.test(f)) {
    return { text: 'Nhớ giống của danh từ là bước đầu tiên. Thử một lượt 60 giây: chọn der, die hoặc das cho từng danh từ nhé.', source: 'canned', mood: 'excited',
      action: { type: 'article_drill' } };
  }
  if (MK_MAKE.test(f)) {
    const topic = MK_TOPICS.find((t) => MK_TOPIC_RX[t].test(f)) || 'variables';
    return { text: 'Được chứ! Mình viết cho bạn một câu đố riêng nhé. Bấm nút bên dưới để mình bắt đầu.', source: 'canned', mood: 'excited',
      action: { type: 'make_puzzle', topic, idea: String(last.text).slice(0, 200) } };
  }
  const bored = MK_BORED.test(f);
  const stuck = MK_STUCK.test(f);
  let topic = MK_TOPICS.find((t) => MK_TOPIC_RX[t].test(f));
  if (topic) {
    return { text: MK_EXPLAIN[topic], source: 'canned', mood: 'happy',
      action: { type: 'rescue', mode: 'practice', level, focus_topic: topic } };
  }
  if (MK_SUGGEST.test(f)) {
    return { text: 'Bạn thử Wort Rescue nhé: mỗi câu đố là một câu tiếng Đức cần sửa hoặc ghép lại, rồi bạn có thể bấm Nghe để nghe câu đúng.', source: 'canned', mood: 'happy',
      action: { type: 'rescue', mode: 'rescue', level, focus_topic: null } };
  }
  if (bored) {
    return { text: 'Chán rồi à? Vậy mình đấu một ván tập với mình cho vui nhé, thua cũng không sao đâu.', source: 'canned', mood: 'excited',
      action: { type: 'pvp_training', misaki: 1 } };
  }
  if (stuck) {
    return { text: 'Ai học tiếng Đức cũng có lúc bị kẹt, không sao đâu. Mình mở khay luyện tập các lỗi bạn hay sai để ôn lại từng chút nhé.', source: 'canned', mood: 'worried',
      action: { type: 'practice_tray' } };
  }
  return { text: 'Mình giúp được vài việc: giải thích mạo từ, Akkusativ và Dativ, giới từ, chia động từ hay trật tự câu tiếng Đức, hoặc gợi ý bài tập khi bạn thấy chán hay bị kẹt. Bạn đang vướng chỗ nào?',
    source: 'canned', mood: 'happy', action: null };
}

export async function misakiReviewPuzzle({ focus, puzzle_id, exclude_ids = [], level }) {
  const excluded = new Set([byId(puzzle_id)?.pub.id, ...exclude_ids]);
  const row = DE_BANK.find((b) => b.pub.grammar === focus.grammar && !excluded.has(b.pub.id)
    && ['fill_blank', 'parsons', 'predict_output', 'find_bug'].includes(b.pub.type));
  if (!row) throw mockFail(404, t('Chưa có câu mới cho quy tắc này.'));
  const label = focus.grammar === 'dativ' ? t('Tặng cách sau mit') : focus.grammar;
  return { puzzle: publicCopy(row, level), label };
}

// ---- custom puzzle sets (?mock=1): the canned bank puzzles repeated for each of up to 5 sentences ----
const MOCK_TOPICS = ['variables', 'functions', 'loops', 'conditions'];
/** 1-5 sentences: one per line, or split after ". " on a single line (same rule as the backend). */
function splitSentences(text) {
  return String(text).split(/\n+|(?<=[.!?])\s+/).map((x) => x.trim()).filter(Boolean);
}

function mockSet(id, sentences, level) {
  const puzzles = sentences.flatMap((_, s) => CLASSIC.map((b, i) => ({ ...publicCopy(b, level), id: `c-${id}-s${s + 1}-${i + 1}`, sentence: s + 1, topic: MOCK_TOPICS[(s + i) % 4] })));
  return { id, topic: 'variables', sentences, text: sentences.join('\n'), puzzles, rows_level: `c-${id}~${sentences.length}`, skipped: [] };
}

export async function createCustomSet(body) {
  await sleep(500);
  const text = String(body?.text ?? '').trim();
  if (!text) throw mockFail(422, 'Câu đang trống. Hãy nhập một câu tiếng Đức ngắn.');
  if (text.length > 600) throw mockFail(422, 'Văn bản quá dài (tối đa 600 ký tự).');
  const sentences = splitSentences(text);
  if (sentences.length > 5) throw mockFail(422, 'Chỉ nhận tối đa 5 câu.');
  const bad = sentences.findIndex((x) => /xyz/i.test(x));
  if (bad >= 0) throw mockFail(422, `Câu ${bad + 1}: Câu này có từ chưa có trong trò chơi: "xyz". Hãy thử một câu khác.`);
  return mockSet('mock0001', sentences, body.level);
}

export async function getCustomSet(id, level) {
  await sleep(250);
  if (id !== 'mock0001' && id !== 'demo') throw mockFail(404, 'Không tìm thấy bộ câu đố.');
  return { ...mockSet(id, ['Ich warte auf den Bus.', 'Das Buch liegt im Regal.'], level), sentences: null, text: null };
}

// "Misaki writes you a puzzle": a canned German sentence per topic, built by the same generator as POST /api/custom/sets.
const MK_SENTENCES = {
  variables: 'Ich suche den Hund.',
  conditions: 'Ich fahre mit dem Bus zur Arbeit.',
  loops: 'Ich kaufe einen Apfel.',
  functions: 'Heute kaufe ich einen Apfel.',
};

export async function misakiActivities() {
  const cards = await grammarCards();
  const roleplays = [
    { id: 'bakery', title: t('Ở tiệm bánh'), steps: [
      { goal: t('Chào và gọi một món bánh.'), cue: 'Guten Tag! Was möchten Sie?', example: 'Ich möchte ein Brot, bitte.' },
      { goal: t('Hỏi giá món bánh.'), cue: 'Haben Sie noch eine Frage?', example: 'Wie viel kostet das Brot?' },
      { goal: t('Cảm ơn và chào tạm biệt.'), cue: 'Das kostet zwei Euro.', example: 'Danke! Auf Wiedersehen!' },
    ] },
    { id: 'tickets', title: t('Mua vé tàu'), steps: [
      { goal: t('Xin mua một vé đi Berlin.'), cue: 'Wohin möchten Sie fahren?', example: 'Eine Fahrkarte nach Berlin, bitte.' },
      { goal: t('Hỏi giờ tàu chạy.'), cue: 'Was möchten Sie wissen?', example: 'Wann fährt der Zug ab?' },
      { goal: t('Cảm ơn và chào tạm biệt.'), cue: 'Der Zug fährt um neun Uhr ab.', example: 'Vielen Dank!' },
    ] },
    { id: 'directions', title: t('Hỏi đường'), steps: [
      { goal: t('Lịch sự hỏi nhà ga ở đâu.'), cue: 'Kann ich Ihnen helfen?', example: 'Wo ist der Bahnhof?' },
      { goal: t('Hỏi có thể đi bộ đến đó không.'), cue: 'Der Bahnhof ist in der Nähe.', example: 'Kann ich zu Fuß dorthin gehen?' },
      { goal: t('Cảm ơn người chỉ đường.'), cue: 'Gehen Sie geradeaus.', example: 'Vielen Dank für Ihre Hilfe!' },
    ] },
    { id: 'doctor', title: t('Đi khám bác sĩ (A2)'), steps: [
      { goal: t('Nói bạn bị đau gì và từ bao giờ.'), cue: 'Guten Tag! Was fehlt Ihnen denn?', example: 'Ich habe seit zwei Tagen Kopfschmerzen.' },
      { goal: t('Trả lời câu hỏi và hỏi cần làm gì.'), cue: 'Haben Sie auch Fieber?', example: 'Nein, kein Fieber. Muss ich Medikamente nehmen?' },
      { goal: t('Xin giấy nghỉ ốm hoặc cảm ơn hẹn tái khám.'), cue: 'Ruhen Sie sich gut aus.', example: 'Kann ich bitte eine Krankschreibung bekommen? Vielen Dank!' },
    ] },
    { id: 'restaurant', title: t('Đặt bàn & gọi món (A2)'), steps: [
      { goal: t('Hỏi còn bàn cho hai người không.'), cue: 'Guten Abend! Haben Sie reserviert?', example: 'Nein, haben Sie noch einen Tisch für zwei Personen?' },
      { goal: t('Gọi món chính và đồ uống.'), cue: 'Was möchten Sie essen und trinken?', example: 'Ich hätte gern die Suppe und ein stilles Wasser, bitte.' },
      { goal: t('Gọi thanh toán bằng thẻ hoặc tiền mặt.'), cue: 'Hat es Ihnen geschmeckt?', example: 'Ja, sehr lecker! Können wir bitte mit Karte zahlen?' },
    ] },
    { id: 'apartment', title: t('Xem phòng trọ (A2)'), steps: [
      { goal: t('Chào chủ nhà và hỏi về tiền thuê phòng.'), cue: 'Hallo! Gefällt Ihnen das Zimmer?', example: 'Ja, das Zimmer ist sehr hell. Wie hoch ist die Miete?' },
      { goal: t('Hỏi xem tiền thuê đã gồm chi phí phụ chưa.'), cue: 'Die Miete ist vierhundert Euro.', example: 'Sind die Nebenkosten schon inklusive?' },
      { goal: t('Nói bạn rất thích và hỏi khi nào có thể dọn vào.'), cue: 'Ja, Heizung und Wasser sind dabei.', example: 'Super! Ab wann kann ich einziehen?' },
    ] },
  ];
  return { roleplays, speaking_available: false, lesson_steps: ['review', 'explain', 'challenge'], limits: { custom_scenario: 120 },
    cards: cards.map((card) => ({ key: card.key,
    topic: ['akkusativ', 'dativ', 'wechselpraepositionen'].includes(card.key) ? 'conditions' : 'functions',
    title: card.title[lang()], rule: card.rule[lang()], example: card.examples[0].de,
    question: t('Giải thích quy tắc này bằng lời của bạn.') + ' ' + card.examples[0].de })) };
}

export async function misakiPuzzle(body) {
  await sleep(900);
  const idea = String(body?.idea ?? '');
  if (/fail|loi/i.test(idea)) throw mockFail(500, 'Mock failure');
  if (/fast|nhanh/i.test(idea)) throw mockFail(429, 'Bạn tạo câu đố hơi nhanh.');
  const topic = MK_TOPICS.includes(body?.topic) ? body.topic : 'variables';
  if (Array.isArray(body?.from_puzzles)) { // built from the learner's mistakes: the sentences of those bank puzzles
    if (body.from_puzzles.length < 1 || body.from_puzzles.length > 5 || body.from_puzzles.some((id) => String(id).startsWith('c-'))) throw mockFail(422, 'Danh sách câu đố không hợp lệ.');
    const sentences = [...new Set(body.from_puzzles.map((id) => byId(id)?.priv.solution).filter(Boolean))];
    if (sentences.length) {
      const made = mockSet('mockmist', sentences, body?.level);
      made.topic = topic;
      return { set: made, source: 'canned', note: lang() === 'en' ? 'I built this set from the puzzles you missed. Give it a try!' : 'Mình lấy những câu bạn vừa sai để làm bộ này. Vào giải thử nhé!' };
    }
  }
  const set = mockSet('mockmk' + topic.slice(0, 3), [MK_SENTENCES[topic]], body?.level);
  set.topic = topic;
  const note = lang() === 'en' ? 'Here’s your puzzle. Give it a try!' : 'Câu đố của bạn đây. Vào giải thử nhé!';
  return { set, source: 'canned', note }; // no voice in the mock: its fake ticket cannot be played
}

// ---- Article drill (?mock=1): a small noun list, a random sample per call (public shape of GET /api/drill/articles) ----
const DRILL_NOUNS = [
  ['Hund', 'm', 'Hunde', 'con chó', 'dog'], ['Tisch', 'm', 'Tische', 'cái bàn', 'table'], ['Apfel', 'm', 'Äpfel', 'quả táo', 'apple'],
  ['Bus', 'm', 'Busse', 'xe buýt', 'bus'], ['Mann', 'm', 'Männer', 'người đàn ông', 'man'], ['Käse', 'm', null, 'pho mát', 'cheese'],
  ['Frau', 'f', 'Frauen', 'người phụ nữ', 'woman'], ['Lampe', 'f', 'Lampen', 'cái đèn', 'lamp'], ['Katze', 'f', 'Katzen', 'con mèo', 'cat'],
  ['Schule', 'f', 'Schulen', 'trường học', 'school'], ['Milch', 'f', null, 'sữa', 'milk'], ['Stadt', 'f', 'Städte', 'thành phố', 'city'],
  ['Buch', 'n', 'Bücher', 'quyển sách', 'book'], ['Kind', 'n', 'Kinder', 'đứa trẻ', 'child'], ['Haus', 'n', 'Häuser', 'ngôi nhà', 'house'],
  ['Fenster', 'n', 'Fenster', 'cửa sổ', 'window'], ['Wasser', 'n', null, 'nước', 'water'], ['Auto', 'n', 'Autos', 'xe hơi', 'car'],
  ['Geburtstagsgeschenk', 'n', 'Geburtstagsgeschenke', 'quà sinh nhật', 'birthday present'],
  ['Krankenversicherung', 'f', 'Krankenversicherungen', 'bảo hiểm y tế', 'health insurance'],
  ['Bahnhof', 'm', 'Bahnhöfe', 'nhà ga', 'train station'], ['Zeitung', 'f', 'Zeitungen', 'tờ báo', 'newspaper'], ['Mädchen', 'n', 'Mädchen', 'cô bé', 'girl'],
  ['Garten', 'm', 'Gärten', 'khu vườn', 'garden'], ['Blume', 'f', 'Blumen', 'bông hoa', 'flower'], ['Brot', 'n', 'Brote', 'bánh mì', 'bread'],
];

export async function articleDrill(level, n = 20) {
  await sleep(250);
  if (new URLSearchParams(location.search).get('drillerr') === '1') throw mockFail(500, 'Mock failure');
  const all = DRILL_NOUNS.map(([lemma, gender, plural, vi, en]) => ({ lemma, gender, plural, vi, en }));
  for (let i = all.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [all[i], all[j]] = [all[j], all[i]]; }
  return { nouns: all.slice(0, Math.min(n, all.length)) };
}

// Satz Rows mock lives in mock-rows.js
import { grammarCards } from './mock-grammar.js';
export { grammarCards };
export { rowsLevels, rowsLevel, rowsRun, rowsHint, rowsPractice } from './mock-rows.js';
export { createRoom, getRoom, joinRoom, roomSummary, roomExport, closeRoom, deleteRoom, kickPlayer,
  tournamentCreate, tournamentTeams, tournamentTeam, tournamentFinal, tournamentRound, tournamentEndRound, tournamentVoid, tournamentDone, tournamentWatch, tournamentPlay } from './mock-rooms.js';
export { syncCreate, syncGet, syncPut, syncDelete } from './mock-sync.js';
export { createRun, leaderboard, createRace, getRace, fetchNickname } from './mock-ranked.js';
import { finishRun as finishRankedRun } from './mock-ranked.js';
import { isTournamentRun, noteAnswer, tournamentFinish } from './mock-rooms.js';
/** A tournament attempt finishes through the room mock (it keeps the attempt tables); every other run is a ranked or race run. */
export const finishRun = (id, body) => (isTournamentRun(id) ? tournamentFinish(id, body) : finishRankedRun(id, body));
export { pvpPolicy, pvpQueue, pvpLeaveQueue, pvpPrivate, pvpJoinPrivate, pvpBot, pvpMisaki, MockPvpSocket } from './mock-pvp.js';
