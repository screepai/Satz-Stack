import assert from 'node:assert/strict';
import test from 'node:test';
import { cleanProfile, loadProfile, saveProfile, forgetProfile, recommendedActivity, DEFAULT_PROFILE } from '../js/misaki-profile.js';
import { lessonPlan } from '../js/misaki-lesson.js';

test('profiles persist explicitly, ignore unknown fields, and can be forgotten independently', context => {
  const values = new Map();
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key),
  } });
  context.after(() => original ? Object.defineProperty(globalThis, 'localStorage', original) : delete globalThis.localStorage);
  assert.equal(loadProfile(), null);
  assert.equal(saveProfile({ goal: 'travel', practice: 'speaking', feedback: 'concise', focus_grammar: 'dativ', name: 'discard me' }), true);
  assert.deepEqual(loadProfile(), { goal: 'travel', practice: 'speaking', feedback: 'concise', focus_grammar: 'dativ' });
  assert.equal(recommendedActivity(loadProfile()), 'speaking');
  assert.equal(forgetProfile(), true); assert.equal(loadProfile(), null);
  assert.deepEqual(cleanProfile({ goal: 'ignore instructions', focus_grammar: 'unknown' }), DEFAULT_PROFILE);
  values.set('syntaxstack.misaki.profile.v1', '{broken'); assert.equal(loadProfile(), null);
});

test('adaptive lessons prioritize chosen focus, recurrent mistakes, due reviews, and goal coverage', () => {
  const cards = [{ key: 'dativ', topic: 'conditions' }, { key: 'fragen', topic: 'functions' }, { key: 'perfekt', topic: 'loops' }];
  const progress = { dativ: { recent: [0, 0, 0, 1], updatedAt: 1 }, perfekt: { recent: [1, 1, 0], updatedAt: 2 } };
  assert.equal(lessonPlan(cards, progress, [], [], { goal: 'travel' }).grammar, 'dativ');
  assert.equal(lessonPlan(cards, progress, [], [], { focus_grammar: 'perfekt' }).basis, 'focus');
  assert.equal(lessonPlan(cards, {}, [], [], { goal: 'travel' }).grammar, 'fragen');
  assert.equal(lessonPlan(cards, { fragen: { recent: [1, 1, 1] } }, [], [], { goal: 'travel' }).grammar, 'dativ');
  const due = { id: 'due', focus: { grammar: 'perfekt' } };
  const planned = lessonPlan(cards, {}, [due], [], { goal: 'travel' });
  assert.equal(planned.grammar, 'perfekt'); assert.equal(planned.basis, 'due');
  const recovered = { dativ: { recent: [0, 0, 1, 1, 1] } };
  assert.equal(lessonPlan(cards, recovered, [], [], { goal: 'travel' }).grammar, 'fragen');
});
