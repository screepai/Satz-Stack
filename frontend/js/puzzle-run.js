// Runs a short sequence of puzzles one after another in the standalone puzzle panel (no penalties). Shared by the review
// session (review-session.js) and the grammar practice run (skills.js); each caller keeps its own loading, titles and summary.
import { openPuzzle } from './puzzle-modal.js';
import { changed as syncChanged } from './sync-ui.js';

/**
 * @param {Array} steps                       what to run (review items, or just the numbers 0..n-1)
 * @param {object} o
 * @param {(step, i) => Promise<{puzzle, intro?, introSource?}>} o.load   gets the puzzle for a step; a throw skips the step
 * @param {(v, step, i) => object} o.open     options for openPuzzle (title, tag, closeLabel, ...); v = what load returned
 * @param {(error, step, i) => (boolean|void)} [o.onLoadError]   return true to stop the whole run
 * @param {(step, res, v, i) => void} [o.onAnswered]              called after each answered puzzle (res = the openPuzzle result)
 * @returns {Promise<{asked: number, right: number}>}  a puzzle closed before it was answered ends the run and is not counted
 */
export async function runPuzzles(steps, { load, open, onLoadError, onAnswered }) {
  let asked = 0;
  let right = 0;
  try {
    for (let i = 0; i < steps.length; i++) {
      let v;
      try {
        v = await load(steps[i], i);
      } catch (e) {
        if (onLoadError?.(e, steps[i], i)) break;
        continue;
      }
      const res = await openPuzzle({ penalties: false, standalone: true, intro: v.intro || '', introSource: v.introSource || 'canned', ...open(v, steps[i], i) });
      if (!res.response) break;
      asked++;
      if (res.correct) right++;
      onAnswered?.(steps[i], res, v, i);
    }
  } finally {
    if (asked) syncChanged(); // progress changed: let a linked device sync it
  }
  return { asked, right };
}
