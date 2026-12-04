import assert from 'node:assert/strict';
import test from 'node:test';
import * as memory from '../js/misaki-memory.js';

function storageFor(context, value) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value });
  context.after(() => {
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous);
    else delete globalThis.localStorage;
  });
}

test('memory is opt-in, bounded, redacted, persists across chats and can be forgotten', (context) => {
  const storage = new Map();
  storageFor(context, { getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value) });
  memory.remember('Should not be saved');
  assert.deepEqual(memory.context([], {}), { memory: [], grammar_history: [] });
  assert.equal(memory.setEnabled(true), true);
  for (let n = 0; n < 80; n++) memory.remember(`message ${n}`);
  assert.equal(memory.context([], {}).memory.length, 48);
  assert.equal(memory.context([], {}).memory.at(-1), 'message 79');
  memory.remember('Dativ notes learner@example.com +12345678901');
  const found = memory.context([], { dativ: { recent: [0, 1] }, broken: null });
  assert.match(found.memory.at(-1), /Dativ notes \[redacted\] \[redacted\]/);
  assert.deepEqual(found.grammar_history, [{ key: 'dativ', recent: [0, 1] }]);
  memory.remember('Already in current conversation');
  assert(!memory.context([{ role: 'user', text: 'Already in current conversation' }], {}).memory.includes('Already in current conversation'));
  memory.forget();
  assert.equal(memory.enabled(), false);
  assert.deepEqual(memory.context([], {}).memory, []);
  memory.setEnabled(true);
  assert.deepEqual(memory.context([], {}).memory, []);
});

test('corrupt or unavailable storage leaves memory off without interrupting chat', (context) => {
  storageFor(context, { getItem: () => '{bad', setItem: () => { throw new Error('blocked'); } });
  assert.equal(memory.enabled(), false);
  assert.equal(memory.setEnabled(true), false);
  assert.equal(memory.forget(), false);
  assert.deepEqual(memory.context([], {}).memory, []);
});
