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
const satzText = (id) => SATZ.tokens.find((t) => t.id === id).text;

export async function rowsLevels() {
  await sleep(120);
  return [{ id: SATZ.id, order: 1, kind: 'satz', title: SATZ.title, concept: SATZ.concept, rows: SATZ.rows, cols: SATZ.cols }];
}

export async function rowsLevel(id) {
  await sleep(120);
  if (id !== SATZ.id) throw new Error('Không tìm thấy màn chơi');
  return { ...SATZ };
}

export async function rowsRun(id, body) {
  await sleep(260);
  if (id !== SATZ.id) throw new Error('Không tìm thấy màn chơi');
  const byRow = new Map((body.rows || []).map((r) => [r.row, [...r.tokens].sort((a, b) => a.col - b.col).map((t) => t.id)]));
  if (![...byRow.values()].some((ids) => ids.length)) {
    return { passed: false, error_group: 'empty', row: null, tile: null, message: 'Chưa có từ nào trên bàn.', rows_passed: [], code: '', actual_output: null, expected_output: null, unused_distractors: null };
  }
  const rowsPassed = [];
  let bad = null;
  SATZ_SOLUTION.forEach((sol, r) => {
    const ids = byRow.get(r) || [];
    if (ids.join() === sol.join()) rowsPassed.push(r);
    else if (!bad) bad = { row: r, tile: ids.find((tid, i) => tid !== sol[i]) ?? null };
  });
  const code = SATZ_SOLUTION.map((_, r) => (byRow.get(r) || []).map(satzText).join(' ')).join('\n');
  const steps = SATZ_SOLUTION.flatMap((_, r) => (byRow.get(r)?.length ? [{ row: r, code: (byRow.get(r) || []).map(satzText).join(' '), scope: null, bindings: { 'vai trò': 'câu' }, output: '' }] : []));
  const trace = { steps, truncated: false };
  // fake voice tickets on passed rows (playback fails in the mock; the quiet error text is expected)
  const voice = (text) => ({ ticket: 'mock-ticket', expires: Math.floor(Date.now() / 1000) + 14400, transcript: text, lang: 'de' });
  const sentences = SATZ_SOLUTION.map((sol, r) => {
    const text = (byRow.get(r) || []).map(satzText).join(' ');
    const passed = rowsPassed.includes(r);
    return { row: r, sentence: text, passed, error_group: null, message: '', phrases: passed ? SATZ_PHRASES[r] : [], goal: {}, verb_frame: [], ...(passed ? { sentence_voice: voice(text) } : {}) };
  });
  if (!bad) return { passed: true, error_group: null, row: null, tile: null, message: 'Cả ba câu đều đúng.', rows_passed: rowsPassed, code, actual_output: null, expected_output: null, sentences, unused_distractors: SATZ.tokens.filter((t) => ['t16', 't17', 't18'].includes(t.id) && !body.rows.some((r) => r.tokens.some((x) => x.id === t.id))).length, trace };
  return { passed: false, error_group: 'wrong_case', row: bad.row, tile: bad.tile, message: `Mock: hàng ${bad.row + 1} chưa đúng.`, rows_passed: rowsPassed, code, actual_output: null, expected_output: null, sentences, unused_distractors: null, trace };
}

const SATZ_HINTS = [
  'Nhiều động từ tiếng Đức luôn đi với một giới từ cố định: warten auf, denken an, sprechen mit.',
  'Giới từ quyết định cách: auf và an trong hai động từ này đi với Akkusativ, còn mit luôn đi với Dativ.',
  'Bus là der, Prüfung là die, Lehrerin là die. Akkusativ của der là den; Dativ của die là der.',
];

export async function rowsHint(id, level) {
  await sleep(100);
  if (id !== SATZ.id) throw new Error('Không tìm thấy màn chơi');
  return { level: Number(level), text: SATZ_HINTS[Number(level) - 1], source: 'canned' };
}

// A repair board: row 1 uses "dem" where the sentence needs "den".
export async function rowsPractice(id) {
  await sleep(100);
  if (id !== SATZ.id) throw new Error('Không tìm thấy màn chơi');
  return { rows: [{ row: 0, tokens: [{ id: 't1', col: 0 }, { id: 't2', col: 1 }, { id: 't3', col: 3 }, { id: 't16', col: 4 }, { id: 't5', col: 5 }] }] };
}
