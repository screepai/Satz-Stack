# Puzzle bank (Wort Rescue content)

Wort Rescue never writes a new puzzle while someone plays. A set of hand-written German YAML templates
is expanded **offline** into over a thousand verified puzzles stored in SQLite. At play time the server
only *selects* a stored puzzle and *checks* an answer with the grammar checker.

The bank is German only. The Python bank, templates and generator were removed.

Related: [validator-and-safety.md](validator-and-safety.md) (the checker),
[architecture.md](architecture.md), [operations.md](operations.md#4-regenerating-the-puzzle-bank),
[the template format](../backend/content/templates_de/README.md) (the full field reference for authors).

Files:

| Path | Role |
| --- | --- |
| `backend/content/templates_de/*.yaml` | 24 templates (source of truth, written by hand) |
| `backend/content/templates_de/README.md` | Author guide: block fields, expressions, distractor rules |
| `backend/content/mistakes_de.yaml` | Short notes for named common mistakes (Vietnamese, `_en` siblings) |
| `backend/content/mistake_labels.yaml` | Short labels for the same mistakes (classroom dashboard) |
| `backend/content/grammar_points.yaml` | The 26 grammar points (key, topic, `vi`, `en`); every template block must name one |
| `backend/content/lexicon/*.yaml` | The words the checker knows |
| `backend/scripts/generate_bank_de.py` | Offline generator and verifier |
| `backend/data/puzzles_de.sqlite` | Generated output (rebuilt by the Docker build) |
| `backend/data/generator-de-report.txt` | Report of the last run, including every dropped variant and why |
| `backend/app/bank.py` | Selection, public view, answer checking at play time |
| `backend/app/grammar.py` | Loads `grammar_points.yaml` (`POINTS`, `KEYS`) |

Current bank (seed `20260516`): **3,006 rows = 2,494 playable puzzles + 512 debug-only `find_bug` forms**.
`GET /api/health` reports 2,494, because `count_puzzles()` counts only `debug_only = 0`. The table has a
`grammar` column (the grammar point key) on every row. `data/generator-de-report.txt` may lag behind the
committed `puzzles_de.sqlite`: regenerate it with the bank.

The bank holds only the authored templates' output. Puzzles that learners make from their own sentences
(ids `c-<set>-<n>`) are generated on request, stored separately in `custom.sqlite` for 30 days and never mix
with it; see [api-contract.md](api-contract.md).

## 1. Topics, types and tiers

| Topic key | Name | Template prefix | Skill |
| --- | --- | --- | --- |
| `variables` | Mạo từ (articles) | `artikel_` | gender, plural, article by case |
| `conditions` | Cách & giới từ (cases and prepositions) | `kasus_` | which case after a preposition, wo? / wohin? (two-way prepositions: position in the room) |
| `loops` | Động từ (verbs) | `verben_` | conjugation, verbs with a fixed preposition, separable and modal verbs, the Perfekt |
| `functions` | Trật tự câu (word order) | `satzbau_` | verb second, separable part last, modal + infinitive last, Perfekt word order, weil/dass clauses |

The internal keys are old (they came from the Python game); only the names changed. Block colours are
topic colours. They never encode gender.

Four base puzzle types, plus `transform` and `reply`: one template per topic and type (4 x 6 = 24). `listen` is
derived from `parsons`. The base types:

| `type` | Name in the game | Template suffix | What the learner does |
| --- | --- | --- | --- |
| `fill_blank` | Điền chỗ trống | `_fill` | choose the missing article, preposition or verb form for the `___` |
| `predict_output` | Chọn câu đúng | `_context` | pick the sentence that is correct for the Vietnamese meaning |
| `parsons` | Sắp xếp câu | `_parsons` | put the word chunks in order |
| `find_bug` | Sửa lỗi | `_bug` | tap the wrong word, then choose the fix |

The `type` keys are the old names; `predict_output` and `parsons` are kept for compatibility.

Tier is the difficulty: 1, 2 or 3, matching the number of rows cleared in the game (1, 2, 3 or more).
Each block in a template has a tier.

Snapshot checked against the committed bank on **2026-12-04**. There are 24 authored YAML templates
and four derived Listen families (28 stored template IDs). Playable totals by type:

| Type | Playable puzzles |
| --- | ---: |
| `fill_blank` | 512 |
| `find_bug` | 500 |
| `listen` | 463 |
| `parsons` | 463 |
| `predict_output` | 432 |
| `reply` | 50 |
| `transform` | 74 |

Per topic: Mạo từ 252, Cách & giới từ 598, Động từ 506 and Trật tự câu 1,138. Individual stored
families contain 10 to 234 playable variants. The four `*_fill` templates also supply 512 debug-only forms.
A block's `count` is its maximum kept variants, not a universal 30–50 target. Dropped variants and their
reasons belong to the report produced with that generation; a stale report is not the current bank's count.

### 1.1 Grammar points

Every template block carries a required `grammar` key from `content/grammar_points.yaml`; the key is stored
on both playable and debug-only rows. The catalogue and grammar-card directory each contain 26 points.
Playable counts below include derived Listen puzzles and use the catalogue's topic:

| Topic | Grammar points (key: playable puzzles) |
| --- | --- |
| Mạo từ | `genus` 88, `plural` 58, `possessiv` 11, `adjektivendungen` 56, `komparation` 39 |
| Cách & giới từ | `akkusativ` 24, `dativ` 51, `wechselpraepositionen` 183, `pronomen` 295, `genitiv` 45 |
| Động từ | `konjugation` 54, `trennbare_verben` 24, `modalverben` 35, `perfekt` 427, `verb_praeposition` 42, `imperativ` 48, `praeteritum` 46, `hoeflichkeit` 47 |
| Trật tự câu | `konjunktionen` 67, `fragen` 102, `v2` 214, `weil_dass` 305, `nebensaetze` 50, `relativsaetze` 50, `zu_infinitiv` 65, `negation` 68 |

A grammar point can have puzzles under more than one topic. `GET /api/grammar-points` returns catalogue
entries with their playable counts; the skill map offers practice for each point with at least one puzzle.

The Perfekt blocks use `haben` or `sein` with a Partizip II in last position; the weil/dass blocks put the
finite verb last. Their puzzles accept either clause order: *Er geht zur Bank, weil er Geld wechseln will.*
and *Weil er Geld wechseln will, geht er zur Bank.* The comma is required in both orders; a fronted clause
makes the main clause start with its finite verb. The checker also supports *wenn, ob, als, obwohl, damit,
bevor* and final or embedded relative clauses, with one subordinate/relative clause per sentence.
`pronomen` covers personal pronouns by case and the order of
two objects (two nouns: Dativ before Akkusativ; two pronouns: Akkusativ before Dativ; a pronoun before a noun).
Their wrong options map to the checker's `wrong_auxiliary`, `participle_form`, `participle_position`,
`sub_verb_position`, `missing_comma`, `split_particle_in_sub`, `clause_needs_verb`, `pronoun_case` and
`pronoun_order` groups ([validator-and-safety.md](validator-and-safety.md#2-error-groups-and-priority)).

Each `kasus_*` template ends with a Position group of six blocks (tiers 1 to 3, with 4, 4 and 3 variants
each: 22 per template). It covers the nine two-way prepositions (*in, an, auf, über, unter, vor, hinter,
neben, zwischen*) in paired scenes: *wo?* (dative, *Das Buch liegt im Regal*, with *liegen / stehen / sitzen /
sein*) and *wohin?* (accusative, *Ich lege das Buch ins Regal*, with *legen / stellen / setzen*), including the
contractions *im / am* against *ins / ans*. The wrong options are the other case, a wrong preposition and, in
the context and parsons templates, the wrong verb of the pair (*liegen* for *legen*). The lexicon gained the
verbs *sitzen* and *setzen* and the position nouns for these scenes.

## 2. Template YAML (summary)

A template file is named after its `id` (`artikel_fill.yaml`). The generator exits if the file name and
`id` differ, if `lang` is not `de`, or if `hints` or `hints_en` does not have exactly three entries. The
complete field list is in [templates_de/README.md](../backend/content/templates_de/README.md); in short:

```yaml
id: artikel_fill
lang: de
topic: variables
type: fill_blank
hints: [concept, direction, specific]          # Vietnamese; hints_en has the same three in English
explanation: "{N.lemma} là {gname(N)}. Ở vị trí này cần {answer}."
blocks:
  - tier: 1
    count: 10                                   # keep at most 10 variants from this block
    nouns: [N]                                  # params whose values are lexicon lemmas
    params: {N: [Hund, Katze, Buch, ...]}       # cartesian product, shuffled by seed
    prompt: "Điền mạo từ xác định (der/die/das): {N.lemma} = {N.vi}."
    sentence: "___ {N.lemma} ist hier."
    answer: "{cap(art('def', N, 'nom'))}"
    goal: {subj: {noun: "{N.lemma}", det: def}, verb: sein, adverbs: [hier]}   # the checker goal
    distractors:
      - {name: wrong_gender, frag: "Der"}
      - {name: akk_for_nom, frag: "Den"}
```

- `goal` is the checker goal: who, which verb, what, where. It is how the checker judges every
  generated sentence, including the ones a learner builds in "put the words in order".
- `{...}` expressions are Python expressions evaluated with a restricted set of helpers (`art`, `nf`,
  `contr`, `pres`, `PRON`, `refl`, `cap`, ...). Templates are trusted, team-written content. This is
  the only place where Python is evaluated, and only offline.
- Each distractor has a `name`, a key into `mistakes_de.yaml`. If it has an entry, the note is shown after
  a wrong answer that matches. Names without an entry just get the template explanation.
- A word the lexicon does not know is never used as a distractor (a learner cannot learn from a non-word).

## 3. Generator pipeline (`backend/scripts/generate_bank_de.py`)

Run `python scripts/generate_bank_de.py [--out PATH] [--seed N]` from `backend/`. Default seed
`20260516`, default output `backend/data/puzzles_de.sqlite`.

1. **Load the templates.** One authored file per topic and type (24: four topics times six types, otherwise a `PROBLEM:` line). Listen is derived from Parsons.
2. **Seed.** Each template uses `random.Random(f"{seed}:{template_id}")`, so output does not depend on the
   order of templates.
3. **Candidates.** For each block, the cartesian product of `params`, shuffled, with `derived` values
   computed and `where` filters applied.
4. **Make a variant** (`make_variant`). The generator renders the sentence and the goal, then
   **checks the answer with `check_sentence`: it must pass.** If not, the variant is dropped and reported.
5. **Check every distractor: it must fail.** A distractor that passes (for example *Ich helfe meinen
   Kollegen* where the accusative also fits) drops the whole variant. Distractors equal to the answer are
   skipped; duplicates are merged; at most 4 are kept.
6. **Type-specific work** (below).
7. **De-duplicate** on the visible sentence and answer.
8. **IDs.** Playable: `{template_id}__001`, `__002`, ... in acceptance order. Debug-only: `{template_id}__d001`.
9. **Coverage.** The run fails (exit 1) if a base-type template has fewer than 20 variants, a Transform or Reply
   template has no surviving variant, a topic and tier cell has fewer than 20, or the authored template set is not 24.
   Each derived Listen puzzle must also have two generated distractors.
10. **Atomic write.** A temporary SQLite file is written and `os.replace`d over the bank **only when coverage
    passes**. A failed run leaves the existing bank untouched and removes its temporary file.

Dropped variants are listed in the report with the parameters and the reason, for example
`distractor passed (akk_for_dat): Ich helfe meinen Nachbarn.` (weak nouns: *Nachbarn* is the same in the
accusative and the dative).

### 3.1 `fill_blank`

The skeleton has exactly one `___`. Options are the answer plus up to four distractor fragments.
Both generators use `option_policy.stored_order` to preserve seeded option IDs. The **debug-only form**
takes the first distractor as the wrong word, the answer as the fix and
the other distractors as wrong replacements, and is stored as a `find_bug` row with `debug_only = 1`. It is
used for the "Sửa lỗi" puzzle on an error row.

### 3.2 `predict_output` (pick the right sentence)

Options are sentences: the correct one plus up to four wrong ones, each proven to fail the checker. The
puzzle `code` is empty.

### 3.3 `parsons` (put the words in order)

`chunks` is the correct sentence split with ` | `; a chunk can be several words (`mit dem Bus`). The shuffle
tries up to 80 permutations until one fails the checker (so the starting order is wrong). The ids `l1..ln`
follow the shuffled order, so ids do not disclose the right order. **Any order the checker accepts for the
goal is correct**: *Heute gehe ich ins Kino* and *Ich gehe heute ins Kino* both pass if both satisfy the goal.
All indents are 0. Authored `distractors` are known wrong orders used only to attach a note when the
learner's final order equals one of them.

### 3.4 `find_bug` (fix the mistake)

The template marks one wrong word in brackets: `Ich warte auf [die] Bus.` The words become lines
(`l1..ln`, indent 0). A marked fragment may be several words; the row stores `bug_span`, so a replacement can
contract or expand it (*in dem* to *im*). Options are:

- the correct fix,
- wrong replacements for the wrong word (`wrong_fix`), and
- up to two decoys on other words (`wrong_line`): a plausible wrong change to a different word, each proven
  to fail the checker. Decoys are chosen by word class (article for article, verb form for verb form),
  and never on adverbs or fixed phrases.

So the options always cover at least two different words, and the option list does not reveal which word is
wrong.

### 3.5 Storage

All variable data is JSON in the `data` column. Every row has `lang: "de"` and the checker `goal`.

`fill_blank` and `predict_output` (abridged):

```json
{"lang": "de", "goal": {"subj": {"noun": "Handy", "det": "def"}, "verb": "sein", "adverbs": ["hier"]},
 "options": [
  {"id": "a", "name": "wrong_gender", "note": "Sai giống của danh từ. ...", "note_en": "...",
   "text": "Die", "sentence": "Die Handy ist hier.", "correct": false, "actual_output": null},
  {"id": "b", "text": "Das", "correct": true, "actual_output": null}]}
```

`parsons`: `lines` (`[{id, text}]`, shuffled), `solution` (`[{line_id, indent: 0}]`, one right order) and
`distractors`. `find_bug`: `lines` (`[{id, text, indent: 0}]`), `bug_line`, `bug_span`, `options`
(`[{id, line_id, text, correct, ...}]`).

SQLite schema:

```sql
CREATE TABLE puzzles (
    id TEXT PRIMARY KEY,            -- artikel_fill__004, artikel_fill__d019
    template_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    type TEXT NOT NULL,             -- fill_blank | predict_output | parsons | find_bug | transform | reply | listen
    tier INTEGER NOT NULL,          -- 1..3
    debug_only INTEGER NOT NULL DEFAULT 0,
    prompt TEXT NOT NULL,           -- Vietnamese; prompt_en is the English text
    code TEXT,                      -- the sentence with ___ (fill_blank), the wrong sentence (find_bug), else ""
    grammar TEXT NOT NULL,          -- key from grammar_points.yaml
    expected_output TEXT NOT NULL,  -- always "" (old field name)
    solution_code TEXT NOT NULL,    -- the correct German sentence
    explanation TEXT NOT NULL,
    hints TEXT NOT NULL,            -- JSON list of 3 strings
    data TEXT NOT NULL,             -- JSON, shapes above
    prompt_en TEXT NOT NULL, explanation_en TEXT NOT NULL, hints_en TEXT NOT NULL
);
CREATE INDEX idx_puzzles_select ON puzzles (topic, tier, debug_only);
CREATE INDEX idx_puzzles_template ON puzzles (template_id);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- one row: seed
```

`bank._connect()` opens the file with `file:...?mode=ro`, so the server cannot modify the bank. A bank whose
rows are not `lang: de` is refused (`Malformed`).

## 4. Selection at play time (`bank.select_puzzle`)

### 4.1 Request

`POST /api/puzzle/next` body: `topic`, `tier`, `level` (default `standard`), `kind` (default `rescue`),
`template_id`, `exclude_ids`, `exclude_templates`. `kind: "rescue"` needs `topic` and `tier`;
`kind: "debug"` needs `template_id`; otherwise 422. Fields for ranked runs and matches are in
[api-contract.md](api-contract.md).

### 4.2 `rescue` and `last_commit`

1. A missing `topic` becomes a random topic; a missing `tier` becomes 3.
2. SQL: `topic = ? AND tier = ? AND debug_only = 0`.
3. Remove ids in `exclude_ids`. The solo HTTP endpoint retries without the seen-ID list if every otherwise
   matching puzzle is excluded; ranked, room and match selection retain their own rules. An explicit
   `different_from` puzzle remains excluded. If no eligible alternative exists the answer is 404.
4. If `template_id` is given keep only that template.
5. `exclude_templates` is a **soft** preference. The client sends its last 3 templates.
6. Choose a **type first**, then choose uniformly among its eligible rows. The four base types share 50%
   according to `TYPE_WEIGHTS[level]`:

| Level | fill_blank | parsons | predict_output | find_bug |
| --- | --- | --- | --- | --- |
| `easy` | 3 | 3 | 2 | 1 |
| `standard` | 2 | 2 | 2 | 2 |


Transform gets 20%, Listen 15% and Reply 15%. Only encountered grammar is eligible for these three types
(`met_grammar`, seen bank IDs, or deliberate grammar/template practice). Missing types are renormalized; bank
volume does not change their intended share. Listen requires server audio, respects `listen_disabled` and is
excluded from ranked/races and live duels.

### 4.2a The `grammar` filter

`POST /api/puzzle/next` accepts `grammar` (a key of the catalogue; 422 for an unknown key, or when it comes with
`set_id`, run, match or room credentials). With `kind: "rescue"` the `topic` defaults to the point's topic in
the catalogue (and `tier` to 3), and only rows with that `grammar` are candidates. When the requested tier has
none, any tier of that point and topic is used. Weights and `exclude_*` work as above.

### 4.3 `debug`

1. All rows of `template_id` (404 if none; a PvP bug family `<topic>_bug` falls back to that topic's
   `find_bug` rows), minus `exclude_ids`.
2. Prefer `find_bug` rows (native ones and the debug-only forms); otherwise the template's playable rows.
3. Pick uniformly at random. Topic, tier and type weights are ignored, so a debug puzzle can have a
   different tier from the puzzle that was failed.

### 4.4 Rematch

`GET /api/puzzle/{id}/rematch?level=` picks a different variant of the same template and tier
(`exclude_ids=[original id]`).

### 4.5 Ranked and live matches

With a valid run or match pair, candidates are sorted by id and the pick comes from the run's seeded
generator, so every machine picks the same puzzle. A match releases the oldest completed exclusion when a
family is used up, so a long match never stalls ([pvp.md](pvp.md)).

## 5. The player view

`bank.public_puzzle(row, level)` returns these common fields: `id, template_id, topic, type, tier, prompt, code,
expected_output (null), lines, options, lang ("de"), grammar` (custom `c-` puzzles carry `grammar: null`).
`POST /api/puzzle/next` can add `speech` and `speech_audio` for a `parsons` puzzle when `listen` is true
([api-contract.md](api-contract.md#listening-audio)). It never contains `correct`, `solution_code`,
`explanation`, `hints`, `name`, `note`, `bug_line`, `goal` or `distractors` (`test_public_views_never_leak`).

- `predict_output`: `code` is `""`.
- `parsons`: `code` is `""`, `options` is `null`, `lines` is `[{id, text}]`.
- `find_bug`: each public option carries `line_id`; submitted indentation is zero.
- `transform`: shuffled `lines` with spare chunks, plus `source` and localized `instruction`.
- `reply`: shuffled `lines` with spare chunks, plus `bubble`, localized `bubble_translation` and optional
  `speech_audio` for the bubble.
- `listen`: shuffled `lines` with spare chunks, a generic prompt, empty `code`, and an opaque audio ticket.
  There is no canonical sentence or gloss in the initial payload.
- `question` and `exclamation` flags request client-added punctuation. They are not punctuation tiles.

See [the detailed type contracts](api-contract.md#post-apipuzzlenext) for conditional fields.

`option_policy.visible_options` selects up to three options for `easy` and four otherwise. It includes the
correct answer even if an older row stores it outside that slice, then shuffles with a seed derived from the
puzzle ID and level. Option IDs remain stable and the public response strips correctness metadata.

## 6. Answer checking (`bank.check_answer`)

The server rebuilds the learner's sentence from ids it owns and runs `check_sentence` with the puzzle's goal.

| Type | Sentence that is checked | Group on a wrong answer |
| --- | --- | --- |
| `fill_blank` | `code` with `___` replaced by the chosen option's text | the checker's group |
| `predict_output` | the chosen option's text | the checker's group |
| `find_bug` | the wrong sentence with the chosen word replaced | `wrong_line` if the word is not the wrong one, else `wrong_fix` or the checker's group |
| `parsons` | the chunks in the learner's order | the checker's group (for example `verb_position`) |
| `transform` | the selected chunks in order, matched to the transformed goal | `unchanged_transform` for an unchanged source; otherwise the checker's group |
| `reply` | the selected chunks in order, matched to the intended reply meaning | the checker's group; grammatical off-topic replies are `wrong_meaning` |
| `listen` | the selected chunks in order, matched to the hidden sentence goal | the checker's group |

Transform, Reply and Listen allow unused spare chunks. After any Listen submission the response includes
`listened_text`, localized `gloss` and its audio; ordinary `solution_code`/explanation reveal rules still apply.

Response shaping: a correct answer always returns `solution_code` and `explanation`; a wrong one returns them
only when `reveal` is true. The `message` is rule-only unless `reveal` is true
([validator-and-safety.md](validator-and-safety.md#3-reveal-and-rule-only-messages)). For a wrong answer the
explanation is `"{note} {explanation}"` when the option has a note. Invalid input (unknown `option_id`,
wrong set of `line_id`s, indent not 0) is HTTP 422. A response with the solution also has `gender_marks` and,
when voice is configured, `sentence_voice` ([api-contract.md](api-contract.md)).

## 7. How to add a variant or a template

### 7.1 More variants for an existing concept (the normal case)

1. Open the template, for example `backend/content/templates_de/artikel_fill.yaml`.
2. Under the tier you want, add a block (or extend `params` of an existing one). Every noun, verb and
   preposition must be in the lexicon.
3. Give the block a `prompt`, `prompt_en`, `sentence` (or `chunks`), the answer field for the type, a `goal`
   and distractors with a `name`. Add a note for each new name in `content/mistakes_de.yaml`
   (Vietnamese and `_en`) and a short label in `mistake_labels.yaml`.
4. Make sure every distractor is genuinely wrong for the goal. The generator drops ambiguous variants, but a
   block whose distractors always pass yields zero variants.
5. Run `python scripts/generate_bank_de.py` and read the report: kept, dropped and why, per block.
6. Run `python -m pytest -q`. `test_bank_de.py` and `test_bank_integrity.py` re-verify every stored puzzle.
7. Have a German-speaking reviewer read new sentences before they reach learners.

### 7.2 A new template

The generator requires exactly 24 authored templates, one per topic and type (the four base types plus
`transform` and `reply`); it derives the four `listen` sets from the parsons ones, so the bank has 28 template ids. To
add another you must change that rule on purpose: relax the check in `build()`, the counts (28) in
`tests/test_bank_integrity.py` and `tests/test_bank_de.py`, and every doc that says 24. Replacing one of the 24 (same topic and type,
new `id`) needs only a new file and a regenerate.

### 7.3 Coverage requirements

| Requirement | Enforced by |
| --- | --- |
| Base and derived Listen families have at least 20 playable variants; Transform/Reply families have at least one | generator exit status; `test_generator_schema_metadata_and_coverage`, `test_bank_shape` |
| Every topic x tier cell has at least 20 playable variants | same |
| 24 authored templates, one per topic x type | generator (`PROBLEM:`), `test_bank_shape` |
| Every answer passes the checker; every distractor fails it | generator (drops), `test_solutions_pass_and_distractors_fail`, `test_every_stored_answer_and_distractor` |
| Exactly one correct option; it is among slots `a` to `c`; distinct option texts | `test_every_puzzle_is_consistent` |
| `find_bug` options reference words, and every level still shows the right one | `test_find_bug_options_reference_words_for_every_level` |
| No `{` left in prompt, explanation or hints; 3 non-empty hints | `test_every_puzzle_is_consistent` |
| Public view never leaks the answer | `test_public_views_never_leak`, `test_public_contract_has_no_solution_fields` |
| A failed coverage check leaves the old bank untouched | `test_failed_coverage_preserves_existing_bank` |
| Same seed gives the committed schema, metadata and puzzle rows across SQLite versions | `test_generator_schema_metadata_and_coverage`, `test_committed_bank_matches_a_fresh_build` |

## 8. Determinism

Same seed, same templates, same lexicon and same Python give the same file. The migration check compared a
fresh build with the earlier one by SHA-256 (`backend/MIGRATION_REPORT.md`). Other Python versions were not
tested; the generator relies on `random.Random(str)` seeding with `shuffle` and `randrange`.

## 9. Open questions

- **Content review (Q1).** A German teacher or mentor has not yet signed off on the lexicon, templates,
  sentences and notes. Review is planned and does not block implementation.
- **Legacy response cleanup (Q10).** D8 chose removal of unused compatibility fields, but `expected_output`
  and `actual_output` remain in `bank.py` responses. Keep documenting the current API until the implementation,
  clients, mocks and tests change together. `code`, `solution_code`, topic keys and type keys stay intentionally.
- **Debug-tier policy (Q11).** Selection ignores the requested tier and samples the chosen template across tiers.
  D7's recorded tier-1 preference is not enforced. Decide whether to implement that preference or revise it;
  the current behavior is described in section 4.3.

Resolved: `kasus_fill` block 1 uses `count: 4`; variant counts come from authored blocks; the last 500 seen bank
IDs persist in localStorage and sync and are sent as `exclude_ids`. These are no longer open questions.
See the [current inventory](open-questions.md) and [decision history](open-questions-triage.md).
