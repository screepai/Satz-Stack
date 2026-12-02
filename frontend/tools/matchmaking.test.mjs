import assert from 'node:assert/strict';
import test from 'node:test';
import { grammarMatchBand } from '../js/storage.js';

function setSkillMap(points) {
  globalThis.localStorage = { getItem: () => JSON.stringify({ v: 1, points }) };
}

test('the match hint gives each recently practiced grammar point equal weight', () => {
  const updatedAt = Date.now();
  setSkillMap({
    dativ: { recent: [0, 0, 0, 1, 1, 1, 1, 1], updatedAt },
    perfekt: { recent: [0, 0, 0, 0, 0], updatedAt },
    v2: { recent: [1, 1, 0], updatedAt },
    pronomen: { recent: [1, 1, 1, 1, 1], updatedAt: 1 },
  });
  assert.equal(grammarMatchBand(), 6);
});

test('sparse, stale, or malformed history supplies no hint', () => {
  const updatedAt = Date.now();
  setSkillMap({
    dativ: { recent: [1, 1, 1, 1, 1], updatedAt },
    perfekt: { recent: [1, 1, 1, 1, 1], updatedAt },
    v2: { recent: [1, 1, 1, 1, 1], updatedAt: 1 },
    pronomen: { recent: [true, 1, NaN], updatedAt },
  });
  assert.equal(grammarMatchBand(), null);
});
