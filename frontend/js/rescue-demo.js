// Board snapshots and sample data used by the demo URLs.
import * as Game from './game.js';
import { TOPICS } from './pieces.js';

/** Accept the requested puzzle type, or the latest result if the live bank cannot supply it. */
export function demoPuzzleSelector(demo, isMock) {
  let target = !isMock && demo?.startsWith('puzzle-') ? demo.slice(7).replace(/-/g, '_') : null;
  let attempts = 0;
  return (puzzle) => {
    if (target && puzzle.type !== target && ++attempts < 80) return false;
    target = null;
    return true;
  };
}

// ---- demo hooks (?mock=1&demo=board | lock | puzzle-<type> | rows-select | rows-3 | rows-3-fail | rows-pass | end) ----
export function demoSetup(s, demo, isMock) {
  const map = { v: 'variables', c: 'conditions', l: 'loops', f: 'functions' };
  const rows = ['........', '..vv....', '.vvvcc..', 'llvvccf.', 'lllc.fff', 'llccfff.', '........', 'BBBBBBBB'];
  rows.forEach((str, r) =>
    [...str].forEach((ch, c) => {
      if (ch === '.') return;
      s.grid[r][c] = ch === 'B' ? { topic: 'conditions', bug: true, bugId: 1 } : { topic: map[ch], bug: false, bugId: null };
    }),
  );
  s.bugLines = [{ id: 1, cells: [...Array(8)].map((_, c) => [7, c]), topic: 'conditions', templateId: isMock ? 'de_buy_bug' : 'conditions_bug', placementsLeft: 5 }];
  s.nextBugId = 2;
  s.mistakes = 1;
  s.score = 1240;
  s.streak = 3;
  s.bestStreak = 3;
  s.items.bomb = 1;
  s.items.undo = 1;
  s.seenIds = [];
  Game.refreshStatus(s);
  if (demo === 'lock' || demo.startsWith('puzzle-')) {
    // complete row 5 (loops/functions majority) to create a lock
    s.grid[5][7] = { topic: 'loops', bug: false, bugId: null };
    s.snapshot = { grid: s.grid.map((r) => r.map((c) => (c ? { ...c } : null))), tray: s.tray.slice(), score: s.score, placements: 0, bugLines: s.bugLines.map((b) => ({ ...b })) };
    s.lock = Game.findLock(s);
    s.lock.topic = 'loops';
  }
}

export function crossClearSetup(s) {
  const intersection = 3;
  const block = (topic) => ({ topic, bug: false, bugId: null });
  for (let i = 0; i < Game.SIZE; i++) {
    if (i === intersection) continue;
    s.grid[intersection][i] = block('conditions');
    s.grid[i][intersection] = block('conditions');
  }
  // One obstacle per quadrant keeps the square out until the cross opens the center.
  [[1, 1], [1, 6], [6, 1], [6, 6]].forEach(([r, c], i) => { s.grid[r][c] = block(TOPICS[i]); });
  s.tray = [
    { id: 'demo-dot', topic: 'conditions', cells: [[0, 0]], w: 1, h: 1 },
    { id: 'demo-square', topic: 'loops', cells: Array.from({ length: 9 }, (_, i) => [Math.floor(i / 3), i % 3]), w: 3, h: 3 },
    { id: 'demo-elbow', topic: 'functions', cells: [[0, 0], [1, 0], [1, 1]], w: 2, h: 2 },
  ];
  s.seenIds = [];
  s.streak = s.bestStreak = 2;
}
export function demoEndSetup(s, isMock) {
  demoSetup(s, 'end', isMock);
  s.grid = s.grid.map((r) => r.map(() => null));
  s.bugLines = [];
  s.wrongLog = [
    { topic: 'variables', prompt: 'Điền mạo từ đúng vào chỗ trống: Ich suche ___ Hund.', explanation: 'Suchen đi với Akkusativ. Danh từ giống đực ở Akkusativ dùng "den".', kind: 'rescue' },
    { topic: 'loops', prompt: 'Tìm từ sai trong câu: Ich kaufen einen Apfel.', explanation: 'Với chủ ngữ "ich", động từ kết thúc bằng -e: ich kaufe.', kind: 'debug' },
  ];
  s.bugsFixed = 1;
  s.bestStreak = 5;
  s.score = 2180;
}

// Sample skill data for ?demo=skills (shown only, never saved).
export function demoSkills() {
  const now = Date.now();
  const mk = (topic, type, recent, wrong = '') => ({ topic, type, attempts: recent.length + 2, correct: recent.filter(Boolean).length + 2, recent, lastWrongPrompt: wrong, updatedAt: now });
  return {
    loops_range_fill: mk('loops', 'fill_blank', [true, true, true, true, true, true]),
    loops_x_bug: mk('loops', 'find_bug', [true, false, true, true, true], 'Tìm từ sai: Ich kaufen einen Apfel.'),
    loops_y_predict: mk('loops', 'predict_output', [false, false, true]),
    vars_a_fill: mk('variables', 'fill_blank', [true, true, true, true]),
    vars_a_parsons: mk('variables', 'parsons', [true, false, true, false]),
    cond_a_bug: mk('conditions', 'find_bug', [false, true], 'Với chủ ngữ ich, động từ kết thúc bằng -e.'),
    func_a_fill: mk('functions', 'fill_blank', [true, true, true]),
    func_a_transform: mk('functions', 'transform', [false, true, true]),
    loops_a_listen: mk('loops', 'listen', [true, true, true]),
    cond_a_reply: mk('conditions', 'reply', [true, false, false]),
  };
}
