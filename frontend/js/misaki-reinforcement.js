// Verifier-gated recursive reinforcement (Levels 1 & 2), stored device-locally.
// Never grades Misaki's own prose: only deterministic checker / puzzle outcomes update weights.

export const STORAGE_KEY = 'syntaxstack.misaki.reinforce.v1';
const EPISODE_TTL_MS = 20 * 60 * 1000;
const UNSCOPED_EPISODE_TTL_MS = 10 * 60 * 1000;
const DELAYED_TRANSFER_MS = 24 * 60 * 60 * 1000;
const HALF_LIFE_MS = 14 * 24 * 60 * 60 * 1000;
const MODE_FRESHNESS_MS = 3 * HALF_LIFE_MS; // 42 days before productive proof ages out
const MAX_EFFECTIVE_TRIES = 24;

export const STRATEGIES = Object.freeze([
  'contrast_pair',
  'hint_first',
  'step_by_step',
  'vi_analogy',
  'inline_drill',
  'word_anchor',
]);
const STRATEGY_SET = new Set(STRATEGIES);

export const MODES = Object.freeze(['puzzle', 'rows', 'clinic', 'roleplay']);
const MODE_SET = new Set(MODES);
const PRODUCTIVE_MODES = new Set(['clinic', 'roleplay']);

const GRAMMAR_KEYS = new Set(
  'adjektivendungen akkusativ dativ fragen genitiv genus hoeflichkeit imperativ komparation konjugation konjunktionen modalverben nebensaetze negation perfekt plural possessiv praeteritum pronomen relativsaetze trennbare_verben v2 verb_praeposition wechselpraepositionen weil_dass zu_infinitiv'.split(' ')
);

export const ERROR_GROUP_TO_GRAMMAR = Object.freeze({
  wrong_article: 'genus',
  wrong_case: 'akkusativ',
  wrong_preposition: 'wechselpraepositionen',
  wrong_conjugation: 'konjugation',
  verb_position: 'v2',
  word_order: 'v2',
  split_particle_in_sub: 'trennbare_verben',
  sub_verb_position: 'nebensaetze',
  clause_needs_verb: 'weil_dass',
  wrong_conjunction: 'konjunktionen',
  missing_comma: 'nebensaetze',
  zu_infinitive: 'zu_infinitiv',
  negation: 'negation',
  wrong_auxiliary: 'perfekt',
  participle_position: 'perfekt',
  participle_form: 'perfekt',
  question_word: 'fragen',
  comparison_word: 'komparation',
  comparative_form: 'komparation',
  pronoun_case: 'pronomen',
  pronoun_order: 'pronomen',
  relative_pronoun: 'relativsaetze',
  adjective_ending: 'adjektivendungen',
  genitive_ending: 'genitiv',
  imperative_form: 'imperativ',
});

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
  if (tries >= MAX_EFFECTIVE_TRIES) {
    const scale = (MAX_EFFECTIVE_TRIES - 1) / tries;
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
    return !lastModeTs || (now - lastModeTs) <= MODE_FRESHNESS_MS;
  });
  const totalPasses = passedModes.reduce((acc, m) => acc + (modesObj[m]?.passes || 0), 0);
  const recentPasses = recent.filter((r) => r.ok).length;
  const recentAcc = recent.length ? recentPasses / recent.length : 0;
  const lastEvent = recent.length ? recent[recent.length - 1] : null;
  const lastTs = lastEvent?.ts || now;
  const ageMs = Math.max(0, now - lastTs);
  const decay = Math.pow(0.5, ageMs / HALF_LIFE_MS);

  const hasProductivePass = freshPassedModes.some((m) => PRODUCTIVE_MODES.has(m));
  const hasDelayedPass = Boolean(
    skill.firstPassTs && lastEvent?.ok && (lastEvent.ts - skill.firstPassTs) >= DELAYED_TRANSFER_MS
  );
  const prevPeak = skill.peakStage || 'fragile';
  let stage = 'fragile';

  if (lastEvent && !lastEvent.ok && (prevPeak === 'mastered' || prevPeak === 'transfer_due')) {
    stage = 'regressed';
  } else if (
    recent.length >= 3
    && recentAcc >= 0.8
    && ((passedModes.length >= 2 && hasProductivePass) || (hasDelayedPass && totalPasses >= 4))
  ) {
    stage = 'mastered';
  } else if (totalPasses >= 2 && recentAcc >= 0.7 && !hasProductivePass) {
    stage = 'transfer_due';
  } else if (totalPasses >= 1 && recentAcc >= 0.5) {
    stage = 'practicing';
  }

  const modeBonus = Math.min(0.15, Math.max(0, passedModes.length - 1) * 0.08);
  const volumeFactor = Math.min(1, recent.length / 4);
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
      ? age >= 0 && age <= EPISODE_TTL_MS
      : age >= 0 && age <= UNSCOPED_EPISODE_TTL_MS);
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
    } else if (age > EPISODE_TTL_MS) {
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
    existing.recent = [...(existing.recent || []), { ok: !!passed, mode: safeMode, ts: now }].slice(-8);

    const nextEval = evaluateSkill(existing, now);
    if (nextEval.stage === 'regressed' && prevEval.stage !== 'regressed') {
      existing.regressions = Math.min(99, (Number(existing.regressions) || 0) + 1);
      nextEval.regressions = existing.regressions;
    }
    if (nextEval.stage === 'mastered') {
      existing.peakStage = 'mastered';
    } else if (nextEval.stage === 'transfer_due' && existing.peakStage !== 'mastered') {
      existing.peakStage = 'transfer_due';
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
    const posterior = (row.wins + 2) / (row.tries + 4);
    const empirical = row.wins / row.tries;
    stratEntries.push({ strategy: s, wins: row.wins, tries: row.tries, posterior, empirical });
  }

  const preferred_strategies = stratEntries
    .filter((e) => e.tries >= 1.5 && e.posterior >= 0.58)
    .sort((a, b) => b.posterior - a.posterior || b.tries - a.tries)
    .slice(0, 3)
    .map((e) => e.strategy);

  const avoid_strategies = stratEntries
    .filter((e) => e.tries >= 3 && e.empirical < 0.42 && !preferred_strategies.includes(e.strategy))
    .sort((a, b) => a.empirical - b.empirical || b.tries - a.tries)
    .slice(0, 3)
    .map((e) => e.strategy);

  let explore_strategy = null;
  if (totalTries >= 2) {
    const candidates = STRATEGIES.filter((s) => !avoid_strategies.includes(s));
    candidates.sort((a, b) => (state.strategies[a]?.tries || 0) - (state.strategies[b]?.tries || 0));
    if (candidates.length && !preferred_strategies.includes(candidates[0])) {
      explore_strategy = candidates[0];
    }
  }

  const overall_stats = stratEntries
    .sort((a, b) => b.tries - a.tries)
    .slice(0, 6)
    .map(({ strategy, wins, tries }) => ({ strategy, wins, tries }));

  const per_grammar_stats = [];
  for (const [grammar, map] of Object.entries(state.byGrammar || {})) {
    if (!GRAMMAR_KEYS.has(grammar) || !map || typeof map !== 'object') continue;
    for (const [strategy, row] of Object.entries(map)) {
      if (!STRATEGY_SET.has(strategy) || !(row?.tries >= 2)) continue;
      per_grammar_stats.push({ strategy, wins: row.wins, tries: row.tries, grammar });
    }
  }
  per_grammar_stats.sort((a, b) => b.tries - a.tries || (b.wins / b.tries) - (a.wins / a.tries));
  const strategy_stats = [...overall_stats, ...per_grammar_stats.slice(0, 6)];

  const stagePriority = { regressed: 0, transfer_due: 1, fragile: 2, practicing: 3, mastered: 4 };
  const transfer_skills = Object.entries(state.skills)
    .filter(([key]) => GRAMMAR_KEYS.has(key))
    .map(([grammar, skill]) => ({ grammar, ...evaluateSkill(skill, now) }))
    .sort((a, b) => stagePriority[a.stage] - stagePriority[b.stage] || a.confidence - b.confidence || a.grammar.localeCompare(b.grammar))
    .slice(0, 16);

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
