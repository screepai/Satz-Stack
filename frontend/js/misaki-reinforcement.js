// Verifier-gated recursive reinforcement (Levels 1 & 2), stored device-locally.
// Never grades Misaki's own prose: only deterministic checker / puzzle outcomes update weights.

// Strategies, modes, stages, grammar keys and the error-group map come from the Python source (generated file).
import {
  STRATEGIES, MODES, PRODUCTIVE_MODES as PRODUCTIVE_MODE_LIST, TRANSFER_STAGES, STAGE_PRIORITY, SNAPSHOT_LIMITS,
  GRAMMAR_KEYS as GRAMMAR_KEY_LIST, ERROR_GROUP_TO_GRAMMAR,
} from './misaki-reinforcement-vocab.js';

export const STORAGE_KEY = 'syntaxstack.misaki.reinforce.v1';
const MINUTE_MS = 60 * 1000;
const DAY_MS = 24 * 60 * MINUTE_MS;

// Every tuning knob of the policy. The functions below only read this table.
export const POLICY = Object.freeze({
  episodeTtlMs: 20 * MINUTE_MS, // a teaching move earns credit for an outcome on its grammar within this window
  unscopedEpisodeTtlMs: 10 * MINUTE_MS, // ... or on any grammar, when either side has none
  delayedTransferMs: DAY_MS, // a pass this long after the first pass counts as delayed recall
  halfLifeMs: 14 * DAY_MS, // confidence halves after this long without practice
  modeFreshnessHalfLives: 3, // productive proof ages out after 3 half-lives (42 days)
  maxEffectiveTries: 24, // older evidence is scaled down past this many tries
  recentWindow: 8, // outcomes kept per grammar
  maxRegressions: 99,
  prior: { wins: 2, tries: 4 }, // Beta(2, 2): a 1/1 fluke cannot dominate immediately
  prefer: { minTries: 1.5, minPosterior: 0.58 },
  avoid: { minTries: 3, maxEmpirical: 0.42 },
  exploreAfterTries: 2,
  perGrammarMinTries: 2,
  mastery: { minModes: 2, delayedMinPasses: 4 },
  confidence: { bonusPerExtraMode: 0.08, maxModeBonus: 0.15, fullVolumeAt: 4 },
});

// Stages a skill can peak at, lowest first. Failing after reaching one of them is a regression.
const PEAK_STAGES = Object.freeze(['transfer_due', 'mastered']);

// Which kind of proof a stage needs on top of its thresholds.
const PROOFS = {
  transfer: (f) => (f.passedModes >= POLICY.mastery.minModes && f.productive)
    || (f.delayed && f.totalPasses >= POLICY.mastery.delayedMinPasses),
  not_productive: (f) => !f.productive,
};

// Checked in order after the regression check; the first matching rule sets the stage, else 'fragile'.
const STAGE_RULES = Object.freeze([
  { stage: 'mastered', minRecent: 3, minAccuracy: 0.8, proof: 'transfer' },
  { stage: 'transfer_due', minPasses: 2, minAccuracy: 0.7, proof: 'not_productive' },
  { stage: 'practicing', minPasses: 1, minAccuracy: 0.5 },
]);

function ruleMatches(rule, f) {
  return f.recentCount >= (rule.minRecent ?? 0)
    && f.totalPasses >= (rule.minPasses ?? 0)
    && f.recentAcc >= (rule.minAccuracy ?? 0)
    && (!rule.proof || PROOFS[rule.proof](f));
}

export { STRATEGIES, MODES, TRANSFER_STAGES, ERROR_GROUP_TO_GRAMMAR };
const STRATEGY_SET = new Set(STRATEGIES);
const MODE_SET = new Set(MODES);
const PRODUCTIVE_MODES = new Set(PRODUCTIVE_MODE_LIST);
const GRAMMAR_KEYS = new Set(GRAMMAR_KEY_LIST);

function emptyState() {
  return {
    v: 1,
    strategies: {},       // strategy -> { wins, tries }
    byGrammar: {},        // grammar -> { strategy -> { wins, tries } }
    skills: {},           // grammar -> { modes, recent, peakStage, regressions, firstPassTs }
    pending: null,        // { strategy, grammar, mode, ts }
  };
}

function loadState() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (raw && raw.v === 1 && typeof raw === 'object') {
      return {
        v: 1,
        strategies: raw.strategies && typeof raw.strategies === 'object' ? raw.strategies : {},
        byGrammar: raw.byGrammar && typeof raw.byGrammar === 'object' ? raw.byGrammar : {},
        skills: raw.skills && typeof raw.skills === 'object' ? raw.skills : {},
        pending: raw.pending && typeof raw.pending === 'object' ? raw.pending : null,
      };
    }
  } catch {
    /* storage unavailable or corrupt */
  }
  return emptyState();
}

function saveState(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

export function forgetReinforcement() {
  try {
    localStorage.removeItem(STORAGE_KEY);
    return true;
  } catch {
    return false;
  }
}

export function getReinforcementState() {
  return loadState();
}

export function resolveGrammarKey(grammar, errorGroup) {
  if (typeof grammar === 'string' && GRAMMAR_KEYS.has(grammar)) return grammar;
  if (typeof errorGroup === 'string') {
    const mapped = ERROR_GROUP_TO_GRAMMAR[errorGroup.trim()];
    if (mapped && GRAMMAR_KEYS.has(mapped)) return mapped;
  }
  return null;
}

function bumpBeta(bucket, passed) {
  let wins = Number(bucket?.wins) || 0;
  let tries = Number(bucket?.tries) || 0;
  if (tries >= POLICY.maxEffectiveTries) {
    const scale = (POLICY.maxEffectiveTries - 1) / tries;
    wins *= scale;
    tries *= scale;
  }
  wins += passed ? 1 : 0;
  tries += 1;
  return { wins: Math.round(wins * 100) / 100, tries: Math.round(tries * 100) / 100 };
}

/** Open a pending teaching episode after a non-local Misaki reply. */
export function noteTeachingMove({ strategy, focusGrammar = null, mode = 'puzzle', now = Date.now() } = {}) {
  if (!STRATEGY_SET.has(strategy)) return false;
  const grammar = resolveGrammarKey(focusGrammar, null);
  const safeMode = MODE_SET.has(mode) ? mode : 'puzzle';
  const state = loadState();
  state.pending = { strategy, grammar, mode: safeMode, ts: now };
  return saveState(state);
}

function evaluateSkill(skill, now) {
  const recent = Array.isArray(skill.recent) ? skill.recent : [];
  const modesObj = skill.modes && typeof skill.modes === 'object' ? skill.modes : {};
  const activeModes = MODES.filter((m) => (modesObj[m]?.passes || 0) + (modesObj[m]?.fails || 0) > 0);
  const passedModes = MODES.filter((m) => (modesObj[m]?.passes || 0) > 0);
  const freshPassedModes = passedModes.filter((m) => {
    const lastModeTs = Number(modesObj[m]?.lastTs) || 0;
    return !lastModeTs || (now - lastModeTs) <= POLICY.modeFreshnessHalfLives * POLICY.halfLifeMs;
  });
  const totalPasses = passedModes.reduce((acc, m) => acc + (modesObj[m]?.passes || 0), 0);
  const recentPasses = recent.filter((r) => r.ok).length;
  const recentAcc = recent.length ? recentPasses / recent.length : 0;
  const lastEvent = recent.length ? recent[recent.length - 1] : null;
  const lastTs = lastEvent?.ts || now;
  const ageMs = Math.max(0, now - lastTs);
  const decay = Math.pow(0.5, ageMs / POLICY.halfLifeMs);

  const hasProductivePass = freshPassedModes.some((m) => PRODUCTIVE_MODES.has(m));
  const hasDelayedPass = Boolean(
    skill.firstPassTs && lastEvent?.ok && (lastEvent.ts - skill.firstPassTs) >= POLICY.delayedTransferMs
  );
  const prevPeak = skill.peakStage || 'fragile';
  const facts = {
    recentCount: recent.length,
    recentAcc,
    totalPasses,
    passedModes: passedModes.length,
    productive: hasProductivePass,
    delayed: hasDelayedPass,
  };
  const stage = lastEvent && !lastEvent.ok && PEAK_STAGES.includes(prevPeak)
    ? 'regressed'
    : STAGE_RULES.find((rule) => ruleMatches(rule, facts))?.stage || 'fragile';

  const { bonusPerExtraMode, maxModeBonus, fullVolumeAt } = POLICY.confidence;
  const modeBonus = Math.min(maxModeBonus, Math.max(0, passedModes.length - 1) * bonusPerExtraMode);
  const volumeFactor = Math.min(1, recent.length / fullVolumeAt);
  const rawConfidence = Math.min(1, Math.max(0, (recentAcc * volumeFactor + modeBonus) * decay));

  return {
    stage,
    confidence: Math.round(rawConfidence * 100) / 100,
    modes: activeModes,
    regressions: Number(skill.regressions) || 0,
  };
}

/**
 * Record one deterministic checker-verified outcome (from inline puzzle, Rescue, Rows, Clinic, or Roleplay).
 * Returns `{ scoredStrategy, grammar, skill }` for optional telemetry / testing.
 */
export function recordVerifiedOutcome({
  grammar = null,
  errorGroup = null,
  mode = 'puzzle',
  passed = false,
  now = Date.now(),
} = {}) {
  const safeMode = MODE_SET.has(mode) ? mode : 'puzzle';
  const resolvedGrammar = resolveGrammarKey(grammar, errorGroup);
  const state = loadState();
  let scoredStrategy = null;

  // Level 1: score pending strategy episode if still fresh and grammar-compatible.
  // Never attribute an outcome for grammar B to a teaching move targeting grammar A.
  if (state.pending && STRATEGY_SET.has(state.pending.strategy)) {
    const age = now - (Number(state.pending.ts) || 0);
    const pendingGrammar = state.pending.grammar || null;
    const grammarMismatch = Boolean(pendingGrammar && resolvedGrammar && pendingGrammar !== resolvedGrammar);
    const matchesGrammar = Boolean(pendingGrammar && resolvedGrammar && pendingGrammar === resolvedGrammar);
    const withinWindow = !grammarMismatch && (matchesGrammar
      ? age >= 0 && age <= POLICY.episodeTtlMs
      : age >= 0 && age <= POLICY.unscopedEpisodeTtlMs);
    if (withinWindow) {
      const strat = state.pending.strategy;
      state.strategies[strat] = bumpBeta(state.strategies[strat], !!passed);
      const targetGrammar = resolvedGrammar || pendingGrammar;
      if (targetGrammar && GRAMMAR_KEYS.has(targetGrammar)) {
        const gramMap = state.byGrammar[targetGrammar] || {};
        gramMap[strat] = bumpBeta(gramMap[strat], !!passed);
        state.byGrammar[targetGrammar] = gramMap;
      }
      scoredStrategy = strat;
      state.pending = null;
    } else if (age > POLICY.episodeTtlMs) {
      state.pending = null;
    }
  }

  // Level 2: update cross-mode recursive mastery & transfer graph.
  let evaluated = null;
  if (resolvedGrammar) {
    const existing = state.skills[resolvedGrammar] || {
      modes: {},
      recent: [],
      peakStage: 'fragile',
      regressions: 0,
      firstPassTs: null,
    };
    const prevEval = evaluateSkill(existing, now);
    const mStat = existing.modes[safeMode] || { passes: 0, fails: 0, lastTs: 0 };
    if (passed) {
      mStat.passes += 1;
      if (!existing.firstPassTs) existing.firstPassTs = now;
    } else {
      mStat.fails += 1;
    }
    mStat.lastTs = now;
    existing.modes[safeMode] = mStat;
    existing.recent = [...(existing.recent || []), { ok: !!passed, mode: safeMode, ts: now }].slice(-POLICY.recentWindow);

    const nextEval = evaluateSkill(existing, now);
    if (nextEval.stage === 'regressed' && prevEval.stage !== 'regressed') {
      existing.regressions = Math.min(POLICY.maxRegressions, (Number(existing.regressions) || 0) + 1);
      nextEval.regressions = existing.regressions;
    }
    // The peak only ever rises (PEAK_STAGES order).
    if (PEAK_STAGES.indexOf(nextEval.stage) > PEAK_STAGES.indexOf(existing.peakStage)) {
      existing.peakStage = nextEval.stage;
    }
    state.skills[resolvedGrammar] = existing;
    evaluated = nextEval;
  }

  saveState(state);
  reportAnonymizedOutcome({
    mode: safeMode,
    grammar: resolvedGrammar,
    error_group: typeof errorGroup === 'string' && errorGroup.trim() ? errorGroup.trim() : null,
    strategy: scoredStrategy,
    passed: !!passed,
  });
  return { scoredStrategy, grammar: resolvedGrammar, skill: evaluated };
}

function reportAnonymizedOutcome(payload) {
  if (!payload.grammar && !payload.error_group && !payload.strategy) return;
  if (typeof fetch !== 'function' || typeof globalThis.location?.origin !== 'string') return;
  try {
    void fetch('/api/misaki/reinforce/outcome', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      keepalive: true,
    }).catch(() => {});
  } catch {
    /* telemetry is strictly best-effort */
  }
}

/** Build the compact ReinforcementSnapshot sent in `POST /api/misaki/chat` context. */
export function buildSnapshot(now = Date.now()) {
  const state = loadState();
  const stratEntries = [];
  let totalTries = 0;

  for (const s of STRATEGIES) {
    const row = state.strategies[s];
    if (!row || !(row.tries > 0)) continue;
    totalTries += row.tries;
    // Beta(2, 2) prior prevents 1/1 flukes from dominating immediately.
    const posterior = (row.wins + POLICY.prior.wins) / (row.tries + POLICY.prior.tries);
    const empirical = row.wins / row.tries;
    stratEntries.push({ strategy: s, wins: row.wins, tries: row.tries, posterior, empirical });
  }

  const preferred_strategies = stratEntries
    .filter((e) => e.tries >= POLICY.prefer.minTries && e.posterior >= POLICY.prefer.minPosterior)
    .sort((a, b) => b.posterior - a.posterior || b.tries - a.tries)
    .slice(0, SNAPSHOT_LIMITS.preferred_strategies)
    .map((e) => e.strategy);

  const avoid_strategies = stratEntries
    .filter((e) => e.tries >= POLICY.avoid.minTries && e.empirical < POLICY.avoid.maxEmpirical && !preferred_strategies.includes(e.strategy))
    .sort((a, b) => a.empirical - b.empirical || b.tries - a.tries)
    .slice(0, SNAPSHOT_LIMITS.avoid_strategies)
    .map((e) => e.strategy);

  let explore_strategy = null;
  if (totalTries >= POLICY.exploreAfterTries) {
    const candidates = STRATEGIES.filter((s) => !avoid_strategies.includes(s));
    candidates.sort((a, b) => (state.strategies[a]?.tries || 0) - (state.strategies[b]?.tries || 0));
    if (candidates.length && !preferred_strategies.includes(candidates[0])) {
      explore_strategy = candidates[0];
    }
  }

  const statsPerKind = SNAPSHOT_LIMITS.strategy_stats / 2; // half overall, half per grammar
  const overall_stats = stratEntries
    .sort((a, b) => b.tries - a.tries)
    .slice(0, statsPerKind)
    .map(({ strategy, wins, tries }) => ({ strategy, wins, tries }));

  const per_grammar_stats = [];
  for (const [grammar, map] of Object.entries(state.byGrammar || {})) {
    if (!GRAMMAR_KEYS.has(grammar) || !map || typeof map !== 'object') continue;
    for (const [strategy, row] of Object.entries(map)) {
      if (!STRATEGY_SET.has(strategy) || !(row?.tries >= POLICY.perGrammarMinTries)) continue;
      per_grammar_stats.push({ strategy, wins: row.wins, tries: row.tries, grammar });
    }
  }
  per_grammar_stats.sort((a, b) => b.tries - a.tries || (b.wins / b.tries) - (a.wins / a.tries));
  const strategy_stats = [...overall_stats, ...per_grammar_stats.slice(0, statsPerKind)];

  const transfer_skills = Object.entries(state.skills)
    .filter(([key]) => GRAMMAR_KEYS.has(key))
    .map(([grammar, skill]) => ({ grammar, ...evaluateSkill(skill, now) }))
    .sort((a, b) => STAGE_PRIORITY[a.stage] - STAGE_PRIORITY[b.stage] || a.confidence - b.confidence || a.grammar.localeCompare(b.grammar))
    .slice(0, SNAPSHOT_LIMITS.transfer_skills);

  if (!preferred_strategies.length && !avoid_strategies.length && !explore_strategy && !strategy_stats.length && !transfer_skills.length) {
    return null;
  }
  return {
    preferred_strategies,
    avoid_strategies,
    ...(explore_strategy ? { explore_strategy } : {}),
    strategy_stats,
    transfer_skills,
  };
}
