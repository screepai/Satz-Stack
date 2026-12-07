// Plays random but legal verified Satz Rows runs with the REAL frontend rules (frontend/js/rows-game.js) and prints
// one JSON trace per run: the scene ids, the move log in the format of docs/rows-verified.md, the records an honest
// client makes the server keep (served scenes with their highest hint, every checked board), and the result the
// browser computes itself (stars, score, final boards). backend/tests/test_rows_runs.py replays every trace with
// backend/app/rows_engine.py and expects the same result.
//
// Usage: node rows_play.mjs <scenes.json> [runs=200] [seed0=1]
//   scenes.json: [{ scene: <public scene>, solution: <canonical board rows>, distractors: [tile ids] }, ...]
//
// The client flow mirrors frontend/js/rows-screen.js (edit -> place/remove, run -> recordRun + onFail/onPass,
// showHint -> addHint with n = hintsShown.length + 1). The checker is replaced by an oracle: a board passes when it
// is the authored solution. The HTTP part of the test sends the same boards to the real checker.
import { readFileSync } from 'node:fs';
import * as R from '../../../frontend/js/rows-game.js';

function mulberry(a) {
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const GROUPS = ['wrong_article', 'wrong_case', 'missing_element', 'verb_position'];
const [file, runsArg = '200', seedArg = '1'] = process.argv.slice(2);
const POOL = JSON.parse(readFileSync(file, 'utf8'));

function playRun(seed) {
  const rng = mulberry(seed);
  const pick = (xs) => xs[Math.floor(rng() * xs.length)];
  const order = POOL.map((_, i) => i);
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  const count = 1 + Math.floor(rng() * 4);
  const chosen = order.slice(0, count).map((i) => POOL[i]);
  const moves = [];
  const served = [];
  const checks = [];
  const result = [];
  const boards = [];
  const stats = { checks: 0, fails: 0, hints: 0, places: 0, removes: 0, slides: 0, abandoned: 0, stars: [0, 0, 0, 0] };
  const pHint = [0, 0.15, 0.5][Math.floor(rng() * 3)];

  for (let idx = 0; idx < chosen.length; idx++) {
    const { scene, solution, distractors } = chosen[idx];
    if (idx > 0) moves.push({ t: 'next' }); // rows-screen nextRunScene
    const s = R.newState(scene, { log: moves });
    served.push({ scene_id: scene.id, hint: 0 });
    const want = JSON.stringify(solution);
    const last = idx === chosen.length - 1;
    const strategy = last && rng() < 0.2 ? 'abandon' : rng() < 0.3 ? 'perfect' : 'messy';
    let unused = null;

    const check = () => {
      const board = JSON.stringify(R.payload(s).rows);
      const passed = board === want;
      unused = passed ? distractors.filter((d) => !s.placed[d]).length : null;
      checks.push({ idx, board, passed, unused });
      R.recordRun(s);
      stats.checks++;
      if (passed) s.passed = true;
      else {
        stats.fails++;
        R.setHintContext(s, pick(GROUPS)); // onFail: the diagnosed group (a new one restarts the hint list)
      }
    };
    const hint = () => {
      const n = s.hintsShown.length + 1;
      if (n > 3) return;
      served[idx].hint = Math.max(served[idx].hint, n);
      R.addHint(s, { level: n, text: '' });
      stats.hints++;
    };
    const randomMove = () => {
      const x = rng();
      const placed = Object.keys(s.placed);
      if (x < 0.55 || !placed.length) {
        const t = pick(scene.tokens);
        const row = t.pinned && rng() < 0.7 ? t.pinned.row : Math.floor(rng() * scene.rows);
        const col = rng() < 0.5 ? R.fitCol(s, t.id, row, Math.floor(rng() * scene.cols)) : Math.floor(rng() * (scene.cols + 2)) - 1;
        if (col != null && R.place(s, t.id, row, col)) {
          stats.places++;
          if (t.pinned) stats.slides++;
        }
      } else {
        const id = pick(placed);
        if (!R.isPinned(s, id)) stats.removes++;
        R.remove(s, id); // a pinned verb is a no-op and logs nothing
      }
    };
    const buildSolution = () => {
      for (const id of Object.keys(s.placed)) R.remove(s, id);
      for (const row of solution) {
        for (const tok of row.tokens) if (R.isPinned(s, tok.id)) R.place(s, tok.id, row.row, tok.col);
      }
      for (const row of solution) {
        for (const tok of row.tokens) if (!R.isPinned(s, tok.id) && !R.place(s, tok.id, row.row, tok.col)) throw new Error('solution does not fit');
      }
    };

    if (strategy === 'perfect') {
      if (rng() < pHint) hint();
      buildSolution();
      check();
    } else {
      const rounds = Math.floor(rng() * 5);
      for (let k = 0; k < rounds && !s.passed; k++) {
        const n = 1 + Math.floor(rng() * 12);
        for (let m = 0; m < n; m++) randomMove();
        if (rng() < pHint) hint();
        if (rng() < 0.8) check();
      }
      if (strategy === 'abandon') {
        for (let m = 0; m < 6; m++) randomMove();
        stats.abandoned++;
      } else if (!s.passed) {
        if (rng() < pHint) hint();
        buildSolution();
        check();
      }
    }

    if (s.passed) {
      const stars = R.starsFor(s.runs, s.revealed ? 3 : s.hintsMax); // rows-screen onPass
      const score = R.scoreFor(stars, unused || 0);
      stats.stars[stars]++;
      result.push({ scene: scene.id, passed: true, stars, score, checks: s.runs, hints: s.hintsMax, unused: unused || 0 });
    } else {
      stats.stars[0]++;
      result.push({ scene: scene.id, passed: false, stars: 0, score: 0, checks: s.runs, hints: s.hintsMax, unused: null });
    }
    boards.push(R.payload(s).rows);
    if (!s.passed) break; // a run only moves on from a passed scene
  }
  const sum = (k) => result.reduce((a, r) => a + r[k], 0);
  return {
    seed, scenes: served.map((x) => x.scene_id), moves, served, checks, stats,
    final: { score: sum('score'), stars: sum('stars'), passed: result.filter((r) => r.passed).length, scenes: result, boards },
  };
}

const runs = Number(runsArg);
const seed0 = Number(seedArg);
const out = [];
for (let i = 0; i < runs; i++) out.push(playRun((seed0 + Math.imul(i, 2654435761)) >>> 0));
process.stdout.write(JSON.stringify(out));
