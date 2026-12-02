// Stepped feedback (hint, rule, show answer): the client keeps the per-puzzle / per-row mistake counts and sends them with each check.
// The server only accepts these group names in `mistake_counts` (backend/app/checker.py PRIORITY, plus the two find-the-error groups); anything else is a 422.
const GROUPS = new Set([
  'empty', 'missing_comma', 'clause_needs_verb', 'split_particle_in_sub', 'sub_verb_position', 'zu_infinitive', 'missing_element', 'verb_position',
  'word_order', 'negation', 'wrong_auxiliary', 'participle_position', 'participle_form', 'extra_word', 'wrong_preposition', 'question_word',
  'wrong_conjunction', 'comparison_word', 'wrong_case', 'pronoun_case', 'relative_pronoun', 'pronoun_order', 'wrong_article', 'adjective_ending',
  'genitive_ending', 'comparative_form', 'wrong_conjugation', 'imperative_form', 'wrong_meaning', 'unchanged_transform', 'wrong_line', 'wrong_fix',
]);

/** After a wrong check: the diagnosed group goes up by one (3 is the last step), every other group stays. Unknown groups are never stored. */
export function bump(counts, group) {
  if (!GROUPS.has(group)) return;
  counts[group] = Math.min(3, (counts[group] || 0) + 1);
}

const NO_HABIT = new Set(['empty', 'unchanged_transform', 'wrong_line', 'wrong_fix']); // these say nothing about a grammar habit

/** Groups found at least 3 times in the mistake history (the last 40 mistakes). */
export function habitGroups(history) {
  const n = new Map();
  for (const e of history) if (GROUPS.has(e?.errorGroup) && !NO_HABIT.has(e.errorGroup)) n.set(e.errorGroup, (n.get(e.errorGroup) || 0) + 1);
  return [...n.keys()].filter((g) => n.get(g) >= 3);
}

/** The counts to send: a habitual group skips the first hint and starts at the rule. The third miss still offers the answer, as for any group. */
export function withHabits(counts, habits) {
  const out = { ...counts };
  for (const g of habits) out[g] = Math.max(1, out[g] || 0);
  return out;
}
