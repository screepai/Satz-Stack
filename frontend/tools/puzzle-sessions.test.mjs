import assert from 'node:assert/strict';
import test from 'node:test';

globalThis.location = { search: '' };
const api = await import('../js/api.js');

test('parallel play sessions keep selection, answer, hint, and explanation credentials separate', async (t) => {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (path, { body }) => {
    calls.push({ url: new URL(path, 'https://satz.example'), body: body && JSON.parse(body) });
    return Response.json({});
  });
  const room = api.createPuzzleSession({ room: { code: 'ROOM', player_token: 'learner' } });
  const run = api.createPuzzleSession({ run: { id: 'run', token: 'run-token' } });
  const duel = api.createPuzzleSession({ match: { id: 'match', token: 'match-token' } });

  await Promise.all([
    run.nextPuzzle({ kind: 'rescue', listen: true }),
    api.nextPuzzle({ kind: 'rescue', listen: true }),
    duel.submitAnswer('puzzle', { reveal: false }),
    room.getHint('puzzle', 2, { coach: true }),
    room.explainChoice('puzzle', { option_id: 'b' }),
    api.submitAnswer('practice', { option_id: 'a' }),
  ]);

  assert.deepEqual(calls.map(({ body }) => body), [
    { kind: 'rescue', run_id: 'run', run_token: 'run-token' },
    { kind: 'rescue', listen: true },
    { reveal: false, match_id: 'match', match_token: 'match-token' },
    undefined,
    { option_id: 'b', room: 'ROOM', player_token: 'learner' },
    { option_id: 'a' },
  ]);
  assert.deepEqual(Object.fromEntries(calls[3].url.searchParams), {
    level: '2', room: 'ROOM', player_token: 'learner', coach: 'true',
  });
});

test('a Listen replacement keeps its original filters even after another activity or a failed swap', async (t) => {
  const swaps = [];
  t.mock.method(globalThis, 'fetch', async (path, { body }) => {
    if (path.endsWith('/cant-listen')) {
      swaps.push(JSON.parse(body));
      if (swaps.length === 1) throw new TypeError('offline');
      return Response.json({ puzzle: { id: 'replacement' } });
    }
    return Response.json({ id: 'audio', type: 'listen' });
  });
  const rescue = api.createPuzzleSession();
  await rescue.nextPuzzle({ kind: 'rescue', topic: 'conditions', exclude_ids: ['prior'] });
  await api.nextPuzzle({ kind: 'rescue', topic: 'loops' });
  await assert.rejects(rescue.cantListen('audio'));
  await rescue.cantListen('audio');
  assert.deepEqual(swaps, Array.from({ length: 2 }, () => ({
    kind: 'rescue', topic: 'conditions', exclude_ids: ['prior'], listen_disabled: true,
  })));
});
