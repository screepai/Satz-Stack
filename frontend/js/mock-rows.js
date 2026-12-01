// Satz Rows mock (MOCK ONLY): one German sentence scene, checked against its canonical solution.
// The real client never sees the solution (docs/api-contract.md).
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const S = 'syntax';

// ---- German sentence scene d1 (mock of GET /api/rows/levels/d1; content mirrors backend/content/levels/d1.yaml) ----
const SATZ_TOKENS = [
  ['Ich', 1, 'variables'], ['warte', 2, 'functions', 0, 1], ['auf', 1, 'conditions'], ['den', 1, S], ['Bus', 1, 'variables'],
  ['Er', 1, 'variables'], ['denkt', 2, 'functions', 0, 1], ['an', 1, 'conditions'], ['die', 1, S], ['Prüfung', 2, 'variables'],
  ['Wir', 1, 'variables'], ['sprechen', 3, 'functions', 0, 1], ['mit', 1, 'conditions'], ['der', 1, S], ['Lehrerin', 3, 'variables'],
  ['dem', 1, S], ['für', 1, 'conditions'], ['zu', 1, 'conditions'],
];
const SATZ_SOLUTION = [['t1', 't2', 't3', 't4', 't5'], ['t6', 't7', 't8', 't9', 't10'], ['t11', 't12', 't13', 't14', 't15']];
const SATZ = {
  id: 'd1', order: 1, kind: 'satz', title: 'Ở trạm xe buýt', concept: 'functions',
  goal: 'Ghép mỗi hàng thành một câu tiếng Đức. Động từ đã có sẵn; hãy thêm giới từ, mạo từ và danh từ.',
  sentence_goals: ['Tôi đang đợi xe buýt.', 'Anh ấy đang nghĩ về kỳ thi.', 'Chúng tôi nói chuyện với cô giáo.'],
  expected_output: null, twist_output: null, predictions: [], rows: 3, cols: 10, indent_cols: 10,
  tokens: SATZ_TOKENS.map(([text, w, topic, , verb], i) => ({ id: 't' + (i + 1), text, w, topic, ...(verb ? { pinned: { row: SATZ_SOLUTION.findIndex((r) => r.includes('t' + (i + 1))), col: 1 } } : {}) })),
};
// sentence breakdown per solution row (mock of `phrases`): the noun phrases carry gender and number
const NP = (start, end, lemma, gender) => ({ start, end, role: 'noun phrase', lemma, case: null, gender, number: 'sg', prep: null });
const SATZ_PHRASES = [
  [{ start: 0, end: 1, role: 'subject', lemma: 'ich', case: 'Nominativ', gender: null, number: 'sg', prep: null }, NP(3, 5, 'Bus', 'm')],
  [{ start: 0, end: 1, role: 'subject', lemma: 'er', case: 'Nominativ', gender: 'm', number: 'sg', prep: null }, NP(3, 5, 'Prüfung', 'f')],
  [{ start: 0, end: 1, role: 'subject', lemma: 'wir', case: 'Nominativ', gender: null, number: 'pl', prep: null }, NP(3, 5, 'Lehrerin', 'f')],
];
const satzText = (id) => SATZ.tokens.find((t) => t.id === baseId(id)).text;

export async function rowsLevels() {
  await sleep(120);
  return [{ id: SATZ.id, order: 1, kind: 'satz', title: SATZ.title, concept: SATZ.concept, rows: SATZ.rows, cols: SATZ.cols }];
}

// custom set scene (c-<set>~<n>): the d1 scene reshaped to n rows (one per sentence); extra rows past 3 reuse d1's sentences
const isCustomId = (id) => /^c-/.test(id);
const customRows = (id) => Math.min(5, Math.max(1, Number(/~(\d+)$/.exec(id)?.[1]) || 1));
const rid = (tid, r) => (r < 3 ? tid : `${tid}_${r}`);
const baseId = (tid) => String(tid).replace(/_\d+$/, '');
const customSolution = (n) => Array.from({ length: n }, (_, r) => SATZ_SOLUTION[r % 3].map((t) => rid(t, r)));
function customScene(id) {
  const n = customRows(id);
  const tokens = [];
  for (let r = 0; r < n; r++) {
    for (const tid of SATZ_SOLUTION[r % 3]) {
      const t = SATZ.tokens.find((x) => x.id === tid);
      tokens.push({ ...t, id: rid(tid, r), ...(t.pinned ? { pinned: { row: r, col: 1 } } : {}) });
    }
  }
  tokens.push(...SATZ.tokens.filter((t) => ['t16', 't17', 't18'].includes(t.id)));
  return { ...SATZ, id, order: 0, title: 'Câu của bạn', rows: n, sentence_goals: Array.from({ length: n }, (_, r) => SATZ.sentence_goals[r % 3]),
    goal: n > 1 ? 'Ghép mỗi hàng thành một câu tiếng Đức. Có mảnh gây nhiễu, đừng dùng hết.' : 'Ghép các mảnh thành một câu tiếng Đức. Có mảnh gây nhiễu, đừng dùng hết.',
    tokens };
}

export async function rowsLevel(id) {
  await sleep(120);
  if (isCustomId(id)) return customScene(id);
  if (id !== SATZ.id) throw new Error('Không tìm thấy màn chơi');
  return { ...SATZ };
}

// Stepped feedback (docs/api-contract.md): count = misses so far for this row and group (client-owned), capped at 3.
// 1 -> the authored hint, 2 -> the rule line plus the card, 3 -> the answer is on offer (a button; never shown on its own).
const SATZ_COLS = [0, 1, 3, 4, 5];
function stepped(group, row, message, grammar, counts) {
  const count = Math.min(((counts && counts[row] && counts[row][group]) || 0) + 1, 3);
  return { count, stage: count === 1 ? 'hint' : count === 2 ? 'rule' : 'offer_answer', text: count === 1 ? SATZ_HINTS[0] : message, grammar: count >= 2 ? grammar : null, show_answer: count >= 3 };
}

export async function rowsRun(id, body) {
  const result = await rowsRunBase(id, body);
  const row = body.reveal_row;
  if (row == null) return result;
  const custom = isCustomId(id);
  const SOL = custom ? customSolution(customRows(id)) : SATZ_SOLUTION;
  if (!SOL[row]) throw Object.assign(new Error('Hàng không hợp lệ'), { status: 422 });
  const tokens = SOL[row].map((tid, i) => ({ id: tid, col: SATZ_COLS[i] }));
  return { ...result, passed: false, revealed_answer: { row, tokens, sentence: SOL[row].map(satzText).join(' ') + '.' } };
}

async function rowsRunBase(id, body) {
  await sleep(260);
  const custom = isCustomId(id);
  if (id !== SATZ.id && !custom) throw new Error('Không tìm thấy màn chơi');
  const SOL = custom ? customSolution(customRows(id)) : SATZ_SOLUTION;
  const byRow = new Map((body.rows || []).map((r) => [r.row, [...r.tokens].sort((a, b) => a.col - b.col).map((t) => t.id)]));
  if (![...byRow.values()].some((ids) => ids.length)) {
    return { passed: false, error_group: 'empty', row: null, tile: null, message: 'Chưa có từ nào trên bàn.', rows_passed: [], code: '', actual_output: null, expected_output: null, unused_distractors: null };
  }
  const rowsPassed = [];
  let bad = null;
  SOL.forEach((sol, r) => {
    const ids = byRow.get(r) || [];
    if (ids.join() === sol.join()) rowsPassed.push(r);
    else if (!bad) bad = { row: r, tile: ids.find((tid, i) => tid !== sol[i]) ?? null };
  });
  const code = SOL.map((_, r) => (byRow.get(r) || []).map(satzText).join(' ')).join('\n');
  const steps = SOL.flatMap((_, r) => (byRow.get(r)?.length ? [{ row: r, code: (byRow.get(r) || []).map(satzText).join(' '), scope: null, bindings: { 'vai trò': 'câu' }, output: '' }] : []));
  const trace = { steps, truncated: false };
  // fake voice tickets on passed rows (playback fails in the mock; the quiet error text is expected)
  const voice = (text) => ({ ticket: 'mock-ticket', expires: Math.floor(Date.now() / 1000) + 14400, transcript: text, lang: 'de' });
  const sentences = SOL.map((sol, r) => {
    const text = (byRow.get(r) || []).map(satzText).join(' ');
    const passed = rowsPassed.includes(r);
    return { row: r, sentence: text, passed, error_group: null, message: '', phrases: passed ? SATZ_PHRASES[r % 3] : [], goal: {}, verb_frame: [], ...(passed ? { sentence_voice: voice(text) } : {}) };
  });
  if (!bad) return { passed: true, feedback: null, error_group: null, row: null, tile: null, message: (custom ? 'Câu đúng rồi.' : 'Cả ba câu đều đúng.'), rows_passed: rowsPassed, code, actual_output: null, expected_output: null, sentences, unused_distractors: SATZ.tokens.filter((t) => ['t16', 't17', 't18'].includes(t.id) && !body.rows.some((r) => r.tokens.some((x) => x.id === t.id))).length, trace };
  const message = `Mock: hàng ${bad.row + 1} chưa đúng.`;
  return { passed: false, error_group: 'wrong_case', grammar: 'wechselpraepositionen', row: bad.row, tile: bad.tile, message, feedback: stepped('wrong_case', bad.row, message, 'wechselpraepositionen', body.mistake_counts), rows_passed: rowsPassed, code, actual_output: null, expected_output: null, sentences, unused_distractors: null, trace };
}

const SATZ_HINTS = [
  'Nhiều động từ tiếng Đức luôn đi với một giới từ cố định: warten auf, denken an, sprechen mit.',
  'Giới từ quyết định cách: auf và an trong hai động từ này đi với Akkusativ, còn mit luôn đi với Dativ.',
  'Bus là der, Prüfung là die, Lehrerin là die. Akkusativ của der là den; Dativ của die là der.',
];

export async function rowsHint(id, level) {
  await sleep(100);
  if (id !== SATZ.id && !isCustomId(id)) throw new Error('Không tìm thấy màn chơi');
  return { level: Number(level), text: SATZ_HINTS[Number(level) - 1], source: 'canned' };
}

// A repair board: row 1 uses "dem" where the sentence needs "den".
export async function rowsPractice(id) {
  await sleep(100);
  if (isCustomId(id)) return { rows: [] };
  if (id !== SATZ.id) throw new Error('Không tìm thấy màn chơi');
  return { rows: [{ row: 0, tokens: [{ id: 't1', col: 0 }, { id: 't2', col: 1 }, { id: 't3', col: 3 }, { id: 't16', col: 4 }, { id: 't5', col: 5 }] }] };
}
