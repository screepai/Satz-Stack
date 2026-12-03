import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { MockPvpSocket, pvpBot, pvpPolicy } from '../js/mock-pvp.js';
import { queueIncoming } from '../js/game.js';

test('mock timed landings apply the shared PvP game rules', { timeout: 2000 }, async (t) => {
  const location = globalThis.location;
  globalThis.location = { search: '?mock=1&pvpot=20' };
  t.after(() => { globalThis.location = location; });
  t.mock.method(globalThis, 'fetch', async (url) => new Response(await readFile(url)));

  const policy = await pvpPolicy();
  assert.equal(policy.overtime_at_s, 20);
  const { ticket } = await pvpBot({ level: 'beginner', nickname: 'Test' });
  const socket = new MockPvpSocket(ticket);
  t.after(() => socket.close());
  await socket.open();
  const { sim } = socket;
  const messages = [];
  const endMessage = new Promise((resolve) => {
    socket.onmessage = ({ data }) => {
      const message = JSON.parse(data);
      messages.push(message);
      if (message.t === 'end') resolve(message);
    };
  });
  sim.begin();
  sim.stop();

  sim.me.grid[0][0] = { topic: 'loops' };
  queueIncoming(sim.me, [{ topic: 'loops' }]);
  sim.sendState();
  assert.equal(sim.landTotal, policy.land_delay_s);
  sim.landAt = Date.now() - 1;
  sim.limitTick();

  assert.equal(sim.me.phase, 'play');
  assert.equal(sim.me.grid[0][0], null);
  assert.equal(sim.me.grid.at(-1).filter((cell) => cell?.bug).length, 8);

  queueIncoming(sim.me, Array.from({ length: 8 }, () => ({ topic: 'loops' })));
  sim.sendState();
  sim.landAt = Date.now() - 1;
  sim.limitTick();

  assert.equal((await endMessage).reason, 'nofit');
  assert.equal(messages.find((msg) => msg.t === 'start').overtime_at_s, 20);
  assert(messages.some((msg) => msg.t === 'state' && msg.you.land_total_s === policy.land_delay_s));
  assert.deepEqual(messages.find((msg) => msg.t === 'landed'), { t: 'landed', rows: 1, timed: true });
});
