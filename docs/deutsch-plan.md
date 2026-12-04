# German version: plan (draft)

Status (2026-11-29): steps 1 to 5 are built and tested. The game is Satz Stack, with Wort Rescue and Satz
Rows, and no Python content is left. The historical migration recorded 1,254 backend tests passed;
`backend/MIGRATION_REPORT.md` is not present in this checkout. No current suite count is claimed here.

Current repository snapshot (2026-12-04): German custom puzzle sets, Misaki-authored sets, grammar practice,
article drills, spaced review, listening, sync codes, classroom exports and vi/en UI are implemented.
The committed bank has 2,494 playable puzzles and 512 debug-only forms, from 24 authored templates plus four
derived Listen families. There are 26 grammar points/cards and 19 scenes (d1–d19). The lexicon has 655 nouns,
276 verbs and 173 adjectives. See [puzzle-bank.md](puzzle-bank.md) for the measured counts and
[validator-and-safety.md](validator-and-safety.md) for the supported grammar.

Satz Stack is documented as live at `https://satz.screepai.moe`, beside Syntax Stack at
`/opt/stacks/satz-stack` on port 8001 ([operations](operations.md#production-server-satz-stack-beside-the-live-syntax-stack)).
The Bauhaus styling, gender marks and share assets are implemented. Remaining work includes German teacher
review, systematic live AI/speech review and confirmation of visual acceptance; see
[open-questions.md](open-questions.md). The German deadline is still unrecorded.

What step 5 removed: the Python bank, templates and levels (`r1` to `r5`), the validator and sandbox, the Python custom
puzzle sets, the Python tutor prompts, the Python Misaki puzzle writer (German versions of both came back later), the presenter rehearsal demo, and the Satz Rows
twist, teach-back and prediction endpoints. Six endpoints were removed (`POST /api/misaki/puzzle` came back later with a German meaning); the list, with what each did, is in
[api-contract.md](api-contract.md#removed-endpoints). The historical `backend/MIGRATION_REPORT.md` recorded
deleted files and tests but is absent from this checkout. The sections below are the plan as it was written,
kept as history; where they talk
about `validator.py`, `generate_bank.py` or the Python levels, those files no longer exist. Two file names were
kept: [syntax-rows.md](syntax-rows.md) now describes Satz Rows and [validator-and-safety.md](validator-and-safety.md)
now describes the checker and the safety rules.

Step 4 makes Misaki a German tutor. Her prompts, chat replies and recommendations are about German;
tutor contexts carry the checker's evidence (sentence, error group, phrase breakdown, goal, verb
frame). For German content she offers practice instead of writing puzzles. Correct German sentences
come with a voice ticket (`sentence_voice`), and the game shows a "Nghe" button that reads the
sentence with German pronunciation. API details: [deutsch-misaki-report.md](deutsch-misaki-report.md).
Tests: `tests/test_misaki_de.py`. Real audio has not been checked (no AI key locally).

Step 3 replaces the Code Rescue bank. `backend/content/templates_de/` holds 16 templates (4 topics x 4
types; schema in its README) that `scripts/generate_bank_de.py` expands into `data/puzzles_de.sqlite`:
448 puzzles plus debug forms. Every answer passes the checker and every distractor fails it.
The German bank is the default; tests still run on the Python bank (`tests/conftest.py`). Topics are
renamed: Mạo từ, Cách & giới từ, Động từ, Trật tự câu. Tests: `tests/test_bank_de.py`.

Known gaps after step 4 (all closed in step 5): the level result receipt still showed Python-era fields such as
`read_code`; the home page, page title and Syntax Rows help still talked about Python; the Misaki presenter
rehearsal was still the Python demo; `test_pvp_match.py::test_bot_match_runs_to_the_end_without_rating`
failed about one run in six (Python bank, flaky since step 2; fixed by releasing the oldest completed exclusion
in `Match.pick_puzzle`).

Step 2 ships five sentence scenes, `backend/content/levels/d1.yaml` to `d5.yaml` (`kind: satz`). Syntax Rows
now lists only these scenes; the Python levels r1–r5 stay reachable by id until step 5 removes them. A run
checks each row against its sentence goal and reports the first failing row and tile with a rule-only
message ("'warten auf' takes the accusative: check 'dem' again"), so the right form is not given away.
The verb starts in its row and can move only along that row. The trace panel shows the sentence breakdown.
Prediction, twist and teach-back are hidden and return 422 for German scenes. Tests: `tests/test_satz.py`.

Known gaps after step 2: Misaki's chat still opens and recommends the Python levels (step 4); the level
result receipt still shows Python-era fields such as `read_code`; the header still says "Syntax Rows".

Step 1 ships `backend/app/checker.py` (`check_sentence(tokens, goal)`), `backend/app/lexicon.py`, the
lexicon in `backend/content/lexicon/` (98 nouns, 48 verbs, 22 prepositions, 14 adverbs, contractions
and fixed phrases) and 228 tests in `tests/test_checker.py` and `tests/test_lexicon.py`. Nothing calls
the checker yet. The lexicon has **not** been checked by a German teacher.

A fork of Syntax Stack for another group that teaches German instead of Python. The game loop,
classroom, ranked play, 1v1 and Misaki stay. The content and the thing that decides right or wrong
change.

The numbered sections 1–7 below preserve the original migration plan and phase-1 scope; they are not the
current checker capability or content inventory.

## 1. Audience and scope

- **Learners:** Vietnamese speakers at CEFR A1 to A2. The interface and explanations are in
  Vietnamese, with the existing VI | EN switch kept for English.
- **Phase 1:** both core modes only (vocabulary and sentence building). Ranked, 1v1 and classroom
  keep working because they only depend on the game rules and the puzzle bank, but they get no
  German-specific work in phase 1. Pasted-code puzzles are switched off.
- **Grammar in scope:** der/die/das, ein/eine/kein, plural, the nominative, accusative and dative
  cases (no genitive), present tense, separable verbs, modal verbs, two-way prepositions
  (wo? → dative, wohin? → accusative), verbs with a fixed preposition (warten auf + Akk.), verb in
  second position, and the verb at the end after weil/dass (A2).
- **Out of scope for phase 1:** adjective endings, the genitive, Präteritum except war/hatte, and
  free text input.

## 2. The rule that carries over: the checker decides, Misaki explains

Python had a restricted runner. German has no runner, so `validator.py` is replaced by a
**deterministic grammar checker** (`backend/app/checker.py`). It needs a lexicon and a small grammar
covering A1 to A2 sentence patterns. It never calls an AI, and the same tiles always give the same
verdict.

### 2.1 Lexicon (`backend/content/lexicon/*.yaml`)

```yaml
nouns:
  - {lemma: Bus, gender: m, plural: Busse, vi: "xe buýt", level: A1}
  - {lemma: Schule, gender: f, plural: Schulen, vi: "trường học", level: A1}
verbs:
  - lemma: warten
    vi: "chờ, đợi"
    present: {ich: warte, du: wartest, er: wartet, wir: warten, ihr: wartet, sie: warten}
    frames:
      - {subj: nom, pp: {prep: auf, case: akk}, vi: "đợi ai / cái gì"}
  - lemma: helfen
    present: {ich: helfe, du: hilfst, er: hilft, wir: helfen, ihr: helft, sie: helfen}
    frames:
      - {subj: nom, obj: dat, vi: "giúp ai"}
prepositions:
  - {lemma: mit, case: dat}
  - {lemma: für, case: akk}
  - {lemma: in, case: wechsel}   # wo? -> dat, wohin? -> akk
```

Articles and pronoun forms are generated from declension tables in code, not typed out. Every noun
and verb frame must be **checked by a German teacher** before it reaches students. AI can draft
entries, but it doesn't decide whether they are correct.

### 2.2 What the checker does with a sentence

1. **Split** the tiles into phrases: a noun phrase is (article) + noun or a pronoun; a prepositional
   phrase is a preposition + a noun phrase; then the finite verb, any separable particle, and any
   infinitive.
2. **Find the verb's frame** in the lexicon (for example warten = subject + auf + accusative).
3. **Check, in this order,** and report the first failure with the row and the tile:

| Order | Error group | Example of the mistake |
| --- | --- | --- |
| 1 | `empty` | nothing placed |
| 2 | `missing_element` | *Ich warte den Bus.* (the frame needs auf) |
| 3 | `verb_position` | *Ich auf den Bus warte.* (main clause: verb in second position) |
| 4 | `extra_word` | *Ich gehe ins die Schule.* (a tile with no place in the sentence) |
| 5 | `wrong_preposition` | *Ich warte an den Bus.* |
| 6 | `wrong_case` | *Ich warte auf dem Bus.* (auf here takes the accusative) |
| 7 | `wrong_article` | *Ich warte auf die Bus.* (Bus is masculine) |
| 8 | `wrong_conjugation` | *Ich wartet auf den Bus.* |
| 9 | `wrong_meaning` | grammatical, but not the sentence the goal asks for |

Groups 6 and 7 can't always be told apart: *die* is a wrong gender for Bus, but also a correct
plural article. The checker works out every reading of the article (gender, case, number) and
names the error that needs the fewest changes. Where two errors tie, the earlier one in the table
wins, so *Ich helfe den Mann* reports `wrong_case` (*dem*), not a plural mismatch.

4. **Meaning check:** the goal is given as a Vietnamese sentence. The level lists the roles that
   must be filled (who, verb, what, where). That allows more than one correct word order:
   *Heute warte ich auf den Bus* and *Ich warte heute auf den Bus* both pass.

### 2.3 Same response shape as today

`run_level` currently returns `passed, error_group, row, message, trace, expected_output`. The
checker returns the same fields, so `rows-screen.js` and the result panel barely change:

- `trace` becomes a **sentence breakdown**: one step per phrase, with its role (subject, verb,
  object, place), case, gender and number.
- `expected_output` becomes the target German sentence. It is shown only on reveal.

## 3. Mode 2: sentence building (replaces Syntax Rows)

Each row on the board is one sentence. Each level is a short scene of 3 to 5 sentences (at the bus
stop, at school, a birthday).

- **The verb tile is pinned** in its row and can't be moved off the board. That follows the brief:
  only the key verb is given. The learner adds the subject, preposition, article and noun from the
  tray.
- **Distractors** are the other articles (den/dem/der), the wrong preposition (an instead of auf) and
  the wrong verb form. Each distractor is checked to fail, just as Python distractors are today.
- **The indent columns go away** (`indent_cols: 0`). Column 0 becomes the Vorfeld (the first
  position). The second position gets a subtle socket marker so verb-second is visible.
- **Prediction** becomes "guess the case first": before checking, the learner taps Akk. or Dat. for
  each preposition. It's compared with the checker's answer but doesn't change the grade, as now.
- **Twist:** *Ich bin in der Schule* (wo?) → *Ich gehe in die Schule* (wohin?). Today's
  "change exactly one tile" rule must loosen to "change up to two tiles", because the case and the
  verb change together. See the open questions.
- **Teach-back** stays: the learner explains in Vietnamese why it's *den* and not *dem*.

Level file sketch (`backend/content/levels/d1.yaml`):

```yaml
id: d1
title: "Ở trạm xe buýt"
goal: "Tôi đang đợi xe buýt."
target: "Ich warte auf den Bus."
roles: {subj: ich, verb: warten, pp: {prep: auf, noun: Bus}}
required: [verb_frame_pp]
tokens:
  - {id: t1, text: "Ich", w: 2}
  - {id: t2, text: "warte", w: 2, pinned: {row: 0, col: 2}}
  - {id: t3, text: "auf", w: 2}
  - {id: t4, text: "den", w: 2}
  - {id: t5, text: "Bus", w: 2}
  - {id: t6, text: "dem", w: 2, is_distractor: true}
  - {id: t7, text: "an", w: 2, is_distractor: true}
```

## 4. Mode 1: vocabulary (replaces the Code Rescue puzzles)

The 8x8 block game, locks, bug lines, Debug, Last Commit and the two-mistakes rule stay exactly as
they are. Only the puzzle in the panel changes.

**Four topics** (they keep the four colour slots):

| Topic | Skill | Example |
| --- | --- | --- |
| `artikel` | gender and plural | ___ Schule → die |
| `kasus` | preposition + case | mit ___ Zug → dem |
| `verben` | verb + its preposition or case | Ich warte ___ den Bus → auf |
| `satzbau` | word order | Ich / heute / gehe / ins Kino → Heute gehe ich ins Kino. |

The block colours stay topic colours. **They don't encode gender**, because a gender colour on a
lock would give away the der/die/das answer. Gender colours (der blue, die red, das green, a common
teaching aid) can appear only in the explanation after the answer.

**Four puzzle types**, keeping the existing UI:

| Current type | German version |
| --- | --- |
| `fill_blank` | choose the missing article, preposition or ending |
| `predict_output` | context: pick the sentence where the word is used correctly, or the right meaning in Vietnamese |
| `parsons` | put the words in order (verb second, or verb last after weil) |
| `find_bug` | tap the wrong word in the sentence, then choose the fix |

Templates and the offline generator (`generate_bank.py`) keep the same pipeline. The parameters come
from the lexicon, the checker proves the answer passes and every distractor fails, and ambiguous
variants are dropped (for example, where *in die* and *in der* both fit because the context doesn't
say wo or wohin).

## 5. Misaki

- She becomes a German tutor. The tutor prompts receive the checker's evidence (error group, phrase
  breakdown, the verb frame) instead of the Python trace. She still never grades.
- **Voice:** German sentences must be read with a German voice, since hearing the article is part
  of learning it. Vietnamese explanations stay in Vietnamese. The voice pipeline needs a `de`
  voice.
- Chat actions open a scene or a topic instead of a Python level.

## 6. What changes, what stays

| Area | Phase 1 |
| --- | --- |
| `game.js`, `board.js`, `rescue_engine.py`, ranked, 1v1, rooms | keep, only rename the topics |
| `validator.py`, `sandbox*.py`, `custom*.py` | replace with `checker.py`; switch off custom puzzles |
| `rows.py` | rewrite `assemble` / `run_level` on the checker, keep the response shape |
| `content/templates`, `content/levels`, `mistakes.yaml`, `hints.py` | new German content |
| `tutor_prompts.py`, `misaki.py` | German-tutor prompts and actions; add a de voice |
| `keycap.js`, the Keycap design system | keep; widen tokens for long nouns (*Fahrkartenautomat*) |
| `i18n` | Vietnamese UI copy rewritten for German, EN kept |
| tests | the checker gets its own suite: every lexicon frame, every error group, the tie rules |

## 7. Order of work

1. **Checker + starter lexicon** (about 150 nouns, 40 verbs with frames, all A1 prepositions) with a
   full test suite. Everything else depends on this.
2. **Sentence building:** 5 scenes, A1 → A2, on the checker.
3. **Vocabulary:** 16 templates (4 topics × 4 types), the generator, a new bank.
4. **Misaki** as a German tutor with a German voice.
5. **Rename and rebrand,** docs, deploy to its own repo and server.

Each step is a separate slice that is tested before the next one starts.

## 8. Open questions

- **German review (Q1).** Who will review the lexicon, templates, scenes, grammar cards, hints and notes, and
  when? Confirm alignment with the learners' syllabus. Current headwords use the Goethe A1/A2 lists, with
  grammar facts from Wiktionary/kaikki.org and game-authored glosses; this does not replace teacher review.
- **Deadline (Q4).** The German release/demo deadline has not been recorded.

Resolved: the name/domain are Satz Stack and `satz.screepai.moe`; the twist feature was removed; adjective
endings and the subsequent A1/A2 grammar phases are implemented. Do not treat the original phase-1 exclusions
as present limitations. See [the current inventory](open-questions.md) for other cross-document follow-ups.
