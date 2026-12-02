# German vocabulary templates (Wort Rescue puzzles)

One file per topic × authored type (the original four plus Transform and Reply). `scripts/generate_bank_de.py` expands them into
`data/puzzles_de.sqlite`, preserving the existing SQLite schema. Every answer must pass
`app.checker.check_sentence(tokens, goal)` and every distractor must fail it; a variant where a
distractor passes is dropped and reported, never shipped.

Topics keep the game's internal keys and colours:
variables = Artikel (articles, gender, plural), conditions = Kasus (cases, prepositions),
loops = Verben (verb forms, verb + preposition / case), functions = Satzbau (word order).

Types keep the bank's keys: `fill_blank` (fill the gap), `predict_output` (pick the correct
sentence), `parsons` (put chunks in order), `find_bug` (find and fix the wrong word).

## Template fields

`id`, `lang: de`, `topic`, `type`, `hints` / `hints_en` (3 each), `explanation` / `explanation_en`,
`blocks`. A block may override `hints*` and `explanation*`.

## Block fields

| Field | Types | Meaning |
| --- | --- | --- |
| `grammar` | all | Required key from `content/grammar_points.yaml`; missing or unknown keys fail generation. Stored on visible and debug puzzles. |
| `tier` | all | 1, 2 or 3. |
| `count` | all | Maximum variants kept from this block (after dropping bad ones). |
| `params` | all | Name -> list of values. Cartesian product, shuffled by seed. A value that is a map becomes an object with attribute access (`X.v`, `X.vi`, `X.g`). |
| `nouns`, `verbs` | all | Param names whose string values are lexicon lemmas; they become Noun / Verb objects. |
| `derived` | all | Name -> expression, evaluated in order after params. |
| `where` | all | Expressions; a combination is kept only if all are true. |
| `prompt`, `prompt_en` | all | Question text. |
| `goal` | all | The checker goal (subj, verb, modal, obj, obj2, pps, adverbs). Every string inside is rendered. A string that is exactly one `{expr}` keeps the expression's type (so a map or list stays one). |
| `goal_extra` | all | Optional expression giving a map merged into `goal`; list values (pps, adverbs) are concatenated. |
| `sentence` | fill_blank | Sentence with exactly one `___`. |
| `answer` | fill_blank | The fragment that fills `___`. |
| `sentence` | predict_output | The correct sentence. |
| `chunks` | parsons | The correct sentence split with ` \| `. A chunk may hold several words (`mit dem Bus`). Any order the checker accepts with the goal is correct. Chunks are written as they stand mid-sentence (pronouns and adverbs lower case); whichever chunk comes first is capitalised for display and checking. |
| `sentence` | find_bug | The wrong sentence; exactly one `[...]` marks the wrong word (it may render to several words only if the fix does too). |
| `fix` | find_bug | The right replacement for the bracketed word. |
| `mistake` | find_bug | Mistake name for the bug itself (looked up in `content/mistakes_de.yaml`). |
| `distractors` | all | fill_blank `{name, frag}`; predict_output `{name, sentence}`; parsons `{name, sentence}` (a known wrong order, used only to match a mistake note); find_bug `{name, rep}` (a wrong replacement for the bug word). `name` is rendered too. |

Distractor rules: a distractor that renders equal to the answer (case-insensitive) is skipped, not
an error; duplicate distractors are merged; at most 4 are kept (bank MAX_DISTRACTORS). A distractor
that uses a word the lexicon doesn't know is dropped (a learner can't learn from a non-word).
A variant left with no distractors is dropped for fill_blank and predict_output.

Tokenising for the checker: split on spaces and strip the final `.`, but keep lexicon phrases
(`nach Hause`, `zu Hause`) as one token.

## Expressions inside `{...}`

Plain Python expressions over the names below; no other builtins except `len`, `str`, `min`,
`max`. Conditional expressions and string methods (`.lower()`, slicing) are allowed.

| Name | Meaning |
| --- | --- |
| Noun object | `.lemma`, `.gender` (`m`/`f`/`n`), `.plural` (or `None`), `.vi`, `.mass`. |
| Verb object | `.lemma`, `.vi`, `.particle` (`""` when none), `.reflexive` (truthy when reflexive), `.modal`. |
| `noun(lemma)`, `verb(lemma)` | Look up a lexicon entry. |
| `art(kind, N, case, num="sg")` | Determiner. kind `def`, `indef`, `neg`, `mein`, `dein`, `sein`, `ihr`, `unser`, `euer`; case `nom`, `akk`, `dat`. |
| `nf(N, case, num="sg")` | Noun form (weak nouns: `Nachbarn`; dative plural: `Kindern`). |
| `contr(prep, article)` | `im`, `ins`, `am`, `ans`, `zum`, `zur`, `beim`, `vom` when the pair contracts, else `"prep article"`. |
| `pres(V, p)` | Present form; `p` 0 ich, 1 du, 2 er, 3 wir, 4 ihr, 5 sie. For a separable verb, the stem form (`rufe`). |
| `PRON[p]` | Subject pronoun: ich, du, er, wir, ihr, sie. |
| `PRON_GOAL[p]` | Subject goal for the same person index. Index 5 specifies plural *sie* (“they”). |
| `PRON_VI[p]`, `PRON_EN[p]` | tôi, bạn, anh ấy, chúng tôi, các bạn, họ / I, you, he, we, you all, they (lower case; use `cap()` at the start of a sentence). |
| `refl(p)` | Reflexive accusative pronoun: mich, dich, sich, uns, euch, sich. |
| `cap(s)` | First letter upper case. |
| `gname(N)`, `gname_en(N)` | "giống đực (der)" / "masculine (der)" and so on. |
| `answer` | In hints and explanations only: the fill fragment, the correct sentence, one right order, or the fix. |

`grammar` is also exposed by `public_puzzle` and tutor attempt context (custom `c-` puzzles use null).

When a prompt specifies “she” or “they”, use `subj: {pronoun: sie, number: sg}` or
`subj: {pronoun: sie, number: pl}`. A bare `subj: sie` allows either number. Formal address uses `subj: Sie`.
When a prompt specifies an amount, use a cardinal in the noun goal, such as
`obj: {noun: Euro, quantity: hundert}`.
For an activity after `gehen`, use a goal such as `{verb: gehen, activity: einkaufen}`.
For an exercise that distinguishes place from target with `auf`, specify the case in
the prepositional phrase goal, for example `{prep: auf, noun: Bahnsteig, case: dat}`.
`GET /api/grammar-points` returns the authored catalogue with `count` of visible puzzles.
Practice `POST /api/puzzle/next` accepts `grammar`; selection falls back to any tier of that point
when the requested tier has no candidates. It cannot accompany custom-set, run, match or room credentials.
Pronoun tier 3 teaches neutral object order: two nouns Dativ–Akkusativ, two pronouns Akkusativ–Dativ,
and a pronoun before a noun. Contextual emphasis outside this neutral order is outside these exercises.

## Transform, Listen and Reply

`transform` and `reply` use `chunks` like Parsons, plus `distractors: [chunk, chunk]`
(two or three spare chunks, from source forms or near misses). The correct order is checker-verified;
answers may omit spare chunks and use any order satisfying `goal`.
Transform blocks require `source`, `instruction`, `instruction_en` and the target `goal`.
Reply blocks require `bubble` (German), `bubble_translation`, `bubble_translation_en`, and
`prompt` / `prompt_en` describing the intended reply meaning, plus the reply `goal`.
Do not put a canonical German answer in the meaning prompt. These are bank puzzles only.

Listen has no YAML file: every visible Parsons variant also produces a Listen variant with the
same grammar, goal and correct chunks, plus near-miss chunks. The original bilingual meaning
prompt is retained privately as its gloss. All listening hints are built by the server, never the
Parsons answer-bearing hints. Public payloads contain neither this gloss nor the canonical sentence.
Seed Transform/Reply families are exempt from the original twenty-variant family minimum;
the original topic/tier coverage minimums remain mandatory.

## Imperative, past and polite goals

- `mood: imperative`, `person: du | ihr | Sie`, `exclamation: true`: command forms
  come from verb lexicon `imperative_du` stems/forms and optional `imperative_ihr` /
  `imperative_Sie` overrides (sein). `imperative_e_to_i` flags the e→i change and
  registers the unchanged short stem as a correctable tile. No punctuation tile is authored.
- `tense: past`: sein/haben and the five past modals use lexicon `past` arrays in
  ich/du/er/wir/ihr/sie order. geben has only `impersonal_past: gab`, with es and an
  accusative object; ordinary verb Präteritum and Plusquamperfekt are unsupported.
- `polite: true`: lexicon `polite` arrays for haben, werden, können and sein. Scope is
  hätte gern, würde gern + infinitive, könnte in questions, and wäre in fixed das/es
  phrases. Use `modal: werden` for würde + infinitive and `modal: können` for könnte.
  A plain form against this goal is `wrong_meaning` with the polite-form message.

Public bank puzzles expose `exclamation: true` for commands, alongside the existing
`question` field. Public levels can expose `sentence_exclamations: [boolean, …]`,
parallel to `sentence_questions`. The game adds `!` itself. No new scenes are authored here.
`imperativ`, `praeteritum` and `hoeflichkeit` have starter grammar cards and seed blocks
in `verben_parsons`; Transform also has a seed for each phase.

Goals in template blocks and scene rows may carry `focus: [participle_form]` and
`quiet: [wrong_case]`. Both accept only checker group names. Focus groups are
reported first, quiet groups last; all issues still fail the answer, even if only
quiet issues remain. Existing priority and tile order break ties. If a group is
in both lists, focus wins. These fields stay private and never enter public puzzles.

Perfekt blocks focus on `participle_form` and `wrong_auxiliary`; case blocks on
`wrong_case`; word-order blocks on `verb_position` and `sub_verb_position`; adjective
blocks on `adjective_ending`. Blocks that do not teach clause punctuation use
`quiet: [missing_comma]`. These preferences only reorder feedback, never accept answers.

The number lexicon is the `numbers` list in `lexicon/words.yaml`: each entry has
`lemma`, integer `value` (at least 2), `vi`, and `en`. Cardinals are uninflected;
count nouns following them are plural, with strong plural adjective endings and
the usual dative plural -n. Bare mass quantities such as `zwei Wasser` remain allowed.
Verb frames include `{}` for licensed absolute uses (for example `essen`, `lesen`);
only verbs whose every frame has an object require one in a standalone main clause.
Subordinate and infinitive ellipsis retain their existing treatment.

Three existing Parsons blocks were expanded: `satzbau_parsons` 38 (five variants,
`ein bisschen`), 44 (three variants, including two object-`es` orders), and
`artikel_parsons` 11 (four variants, including three number phrases). Hints are
specific to the variant. There are still 24 authored templates; listening variants
continue to be derived from Parsons.

The transform/reply/Parsons and scene-row prompt audit found their existing explicit
past, polite-request and du/ihr/Sie instructions already represented in goals; no
existing prompt or meaning goal needed changing. The added Perfekt `es` variant
explicitly names `tense: perfekt`. Meaning is checked only by the named goal.

Solo practice can use `habit_groups` to choose between equally small inflection
repairs for the same object in a simple clause. A correct reading or a better match
to the authored object takes precedence. `mistake_counts` sets the feedback step.
