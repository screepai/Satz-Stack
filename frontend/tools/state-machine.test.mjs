import assert from 'node:assert/strict';
import test from 'node:test';
import { createMachine } from '../js/state-machine.js';

test('createMachine enforces declared transitions and invokes onTransition only on real changes', () => {
  const seen = [];
  const fsm = createMachine({
    name: 'demo',
    initial: 'idle',
    transitions: {
      idle: ['loading'],
      loading: ['ready', 'error'],
      error: ['loading', 'idle'],
      ready: ['idle'],
    },
    onTransition: (next, prev, meta) => seen.push([prev, next, meta]),
  });

  assert.equal(fsm.state, 'idle');
  assert.equal(fsm.can('loading'), true);
  assert.equal(fsm.can('ready'), false);
  assert.equal(fsm.is('idle', 'error'), true);

  fsm.to('loading', { id: 1 });
  fsm.to('loading', { id: 2 }); // same-state no-op does not re-notify
  fsm.to('ready');
  assert.deepEqual(seen, [
    ['idle', 'loading', { id: 1 }],
    ['loading', 'ready', undefined],
  ]);

  assert.throws(() => fsm.to('error'), /illegal transition "ready" -> "error"/);
  assert.equal(fsm.tryTo('error'), false);
  assert.equal(fsm.state, 'ready');
  assert.equal(fsm.tryTo('idle'), true);
  assert.equal(fsm.state, 'idle');
});

test('createMachine validates config upfront and tracks async generation tokens', () => {
  assert.throws(() => createMachine({ name: 'bad', initial: 'ghost', transitions: { idle: [] } }), /unknown initial/);
  assert.throws(() => createMachine({ name: 'bad', initial: 'idle', transitions: { idle: ['missing'] } }), /unknown target/);

  const fsm = createMachine({
    name: 'async',
    initial: 'idle',
    transitions: { idle: ['busy'], busy: ['idle'] },
  });
  const g0 = fsm.generation;
  fsm.to('busy', null, { bump: true });
  assert.equal(fsm.stale(g0), true);
  const g1 = fsm.generation;
  assert.equal(fsm.stale(g1), false);
  fsm.bump();
  assert.equal(fsm.stale(g1), true);
  assert.deepEqual(fsm.snapshot(), { name: 'async', state: 'busy', generation: g1 + 1 });
});
