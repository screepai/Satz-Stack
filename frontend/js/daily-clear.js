import { SIZE } from './game.js';
import { TOPICS, normalize } from './pieces.js';
import { mulberry } from './rng.js';

const calendar = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' });

export function dailyDate(now = new Date()) {
  return calendar.format(now);
}

export function validDailyDate(day) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day || '')) return false;
  const date = new Date(`${day}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === day;
}

export function dailyBoard(day) {
  const rng = mulberry(Math.imul(Math.floor(Date.parse(day) / 86400000), 2654435761));
  const n = (size) => Math.floor(rng() * size);
  const first = 1 + n(3);
  const second = 2 + n(3);
  const third = 1 + n(3);
  const gap = second + third;
  const row = n(SIZE);
  const otherRow = (row + 1 + n(SIZE - 1)) % SIZE;
  const col = n(SIZE - Math.max(gap, first) + 1);
  const rotation = n(4);
  const mirror = n(2);
  const topic = n(TOPICS.length);
  const transform = (r, c) => {
    if (mirror) c = SIZE - c - 1;
    for (let i = 0; i < rotation; i++) [r, c] = [c, SIZE - r - 1];
    return [r, c];
  };
  const grid = Array.from({ length: SIZE }, () => Array(SIZE).fill(null));
  const put = (r, c, t) => {
    const [y, x] = transform(r, c);
    grid[y][x] = { topic: TOPICS[t % TOPICS.length], bug: false, bugId: null };
  };
  // Fill the cross with the first bar. Its column opens one extra cell in the second line.
  for (let i = 0; i < SIZE; i++) {
    if (i !== row) put(i, col, topic);
    if (i < col || i >= col + first) put(row, i, topic);
    if (i < col || i >= col + gap) put(otherRow, i, topic + 1);
  }
  const tray = [first, second, third].map((length, i) => {
    const cells = normalize(Array.from({ length }, (_, c) => transform(0, c)));
    const h = Math.max(...cells.map(([r]) => r)) + 1;
    const w = Math.max(...cells.map(([, c]) => c)) + 1;
    return { id: `${day}-${i}`, topic: TOPICS[(topic + i) % TOPICS.length], cells, h, w };
  });
  // Seeded shuffle keeps the answer order from revealing which piece should start.
  for (let i = tray.length - 1; i > 0; i--) {
    const j = n(i + 1);
    [tray[i], tray[j]] = [tray[j], tray[i]];
  }
  return { grid, tray };
}
