import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const live = read('../js/misaki-live.js');

// Every Live phase the client can emit has a view in the chat and a row in the transition table.
test('Live client phases, transitions and the chat view table stay in step', () => {
  const phases = JSON.parse(live.match(/PHASES = Object\.freeze\((\[[^\]]+\])\)/)[1].replace(/'/g, '"'));
  const transitions = live.match(/const TRANSITIONS = Object\.freeze\(\{([\s\S]*?)\}\);/)[1];
  const transitionKeys = [...transitions.matchAll(/^\s+(\w+): \[/gm)].map((m) => m[1]);
  const chat = read('../js/misaki-chat.js');
  const view = chat.match(/const LIVE_PHASE_VIEW = \{([\s\S]*?)\n\};/)[1];
  const viewKeys = [...view.matchAll(/^\s{2}(\w+): \{/gm)].map((m) => m[1]);
  assert.deepEqual([...transitionKeys].sort(), [...phases].sort());
  assert.deepEqual([...viewKeys].sort(), [...phases].sort());
  for (const targets of transitions.matchAll(/\[([^\]]*)\]/g)) {
    for (const target of targets[1].split(',').map((x) => x.trim().replace(/'/g, '')).filter(Boolean)) {
      assert.ok(phases.includes(target), `unknown phase ${target}`);
    }
  }
});

test('capture worklet registers the processor name the client loads', () => {
  const worklet = read('../js/misaki-live-capture.worklet.js');
  const name = live.match(/WORKLET_NAME = '([^']+)'/)[1];
  assert.ok(worklet.includes(`registerProcessor('${name}'`));
});
