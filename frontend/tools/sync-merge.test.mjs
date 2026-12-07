#!/usr/bin/env node
// Unit tests for the pure part of progress sync (js/sync.js). Run:  node frontend/tools/sync-merge.test.mjs
import assert from 'node:assert/strict';
import { SYNC_KEYS, mergeBlobs, cleanBlob, sameBlob, buildBlob, applyBlob, normalizeCode, formatCode } from '../js/sync.js';

let n = 0;
const test = (name, fn) => { fn(); n++; console.log('ok  ' + name); };
const blob = (keys) => ({ v: 1, keys });
const merge = (lk, rk) => mergeBlobs(blob(lk), blob(rk)).keys;

test('allowlist holds exactly the progress keys', () => {
  assert.deepEqual(SYNC_KEYS.map((s) => s.key).sort(), [
    'satz-theme', 'syntaxstack.grammar', 'syntaxstack.grammar.met', 'syntaxstack.tips.seen', 'syntaxstack.practice.listen', 'syntaxstack.practice.mistakes', 'syntaxstack.pvp.rating',
    'syntaxstack.puzzles.seen', 'syntaxstack.reviews', 'syntaxstack.rescue.highscore', 'syntaxstack.rescue.prefs', 'syntaxstack.rows.progress', 'syntaxstack.skills',
    'syntaxstack.skills.seen', 'syntaxstack.sound',
    'syntaxstack.misaki.autoplay', 'syntaxstack.misaki.body', 'syntaxstack.misaki.diary.v1', 'syntaxstack.misaki.language', 'syntaxstack.misaki.profile.v1', 'syntaxstack.misaki.reinforce.v1', 'syntaxstack.misaki.stage', 'syntaxstack.misaki.vault.v1',
    'syntaxstack.stories.v1', 'syntaxstack.daily.path.v1',
  ].sort());
});

test('keys outside the allowlist and wrong kinds are dropped', () => {
  const c = cleanBlob(blob({ 'syntaxstack.device': 'abc', 'syntaxstack.nickname': 'x', 'syntaxstack.sync': { code: 'x' }, 'syntaxstack.misaki.chat': {},
    'syntaxstack.skills': [1], 'satz-theme': 5, 'syntaxstack.reviews': { v: 1 } }));
  assert.deepEqual(Object.keys(c.keys), ['syntaxstack.reviews']);
  assert.deepEqual(cleanBlob(null), blob({}));
  assert.deepEqual(cleanBlob('x'), blob({}));
});

test('skills and grammar: the newer updatedAt wins per entry, a tie keeps local', () => {
  const k = 'syntaxstack.skills';
  const m = merge({ [k]: { a: { attempts: 1, updatedAt: 10 }, b: { attempts: 5, updatedAt: 50 }, t: { attempts: 1, updatedAt: 7 } } },
    { [k]: { a: { attempts: 9, updatedAt: 20 }, b: { attempts: 2, updatedAt: 40 }, c: { attempts: 3, updatedAt: 1 }, t: { attempts: 2, updatedAt: 7 } } });
  assert.equal(m[k].a.attempts, 9);
  assert.equal(m[k].b.attempts, 5);
  assert.equal(m[k].c.attempts, 3);
  assert.equal(m[k].t.attempts, 1);
  const g = 'syntaxstack.grammar';
  const mg = merge({ [g]: { v: 1, points: { dativ: { recent: [1, 1, 0], updatedAt: 5 } } } },
    { [g]: { v: 1, points: { dativ: { recent: [0], updatedAt: 9 }, v2: { recent: [1, 2, 'x', 0], updatedAt: 1 } } } });
  assert.deepEqual(mg[g].points.dativ.recent, [0]);
  assert.deepEqual(mg[g].points.v2.recent, [1, 0]);
  assert.equal(mg[g].v, 1);
});

test('grammar keeps only the last 10 outcomes', () => {
  const g = 'syntaxstack.grammar';
  const long = Array.from({ length: 14 }, (_, i) => i % 2);
  assert.equal(merge({ [g]: { v: 1, points: { a: { recent: long, updatedAt: 1 } } } }, {})[g].points.a.recent.length, 10);
});

test('hostile keys never reach the prototype', () => {
  const remote = JSON.parse('{"v":1,"keys":{"syntaxstack.skills":{"__proto__":{"updatedAt":1,"polluted":true},"constructor":{"updatedAt":1}}}}');
  const out = mergeBlobs(blob({}), remote);
  assert.equal(({}).polluted, undefined);
  assert.deepEqual(Object.keys(out.keys['syntaxstack.skills']), []);
});

test('reviews: later lastSeen wins, ties take the lower step, day.done is the max for the same date', () => {
  const k = 'syntaxstack.reviews';
  const it = (step, lastSeen, extra = {}) => ({ topic: 'loops', templateId: 't', tier: 1, step, due: '2030-01-01', added: 1, lastSeen, ...extra });
  const local = { v: 1, items: { a: it(1, '2030-01-02'), b: it(2, '2030-01-05'), c: it(3, '2030-01-01'), only: it(0, '2030-01-01') }, day: { date: '2030-01-05', done: 3 }, misakiDay: '2030-01-04' };
  const remote = { v: 1, items: { a: it(0, '2030-01-03'), b: it(0, '2030-01-04'), c: it(1, '2030-01-01'), bad: { step: 'x' } }, day: { date: '2030-01-05', done: 7 }, misakiDay: '2030-01-05' };
  const m = merge({ [k]: local }, { [k]: remote })[k];
  assert.equal(m.items.a.step, 0);
  assert.equal(m.items.b.step, 2);
  assert.equal(m.items.c.step, 1);
  assert.ok(m.items.only);
  assert.equal(m.items.bad, undefined);
  assert.deepEqual(m.day, { date: '2030-01-05', done: 7 });
  assert.equal(m.misakiDay, '2030-01-05');
  const later = merge({ [k]: { ...local, day: { date: '2030-01-06', done: 1 } } }, { [k]: remote })[k];
  assert.deepEqual(later.day, { date: '2030-01-06', done: 1 });
  assert.equal(m.v, 1);
});

test('reviews: an item retired on one device stays retired unless it was missed again afterwards', () => {
  const k = 'syntaxstack.reviews';
  const it = (lastSeen) => ({ topic: 'loops', templateId: 't', tier: 1, step: 2, due: '2030-01-01', added: 1, lastSeen });
  const local = { v: 1, items: {}, retired: { gone: '2030-01-10', back: '2030-01-10' }, day: { date: '2030-01-10', done: 1 } };
  const remote = { v: 1, items: { gone: it('2030-01-05'), back: it('2030-01-12'), keep: it('2030-01-01') }, retired: { bad: 7 } };
  const m = merge({ [k]: local }, { [k]: remote })[k];
  assert.equal(m.items.gone, undefined);
  assert.ok(m.items.back);
  assert.ok(m.items.keep);
  assert.deepEqual(m.retired, { gone: '2030-01-10' });
});

test('rows progress: max stars and max score per level', () => {
  const k = 'syntaxstack.rows.progress';
  const m = merge({ [k]: { d1: { stars: 3, score: 100 }, d2: { stars: 1, score: 500 } } }, { [k]: { d1: { stars: 2, score: 900 }, d3: { stars: 1, score: 5 } } })[k];
  assert.deepEqual(m, { d1: { stars: 3, score: 900 }, d2: { stars: 1, score: 500 }, d3: { stars: 1, score: 5 } });
});

test('high score: the larger one; one side missing keeps the other', () => {
  const k = 'syntaxstack.rescue.highscore';
  assert.equal(merge({ [k]: '120' }, { [k]: '900' })[k], '900');
  assert.equal(merge({ [k]: '1500' }, { [k]: '900' })[k], '1500');
  assert.equal(merge({}, { [k]: '40' })[k], '40');
});

test('practice mistakes: concatenated, deduplicated, last 40, remote first', () => {
  const k = 'syntaxstack.practice.mistakes';
  const e = (i) => ({ topic: 'loops', puzzleId: 'p' + i });
  const m = merge({ [k]: [e(1), e(2), e(9)] }, { [k]: [e(1), e(3)] })[k];
  assert.deepEqual(m.map((x) => x.puzzleId), ['p1', 'p3', 'p2', 'p9']);
  const many = merge({ [k]: Array.from({ length: 30 }, (_, i) => e(i)) }, { [k]: Array.from({ length: 30 }, (_, i) => e(100 + i)) })[k];
  assert.equal(many.length, 40);
  assert.equal(many.at(-1).puzzleId, 'p29');
});

test('seen puzzles: union, remote first and local last, no c- ids, last 500', () => {
  const k = 'syntaxstack.puzzles.seen';
  assert.deepEqual(merge({ [k]: ['a', 'b', 'x'] }, { [k]: ['r1', 'b', 'c-9', 'r2'] })[k], ['r1', 'r2', 'a', 'b', 'x']);
  assert.deepEqual(merge({ [k]: ['a'] }, {})[k], ['a']);
  assert.deepEqual(merge({}, { [k]: ['r'] })[k], ['r']);
  const many = merge({ [k]: Array.from({ length: 400 }, (_, i) => 'l' + i) }, { [k]: Array.from({ length: 400 }, (_, i) => 'r' + i) })[k];
  assert.equal(many.length, 500);
  assert.equal(many.at(-1), 'l399');
  assert.equal(many[0], 'r300');
});

test('met grammar and seen tips: union without junk, capped; opened cards stay local', () => {
  const k = 'syntaxstack.grammar.met';
  assert.deepEqual(merge({ [k]: ['v2', 'negation'] }, { [k]: ['dativ', 'v2', 5, '<b>', '__PROTO__'] })[k], ['dativ', 'v2', 'negation']);
  assert.deepEqual(merge({ 'syntaxstack.tips.seen': ['reply'] }, { 'syntaxstack.tips.seen': ['listen'] })['syntaxstack.tips.seen'], ['listen', 'reply']);
  const a = { [k]: Array.from({ length: 60 }, (_, i) => 'a' + i) };
  const b = { [k]: Array.from({ length: 60 }, (_, i) => 'b' + i) };
  const m = merge(a, b);
  assert.equal(m[k].length, 80);
  assert.deepEqual(merge(m, b)[k], m[k]);
  assert.equal(merge({ 'syntaxstack.grammar.seen': ['v2'] }, {})['syntaxstack.grammar.seen'], undefined);
});

test('prefs, theme, sound, listen: local wins when set, otherwise remote', () => {
  const m = merge({ 'satz-theme': 'dark', 'syntaxstack.rescue.prefs': { mode: 'rescue', level: 'easy' } },
    { 'satz-theme': 'light', 'syntaxstack.sound': 'off', 'syntaxstack.practice.listen': '1', 'syntaxstack.rescue.prefs': { mode: 'practice', level: 'standard' } });
  assert.equal(m['satz-theme'], 'dark');
  assert.equal(m['syntaxstack.sound'], 'off');
  assert.equal(m['syntaxstack.practice.listen'], '1');
  assert.deepEqual(m['syntaxstack.rescue.prefs'], { mode: 'rescue', level: 'easy' });
});

test('sync upgrades saved difficulties before writing and sends the new value back', () => {
  const key = 'syntaxstack.rescue.prefs';
  const remote = blob({ [key]: { mode: 'practice', level: 'advanced' } });
  const upgraded = mergeBlobs(null, remote);
  assert.deepEqual(upgraded.keys[key], { mode: 'practice', level: 'standard' });
  assert.equal(sameBlob(upgraded, remote), false);
});

test('merging is idempotent and does not change its inputs', () => {
  const a = blob({ 'syntaxstack.skills': { x: { updatedAt: 1 } }, 'syntaxstack.practice.mistakes': [{ a: 1 }], 'syntaxstack.rescue.highscore': '5' });
  const b = blob({ 'syntaxstack.skills': { y: { updatedAt: 2 } }, 'syntaxstack.practice.mistakes': [{ a: 2 }], 'syntaxstack.rescue.highscore': '9' });
  const before = JSON.stringify([a, b]);
  const m = mergeBlobs(a, b);
  assert.equal(JSON.stringify([a, b]), before);
  assert.ok(sameBlob(mergeBlobs(m, b), m));
  assert.ok(sameBlob(mergeBlobs(m, m), m));
  assert.ok(sameBlob(blob({ 'satz-theme': 'dark' }), { keys: { 'satz-theme': 'dark' }, v: 1 }));
  assert.ok(!sameBlob(a, b));
});

test('buildBlob and applyBlob only touch the allowlist', () => {
  const data = new Map([['syntaxstack.skills', '{"t":{"updatedAt":1}}'], ['satz-theme', 'dark'], ['syntaxstack.device', 'secret'], ['syntaxstack.reviews', '{broken']]);
  const storage = { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)) };
  const b = buildBlob(storage);
  assert.deepEqual(Object.keys(b.keys).sort(), ['satz-theme', 'syntaxstack.skills']);
  const wrote = applyBlob(blob({ 'satz-theme': 'dark', 'syntaxstack.sound': 'off', 'syntaxstack.device': 'evil', 'syntaxstack.sync': { code: 'x' } }), storage);
  assert.deepEqual(wrote, ['syntaxstack.sound']);
  assert.equal(data.get('syntaxstack.device'), 'secret');
  assert.equal(data.has('syntaxstack.sync'), false);
});

test('misaki reinforcement merges cleanly, drops transient pending, and is idempotent', () => {
  const rk = 'syntaxstack.misaki.reinforce.v1';
  const local = {
    v: 1,
    strategies: { contrast_pair: { wins: 3, tries: 4 } },
    byGrammar: { dativ: { contrast_pair: { wins: 2, tries: 3 } } },
    skills: { dativ: { modes: { puzzle: { passes: 2, fails: 0, lastTs: 100 } }, recent: [{ ok: true, mode: 'puzzle', ts: 100 }], peakStage: 'transfer_due', regressions: 0, firstPassTs: 50 } },
    pending: { strategy: 'contrast_pair', grammar: 'dativ', ts: 100 },
  };
  const remote = {
    v: 1,
    strategies: { contrast_pair: { wins: 1, tries: 1 }, vi_analogy: { wins: 2, tries: 2 } },
    byGrammar: { dativ: { vi_analogy: { wins: 2, tries: 2 } } },
    skills: { dativ: { modes: { clinic: { passes: 1, fails: 0, lastTs: 200 } }, recent: [{ ok: true, mode: 'clinic', ts: 200 }], peakStage: 'mastered', regressions: 1, firstPassTs: 80 } },
    pending: null,
  };
  const merged = mergeBlobs(blob({ [rk]: local }), blob({ [rk]: remote }));
  const m = merged.keys[rk];
  assert.equal(m.pending, null);
  assert.equal(m.strategies.contrast_pair.tries, 4);
  assert.equal(m.strategies.vi_analogy.tries, 2);
  assert.equal(m.skills.dativ.modes.clinic.passes, 1);
  assert.equal(m.skills.dativ.modes.puzzle.passes, 2);
  assert.equal(m.skills.dativ.peakStage, 'mastered');
  assert.equal(m.skills.dativ.regressions, 1);
  assert.equal(m.skills.dativ.firstPassTs, 50);
  assert.ok(sameBlob(merged, mergeBlobs(merged, merged)));
});

test('codes: Crockford, case and dashes ignored, O to 0, I and L to 1', () => {
  assert.equal(normalizeCode('01ab-cdef-ghjk'), '01ABCDEFGHJK');
  assert.equal(normalizeCode(' 01AB CDEF GHJK '), '01ABCDEFGHJK');
  assert.equal(normalizeCode('OIAB-CDEF-GHJL'), '01ABCDEFGH' + 'J1');
  assert.equal(normalizeCode('01AB-CDEF-GHJ'), '');
  assert.equal(normalizeCode('01AB-CDEF-GHJU'), '');
  assert.equal(normalizeCode(null), '');
  assert.equal(formatCode('01abcdefghjk'), '01AB-CDEF-GHJK');
});

console.log(`\n${n} tests passed`);
