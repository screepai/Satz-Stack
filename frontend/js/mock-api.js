// Mock of the real API (docs/api-contract.md). Used ONLY with ?mock=1.
// Answers live here and are checked client-side for the mock only; the real client never sees them.

import { pvpServed, pvpAnswered, pvpHinted } from './mock-pvp.js';
import { lang } from './i18n.js';

// ---- German bank (?mock=1): one puzzle per type, public shape of the "lang": "de" contract ----
const dePub = (o) => ({ lang: 'de', tier: 1, code: null, expected_output: null, lines: null, options: null, ...o });
const DE_BANK = [
  { pub: dePub({ id: 'de_acc_fill__001', template_id: 'de_acc_fill', topic: 'variables', type: 'fill_blank',
      prompt: 'Điền mạo từ đúng vào chỗ trống. (Hund là danh từ giống đực, đứng sau suchen nên ở cách 4.)',
      code: 'Ich suche ___ Hund.', options: [{ id: 'a', text: 'den' }, { id: 'b', text: 'der' }, { id: 'c', text: 'dem' }] }),
    priv: { gender_marks: [{ word: 'Hund', gender: 'm' }], answer: 'a', group: 'wrong_case', solution: 'Ich suche den Hund.', explain: 'Suchen đi với Akkusativ. Danh từ giống đực ở Akkusativ dùng "den".',
      hints: ['Suchen đòi hỏi Akkusativ.', 'Der Hund (Nominativ) đổi thế nào ở Akkusativ?', 'der → den.'] } },
  { pub: dePub({ id: 'de_bus_pred__001', template_id: 'de_bus_pred', topic: 'conditions', type: 'predict_output', tier: 2,
      prompt: 'Chọn câu đúng cho nghĩa: "Tôi đi làm bằng xe buýt."',
      options: [{ id: 'a', text: 'Ich fahre mit dem Bus zur Arbeit.' }, { id: 'b', text: 'Ich fahre mit der Bus zur Arbeit.' },
        { id: 'c', text: 'Ich fahre mit den Bus zur Arbeit.' }, { id: 'd', text: 'Ich fahre mit Bus zur Arbeit dem.' }] }),
    priv: { gender_marks: [{ word: 'Bus', gender: 'm' }, { word: 'Arbeit', gender: 'f' }], answer: 'a', group: 'wrong_choice', solution: 'Ich fahre mit dem Bus zur Arbeit.', explain: 'Giới từ "mit" luôn đi với Dativ. Der Bus (giống đực) ở Dativ là "dem Bus".',
      hints: ['"mit" là giới từ đi với một cách cố định.', 'mit + Dativ.', 'Giống đực ở Dativ: dem.'] } },
  { pub: dePub({ id: 'de_buy_parsons__001', template_id: 'de_buy_parsons', topic: 'functions', type: 'parsons', tier: 2,
      prompt: 'Sắp xếp các từ thành câu đúng: "Hôm nay tôi mua một quả táo."',
      lines: [{ id: 'l4', text: 'einen' }, { id: 'l1', text: 'heute' }, { id: 'l5', text: 'Apfel' }, { id: 'l3', text: 'ich' }, { id: 'l2', text: 'kaufe' }] }),
    priv: { gender_marks: [{ word: 'Apfel', gender: 'm' }], accept: ['heute kaufe ich einen apfel', 'ich kaufe heute einen apfel', 'ich kaufe einen apfel heute'], group: 'verb_position',
      solution: 'Heute kaufe ich einen Apfel.', explain: 'Động từ chia luôn đứng ở vị trí thứ hai. Nếu "heute" đứng đầu thì chủ ngữ "ich" đi sau động từ.',
      hints: ['Câu có thể bắt đầu bằng heute hoặc ich.', 'Động từ chia đứng ở vị trí thứ hai.', 'Heute kaufe ich einen Apfel.'] } },
  { pub: dePub({ id: 'de_buy_bug__001', template_id: 'de_buy_bug', topic: 'loops', type: 'find_bug',
      prompt: 'Câu này có một lỗi. Chạm vào từ sai rồi chọn cách sửa: "Tôi mua một quả táo."',
      code: 'Ich kaufen einen Apfel.',
      lines: [{ id: 'l1', text: 'Ich', indent: 0 }, { id: 'l2', text: 'kaufen', indent: 0 }, { id: 'l3', text: 'einen', indent: 0 }, { id: 'l4', text: 'Apfel.', indent: 0 }],
      options: [{ id: 'a', line_id: 'l3', text: 'ein' }, { id: 'b', line_id: 'l2', text: 'kaufe' }, { id: 'c', line_id: 'l2', text: 'kaufst' }, { id: 'd', line_id: 'l2', text: 'kauft' }] }),
    priv: { gender_marks: [{ word: 'Apfel', gender: 'm' }], answer: 'b', lineId: 'l2', group: 'wrong_conjugation', solution: 'Ich kaufe einen Apfel.', explain: 'Với chủ ngữ "ich", động từ kết thúc bằng -e: ich kaufe.',
      hints: ['Lỗi nằm ở động từ.', 'Chủ ngữ là "ich".', 'ich kaufe.'] } },
];
const deVoice = (transcript) => ({ ticket: 'mock-ticket', expires: Math.floor(Date.now() / 1000) + 14400, transcript, lang: 'de' });
const byId = (id) => DE_BANK.find((b) => b.pub.id === id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
let firstCall = true;

export async function health() {
  await sleep(40);
  return { ok: true, puzzles: DE_BANK.length };
}

function publicCopy(entry, level) {
  const p = JSON.parse(JSON.stringify(entry.pub));
  if (p.options && level === 'beginner') p.options = p.options.slice(0, 3);
  return p;
}

export async function nextPuzzle(req) {
  const puzzle = await nextPuzzleBase(req);
  if (req.match_id) pvpServed(req, puzzle);
  return puzzle;
}

async function nextPuzzleBase(req) {
  await sleep(150);
  const ex = new Set(req.exclude_ids || []);
  let pool;

  const demo = new URLSearchParams(location.search).get('demo') || '';
  if (firstCall && demo.startsWith('puzzle-')) {
    const type = demo.slice(7).replace(/-/g, '_');
    const c = DE_BANK.filter((b) => b.pub.type === type);
    firstCall = false;
    if (c.length) return publicCopy(pick(c), req.level);
  }
  firstCall = false;

  // tiny German bank: match the topic when there is one, otherwise (or when the topic has none) serve any German puzzle
  pool = DE_BANK.filter((b) => (req.kind === 'debug' ? b.pub.type === 'find_bug' : b.pub.topic === req.topic) && !ex.has(b.pub.id));
  if (!pool.length) pool = DE_BANK.filter((b) => !ex.has(b.pub.id));
  if (!pool.length) pool = DE_BANK;
  if (!pool.length) throw new Error('Không có câu đố phù hợp');
  return publicCopy(pick(pool), req.level);
}

function checkDe(entry, body) {
  const { pub, priv } = entry;
  if (pub.type === 'parsons') {
    const text = (body.order || []).map((g) => pub.lines.find((l) => l.id === g.line_id)?.text ?? '').join(' ').toLowerCase().replace(/\s+/g, ' ').trim();
    return priv.accept.includes(text) ? { ok: true } : { ok: false, group: priv.group, message: 'Thứ tự các từ chưa đúng. Động từ chia phải đứng ở vị trí thứ hai.' };
  }
  if (body.option_id === priv.answer) return { ok: true };
  if (pub.type === 'find_bug') {
    const picked = pub.options.find((o) => o.id === body.option_id);
    return picked && picked.line_id !== priv.lineId
      ? { ok: false, group: 'wrong_line', message: 'Cách sửa này nằm ở từ không sai.' }
      : { ok: false, group: 'wrong_fix', message: 'Đúng từ sai, nhưng cách sửa chưa đúng.' };
  }
  return { ok: false, group: pub.type === 'fill_blank' ? priv.group : 'wrong_choice', message: 'Câu trả lời chưa đúng.' };
}

export async function submitAnswer(id, body) {
  const result = await submitAnswerBase(id, body);
  if (body.match_id) pvpAnswered(id, body, result);
  return result;
}

async function submitAnswerBase(id, body) {
  await sleep(200);
  const entry = byId(id);
  if (!entry) throw new Error('Không tìm thấy câu đố');
  const r = checkDe(entry, body);
  const voice = entry.pub.lang === 'de' ? deVoice(entry.priv.solution) : null; // fake ticket: playback fails in the mock, the error text is expected
  if (r.ok) {
    return { correct: true, error_group: null, message: 'Chính xác!', actual_output: null, solution_code: null, explanation: null,
      gender_marks: entry.priv.gender_marks,
      ...(voice ? { sentence_voice: voice } : {}) };
  }
  return {
    ...(body.reveal ? { gender_marks: entry.priv.gender_marks } : {}),
    ...(voice && body.reveal ? { sentence_voice: voice } : {}),
    correct: false,
    error_group: r.group,
    message: r.message,
    actual_output: null,
    solution_code: body.reveal ? entry.priv.solution : null,
    explanation: body.reveal ? entry.priv.explain : null,
  };
}

export async function coachChoice(id, body, level) {
  const result = await submitAnswerBase(id, body);
  const puzzle = byId(id)?.pub;
  const follow = (result.correct || body.reveal) && DE_BANK.find(({ pub }) =>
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

// ---- Chat with Misaki: the canned keyword rules of docs/misaki-chat.md section 4 (Vietnamese; i18n-en.js translates) ----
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
  const level = ['beginner', 'intermediate', 'advanced'].includes(body?.context?.level) ? body.context.level : 'intermediate';
  if (MK_CRISIS.test(f)) {
    return {
      text: 'Mình rất vui vì bạn đã nói với mình. Chuyện này quan trọng lắm, nhưng mình chỉ là một nhân vật trong trò chơi nên không giúp bạn đủ được. Bạn hãy nói ngay với một người lớn bạn tin tưởng hoặc thầy cô nhé. Bạn cũng có thể gọi Tổng đài quốc gia bảo vệ trẻ em 111 (miễn phí, 24/7).',
      source: 'safety', mood: 'worried', action: null,
    };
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

// Satz Rows mock lives in mock-rows.js
export { rowsLevels, rowsLevel, rowsRun, rowsHint, rowsPractice } from './mock-rows.js';
export { createRoom, getRoom, joinRoom, roomSummary, closeRoom, deleteRoom, kickPlayer } from './mock-rooms.js';
export { createRun, finishRun, leaderboard, createRace, getRace, fetchNickname } from './mock-ranked.js';
export { pvpQueue, pvpLeaveQueue, pvpPrivate, pvpJoinPrivate, pvpBot, pvpMisaki, MockPvpSocket } from './mock-pvp.js';
