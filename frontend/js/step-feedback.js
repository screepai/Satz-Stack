// Stepped feedback (hint, rule, show answer): the client keeps the per-puzzle / per-row mistake counts and sends them with each check.
import { FEEDBACK_GROUPS, HABIT_GROUPS } from './feedback-groups.js';

const GROUPS = new Set(FEEDBACK_GROUPS);
const HABITS = new Set(HABIT_GROUPS);

/** After a wrong check: the diagnosed group goes up by one (3 is the last step), every other group stays. Unknown groups are never stored. */
export function bump(counts, group) {
  if (!GROUPS.has(group)) return;
  counts[group] = Math.min(3, (counts[group] || 0) + 1);
}

/** Groups found at least 3 times in the mistake history (the last 40 mistakes). */
export function habitGroups(history) {
  const n = new Map();
  for (const e of history) if (HABITS.has(e?.errorGroup)) n.set(e.errorGroup, (n.get(e.errorGroup) || 0) + 1);
  return [...n.keys()].filter((g) => n.get(g) >= 3);
}

/** The counts to send: a habitual group skips the first hint and starts at the rule. The third miss still offers the answer, as for any group. */
export function withHabits(counts, habits) {
  const out = { ...counts };
  for (const g of habits) out[g] = Math.max(1, out[g] || 0);
  return out;
}
