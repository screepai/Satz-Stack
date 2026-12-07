import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal in-memory localStorage mock before importing the module.
const mem = new Map();
globalThis.localStorage = {
  getItem: (k) => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => { mem.set(k, String(v)); },
  removeItem: (k) => { mem.delete(k); },
  clear: () => { mem.clear(); },
};

const {
  STRATEGIES,
  noteTeachingMove,
  recordVerifiedOutcome,
  buildSnapshot,
  forgetReinforcement,
  getReinforcementState,
  resolveGrammarKey,
} = await import('../js/misaki-reinforcement.js');

test('resolveGrammarKey maps direct grammar keys and checker error groups', () => {
  assert.equal(resolveGrammarKey('dativ', null), 'dativ');
  assert.equal(resolveGrammarKey(null, 'wrong_article'), 'genus');
  assert.equal(resolveGrammarKey(null, 'verb_position'), 'v2');
  assert.equal(resolveGrammarKey('not_real', 'not_real'), null);
});

test('Level 1 strategy bandit scores verified outcomes and computes preferred/avoid/explore', () => {
  forgetReinforcement();
  const t0 = 1_700_000_000_000;

  // 4 successful contrast_pair episodes -> preferred
  for (let i = 0; i < 4; i++) {
    assert.equal(noteTeachingMove({ strategy: 'contrast_pair', focusGrammar: 'dativ', mode: 'clinic', now: t0 + i * 1000 }), true);
    const res = recordVerifiedOutcome({ grammar: 'dativ', mode: 'clinic', passed: true, now: t0 + i * 1000 + 500 });
    assert.equal(res.scoredStrategy, 'contrast_pair');
  }

  // 4 failing hint_first episodes -> avoid
  for (let i = 0; i < 4; i++) {
    noteTeachingMove({ strategy: 'hint_first', focusGrammar: 'dativ', mode: 'puzzle', now: t0 + 10_000 + i * 1000 });
    recordVerifiedOutcome({ grammar: 'dativ', mode: 'puzzle', passed: false, now: t0 + 10_000 + i * 1000 + 500 });
  }

  // Pending episode is consumed once (never double-counted by a second outcome without a new teaching move)
  const extra = recordVerifiedOutcome({ grammar: 'dativ', mode: 'puzzle', passed: true, now: t0 + 20_000 });
  assert.equal(extra.scoredStrategy, null);

  const snap = buildSnapshot(t0 + 20_500);
  assert.ok(snap);
  assert.ok(snap.preferred_strategies.includes('contrast_pair'));
  assert.ok(snap.avoid_strategies.includes('hint_first'));
  assert.ok(STRATEGIES.includes(snap.explore_strategy));
  assert.notEqual(snap.explore_strategy, 'hint_first');
  assert.notEqual(snap.explore_strategy, 'contrast_pair');
});

test('Level 1 expired pending teaching move is not scored', () => {
  forgetReinforcement();
  const t0 = 1_700_000_000_000;
  noteTeachingMove({ strategy: 'vi_analogy', focusGrammar: 'v2', now: t0 });
  const res = recordVerifiedOutcome({ grammar: 'v2', mode: 'puzzle', passed: true, now: t0 + 25 * 60 * 1000 });
  assert.equal(res.scoredStrategy, null);
});

test('Level 2 cross-mode transfer: puzzle -> transfer_due -> clinic -> mastered -> fail -> regressed', () => {
  forgetReinforcement();
  const t0 = 1_700_000_000_000;

  // 2 passes in puzzle mode only -> transfer_due (needs productive clinic/roleplay proof)
  recordVerifiedOutcome({ grammar: 'dativ', mode: 'puzzle', passed: true, now: t0 });
  const r2 = recordVerifiedOutcome({ grammar: 'dativ', mode: 'puzzle', passed: true, now: t0 + 1000 });
  assert.equal(r2.skill.stage, 'transfer_due');

  // 1 pass in productive clinic mode -> mastered!
  const r3 = recordVerifiedOutcome({ grammar: 'dativ', mode: 'clinic', passed: true, now: t0 + 2000 });
  assert.equal(r3.skill.stage, 'mastered');
  assert.deepEqual(r3.skill.modes.sort(), ['clinic', 'puzzle']);

  // Later failure in roleplay -> regressed with regressions=1
  const r4 = recordVerifiedOutcome({ grammar: 'dativ', mode: 'roleplay', passed: false, now: t0 + 3000 });
  assert.equal(r4.skill.stage, 'regressed');
  assert.equal(r4.skill.regressions, 1);

  const snap = buildSnapshot(t0 + 4000);
  assert.equal(snap.transfer_skills[0].grammar, 'dativ');
  assert.equal(snap.transfer_skills[0].stage, 'regressed');

  // Forget clears state cleanly
  assert.equal(forgetReinforcement(), true);
  assert.equal(buildSnapshot(t0 + 5000), null);
  assert.deepEqual(getReinforcementState().skills, {});
});

test('Level 1 never attributes an unrelated grammar outcome and serializes per-grammar stats', () => {
  forgetReinforcement();
  const t0 = 1_700_000_000_000;
  noteTeachingMove({ strategy: 'contrast_pair', focusGrammar: 'dativ', mode: 'clinic', now: t0 });
  // Unrelated grammar v2 must NOT consume or score the dativ episode
  const mismatch = recordVerifiedOutcome({ grammar: 'v2', mode: 'puzzle', passed: false, now: t0 + 1000 });
  assert.equal(mismatch.scoredStrategy, null);
  // Matching dativ outcome still scores the pending dativ episode
  const match1 = recordVerifiedOutcome({ grammar: 'dativ', mode: 'clinic', passed: true, now: t0 + 2000 });
  assert.equal(match1.scoredStrategy, 'contrast_pair');
  noteTeachingMove({ strategy: 'contrast_pair', focusGrammar: 'dativ', mode: 'clinic', now: t0 + 3000 });
  recordVerifiedOutcome({ grammar: 'dativ', mode: 'clinic', passed: true, now: t0 + 4000 });
  const snap = buildSnapshot(t0 + 5000);
  assert.ok(snap.strategy_stats.some((s) => s.grammar === 'dativ' && s.strategy === 'contrast_pair'));
});

test('Level 2 ages out stale productive passes after 42+ days', () => {
  forgetReinforcement();
  const t0 = 1_700_000_000_000;
  recordVerifiedOutcome({ grammar: 'dativ', mode: 'puzzle', passed: true, now: t0 });
  recordVerifiedOutcome({ grammar: 'dativ', mode: 'puzzle', passed: true, now: t0 + 1000 });
  recordVerifiedOutcome({ grammar: 'dativ', mode: 'clinic', passed: true, now: t0 + 2000 });
  assert.equal(buildSnapshot(t0 + 3000).transfer_skills[0].stage, 'mastered');
  const stale = buildSnapshot(t0 + 50 * 24 * 60 * 60 * 1000);
  assert.notEqual(stale.transfer_skills[0].stage, 'mastered');
});

test('Level 2 counts speaking as a productive transfer mode', () => {
  forgetReinforcement();
  const t0 = 1_700_000_000_000;
  recordVerifiedOutcome({ grammar: 'v2', mode: 'puzzle', passed: true, now: t0 });
  const r2 = recordVerifiedOutcome({ grammar: 'v2', mode: 'puzzle', passed: true, now: t0 + 1000 });
  assert.equal(r2.skill.stage, 'transfer_due');
  const r3 = recordVerifiedOutcome({ grammar: 'v2', mode: 'speaking', passed: true, now: t0 + 2000 });
  assert.equal(r3.skill.stage, 'mastered');
  assert.ok(r3.skill.modes.includes('speaking'));
});
