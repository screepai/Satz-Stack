import * as Game from './game.js';

const square = { cells: Array.from({ length: 9 }, (_, i) => [Math.floor(i / 3), i % 3]) };

export function restoreReplay(lesson) {
  const state = Game.newGame({ mode: 'pvp', rng: () => 0.5 });
  state.oneTray = true;
  state.grid = lesson.grid.map((row) => row.map((cell) => cell ? { ...cell } : null));
  state.tray = lesson.tray.slice();
  state.pending = lesson.pending.map((row) => ({ topic: row.topic, templateId: row.template_id }));
  state.streak = lesson.streak;
  return state;
}

export function projectReplay(lesson, [index, row, col]) {
  const state = restoreReplay(lesson);
  const move = Game.place(state, index, row, col);
  if (!move) return null;
  if (move.lock) {
    Game.applyCorrect(state, { base: Game.baseFor(move.lock), lines: move.lock.count, free: 0, maxHint: 0 });
    Game.finishLock(state);
  }
  state.phase = 'over';
  const remaining = state.tray.filter(Boolean);
  return {
    state, lines: move.lock?.count ?? 0, remaining: remaining.length,
    fits: remaining.filter((piece) => Game.fitsAnywhere(state.grid, piece)).length,
    square: Game.fitsAnywhere(state.grid, square),
  };
}
