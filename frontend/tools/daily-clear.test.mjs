import assert from 'node:assert/strict';
import test from 'node:test';
import { dailyBoard, dailyDate, validDailyDate } from '../js/daily-clear.js';
import * as Game from '../js/game.js';
import { projectReplay } from '../js/pvp-replay-state.js';

function solve(state) {
  if (state.grid.every((row) => row.every((cell) => !cell))) return true;
  const moves = [];
  for (const [index, piece] of state.tray.entries()) {
    if (!piece) continue;
    for (let r = 0; r < Game.SIZE; r++) for (let c = 0; c < Game.SIZE; c++) {
      if (!Game.canPlace(state.grid, piece, r, c)) continue;
      const { rows, cols } = Game.completedLines(state.grid, piece, r, c);
      moves.push({ index, r, c, count: rows.length + cols.length });
    }
  }
  moves.sort((a, b) => b.count - a.count);
  return moves.some(({ index, r, c }) => {
    const next = { ...state, grid: state.grid.map((row) => row.slice()), tray: state.tray.slice() };
    Game.place(next, index, r, c);
    if (next.lock) Game.finishLock(next);
    return solve(next);
  });
}

test('the date rolls over at midnight in Vietnam and accepts only calendar dates', () => {
  assert.equal(dailyDate(new Date('2026-12-01T16:59:59Z')), '2026-12-01');
  assert.equal(dailyDate(new Date('2026-12-01T17:00:00Z')), '2026-12-02');
  assert.equal(validDailyDate('2024-02-29'), true);
  assert.equal(validDailyDate('2026-02-29'), false);
});

test('dated challenges have stable layouts and can be cleared with one tray', () => {
  const layouts = new Set();
  for (let offset = 0; offset < 32; offset++) {
    const day = new Date(Date.UTC(2026, 11, 1 + offset)).toISOString().slice(0, 10);
    const fixture = dailyBoard(day);
    assert.deepEqual(fixture, dailyBoard(day));
    layouts.add(JSON.stringify(fixture.grid));
    assert.ok(solve({ ...Game.newGame({ mode: 'practice', oneTray: true }), ...fixture }), day);
  }
  assert.ok(layouts.size >= 24);
});

test('a replay clears its projected lock and preserves the original grid and tray', () => {
  const grid = Array.from({ length: 8 }, () => Array(8).fill(null));
  for (let i = 1; i < 8; i++) grid[0][i] = grid[i][0] = { topic: 'loops', bug: false, bugId: null };
  const tray = [{ cells: [[0, 0]], topic: 'loops' }, null, null];
  const lesson = { grid, tray, pending: [], streak: 0 };
  const saved = JSON.stringify(lesson);
  const result = projectReplay(lesson, [0, 0, 0]);
  assert.equal(result.lines, 2);
  assert.equal(result.square, true);
  assert.deepEqual(result.state.tray, [null, null, null]);
  assert.ok(result.state.grid.every((row) => row.every((cell) => !cell)));
  assert.equal(JSON.stringify(lesson), saved);
});
