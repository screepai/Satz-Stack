import test from 'node:test';
import assert from 'node:assert/strict';

const mem = new Map();
globalThis.localStorage = {
  getItem: (k) => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => { mem.set(k, String(v)); },
  removeItem: (k) => { mem.delete(k); },
  clear: () => { mem.clear(); },
};

const vault = await import('../js/misaki-vault.js');
const diary = await import('../js/misaki-diary.js');

test('Word Vault saves, deduplicates, records flashcard drills, merges, and forgets cleanly', () => {
  vault.forgetVault();
  const card = { kind: 'noun', word: 'Tisch', article: 'der', gender: 'm', plural: 'Tische', vi: 'cái bàn', en: 'table' };
  assert.equal(vault.hasWord(card), false);
  assert.equal(vault.saveWord(card, 1000), true);
  assert.equal(vault.hasWord(card), true);
  const key = vault.vaultKey(card);
  assert.equal(vault.recordVaultDrill(key, true), true);
  const list = vault.listVault();
  assert.equal(list.length, 1);
  assert.equal(list[0].reviews, 1);
  assert.equal(list[0].correct, 1);

  const merged = vault.mergeVault(
    { v: 1, items: { [key]: { ...card, savedAt: 1000, reviews: 2, correct: 1 } } },
    { v: 1, items: { [key]: { ...card, savedAt: 2000, reviews: 4, correct: 3 }, 'verb:helfen': { kind: 'verb', word: 'helfen', savedAt: 1500, reviews: 1, correct: 1 } } },
  );
  assert.equal(merged.items[key].reviews, 4);
  assert.equal(merged.items[key].correct, 3);
  assert.ok(merged.items['verb:helfen']);

  assert.equal(vault.removeWord(key), true);
  assert.equal(vault.listVault().length, 0);
});

test('Anki SM-2 scheduler grades Again/Hard/Good/Easy, flags leeches, prioritizes due queue, and exports TSV', () => {
  vault.forgetVault();
  const t0 = 1_700_000_000_000;
  const noun = { kind: 'noun', word: 'Lampe', article: 'die', gender: 'f', plural: 'Lampen', vi: 'cái đèn', en: 'lamp' };
  const verb = { kind: 'verb', word: 'warten', present: { 'er/sie/es': 'wartet' }, perfekt: 'hat gewartet', frames: ['auf + AKK'], vi: 'chờ đợi', en: 'wait' };
  vault.saveWord(noun, t0);
  vault.saveWord(verb, t0 + 100);
  const kNoun = vault.vaultKey(noun);
  const kVerb = vault.vaultKey(verb);

  // Interval previews for new card
  const pv = vault.previewIntervals(vault.listVault()[0], 'en', t0);
  assert.equal(pv[1], '10m');
  assert.equal(pv[2], '1d');
  assert.equal(pv[3], '1d');
  assert.equal(pv[4], '4d');

  // Good -> 1d -> Good -> 3d -> Good -> 8d (3 * 2.5 = 7.5 -> 8)
  const g1 = vault.gradeWord(kVerb, 3, t0);
  assert.equal(g1.intervalDays, 1);
  const g2 = vault.gradeWord(kVerb, 3, t0 + 86_400_000);
  assert.equal(g2.intervalDays, 3);
  const g3 = vault.gradeWord(kVerb, 3, t0 + 4 * 86_400_000);
  assert.equal(g3.intervalDays, 8);

  // Again x3 flags Lampe as a leech and keeps it due after 10 minutes
  vault.gradeWord(kNoun, 1, t0);
  vault.gradeWord(kNoun, 1, t0 + 700_000);
  const lapsed = vault.gradeWord(kNoun, 1, t0 + 1_400_000);
  assert.equal(lapsed.lapses, 3);
  assert.equal(vault.isLeech(lapsed), true);
  assert.deepEqual(vault.leechWords(), ['die Lampe']);

  // Due queue puts leeches first
  const due = vault.dueWords(t0 + 2_100_000);
  assert.equal(due[0].key, kNoun);

  // TSV export formats German grammar cards cleanly for Anki Desktop
  const tsv = vault.exportAnkiTsv('en');
  assert.ok(tsv.includes('lamp\tdie Lampe · Pl. die Lampen\tsatz-stack noun leech'));
  assert.ok(tsv.includes('warten (wait)\ter/sie wartet · Perfekt: hat gewartet · auf + AKK\tsatz-stack verb'));
});

test('Study Diary aggregates same-day entries, bounds to MAX_ENTRIES, and merges across devices', () => {
  diary.forgetDiary();
  const day1 = Date.UTC(2026, 11, 5, 12, 0, 0);
  const day2 = Date.UTC(2026, 11, 6, 12, 0, 0);
  diary.recordDiaryEntry({ mode: 'clinic', grammar: 'dativ', passed: 1, total: 2, now: day1 });
  diary.recordDiaryEntry({ mode: 'clinic', grammar: 'dativ', passed: 2, total: 2, now: day1 });
  diary.recordDiaryEntry({ mode: 'exam', grammar: 'weil_dass', passed: 1, total: 1, now: day2 });
  const recent = diary.recentDiary(4);
  assert.equal(recent.length, 2);
  assert.equal(recent[0].passed, 3);
  assert.equal(recent[0].total, 4);
  assert.equal(recent[1].mode, 'exam');

  const merged = diary.mergeDiary(
    { v: 1, entries: [{ date: '2026-12-05', mode: 'clinic', grammar: 'dativ', passed: 1, total: 2 }] },
    { v: 1, entries: [{ date: '2026-12-05', mode: 'clinic', grammar: 'dativ', passed: 3, total: 4 }, { date: '2026-12-06', mode: 'speaking', passed: 2, total: 2 }] },
  );
  assert.equal(merged.entries.length, 2);
  assert.equal(merged.entries[0].passed, 3);
  assert.equal(merged.entries[1].mode, 'speaking');
});

test('leech words never exceed the 60-char cap the chat API enforces (a longer one would 422 every turn)', () => {
  vault.forgetVault();
  const long = { kind: 'noun', word: 'Donaudampfschifffahrtsgesellschaftskapitänsmützenabzeichenhalter', article: 'der', gender: 'm' };
  vault.saveWord(long, 1000);
  const key = vault.vaultKey(long);
  for (let i = 0; i < vault.LEECH_LAPSES; i++) vault.gradeWord(key, 1, 2000 + i);
  const [leech] = vault.leechWords(8);
  assert.ok(leech.startsWith('der Donau'));
  assert.ok(leech.length <= 60, `leech is ${leech.length} chars`);
  vault.forgetVault();
});

test('Word Vault keys fold ß like the server ids, so chat and Dictionary saves are one card', () => {
  vault.forgetVault();
  const fromChat = { kind: 'noun', word: 'Straße', article: 'die', gender: 'f', en: 'street' };
  const fromDictionary = { id: 'noun:strasse', kind: 'noun', word: 'Straße', article: 'die', gender: 'f', en: 'street' };
  assert.equal(vault.vaultKey(fromChat), 'noun:strasse');
  assert.equal(vault.vaultKey(fromDictionary), 'noun:strasse');
  vault.saveWord(fromChat, 1000);
  assert.equal(vault.hasWord(fromDictionary), true);
  vault.saveWord(fromDictionary, 2000);
  assert.equal(vault.listVault().length, 1);

  // A deck saved before the fix kept ß in its key: it loads under the new key, and duplicates combine.
  localStorage.setItem(vault.STORAGE_KEY, JSON.stringify({ v: 1, items: {
    'noun:fuß': { kind: 'noun', word: 'Fuß', reviews: 4, lapses: 1, lastReviewAt: 10, savedAt: 5 },
    'noun:fuss': { kind: 'noun', word: 'Fuß', reviews: 2, lapses: 3, lastReviewAt: 20, savedAt: 6 },
  } }));
  const items = vault.loadVault().items;
  assert.deepEqual(Object.keys(items), ['noun:fuss']);
  assert.equal(items['noun:fuss'].reviews, 4);
  assert.equal(items['noun:fuss'].lapses, 3);
  const merged = vault.mergeVault({ v: 1, items: { 'noun:straße': { kind: 'noun', word: 'Straße' } } }, { v: 1, items: {} });
  assert.deepEqual(Object.keys(merged.items), ['noun:strasse']);
  vault.forgetVault();
});

test('gradeWord returns the card state, so a re-queued Again card keeps its leech badge', () => {
  vault.forgetVault();
  const card = { kind: 'noun', word: 'Lampe', article: 'die' };
  vault.saveWord(card, 1000);
  const key = vault.vaultKey(card);
  let graded;
  for (let i = 0; i < vault.LEECH_LAPSES; i++) graded = vault.gradeWord(key, 1, 2000 + i);
  assert.equal(graded.state, 'leech');
  assert.equal(vault.gradeWord(key, 3, 9000).state, 'leech');
  vault.forgetVault();
});

test('deckOverview splits due cards into new and reviews, counts states, and buckets a 7-day forecast', () => {
  vault.forgetVault();
  const noon = new Date(2026, 11, 7, 12, 0, 0).getTime();
  const noun = (word) => ({ kind: 'noun', word, article: 'der', gender: 'm', en: word });
  vault.saveWord(noun('Tisch'), noon - 1000); // new, due now
  vault.saveWord(noun('Stuhl'), noon - 1000);
  vault.gradeWord(vault.vaultKey(noun('Stuhl')), 3, noon); // good: review, due in 1 day
  vault.saveWord(noun('Bus'), noon - 1000);
  vault.gradeWord(vault.vaultKey(noun('Bus')), 1, noon); // again: learning, due in 10 minutes (still today)
  const ov = vault.deckOverview(noon);
  assert.equal(ov.total, 3);
  assert.deepEqual(ov.byState, { new: 1, learning: 1, review: 1, leech: 0 });
  assert.deepEqual(ov.due, { new: 1, review: 0 });
  assert.equal(ov.dueTotal, 1);
  assert.equal(ov.forecast.length, vault.LIMITS.forecastDays);
  assert.deepEqual(ov.forecast.map((d) => d.count), [2, 1, 0, 0, 0, 0, 0]); // the new card and the 10-minute relearn today, Stuhl tomorrow
  assert.equal(ov.nextDueAt, noon + 10 * vault.MINUTE_MS);

  let fired = 0;
  globalThis.dispatchEvent = (e) => { if (e.type === vault.VAULT_EVENT) fired++; };
  vault.saveWord(noun('Zug'), noon);
  vault.forgetVault();
  delete globalThis.dispatchEvent;
  assert.equal(fired, 2, 'every write announces the change so badges repaint');
});

test('formatInterval reads minutes under an hour, hours under a day, then days and months', () => {
  const H = 1 / 24;
  assert.equal(vault.formatInterval(10 / 1440, 'en'), '10m');
  assert.equal(vault.formatInterval(59 / 1440, 'en'), '59m');
  assert.equal(vault.formatInterval(H, 'en'), '1h');
  assert.equal(vault.formatInterval(23 * H, 'en'), '23h');
  assert.equal(vault.formatInterval(1438 / 1440, 'en'), '1d');
  assert.equal(vault.formatInterval(4, 'en'), '4d');
  assert.equal(vault.formatInterval(45, 'en'), '1.5mo');
  assert.equal(vault.formatInterval(3 * H, 'vi'), '3h');
});
