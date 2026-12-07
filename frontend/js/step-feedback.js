// Stepped feedback (hint, rule, show answer): the client keeps the per-puzzle / per-row mistake counts and sends them with each check.
import { FEEDBACK_GROUPS, HABIT_GROUPS } from './feedback-groups.js';
import { ERROR_GROUP_TO_GRAMMAR } from './misaki-reinforcement-vocab.js';

const GROUPS = new Set(FEEDBACK_GROUPS);
const HABITS = new Set(HABIT_GROUPS);

/** Consecutive verified passes on a group's grammar (since its last mistake) that clear habit acceleration. */
export const RECOVERY_STREAK = 3;

/** After a wrong check: the diagnosed group goes up by one (3 is the last step), every other group stays. Unknown groups are never stored. */
export function bump(counts, group) {
  if (!GROUPS.has(group)) return;
  counts[group] = Math.min(3, (counts[group] || 0) + 1);
}

function recovered(group, skills, lastMissTs, streak = RECOVERY_STREAK) {
  if (!skills || typeof skills !== 'object') return false;
  const key = ERROR_GROUP_TO_GRAMMAR[group];
  const record = key ? skills[key] : null;
  const recent = record?.recent;
  if (!Array.isArray(recent) || recent.length < streak) return false;
  const tail = recent.slice(-streak);
  if (tail.every((entry) => entry && typeof entry === 'object')) {
    return tail.every((entry) => entry.ok === true && (Number(entry.ts) || 0) >= lastMissTs);
  }
  const updatedAt = Number(record?.updatedAt) || 0;
  return (!lastMissTs || updatedAt >= lastMissTs) && tail.every((entry) => entry === 1);
}

/**
 * Groups found at least 3 times in the mistake history (the last 40 mistakes),
 * excluding groups whose mapped grammar has recovered with 3 consecutive verified passes
 * since the last recorded mistake for that group.
 */
export function habitGroups(history, skills = null) {
  const n = new Map();
  const lastTs = new Map();
  for (const e of history) {
    if (!HABITS.has(e?.errorGroup)) continue;
    n.set(e.errorGroup, (n.get(e.errorGroup) || 0) + 1);
    const ts = Number(e?.ts) || 0;
    if (ts >= (lastTs.get(e.errorGroup) || 0)) lastTs.set(e.errorGroup, ts);
  }
  return [...n.keys()].filter((g) => n.get(g) >= 3 && !recovered(g, skills, lastTs.get(g) || 0));
}

/** The counts to send: a habitual group skips the first hint and starts at the rule. The third miss still offers the answer, as for any group. */
export function withHabits(counts, habits) {
  const out = { ...counts };
  for (const g of habits) out[g] = Math.max(1, out[g] || 0);
  return out;
}
