import assert from 'node:assert/strict';
import test from 'node:test';

const storage = new Map();
globalThis.window = {
  sessionStorage: {
    getItem: (k) => storage.get(k) ?? null,
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  },
};

const RunSave = await import('../js/runsave.js');
const Game = await import('../js/game.js');
const { mulberry } = await import('../js/rng.js');
const Pieces = await import('../js/pieces.js');

const run = { id: 'run-1', token: 'tok', seed: 4242, level: 'standard', kind: 'ranked' };

test('a counted rng carries on exactly where the saved one stopped', () => {
  const a = RunSave.countedRng(mulberry, 99);
  for (let i = 0; i < 17; i++) a();
  const b = RunSave.countedRng(mulberry, 99, a.calls());
  assert.equal(b.calls(), 17);
  assert.deepEqual([b(), b(), b()], [a(), a(), a()]);
});

test('a reloaded game deals the same pieces as the one that was never reloaded', () => {
  storage.clear();
  const rng = RunSave.countedRng(mulberry, run.seed);
  const G = Game.newGame({ mode: 'rescue', level: 'standard', rng });
  Game.refillTray(G);
  RunSave.checkpoint({ run, moves: [{ t: 'shuffle' }], game: G, rngCalls: rng.calls() });

  const saved = RunSave.load();
  assert.deepEqual(saved.moves, [{ t: 'shuffle' }]);
  assert.equal(saved.run.id, 'run-1');
  assert.equal(saved.pending, null);
  const R = { ...saved.game, rng: RunSave.countedRng(mulberry, run.seed, saved.rngCalls) };
  const shapes = (s) => s.tray.map(({ id, ...piece }) => piece); // ids only tell the board's slots apart
  assert.deepEqual(R.tray, G.tray);
  Pieces.reserveIds(R.tray);
  Game.refillTray(R);
  Game.refillTray(G);
  assert.deepEqual(shapes(R), shapes(G));
  assert.ok(R.tray.every((p) => !saved.game.tray.some((q) => q.id === p.id))); // no id dealt twice
});

test('a step in progress keeps its puzzle and the answer already given', () => {
  storage.clear();
  RunSave.checkpoint({ run, moves: [], game: { phase: 'locked' }, rngCalls: 3 });
  RunSave.beginStep({ t: 'lock' });
  RunSave.servedPuzzle({ id: 'r_abc', type: 'mc' });
  RunSave.hinted(1, { level: 1, text: 'Hint one' });
  RunSave.hinted(2, { level: 2, text: 'Hint two' });
  RunSave.hinted(1); // never drops below the highest hint level opened
  const p0 = RunSave.load().pending.puzzles[0];
  assert.equal(p0.hint, 2);
  assert.deepEqual(p0.hints.map((h) => h.text), ['Hint one', 'Hint two']);
  RunSave.answered({ correct: false, maxHint: 2, response: { correct: false }, answer: { option_id: 'b' } });
  const { pending } = RunSave.load();
  assert.deepEqual(pending.action, { t: 'lock' });
  assert.equal(pending.puzzles[0].puzzle.id, 'r_abc');
  assert.equal(pending.puzzles[0].res.correct, false);
  assert.equal(pending.puzzles[0].res.maxHint, 2);
  RunSave.checkpoint({ run, moves: [{ t: 'lock', puzzles: ['r_abc'] }], game: { phase: 'play' }, rngCalls: 3 });
  assert.equal(RunSave.load().pending, null); // settled again: nothing pending
});

test('an unusable save is dropped', () => {
  storage.clear();
  storage.set('satz.openRun', '{"v":1,"run":{"id":"x"}}');
  assert.equal(RunSave.load(), null);
  assert.equal(storage.has('satz.openRun'), false);
  storage.set('satz.openRun', 'not json');
  assert.equal(RunSave.load(), null);
  RunSave.clear();
  RunSave.beginStep({ t: 'lock' }); // nothing saved: a no-op, not a crash
  assert.equal(storage.size, 0);
});
