// Progress sync, pure part: which browser keys travel, how two copies merge, and the code format. No DOM, no network,
// so it runs under node (frontend/tools/sync-merge.test.mjs). The screen and the auto sync are in sync-ui.js.
//
// Blob = { v: 1, keys: { [localStorage key]: value } }. JSON keys travel as objects, plain keys as strings.
// Only the allowlist below is ever read or written: device ids, nicknames, tokens, tickets, room / run state,
// Misaki chat and the sync key itself are not in it. The server copy is untrusted input (the code is a bearer secret),
// so every value is checked against its kind before it is merged or written.
import { MAX_ITEMS } from './reviews.js';
import { RESCUE_PREFS_KEY, upgradeStoredDifficulty } from './storage.js';
import { mergeVault } from './misaki-vault.js';
import { mergeDiary } from './misaki-diary.js';
import { mergeStoryProgress } from './stories-store.js';
import { mergeDailyPath } from './daily-path.js';

const isObj = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : 0);
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const BAD_KEY = new Set(['__proto__', 'constructor', 'prototype']);
const keysOf = (...objs) => [...new Set(objs.flatMap((o) => (isObj(o) ? Object.keys(o) : [])))].filter((k) => !BAD_KEY.has(k));

/** Entries keyed by id: the one with the newer `updatedAt` wins, a tie keeps the local one. */
function byUpdated(a, b) {
  const out = {};
  for (const k of keysOf(a, b)) {
    const ea = isObj(a) && own(a, k) && isObj(a[k]) ? a[k] : null;
    const eb = isObj(b) && own(b, k) && isObj(b[k]) ? b[k] : null;
    out[k] = ea && eb ? (num(eb.updatedAt) > num(ea.updatedAt) ? eb : ea) : ea || eb;
    if (!out[k]) delete out[k];
  }
  return out;
}

const localOrRemote = (a, b) => (a !== undefined ? a : b);

function mergeSkillsSeen(a, b) {
  const out = {};
  for (const k of keysOf(a, b)) {
    const v = Math.max(num(isObj(a) ? a[k] : 0), num(isObj(b) ? b[k] : 0));
    out[k] = v;
  }
  return out;
}

function mergeGrammar(a, b) {
  const points = byUpdated(isObj(a) ? a.points : null, isObj(b) ? b.points : null);
  for (const [k, p] of Object.entries(points)) {
    const recent = (Array.isArray(p.recent) ? p.recent : []).filter((x) => x === 0 || x === 1).slice(-10);
    points[k] = { recent, updatedAt: num(p.updatedAt) };
  }
  return { v: 1, points };
}

function mergeReviews(a, b) {
  const A = isObj(a) ? a : {};
  const B = isObj(b) ? b : {};
  const ok = (it) => isObj(it) && typeof it.due === 'string' && Number.isInteger(it.step);
  const AI = isObj(A.items) ? A.items : {};
  const BI = isObj(B.items) ? B.items : {};
  const items = {};
  for (const k of keysOf(AI, BI)) {
    const ia = own(AI, k) && ok(AI[k]) ? AI[k] : null;
    const ib = own(BI, k) && ok(BI[k]) ? BI[k] : null;
    if (ia && ib) {
      const la = String(ia.lastSeen || '');
      const lb = String(ib.lastSeen || '');
      items[k] = lb > la ? ib : la > lb ? ia : ib.step < ia.step ? ib : ia;
      if (items[k].focus) {
        const other = items[k] === ia ? ib : ia;
        const variants = [...(Array.isArray(other.variants) ? other.variants : []),
          ...(Array.isArray(items[k].variants) ? items[k].variants : [])].filter((id) => typeof id === 'string');
        items[k] = { ...items[k], variants: [...new Set(variants.reverse())].slice(0, 4).reverse() };
      }
    } else items[k] = ia || ib;
    if (!items[k]) delete items[k];
  }
  // retired tombstones: union (latest date wins); an item last seen on or before its retirement stays retired
  const retired = {};
  for (const src of [A.retired, B.retired]) {
    if (!isObj(src)) continue;
    for (const [k, d] of Object.entries(src)) {
      if (typeof d === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d) && (!own(retired, k) || d > retired[k])) retired[k] = d;
    }
  }
  for (const k of Object.keys(retired)) {
    if (own(items, k) && String(items[k].lastSeen || '') > retired[k]) delete retired[k]; // re-missed after retiring
    else delete items[k];
  }
  const ids = Object.keys(items);
  if (ids.length > MAX_ITEMS) {
    ids.sort((x, y) => num(items[x].added) - num(items[y].added));
    for (const id of ids.slice(0, ids.length - MAX_ITEMS)) delete items[id];
  }
  const dayOf = (s) => (isObj(s.day) && typeof s.day.date === 'string' ? { date: s.day.date, done: Math.max(0, num(s.day.done)) } : null);
  const da = dayOf(A);
  const db = dayOf(B);
  const day = da && db ? (da.date === db.date ? { date: da.date, done: Math.max(da.done, db.done) } : db.date > da.date ? db : da) : da || db || { date: '', done: 0 };
  const misakiDay = [A.misakiDay, B.misakiDay].filter((x) => typeof x === 'string').sort().pop() || '';
  return { v: 1, items, retired, day, misakiDay };
}

function mergeRows(a, b) {
  const out = {};
  for (const k of keysOf(a, b)) {
    const ea = isObj(a) && isObj(a[k]) ? a[k] : {};
    const eb = isObj(b) && isObj(b[k]) ? b[k] : {};
    out[k] = { stars: Math.max(num(ea.stars), num(eb.stars)), score: Math.max(num(ea.score), num(eb.score)) };
  }
  return out;
}

function mergeMistakes(a, b) {
  const seen = new Set();
  const out = [];
  for (const e of [...(Array.isArray(b) ? b : []), ...(Array.isArray(a) ? a : [])]) { // remote first, so every device converges on one order
    if (!isObj(e)) continue;
    const s = JSON.stringify(e);
    if (seen.has(s)) continue;
    seen.add(s);
    out.push(e);
  }
  return out.slice(-40);
}

/** Seen puzzle ids: union of both lists, remote order first and local last, a repeated id keeps its latest place; last 500. */
function mergeSeenPuzzles(a, b) {
  const all = [...(Array.isArray(b) ? b : []), ...(Array.isArray(a) ? a : [])].filter((id) => typeof id === 'string' && id && id.length <= 80 && !id.startsWith('c-'));
  const out = [];
  const seen = new Set();
  for (let i = all.length - 1; i >= 0; i--) {
    if (seen.has(all[i])) continue;
    seen.add(all[i]);
    out.unshift(all[i]);
  }
  return out.slice(-500);
}

/** A list of short keys: union (remote first, so every device converges on one order), the last `max`. */
const mergeKeyList = (max) => (a, b) => [...new Set([...(Array.isArray(b) ? b : []), ...(Array.isArray(a) ? a : [])]
  .filter((k) => typeof k === 'string' && /^[a-z0-9_]{1,80}$/.test(k)))].slice(-max);

function mergeHighscore(a, b) {
  const n = [a, b].map(Number).filter((x) => Number.isFinite(x) && x > 0);
  return n.length ? String(Math.max(...n)) : undefined;
}

function mergeBeta(a, b) {
  if (!isObj(a)) return isObj(b) ? { wins: Number(b.wins) || 0, tries: Number(b.tries) || 0 } : undefined;
  if (!isObj(b)) return { wins: Number(a.wins) || 0, tries: Number(a.tries) || 0 };
  const ta = Number(a.tries) || 0;
  const tb = Number(b.tries) || 0;
  return ta >= tb ? { wins: Number(a.wins) || 0, tries: ta } : { wins: Number(b.wins) || 0, tries: tb };
}

const SAFE_REINFORCE_KEY = /^[a-z0-9_]{1,40}$/;

function mergeReinforce(a, b) {
  if (!isObj(a) && !isObj(b)) return undefined;
  const la = isObj(a) ? a : {};
  const rb = isObj(b) ? b : {};
  const strategies = {};
  for (const k of keysOf(la.strategies, rb.strategies)) {
    if (!SAFE_REINFORCE_KEY.test(k)) continue;
    const v = mergeBeta(la.strategies?.[k], rb.strategies?.[k]);
    if (v && v.tries > 0) strategies[k] = v;
  }
  const byGrammar = {};
  for (const g of keysOf(la.byGrammar, rb.byGrammar)) {
    if (!SAFE_REINFORCE_KEY.test(g)) continue;
    const sub = {};
    const am = isObj(la.byGrammar?.[g]) ? la.byGrammar[g] : {};
    const bm = isObj(rb.byGrammar?.[g]) ? rb.byGrammar[g] : {};
    for (const s of keysOf(am, bm)) {
      if (!SAFE_REINFORCE_KEY.test(s)) continue;
      const v = mergeBeta(am[s], bm[s]);
      if (v && v.tries > 0) sub[s] = v;
    }
    if (Object.keys(sub).length) byGrammar[g] = sub;
  }
  const skills = {};
  const stageRank = { fragile: 0, practicing: 1, transfer_due: 2, mastered: 3, regressed: 2 };
  for (const g of keysOf(la.skills, rb.skills)) {
    if (!SAFE_REINFORCE_KEY.test(g)) continue;
    const x = isObj(la.skills?.[g]) ? la.skills[g] : null;
    const y = isObj(rb.skills?.[g]) ? rb.skills[g] : null;
    if (!x || !y) { skills[g] = { ...(x || y) }; continue; }
    const xRecent = Array.isArray(x.recent) ? x.recent : [];
    const yRecent = Array.isArray(y.recent) ? y.recent : [];
    const xLast = Number(xRecent.at(-1)?.ts) || 0;
    const yLast = Number(yRecent.at(-1)?.ts) || 0;
    const modes = {};
    for (const m of keysOf(x.modes, y.modes)) {
      if (!SAFE_REINFORCE_KEY.test(m)) continue;
      const mx = isObj(x.modes?.[m]) ? x.modes[m] : {};
      const my = isObj(y.modes?.[m]) ? y.modes[m] : {};
      modes[m] = {
        passes: Math.max(Number(mx.passes) || 0, Number(my.passes) || 0),
        fails: Math.max(Number(mx.fails) || 0, Number(my.fails) || 0),
        lastTs: Math.max(Number(mx.lastTs) || 0, Number(my.lastTs) || 0),
      };
    }
    const peak = (stageRank[x.peakStage] || 0) >= (stageRank[y.peakStage] || 0) ? (x.peakStage || 'fragile') : (y.peakStage || 'fragile');
    skills[g] = {
      modes,
      recent: (xLast >= yLast ? xRecent : yRecent).slice(-8),
      peakStage: peak,
      regressions: Math.max(Number(x.regressions) || 0, Number(y.regressions) || 0),
      firstPassTs: [x.firstPassTs, y.firstPassTs].filter((n) => Number.isFinite(n) && n > 0).sort((u, v) => u - v)[0] || null,
    };
  }
  return { v: 1, strategies, byGrammar, skills, pending: null };
}

/** The allowlist. kind 'json': an object (or array) travelling as such; 'string': stored text. */
export const SYNC_KEYS = [
  { key: 'syntaxstack.skills', kind: 'json', merge: byUpdated },
  { key: 'syntaxstack.skills.seen', kind: 'json', merge: mergeSkillsSeen },
  { key: 'syntaxstack.grammar', kind: 'json', merge: mergeGrammar },
  { key: 'syntaxstack.grammar.met', kind: 'json', array: true, merge: mergeKeyList(80) }, // opened cards (grammar.seen) stay on the device
  { key: 'syntaxstack.tips.seen', kind: 'json', array: true, merge: mergeKeyList(20) },
  { key: 'syntaxstack.reviews', kind: 'json', merge: mergeReviews },
  { key: 'syntaxstack.practice.mistakes', kind: 'json', array: true, merge: mergeMistakes },
  { key: 'syntaxstack.puzzles.seen', kind: 'json', array: true, merge: mergeSeenPuzzles },
  { key: 'syntaxstack.rows.progress', kind: 'json', merge: mergeRows },
  { key: 'syntaxstack.rescue.highscore', kind: 'string', merge: mergeHighscore },
  { key: 'syntaxstack.pvp.rating', kind: 'string', merge: localOrRemote },
  { key: RESCUE_PREFS_KEY, kind: 'json', merge: (a, b) => upgradeStoredDifficulty(localOrRemote(a, b)) },
  { key: 'satz-theme', kind: 'string', merge: localOrRemote },
  { key: 'syntaxstack.practice.listen', kind: 'string', merge: localOrRemote },
  { key: 'syntaxstack.sound', kind: 'string', merge: localOrRemote },
  { key: 'syntaxstack.misaki.profile.v1', kind: 'json', merge: localOrRemote },
  { key: 'syntaxstack.misaki.reinforce.v1', kind: 'json', merge: mergeReinforce },
  { key: 'syntaxstack.misaki.vault.v1', kind: 'json', merge: mergeVault },
  { key: 'syntaxstack.misaki.diary.v1', kind: 'json', merge: mergeDiary },
  { key: 'syntaxstack.stories.v1', kind: 'json', merge: mergeStoryProgress },
  { key: 'syntaxstack.daily.path.v1', kind: 'json', merge: mergeDailyPath },
  { key: 'syntaxstack.misaki.language', kind: 'string', merge: localOrRemote },
  { key: 'syntaxstack.misaki.autoplay', kind: 'string', merge: localOrRemote },
  { key: 'syntaxstack.misaki.body', kind: 'string', merge: localOrRemote },
  { key: 'syntaxstack.misaki.stage', kind: 'string', merge: localOrRemote },
];

const validValue = (spec, v) => (spec.kind === 'string' ? typeof v === 'string' && v.length > 0 && v.length <= 64 : spec.array ? Array.isArray(v) : isObj(v));

/** Anything -> { v: 1, keys } holding only allowlisted keys with a value of the right kind. */
export function cleanBlob(blob) {
  const keys = {};
  const src = isObj(blob) && isObj(blob.keys) ? blob.keys : {};
  for (const spec of SYNC_KEYS) if (own(src, spec.key) && validValue(spec, src[spec.key])) keys[spec.key] = src[spec.key];
  return { v: 1, keys };
}

/** Merges two blobs (either may be junk). Pure: neither input is changed. */
export function mergeBlobs(local, remote) {
  const l = cleanBlob(local).keys;
  const r = cleanBlob(remote).keys;
  const keys = {};
  for (const spec of SYNC_KEYS) {
    const v = spec.merge(l[spec.key], r[spec.key]);
    if (v !== undefined && validValue(spec, v)) keys[spec.key] = v;
  }
  return { v: 1, keys };
}

const stable = (v) => (Array.isArray(v) ? '[' + v.map(stable).join(',') + ']'
  : isObj(v) ? '{' + Object.keys(v).sort().map((k) => JSON.stringify(k) + ':' + stable(v[k])).join(',') + '}'
  : JSON.stringify(v));

/** True when two blobs carry the same data (key order does not matter). */
export const sameBlob = (a, b) => stable(cleanBlob(a)) === stable(cleanBlob(b));

const store = () => globalThis.localStorage;

/** Reads the allowlisted keys from storage (default localStorage). Unreadable or invalid values are left out. */
export function buildBlob(storage = store()) {
  const keys = {};
  for (const spec of SYNC_KEYS) {
    let raw = null;
    try { raw = storage.getItem(spec.key); } catch { /* storage blocked */ }
    if (raw === null || raw === undefined) continue;
    if (spec.kind === 'string') { keys[spec.key] = raw; continue; }
    try { keys[spec.key] = JSON.parse(raw); } catch { /* corrupt: skip */ }
  }
  return cleanBlob({ keys });
}

/** Writes a blob's keys to storage, only those whose stored text changes. Returns the keys written. */
export function applyBlob(blob, storage = store()) {
  const changed = [];
  const { keys } = cleanBlob(blob);
  for (const spec of SYNC_KEYS) {
    if (!own(keys, spec.key)) continue;
    const text = spec.kind === 'string' ? keys[spec.key] : JSON.stringify(keys[spec.key]);
    try {
      if (storage.getItem(spec.key) === text) continue;
      storage.setItem(spec.key, text);
      changed.push(spec.key);
    } catch { /* storage blocked or full */ }
  }
  return changed;
}

// ---- codes: 12 Crockford base32 symbols, shown in three groups of four ----
const CODE_RE = /^[0-9ABCDEFGHJKMNPQRSTVWXYZ]{12}$/;

/** User input -> the 12 symbols ('' when it cannot be a code). Case-insensitive; dashes and spaces ignored; O -> 0, I and L -> 1. */
export function normalizeCode(text) {
  const s = String(text ?? '').toUpperCase().replace(/[\s-]+/g, '').replace(/O/g, '0').replace(/[IL]/g, '1');
  return CODE_RE.test(s) ? s : '';
}

/** 'ABCDEFGHJKMN' (or already formatted) -> 'ABCD-EFGH-JKMN'. */
export function formatCode(code) {
  const s = normalizeCode(code);
  return s ? `${s.slice(0, 4)}-${s.slice(4, 8)}-${s.slice(8)}` : String(code ?? '');
}
