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
