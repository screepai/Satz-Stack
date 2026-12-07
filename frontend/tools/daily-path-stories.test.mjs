import test from 'node:test';
import assert from 'node:assert/strict';

function makeMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    clear: () => map.clear(),
  };
}

globalThis.localStorage = makeMemoryStorage();

const stories = await import('../js/stories-store.js');
const daily = await import('../js/daily-path.js');

test('Story progress records best scores, graduates A1 -> A2, and merges idempotently', () => {
  localStorage.clear();
  const rec1 = stories.pickRecommendedStory({ rowsCompletedCount: 0 });
  assert.equal(rec1.level, 'A1');

  stories.recordStoryResult('a1_baeckerei', { score: 2, total: 3, passed: true, now: 1000 });
  stories.recordStoryResult('a1_baeckerei', { score: 1, total: 3, passed: false, now: 2000 });
  const loaded = stories.loadStoryProgress();
  assert.equal(loaded.items.a1_baeckerei.bestScore, 2);
  assert.equal(loaded.items.a1_baeckerei.passed, true);
  assert.equal(loaded.items.a1_baeckerei.completions, 2);

  // With 6+ Satz Rows completed, recommender graduates directly to A2 stories
  const recA2 = stories.pickRecommendedStory({ rowsCompletedCount: 6, progress: loaded });
  assert.equal(recA2.level, 'A2');

  // Cross-device merge preserves max scores, completions, and rejects hostile keys
  const merged = stories.mergeStoryProgress(
    { v: 1, items: { a1_baeckerei: { bestScore: 2, total: 3, passed: true, completions: 1, lastAt: 1000 } } },
    JSON.parse('{"v":1,"items":{"a1_baeckerei":{"bestScore":3,"total":3,"passed":true,"completions":2,"lastAt":2000},"__proto__":{"bestScore":9,"total":9}}}'),
  );
  assert.equal(merged.items.a1_baeckerei.bestScore, 3);
  assert.equal(merged.items.a1_baeckerei.completions, 2);
  assert.equal(({}).bestScore, undefined);
});

test('Daily Guided Path adapts all 4 steps, computes active streaks, and merges across devices', () => {
  localStorage.clear();
  const plan = daily.buildDailyPlan({
    date: '2026-12-07',
    dueAnkiCount: 5,
    dueReviewCount: 0,
    rowsProgress: { d1: { stars: 3 }, d2: { stars: 2 } },
    transferSkills: [{ grammar: 'dativ', stage: 'transfer_due' }],
    leeches: ['der Tisch'],
    dailyState: {
      v: 1,
      days: {
        '2026-12-05': ['vocab', 'grammar', 'story', 'misaki'],
        '2026-12-06': ['vocab', 'grammar', 'story', 'misaki'],
      },
    },
  });

  assert.equal(plan.steps.length, 4);
  assert.equal(plan.steps[0].target.type, 'anki');
  assert.equal(plan.steps[1].target.type, 'rows');
  assert.equal(plan.steps[1].target.levelId, 'd3');
  assert.equal(plan.steps[2].target.type, 'story');
  assert.equal(plan.steps[3].target.type, 'misaki_clinic');
  assert.equal(plan.steps[3].target.grammar, 'dativ');
  // Yesterday's 2-day streak remains alive until today completes
  assert.equal(plan.streak, 2);
  assert.equal(plan.doneCount, 0);
  assert.equal(plan.nextStep.id, 'vocab');

  // Marking all 4 steps today increments streak to 3
  for (const id of daily.STEP_IDS) daily.markDailyStep(id, '2026-12-07');
  const mergedDays = daily.mergeDailyPath(
    daily.loadDailyPath(),
    {
      v: 1,
      days: {
        '2026-12-05': ['vocab', 'grammar', 'story', 'misaki'],
        '2026-12-06': ['vocab', 'grammar', 'story', 'misaki'],
      },
    },
  );
  assert.equal(daily.computeStreak(mergedDays.days, '2026-12-07'), 3);

  // Union merge on the same day combines steps from both devices idempotently
  const sameDay = daily.mergeDailyPath(
    { v: 1, days: { '2026-12-07': ['vocab', 'story'] } },
    { v: 1, days: { '2026-12-07': ['grammar', 'story'] } },
  );
  assert.deepEqual(sameDay.days['2026-12-07'], ['vocab', 'grammar', 'story']);

  // Regressed grammar uses dedicated grammar_puzzle target (distinct from Step 4 misaki_clinic)
  const regPlan = daily.buildDailyPlan({
    date: '2026-12-07',
    transferSkills: [{ grammar: 'akkusativ', stage: 'regressed' }],
  });
  assert.equal(regPlan.steps[1].target.type, 'grammar_puzzle');
  assert.equal(regPlan.steps[1].target.grammar, 'akkusativ');
});

test('Stories screen preserves keycap DOM and waits for audio end in sequential playback', async () => {
  const { readFileSync } = await import('node:fs');
  const src = readFileSync(new URL('../js/stories-screen.js', import.meta.url), 'utf8');
  assert.ok(src.includes("playBtn.querySelector('.kb-label')"), 'must update .kb-label rather than clobbering keycap DOM');
  assert.ok(src.includes('playVoiceUntilEnded'), 'sequential Play All must wait for onState(false) playback end');
  assert.ok(src.includes('visibilitychange'), 'must stop story audio when tab hides');
});
