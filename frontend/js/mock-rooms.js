// Mock of the live-classroom endpoints (?mock=1 only). The summary is simulated: a few made-up players
// answer every couple of seconds, so the teacher dashboard can be judged without a backend.
import { lang } from './i18n.js';
import * as TN from './mock-tournament.js';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (status, detail) => Object.assign(new Error(detail), { status });

const TOPICS = ['variables', 'conditions', 'loops', 'functions'];
const TYPES = ['fill_blank', 'predict_output', 'parsons', 'find_bug', 'transform', 'listen', 'reply'];
// Chance of a correct answer per topic x type, so the heatmap shows all three tints.
const SKILL = {
  variables: [0.95, 0.9, 0.82, 0.7, 0.8, 0.9, 0.6],
  conditions: [0.85, 0.6, 0.7, 0.35, 0.5, 0.75, 0.4],
  loops: [0.75, 0.4, 0.3, 0.55, 0.45, 0.6, 0.85],
  functions: [0.9, 0.7, 0.5, 0.2, 0.65, 0.4, 0.7],
};
const MISTAKES = {
  variables: ['Nhầm den và dem sau giới từ', 'Dùng sai giống của danh từ'],
  conditions: ['Nhầm Akkusativ và Dativ sau in, an, auf', 'Dùng sai giới từ đi với động từ'],
  loops: ['Quên chia động từ theo chủ ngữ', 'Chia sai động từ với du và er'],
  functions: ['Đặt động từ sai vị trí thứ hai', 'Đặt từ chỉ thời gian sai chỗ'],
};
const UNSOLVED = [
  { puzzle_id: 'mock_u1', prompt: 'Sắp xếp các từ thành câu đúng: "Hôm nay tôi mua một quả táo."', topic: 'functions', base: 5 },
  { puzzle_id: 'mock_u2', prompt: 'Chọn câu đúng cho nghĩa: "Tôi đi làm bằng xe buýt."', topic: 'conditions', base: 4 },
  { puzzle_id: 'mock_u3', prompt: 'Câu này có một lỗi. Chạm vào từ sai rồi chọn cách sửa: "Tôi mua một quả táo."', topic: 'loops', base: 3 },
];
const NAMES = ['Mèo Xanh 42', 'Cáo Đỏ 17', 'Gấu Tím 63', 'Hổ Vàng 28', 'Cú Cam 85', 'Rùa Bạc 31', 'Thỏ Hồng 56', 'Sói Nâu 74'];
let nextPid = 1;
const rand = (a) => a[Math.floor(Math.random() * a.length)];

const rooms = new Map();

function newRoom(code, level = 'easy', title = '', names = 'random', set_id = null) {
  const r = { code, level, title, names, set_id, open: true, created: Date.now(), players: [], grid: {}, mistakes: {}, unsolved: UNSOLVED.map((u) => ({ ...u, attempts: 0, who: new Set() })), recent: [], lastStep: 0, key: 'mock-key', sim: false };
  for (const t of TOPICS) {
    r.grid[t] = {};
    for (const ty of TYPES) r.grid[t][ty] = { answers: 0, correct: 0 };
  }
  rooms.set(code, r);
  return r;
}

// ?mock=1&room=SET01 / &teach=SET01: a demo classroom that runs a custom set
const demoRoom = (code) => newRoom(code, 'easy', 'Lớp Deutsch 10A (mô phỏng)', 'random', /^SET/.test(code) ? 'c-mock0001' : null);

function step(r, now) {
  if (!r.open) return;
  const free = NAMES.find((n) => !r.players.some((p) => p.nickname === n));
  if (free && (r.players.length < 3 || Math.random() < 0.25)) {
    r.players.push({ player_id: 'mock-p' + nextPid++, nickname: free, score: 0, status: 'playing', answers: 0, correct: 0, seen: now });
  }
  const n = 1 + Math.floor(Math.random() * 3);
  for (let i = 0; i < n && r.players.length; i++) {
    const p = rand(r.players.filter((x) => x.status === 'playing')) || null;
    if (!p) break;
    const ti = Math.floor(Math.random() * 4);
    const topic = TOPICS[ti];
    const tyi = Math.floor(Math.random() * TYPES.length);
    const type = TYPES[tyi];
    const ok = Math.random() < SKILL[topic][tyi];
    const cell = r.grid[topic][type];
    cell.answers++;
    p.answers++;
    p.seen = now;
    let label = null;
    if (ok) {
      cell.correct++;
      p.correct++;
      p.score += 100 + Math.floor(Math.random() * 80);
    } else {
      label = rand(MISTAKES[topic]);
      const m = (r.mistakes[label] ||= { key: label, label, count: 0, topic, who: new Set() });
      m.count++;
      m.who.add(p.nickname);
      const u = r.unsolved.find((x) => x.topic === topic);
      if (u && Math.random() < 0.6) {
        u.attempts++;
        u.who.add(p.nickname);
      }
      if (Math.random() < 0.06) p.status = Math.random() < 0.5 ? 'crash' : 'nofit';
    }
    r.recent.push({ nickname: p.nickname, topic, type, correct: ok, mistake_label: label, at: now });
  }
  r.recent = r.recent.slice(-12);
  // one player drifts away so the "greyed out" state is visible
  if (r.players.length > 4) r.players[3].seen = Math.min(r.players[3].seen, now - 90000);
}

function ensure(code) {
  const r = rooms.get(code) || demoRoom(code);
  if (!r.sim) {
    r.sim = true;
    // pre-seed some history
    let t = Date.now() - 60000;
    for (let i = 0; i < 14; i++, t += 4000) step(r, t);
    r.lastStep = Date.now();
  }
  return r;
}

export async function createRoom(body) {
  await sleep(250);
  const set_id = body.set_id ? 'c-' + String(body.set_id).replace(/^c-/, '') : null;
  if (set_id && body.level) throw fail(422, 'set_id cannot be combined with level or topic');
  if (set_id && /gone|expired/i.test(set_id)) throw fail(404, 'Bộ câu đố đã hết hạn hoặc không tồn tại'); // an unknown or expired set (try ?set=gone0000)
  const code = Array.from({ length: 5 }, () => 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'[Math.floor(Math.random() * 32)]).join('');
  const level = body.level || 'standard';
  newRoom(code, level, body.title || '', body.names === 'free' ? 'free' : 'random', set_id);
  return { code, teacher_key: 'mock-key', join_url: `${location.origin}/?room=${code}`, level, title: body.title || '', names: body.names === 'free' ? 'free' : 'random', ...(set_id ? { set_id } : {}) };
}

export async function getRoom(code) {
  await sleep(200);
  if (code === 'NOPE0') throw fail(404, 'Không tìm thấy phòng');
  if (code === 'CLOSD') throw fail(410, 'Phòng đã đóng');
  const r = rooms.get(code) || demoRoom(code);
  return { code, level: r.level, title: r.title, names: r.names, open: r.open, players: r.players.length, ...(r.set_id ? { set_id: r.set_id } : {}) };
}

export async function joinRoom(code, nickname, device = '') {
  await sleep(250);
  const r = rooms.get(code) || demoRoom(code);
  if (!r.open) throw fail(410, 'Phòng đã đóng');
  // one device, one player: the same device gets its player and nickname back (with a fresh token)
  const known = device ? TN.findPlayerByDevice(code, device) : null;
  if (known) {
    if (!r.players.some((p) => p.player_id === known.pid)) r.players.push({ player_id: known.pid, nickname: known.nickname, score: 0, status: 'playing', answers: 0, correct: 0, seen: Date.now(), joined: true });
    return { player_id: known.pid, player_token: 'mock-token-' + known.pid, nickname: known.nickname, level: r.level, ...(r.set_id ? { set_id: r.set_id } : {}) };
  }
  let name = String(nickname || '').trim();
  if (r.names === 'free') {
    if (!name) throw fail(422, 'Biệt danh không hợp lệ');
    if (/^(admin|fuck|dm)$/i.test(name)) throw fail(422, 'Biệt danh này không được dùng. Hãy chọn tên khác.');
  } else {
    name = NAMES[Math.floor(Math.random() * NAMES.length)].replace(/\d+$/, '') + (10 + Math.floor(Math.random() * 90));
  }
  const player_id = 'mp' + (device || String(Math.random()).slice(2)).slice(0, 8) + nextPid++;
  r.players.push({ player_id, nickname: name, score: 0, status: 'playing', answers: 0, correct: 0, seen: Date.now(), joined: true });
  if (device) TN.registerPlayer(code, player_id, name, device);
  return { player_id, player_token: 'mock-token-' + player_id, nickname: name, level: r.level, ...(r.set_id ? { set_id: r.set_id } : {}) };
}

export async function roomSummary(code, key) {
  await sleep(120);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  const r = ensure(code);
  const now = Date.now();
  if (now - r.lastStep > 1800) {
    step(r, now);
    r.lastStep = now;
  }
  const ago = (t) => Math.max(0, Math.round((now - t) / 1000));
  const grid = {};
  let answers = 0;
  let correct = 0;
  for (const t of TOPICS) {
    grid[t] = {};
    for (const ty of TYPES) {
      const c = r.grid[t][ty];
      grid[t][ty] = { ...c };
      answers += c.answers;
      correct += c.correct;
    }
  }
  const top_mistakes = Object.values(r.mistakes).sort((a, b) => b.count - a.count).slice(0, 5)
    .map((m) => ({ key: m.key, label: m.label, count: m.count, topic: m.topic, players: m.who.size }));
  return {
    code, title: r.title, level: r.level, names: r.names, open: r.open, ...(r.set_id ? { set_id: r.set_id } : {}), created_at: new Date(r.created).toISOString(),
    totals: { players: r.players.length, answers, correct },
    players: r.players.map((p) => ({ player_id: p.player_id, nickname: p.nickname, score: p.score, status: p.status, answers: p.answers, correct: p.correct, last_seen_s: ago(p.seen) })),
    grid,
    top_mistakes,
    ...(TN.teacherBlock(code, top_mistakes) ? { tournament: TN.teacherBlock(code, top_mistakes) } : {}), // absent without a tournament
    unsolved: r.unsolved.filter((u) => u.attempts > 1).sort((a, b) => b.attempts - a.attempts)
      .map((u) => ({ puzzle_id: u.puzzle_id, prompt: u.prompt, topic: u.topic, attempts: u.attempts, players: u.who.size })),
    recent: r.recent.slice(-8).reverse().map((e) => ({ nickname: e.nickname, topic: e.topic, type: e.type, correct: e.correct, mistake_label: e.mistake_label, ago_s: ago(e.at) })),
  };
}

// GET /api/rooms/{code}/export/{students|answers}.csv: UTF-8 BOM, CRLF, localized headers, the filename in Content-Disposition.
const CSV_HEAD = {
  students: { vi: ['Biệt danh', 'Trạng thái', 'Điểm', 'Số câu trả lời', 'Số câu đúng', 'Tỷ lệ đúng (%)', 'Số lỗi đã sửa', 'Lỗi thường gặp nhất'],
    en: ['Nickname', 'Status', 'Score', 'Answers', 'Correct', 'Accuracy (%)', 'Bugs fixed', 'Most common mistake'] },
  answers: { vi: ['Thời gian', 'Biệt danh', 'Mã câu đố', 'Chủ đề', 'Loại', 'Bậc', 'Đúng', 'Lỗi'],
    en: ['Time', 'Nickname', 'Puzzle ID', 'Topic', 'Type', 'Tier', 'Correct', 'Mistake'] },
};
const csvCell = (v) => { const s = String(v ?? ''); return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };

export async function roomExport(code, key, which) {
  await sleep(200);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  const r = ensure(code);
  const en = lang() === 'en';
  const rows = which === 'students'
    ? [...r.players].sort((a, b) => b.score - a.score).map((p) => [p.nickname, p.status, p.score, p.answers, p.correct, p.answers ? Math.round((p.correct / p.answers) * 10000) / 100 : 0, 0, ''])
    : r.recent.map((e) => [new Date(e.at).toISOString(), e.nickname, 'mock', e.topic, e.type, 1, e.correct ? 1 : 0, e.correct ? '' : e.mistake_label]);
  const text = '\ufeff' + [CSV_HEAD[which][en ? 'en' : 'vi'], ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
  const name = `lop-${code}-${which === 'students' ? 'hoc-sinh' : 'cau-tra-loi'}.csv`;
  return { blob: new Blob([text], { type: 'text/csv;charset=utf-8' }), disposition: `attachment; filename="${name}"` };
}

export async function kickPlayer(code, playerId, key) {
  await sleep(120);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  const r = rooms.get(code);
  if (!r) throw fail(404, 'Không tìm thấy phòng');
  r.players = r.players.filter((p) => p.player_id !== playerId);
  return null;
}

export async function closeRoom(code, key) {
  await sleep(150);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  const r = rooms.get(code);
  if (r) r.open = false;
  return { open: false };
}

export async function deleteRoom(code, key) {
  await sleep(150);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  rooms.delete(code);
  return null;
}


export async function roomCopilot(code, key) {
  await sleep(220);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  const r = ensure(code);
  const top = Object.values(r.mistakes).sort((a, b) => b.count - a.count).slice(0, 3)
    .map((m) => ({ key: m.key, label: m.label, count: m.count, players: m.who.size, topic: m.topic }));
  const answers = r.players.reduce((s, p) => s + p.answers, 0);
  const correct = r.players.reduce((s, p) => s + p.correct, 0);
  const pct = answers ? Math.round((100 * correct) / answers) : 0;
  const en = lang() === 'en';
  const first = top[0];
  return {
    summary: first
      ? (en ? `Current accuracy is ${pct}% (${answers} answers). Top misconception: «${first.label}» (${first.count}x).`
        : `Tỷ lệ đúng hiện tại ${pct}% (${answers} lượt). Lỗi nổi bật nhất là «${first.label}» (${first.count} lần).`)
      : (en ? 'No recurring misconceptions yet.' : 'Chưa có lỗi lặp lại nổi bật.'),
    teaching_tip: en
      ? 'Spend 2 minutes reviewing one board example, then launch a follow-up set.'
      : 'Dành 2 phút chữa một câu ví dụ trên bảng rồi mở bộ ôn tập ngay bên dưới.',
    source: 'canned',
    stats: { players: r.players.length, answers, correct, accuracy_pct: pct },
    focus_topic: first?.topic || 'conditions',
    top_misconceptions: top,
    can_build_followup: answers > 0,
  };
}

export async function roomCopilotFollowup(code, key) {
  await sleep(250);
  if (key !== 'mock-key') throw fail(403, 'Sai khoá phòng');
  ensure(code);
  const en = lang() === 'en';
  return {
    set: { id: 'mock0001', puzzles: [] },
    source: 'canned',
    note: en ? 'Follow-up set created from the class’s most missed puzzles.' : 'Đã tạo bộ ôn tập từ các câu lớp hay sai nhất.',
    focus_topic: 'conditions',
  };
}

// ---- classroom tournament (mock-tournament.js holds the state) ----------------------------------------------------------------
const meta = (code) => { const r = ensure(code); return { names: r.names, level: r.level }; };
export const tournamentCreate = (code, key, body) => TN.tournamentCreate(code, key, body, meta(code));
export const tournamentRound = (code, key, body) => TN.tournamentRound(code, key, body, meta(code));
export const tournamentTeams = (code, key, body) => TN.tournamentTeams(code, key, body);
export const tournamentTeam = (code, key, body) => TN.tournamentTeam(code, key, body);
export const tournamentFinal = (code, key, body) => TN.tournamentFinal(code, key, body);
export const { tournamentEndRound, tournamentVoid, tournamentDone, tournamentWatch, tournamentPlay, tournamentFinish, noteAnswer, isTournamentRun } = TN;
