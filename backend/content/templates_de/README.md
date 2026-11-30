# German vocabulary templates (Wort Rescue puzzles)

One file per topic x type (4 x 4 = 16). `scripts/generate_bank_de.py` expands them into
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
| `PRON_VI[p]`, `PRON_EN[p]` | tôi, bạn, anh ấy, chúng tôi, các bạn, họ / I, you, he, we, you all, they (lower case; use `cap()` at the start of a sentence). |
| `refl(p)` | Reflexive accusative pronoun: mich, dich, sich, uns, euch, sich. |
| `cap(s)` | First letter upper case. |
| `gname(N)`, `gname_en(N)` | "giống đực (der)" / "masculine (der)" and so on. |
| `answer` | In hints and explanations only: the fill fragment, the correct sentence, one right order, or the fix. |

`grammar` is also exposed by `public_puzzle` and tutor attempt context (custom `c-` puzzles use null).
`GET /api/grammar-points` returns the authored catalogue with `count` of visible puzzles.
Practice `POST /api/puzzle/next` accepts `grammar`; selection falls back to any tier of that point
when the requested tier has no candidates. It cannot accompany custom-set, run, match or room credentials.
Pronoun tier 3 teaches neutral object order: two nouns Dativ–Akkusativ, two pronouns Akkusativ–Dativ,
and a pronoun before a noun. Contextual emphasis outside this neutral order is outside these exercises.
