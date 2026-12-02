import assert from 'node:assert/strict';
import test from 'node:test';
import * as Game from '../js/game.js';

const dot = { id: 'dot', topic: 'conditions', w: 1, h: 1, cells: [[0, 0]] };
const block = () => ({ topic: 'conditions', bug: false, bugId: null });
const options = { base: 100, lines: 1, free: 1, maxHint: 0 };

function lockRow(game, row) {
  for (let col = 1; col < Game.SIZE; col++) game.grid[row][col] = block();
  game.tray[0] = dot;
  assert.ok(Game.place(game, 0, row, 0).lock);
}

test('the third placement can preserve a combo and a placement without a lock expires it', () => {
  const game = Game.newGame({ mode: 'practice' });
  lockRow(game, 7);
  assert.equal(Game.applyCorrect(game, options).points, 300);
  Game.finishLock(game);
  for (const col of [0, 1]) {
    game.tray[0] = dot;
    Game.place(game, 0, 0, col);
  }
  assert.deepEqual(Game.clearCombo(game), { count: 1, left: 1 });
  lockRow(game, 7);
  assert.deepEqual(Game.clearCombo(game), { count: 1, left: 0 });
  assert.equal(Game.applyCorrect(game, options).points, 170);
  Game.finishLock(game);
  for (const col of [2, 3, 4]) {
    game.tray[0] = dot;
    Game.place(game, 0, 0, col);
  }
  assert.equal(Game.clearCombo(game), null);
});

test('the final piece leaves an empty tray and can still resolve its lock', () => {
  const game = Game.newGame({ mode: 'practice', oneTray: true });
  game.tray = [dot, null, null];
  game.streak = 2;
  lockRow(game, 7);
  assert.deepEqual(game.tray, [null, null, null]);
  assert.equal(Game.allClearOnLock(game), true);
  assert.deepEqual(Game.applyCorrect(game, options).newItems, []);
  Game.finishLock(game);
  assert.ok(game.grid.every((row) => row.every((cell) => !cell)));
});

test('a different puzzle on the same point earns a shuffle once', () => {
  const missed = { id: 'missed', topic: 'conditions', grammar: 'dativ', tier: 1, template_id: 'case' };
  for (const [solved, shuffles] of [[{ ...missed, id: 'new' }, 1], [missed, 0], [{ ...missed, id: 'new', grammar: 'akkusativ' }, 0]]) {
    const game = Game.newGame({ mode: 'practice' });
    lockRow(game, 7);
    Game.applyWrong(game, { puzzle: missed });
    const id = game.bugLines[0].id;
    assert.ok(Game.fixBug(game, id, solved));
    assert.equal(Game.fixBug(game, id, solved), null);
    assert.equal(game.items.shuffle, shuffles);
  }
});
