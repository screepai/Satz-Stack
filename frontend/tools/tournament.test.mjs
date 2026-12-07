import assert from 'node:assert/strict';
import test from 'node:test';
import {
  attemptGate, attemptLabel, fairRoundShown, clearAttemptMarker, clockOffset, countdownStep, createLeftCounter, cutoffAt, flaggedCount, fmtClock,
  improvedPercent, markAttemptOpen, moveLabel, podiumGroups, projectorRows, roundClock, secondsLeft, serverNow, takeLostMarker, timerTone,
} from '../js/tournament-logic.js';
import * as L from '../js/tournament-logic.js';

const memoryStore = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
};

test('the clock offset turns the device clock into server time', () => {
  // the device is 5 s behind the server
  const off = clockOffset(1000.5, 995_500);
  assert.equal(off, 5000);
  assert.equal(serverNow(off, 996_000), 1001);
  // a device that is ahead gives a negative offset
  assert.equal(clockOffset(100, 103_000), -3000);
});

test('seconds left round up and never go negative; the clock reads mm:ss', () => {
  assert.equal(secondsLeft(100, 99.2), 1);
  assert.equal(secondsLeft(100, 100.4), 0);
  assert.equal(fmtClock(0), '0:00');
  assert.equal(fmtClock(9.2), '0:10');
  assert.equal(fmtClock(300), '5:00');
  assert.equal(fmtClock(61), '1:01');
  assert.equal(fmtClock(-3), '0:00');
});

test('the timer goes yellow at 60 s and red at 10 s', () => {
  assert.equal(timerTone(300), 'ok');
  assert.equal(timerTone(61), 'ok');
  assert.equal(timerTone(60), 'warn');
  assert.equal(timerTone(11), 'warn');
  assert.equal(timerTone(10), 'crit');
  assert.equal(timerTone(0), 'crit');
});

test('the countdown shows 3, 2, 1 and then LOS (0) as the start passes', () => {
  assert.equal(countdownStep(100, 90), null);
  assert.equal(countdownStep(100, 97.01), 3);
  assert.equal(countdownStep(100, 97.9), 3);
  assert.equal(countdownStep(100, 98.2), 2);
  assert.equal(countdownStep(100, 99.5), 1);
  assert.equal(countdownStep(100, 100), 0);
  assert.equal(countdownStep(100, 105), 0);
});

test('a blur followed by hidden within one second counts once, in either order', () => {
  const c = createLeftCounter();
  assert.equal(c.event('blur', 0), true);
  assert.equal(c.event('hidden', 300), false);
  assert.equal(c.count, 1);
  // coming back and leaving again later is a new departure
  assert.equal(c.event('hidden', 5000), true);
  assert.equal(c.event('blur', 5100), false);
  assert.equal(c.count, 2);
});

test('a blur and a hidden more than a second apart are two departures; repeats of one kind each count', () => {
  const c = createLeftCounter();
  c.event('blur', 0);
  assert.equal(c.event('hidden', 1500), true);
  assert.equal(c.count, 2);
  c.event('blur', 10_000);
  c.event('blur', 10_200); // two blurs in a row (focus came back in between): both are real
  assert.equal(c.count, 4);
});

test('one merge pairs exactly two events: a third event inside the window is counted', () => {
  const c = createLeftCounter();
  c.event('blur', 0);
  c.event('hidden', 100); // merged with the blur
  assert.equal(c.event('blur', 200), true); // a new blur: the hidden was already part of a pair
  assert.equal(c.count, 2);
});

test('reset starts a new attempt from zero', () => {
  const c = createLeftCounter();
  c.event('hidden', 0);
  c.reset();
  assert.equal(c.count, 0);
  assert.equal(c.event('blur', 10), true);
});

const round = (over = {}) => ({ state: 'round', round_no: 1, starts_at: 1000, ends_at: 1300, you: { attempts_left: 4 }, ...over });

test('an attempt can start from 3 s before the start until 30 s before the end', () => {
  assert.deepEqual(attemptGate(round(), 997), { ok: true });
  assert.deepEqual(attemptGate(round(), 1100), { ok: true });
  assert.deepEqual(attemptGate(round(), 1269.9), { ok: true });
  assert.equal(attemptGate(round(), 1270).reason, 'cutoff');
  assert.equal(attemptGate(round(), 1299).reason, 'cutoff');
  assert.equal(attemptGate(round(), 1300).reason, 'closed');
  assert.equal(attemptGate(round(), 990).reason, 'early');
});

test('the cut-off is ends_at minus 30 s', () => {
  assert.equal(cutoffAt(1300), 1270);
});

test('no attempts left, a closed round or another state all block a start', () => {
  assert.equal(attemptGate(round({ you: { attempts_left: 0 } }), 1100).reason, 'cap');
  assert.equal(attemptGate(round({ state: 'results' }), 1100).reason, 'closed');
  assert.equal(attemptGate(null, 1100).reason, 'closed');
  // unknown attempts_left does not block (the server answers 409 if the cap is used)
  assert.deepEqual(attemptGate(round({ you: {} }), 1100), { ok: true });
});

test('the round clock tells before, live and closing', () => {
  assert.equal(roundClock(round(), 999), 'before');
  assert.equal(roundClock(round(), 1000), 'live');
  assert.equal(roundClock(round(), 1299.9), 'live');
  assert.equal(roundClock(round(), 1300), 'closing');
});

test('attempt label uses what the server says is left, else the cap of five', () => {
  assert.deepEqual(attemptLabel(2, 3), { no: 2, total: 5 });
  assert.deepEqual(attemptLabel(1, undefined), { no: 1, total: 5 });
  assert.deepEqual(attemptLabel(3, 1), { no: 3, total: 4 });
});

test('the reload marker is found only in the same room and round, and is always cleared', () => {
  const s = memoryStore();
  markAttemptOpen(s, { code: 'ABCDE', round_no: 2 });
  assert.equal(takeLostMarker(s, { code: 'ABCDE', round_no: 2 }), true);
  assert.equal(takeLostMarker(s, { code: 'ABCDE', round_no: 2 }), false); // taken once

  markAttemptOpen(s, { code: 'ABCDE', round_no: 2 });
  assert.equal(takeLostMarker(s, { code: 'ABCDE', round_no: 3 }), false); // a later round: no toast
  assert.equal(s.getItem('syntaxstack.tournament.open'), null);

  markAttemptOpen(s, { code: 'ABCDE', round_no: 1 });
  assert.equal(takeLostMarker(s, { code: 'ZZZZZ', round_no: 1 }), false);

  markAttemptOpen(s, { code: 'ABCDE', round_no: 1 });
  clearAttemptMarker(s); // the attempt ended normally
  assert.equal(takeLostMarker(s, { code: 'ABCDE', round_no: 1 }), false);
});

test('storage that throws never breaks the game', () => {
  const broken = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); }, removeItem() { throw new Error('blocked'); } };
  markAttemptOpen(broken, { code: 'ABCDE', round_no: 1 });
  clearAttemptMarker(broken);
  assert.equal(takeLostMarker(broken, { code: 'ABCDE', round_no: 1 }), false);
});

test('movement labels use arrows for up and down and a dash for no change', () => {
  assert.equal(moveLabel(2), '▲2');
  assert.equal(moveLabel(-1), '▼1');
  assert.equal(moveLabel(0), '–');
  assert.equal(moveLabel(undefined), '–');
});

test('projector rows drop voided players and stop at ten', () => {
  const list = Array.from({ length: 14 }, (_, i) => ({ rank: i + 1, nickname: 'P' + i, voided: i === 2 }));
  const rows = projectorRows(list);
  assert.equal(rows.length, 10);
  assert.ok(!rows.some((r) => r.voided));
  assert.deepEqual(projectorRows(null), []);
});

test('players who share a place stand on the same podium step', () => {
  const g = podiumGroups([{ rank: 1, nickname: 'A' }, { rank: 1, nickname: 'B' }, { rank: 3, nickname: 'C' }, { rank: 4, nickname: 'D' }]);
  assert.equal(g[1].length, 2);
  assert.equal(g[2].length, 0);
  assert.equal(g[3].length, 1);
});

test('the fair-play button counts flagged players, not flags', () => {
  const fair = [
    { player_id: 'a', rounds: [{ round_no: 1, left: 2, fast: 0, voided: false }, { round_no: 2, left: 1, fast: 3, voided: false }] },
    { player_id: 'b', rounds: [{ round_no: 1, left: 0, fast: 0, voided: false }] },
    { player_id: 'c', rounds: [{ round_no: 2, left: 0, fast: 0, voided: true }] },
  ];
  assert.equal(flaggedCount(fair), 2);
  assert.equal(flaggedCount(undefined), 0);
});

test('most_improved percentile fraction converts to whole percentage points', () => {
  assert.equal(improvedPercent(1.0), 100);
  assert.equal(improvedPercent(0.5), 50);
  assert.equal(improvedPercent(0.333), 33);
  assert.equal(improvedPercent(0), 0);
});

test('the fair-play panel offers a void for every player of the round on the results screen', () => {
  const plain = { round_no: 2, left: 0, fast: 0, voided: false };
  // on round 2's results screen an unflagged player can still be voided (spec section 7.4)
  assert.equal(fairRoundShown(plain, 'results', 2), true);
  // an unflagged earlier round stays out of the list, so the panel does not grow with every round
  assert.equal(fairRoundShown({ ...plain, round_no: 1 }, 'results', 2), false);
  // flagged or voided rounds are always listed
  assert.equal(fairRoundShown({ ...plain, round_no: 1, left: 1 }, 'results', 2), true);
  assert.equal(fairRoundShown({ ...plain, round_no: 1, fast: 2 }, 'round', 2), true);
  assert.equal(fairRoundShown({ ...plain, round_no: 1, voided: true }, 'done', 2), true);
  // during a live round, in the lobby and after done only signals are listed
  assert.equal(fairRoundShown(plain, 'round', 2), false);
  assert.equal(fairRoundShown(plain, 'done', 2), false);
});

test('team checks match the server: placed before round 1, then at least two per team', () => {
  const t = (count, ...teams) => ({ count, members: teams.map((team, i) => ({ player_id: 'p' + i, team })) });
  assert.deepEqual(L.teamSizes(t(3, 1, 1, 2, null)), { sizes: { 1: 2, 2: 1, 3: 0 }, unplaced: 1 });
  assert.equal(L.teamProblem(null, 0), null);
  assert.match(L.teamProblem(t(2, 1, 1, 2, null), 0), /^Còn 1 học sinh chưa có đội/);
  assert.match(L.teamProblem(t(2, 1, 1, 2), 0), /dùng ít đội hơn/);
  assert.match(L.teamProblem(t(2, 1, 1, 1, 2), 1), /đội đang thiếu/);
  assert.equal(L.teamProblem(t(2, 1, 1, 2, 2, 1), 0), null);                 // 3 and 2: odd numbers are fine
});

test('finalist picker keeps locked leaders, prunes stale ids and swaps optional picks smoothly', () => {
  const pool = [{ player_id: 'a' }, { player_id: 'b' }, { player_id: 'c' }, { player_id: 'd' }];
  // lone leader 'a' is always included, stale 'z' is dropped
  assert.deepEqual(L.syncFinalPick(pool, ['a'], ['z']), ['a']);
  assert.deepEqual(L.syncFinalPick(pool, ['a'], ['b', 'c']), ['a', 'b']);
  // toggling locked 'a' does nothing
  assert.deepEqual(L.toggleFinalPick(pool, ['a'], ['a', 'b'], 'a'), ['a', 'b']);
  // tapping 'c' while ['a', 'b'] are picked swaps the optional slot to 'c'
  assert.deepEqual(L.toggleFinalPick(pool, ['a'], ['a', 'b'], 'c'), ['a', 'c']);
  // tapping 'c' again unselects it
  assert.deepEqual(L.toggleFinalPick(pool, ['a'], ['a', 'c'], 'c'), ['a']);
  // three-way tie for first (must = []): tapping a third candidate replaces the oldest pick
  assert.deepEqual(L.toggleFinalPick(pool, [], ['a', 'b'], 'c'), ['b', 'c']);
});
