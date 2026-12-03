import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createProgressReporter } from '../js/room-progress.js';

test('a failed final snapshot is retried after leaving the room screen', async ({ mock }) => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 10000 });
  const terminal = { score: 92, status: 'nofit', bugs_fixed: 1 };
  const writes = [];
  const reporter = createProgressReporter(async (snapshot) => {
    writes.push(snapshot);
    if (writes.length === 1) throw new Error('network unavailable');
  });
  reporter.report(terminal, true);
  await Promise.resolve();
  reporter.close();
  mock.timers.tick(2000);
  await Promise.resolve();
  assert.deepEqual(writes, [terminal, terminal]);
});

test('while a write is pending, only the newest snapshot is sent next', async () => {
  const writes = [];
  let complete;
  const reporter = createProgressReporter((snapshot) => {
    writes.push(snapshot);
    if (writes.length === 1) return new Promise((resolve) => { complete = resolve; });
    return Promise.resolve();
  });
  reporter.report({ score: 20 }, true);
  reporter.report({ score: 21 });
  reporter.report({ score: 24, status: 'nofit' }, true);
  complete();
  await Promise.resolve();
  assert.deepEqual(writes, [{ score: 20 }, { score: 24, status: 'nofit' }]);
});

test('a final update and a new run do not wait behind retries from an old snapshot', async ({ mock }) => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 10000 });
  const writes = [];
  const reporter = createProgressReporter(async (snapshot) => {
    writes.push(snapshot.score);
    if (writes.length === 1) throw new Error('network unavailable');
  });
  reporter.report({ score: 11 });
  await Promise.resolve();
  reporter.report({ score: 12, status: 'nofit' }, true);
  await Promise.resolve();
  reporter.reset();
  reporter.report({ score: 0 });
  await Promise.resolve();
  assert.deepEqual(writes, [11, 12, 0]);
});
