import test from 'node:test';
import assert from 'node:assert/strict';

const { createComposerState, INTENTS, SOURCES } = await import('../js/misaki-composer.js');

function stateWith(on = []) {
  const c = createComposerState();
  for (const source of on) c.set(source, true);
  return c;
}

test('idle composer allows every intent', () => {
  const c = stateWith();
  assert.equal(c.mode(), 'idle');
  for (const intent of INTENTS) assert.equal(c.allows(intent), true, intent);
});

test('an in-flight request blocks everything', () => {
  const c = stateWith(['working']);
  assert.equal(c.mode(), 'working');
  for (const intent of INTENTS) assert.equal(c.allows(intent), false, intent);
});

test('Live blocks new turns and the mic, but not reset, typing cues, browsing or the activity panel', () => {
  const c = stateWith(['live']);
  assert.equal(c.mode(), 'live');
  assert.equal(c.allows('start'), false); // Enter in the text box must not send a text turn during Live
  assert.equal(c.allows('record'), false);
  assert.equal(c.allows('reset'), true);
  assert.equal(c.allows('typingCue'), true);
  assert.equal(c.allows('browse'), true);
  assert.equal(c.allows('useActivities'), true); // the Live stop button lives in the activity panel
});

test('recording blocks new turns and the panel but keeps the mic usable so it can be stopped', () => {
  const c = stateWith(['recording']);
  assert.equal(c.mode(), 'recording');
  assert.equal(c.allows('start'), false);
  assert.equal(c.allows('useActivities'), false);
  assert.equal(c.allows('typingCue'), false);
  assert.equal(c.allows('record'), true);
  assert.equal(c.allows('reset'), true);
});

test('set notifies only on real changes and rejects unknown names', () => {
  const seen = [];
  const c = createComposerState((snap) => seen.push(snap));
  c.set('working', true);
  c.set('working', true);
  c.set('working', false);
  assert.deepEqual(seen, [
    { working: true, recording: false, live: false },
    { working: false, recording: false, live: false },
  ]);
  assert.throws(() => c.set('busy', true), /unknown composer source/);
  assert.throws(() => c.allows('nope'), /unknown composer intent/);
  assert.deepEqual([...SOURCES], ['working', 'recording', 'live']);
});
