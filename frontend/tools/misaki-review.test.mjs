import assert from 'node:assert/strict';
import test from 'node:test';
import * as Reviews from '../js/reviews.js';

test('a grammar rule comes back once, preserves the seen examples, and scores one first try per review', (context) => {
  const { mock } = context;
  const storage = new Map();
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: (key) => storage.get(key) || null,
    setItem: (key, value) => storage.set(key, value),
  } });
  context.after(() => {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous);
    else delete globalThis.localStorage;
  });
  const day = new Date(2025, 2, 8, 10);
  mock.timers.enable({ apis: ['Date'], now: day });
  const focus = { grammar: 'dativ', prep: 'mit' };
  const id = Reviews.focusId(focus);

  Reviews.noteGrammarMiss(focus, { puzzle_id: 'bus' });
  Reviews.skipVariant(id, 'bicycle');
  Reviews.noteGrammarMiss(focus, { level_id: 'd3', row: 1 });
  assert.deepEqual(Reviews.sessionItems(), []);

  mock.timers.setTime(new Date(2025, 2, 9, 10).getTime());
  const [item] = Reviews.sessionItems();
  assert.equal(Reviews.todayCount(), 1);
  assert.equal(item.id, id);
  assert.deepEqual(item.variants, ['bicycle', 'bus']);
  assert.deepEqual(item.source, { level_id: 'd3', row: 1 });

  Reviews.skipVariant(id, 'car');
  const label = { text: 'Dative after mit', language: 'en' };
  assert.deepEqual(Reviews.recordResult(id, false, label), { retired: false, due: '2025-03-10' });
  assert.equal(Reviews.recordResult(id, true, label), null);
  assert.deepEqual(Reviews.load().items[id].firstTry, { correct: false, label, at: Date.now() });
  assert.equal(Reviews.load().day.done, 1);

  mock.timers.setTime(new Date(2025, 2, 10, 10).getTime());
  assert.deepEqual(Reviews.sessionItems()[0].variants, ['bicycle', 'bus', 'car']);
  assert.deepEqual(Reviews.recordResult(id, true, label), { retired: false, due: '2025-03-13' });
  assert.equal(Reviews.load().items[id].firstTry.correct, true);
});
