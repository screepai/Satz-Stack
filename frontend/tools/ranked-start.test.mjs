import assert from 'node:assert/strict';
import test from 'node:test';

globalThis.location = { search: '' };
globalThis.document = { createElement: () => ({}), addEventListener() {} };

test('a saved nickname can start a ranked Wort Rescue run', async (t) => {
  const nickname = 'Quiet Fox';
  const deviceId = 'a'.repeat(32);
  const storage = new Map([
    ['syntaxstack.nickname', nickname],
    ['syntaxstack.device', deviceId],
  ]);
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: (key) => storage.get(key) ?? null },
  });
  const { beginRun } = await import('../js/ranked.js');
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({
    run_id: 'run-1', run_token: 'token', seed: 42,
  }));

  assert.deepEqual(await beginRun({ kind: 'ranked', level: 'easy' }), {
    run: { id: 'run-1', token: 'token', seed: 42, level: 'easy', kind: 'ranked', race: null, nickname },
  });
  assert.equal(fetch.mock.callCount(), 1);
  const [path, request] = fetch.mock.calls[0].arguments;
  assert.equal(path, '/api/runs');
  assert.equal(request.method, 'POST');
  assert.deepEqual(JSON.parse(request.body), { kind: 'ranked', level: 'easy', nickname, device_id: deviceId });
});
