// node --test frontend/tools/step-feedback.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { habitGroups, withHabits, bump } from '../js/step-feedback.js';
import { mistakeCountsPayload } from '../js/rows-game.js';

const miss = (errorGroup, n) => Array.from({ length: n }, () => ({ topic: 'loops', errorGroup }));

test('a group is a habit from three recent mistakes; empty, unknown and old entries never are', () => {
  assert.deepEqual(habitGroups([...miss('negation', 3), ...miss('wrong_case', 2), ...miss('empty', 5), ...miss('nope', 5), { topic: 'x', puzzleId: 'p' }, null]), ['negation']);
});

test('a habit starts at the rule and the third miss still offers the answer', () => {
  const counts = {};
  const sent = [];
  for (let i = 0; i < 3; i++) { sent.push(withHabits(counts, ['negation']).negation); bump(counts, 'negation'); }
  assert.deepEqual(sent, [1, 1, 2]); // the server adds one: rule, rule, answer
  assert.deepEqual(withHabits({ wrong_case: 2 }, []), { wrong_case: 2 });
});

test('scene rows get the habits; without any, empty rows are left out', () => {
  const s = { level: { rows: 2 }, mistakeCounts: { 1: { negation: 2 } } };
  assert.deepEqual(mistakeCountsPayload(s), { 1: { negation: 2 } });
  assert.deepEqual(mistakeCountsPayload(s, ['word_order']), { 0: { word_order: 1 }, 1: { negation: 2, word_order: 1 } });
});

test('three consecutive verified passes since the last mistake clear a habit back to normal hints', () => {
  const history = [
    { topic: 'loops', errorGroup: 'negation', ts: 100 },
    { topic: 'loops', errorGroup: 'negation', ts: 200 },
    { topic: 'loops', errorGroup: 'negation', ts: 300 },
    ...miss('extra_word', 3),
  ];
  // Two passes are not enough yet.
  assert.deepEqual(
    habitGroups(history, { negation: { recent: [{ ok: true, ts: 400 }, { ok: true, ts: 500 }] } }),
    ['negation', 'extra_word'],
  );
  // A failure breaks the streak.
  assert.deepEqual(
    habitGroups(history, { negation: { recent: [{ ok: true, ts: 400 }, { ok: false, ts: 450 }, { ok: true, ts: 500 }, { ok: true, ts: 600 }] } }),
    ['negation', 'extra_word'],
  );
  // Three consecutive passes after the last mistake clear negation, leaving unmapped extra_word intact.
  assert.deepEqual(
    habitGroups(history, { negation: { recent: [{ ok: false, ts: 250 }, { ok: true, ts: 400 }, { ok: true, ts: 500 }, { ok: true, ts: 600 }] } }),
    ['extra_word'],
  );
  // A newer mistake after earlier passes re-activates the habit until three fresh passes follow it.
  const regressed = [...history, { topic: 'loops', errorGroup: 'negation', ts: 700 }];
  assert.deepEqual(
    habitGroups(regressed, { negation: { recent: [{ ok: true, ts: 400 }, { ok: true, ts: 500 }, { ok: true, ts: 600 }] } }),
    ['negation', 'extra_word'],
  );
  // Plain 0/1 grammar records (loadGrammar shape) are also supported.
  assert.deepEqual(
    habitGroups(history, { negation: { recent: [0, 1, 1, 1], updatedAt: 600 } }),
    ['extra_word'],
  );
});
