# Satz Rows

Satz Rows is the second game mode. The board has one row per German sentence. The verb of each
sentence is already on its row; the learner adds the subject, preposition, article and noun from the
tray. The grammar checker decides whether each row is right (see
[validator-and-safety.md](validator-and-safety.md)). Misaki, the AI tutor, can explain but never grades.

The file name `syntax-rows.md` is kept from the Python version so that old links keep working. The
content is about Satz Rows.

Code: `backend/app/rows.py` (levels, assembly, judging), `backend/app/hints.py` (authored hints),
`backend/app/checker.py` (the checker), `frontend/js/rows-game.js`, `rows-board.js`, `rows-screen.js`.
Scenes: `backend/content/levels/d1.yaml` to `d19.yaml`. Tests: `backend/tests/test_satz.py`,
`test_rows.py`, and `test_custom_puzzles.py` for custom scenes.

Contents: [1 Scene YAML](#1-scene-yaml-schema) · [2 Board assembly](#2-board-assembly-rules) ·
[3 Judging a board](#3-judging-a-board) · [4 Sentence breakdown](#4-sentence-breakdown-trace) ·
[5 Practice boards](#5-practice-boards) · [6 Hints and Misaki](#6-hint-endpoints) ·
[7 Stars and score](#7-stars-and-score) · [8 Adding a scene](#8-how-to-add-a-scene) ·
[9 Removed features](#9-removed-features) · [10 Open questions](#10-open-questions)

## The scenes

Every scene has 3 rows (3 sentences) and 10 columns. `order` is the unlock order: a scene opens when
the one before it has at least 1 star.

| Id | Title (vi / en) | Topic slot | What it practises |
| --- | --- | --- | --- |
| `d1` | Ở trạm xe buýt / At the bus stop | `loops` (Động từ) | verbs with a fixed preposition: *warten auf*, *denken an*, *sprechen mit* |
| `d2` | Ở đâu? / Where are you? | `conditions` (Cách & giới từ) | two-way prepositions answering *wo?* (dative) |
| `d3` | Đi đâu? / Where to? | `conditions` | two-way prepositions answering *wohin?* (accusative), *zu* and *nach* |
| `d4` | Quà sinh nhật / Birthday presents | `loops` | objects: accusative and dative together |
| `d5` | Cuối tuần / The weekend | `functions` (Trật tự câu) | word order: verb second, separable verbs, modal + infinitive |
| `d6` | Đi mua sắm / Shopping | `variables` (Mạo từ) | adjective endings |
| `d7` | Miêu tả / Describing | `variables` | adjective endings |
| `d8` | Của ai? / Whose is it? | `variables` | the genitive |
| `d9` | Vì sao và khi nào? / Why and when | `functions` | subordinate clauses, also first: *wenn*, *ob*, *obwohl* |
| `d10` | Người tôi quen / People I know | `functions` | relative clauses |
| `d11` | Để làm gì? / What for? | `functions` | *zu* + infinitive, *um … zu* and *damit* |
| `d12` | Kế hoạch cuối tuần / Weekend plans | `functions` | joining clauses: *und*, *aber*, *oder* |
| `d13` | Không phải cái này mà là cái kia / Not this but that | `functions` | *sondern* and *denn* |
| `d14` | Ở quầy thông tin / At the information desk | `functions` | questions: question words and yes/no |
| `d15` | Làm quen / Getting to know you | `functions` | *ja* / *nein* answers and indirect questions |
| `d16` | Lời dặn của mẹ / Mum's notes | `loops` | the imperative |
| `d17` | Hôm qua / Yesterday | `loops` | past modals and *es gab* |
| `d18` | Ở quán cà phê / At the cafe | `loops` | polite forms: *könnten*, *hätte*, *würden* |
| `d19` | Không, cảm ơn / No, thanks | `functions` | negation with *kein* and *nicht* |

The topic slot is only a colour on the scene card and in the skill map.

Another kind of scene is built on demand: "Tạo câu đố từ câu" ([api-contract.md](api-contract.md)) gives every
custom puzzle set one scene, id `c-<set>`, with one row per pasted sentence (1 to 5), built by
`backend/app/custom_gen.py` instead of a YAML file. It has up to two checker-verified trap tiles per sentence
(at most six in all), static hints (no Misaki), no stars and no saved progress; the screen labels it
"SATZ ROWS · CÂU ĐỐ CỦA BẠN" with the chip TỰ TẠO. It is served by the ordinary `/api/rows/levels/{id}` endpoints,
is not in the scene list, and its hint endpoint answers 422 to `review: true`.

## 1. Scene YAML schema

`rows.py: _prepare` rejects a file that breaks the rules marked "checked". The example is a shortened
`d1.yaml`.

```yaml
id: d1
kind: satz                  # checked: only "satz" is accepted
order: 1                    # unlock order, 1..19
title: "Ở trạm xe buýt"
title_en: "At the bus stop"
concept: loops              # topic slot: variables | conditions | loops | functions
goal: "Ghép mỗi hàng thành một câu tiếng Đức. ..."
goal_en: "Build one German sentence on each row. ..."
practice: {replace: t4, with: t16}   # optional; when present, checked: both are token ids
rows: 3                     # checked: equals len(sentences) and len(solution)
cols: 10
sentences:
  - goal: "Tôi đang đợi xe buýt."        # Vietnamese sentence the learner builds
    goal_en: "I'm waiting for the bus."
    target: "Ich warte auf den Bus."     # the authored sentence; only used as the voice transcript
    verb: t2                             # checked: a token id that is in this row's solution
    check: {subj: ich, verb: warten, pps: [{prep: auf, noun: Bus}]}   # the checker goal
tokens:
  - {id: t1, text: "Ich", w: 1, topic: variables, is_distractor: false}   # checked: unique ids, w 1..3
  - {id: t2, text: "warte", w: 2, topic: loops, is_distractor: false}
  - {id: t16, text: "dem", w: 1, topic: syntax, is_distractor: true}
solution:                   # one entry per row, tokens left to right
  - {indent: 0, tokens: [t1, t2, t3, t4, t5]}
hints: [...]                # 3 general hints (vi) and hints_en (en)
group_hints: {...}          # optional: 3 hints per error group (and group_hints_en)
```

Notes:

- `check` is the goal given to `check_sentence(tokens, goal)`. Its keys are `subj`, `verb`, `modal`,
  `obj`, `obj2`, `pps`, `adverbs`; the full list is in
  [templates_de/README.md](../backend/content/templates_de/README.md). The goal says which roles must be
  filled, not which word order is used, so more than one correct order is accepted
  (*Heute warte ich auf den Bus* and *Ich warte heute auf den Bus*).
- Every tile text must be a word the lexicon knows. An unknown tile makes the checker raise
  `LexiconError`; that is an authoring error and the tests catch it.
- `topic` on a token is a colour slot: `variables` for nouns and pronouns, `loops` for verbs,
  `conditions` for prepositions, `syntax` (neutral) for articles. Colours never encode gender, because
  a gender colour would give away der / die / das.
- `indent` is always 0 and kept only for the response shape.
- Hints: `hints` is the fallback; `group_hints` (optional) gives three hints for an error group. If a
  group has no hints in the file, `hints.py` falls back to generic hints for the original groups (the verb
  position, case and article hints are in `GENERIC_ROWS_HINTS` and the `_EN` copy).

Language: `title`, `goal`, sentence `goal` and hints have `_en` siblings. `i18n.pick` chooses by the
request's `X-Lang`.

### What the client may see

`GET /api/rows/levels` returns `{id, order, kind: "satz", title, concept, rows, cols}` for each scene.
`GET /api/rows/levels/{id}` returns (never `solution`, `check`, `target`, `is_distractor`, `hints`):

```json
{
  "id": "d1", "order": 1, "kind": "satz", "title": "Ở trạm xe buýt", "concept": "loops",
  "goal": "Ghép mỗi hàng thành một câu tiếng Đức. ...",
  "sentence_goals": ["Tôi đang đợi xe buýt.", "Anh ấy đang nghĩ về kỳ thi.", "Chúng tôi nói chuyện với cô giáo."],
  "expected_output": null, "twist_output": null, "predictions": [],
  "rows": 3, "cols": 10, "indent_cols": 10,
  "tokens": [
    {"id": "t1", "text": "Ich", "w": 1, "topic": "variables"},
    {"id": "t2", "text": "warte", "w": 2, "topic": "loops", "pinned": {"row": 0, "col": 0}}
  ]
}
```

`expected_output`, `twist_output`, `predictions` and `indent_cols` are leftovers kept so old clients do
not break (`null`, `null`, `[]`, and the number of columns). `pinned` marks the given verb with its
start position; the position is where the verb stands in the authored solution row.

## 2. Board assembly rules

The client sends `{"rows": [{"row": 0, "tokens": [{"id": "t1", "col": 0}, ...]}, ...]}`.
`rows.assemble` turns it into sentences, or raises `RowsError` (HTTP 422, Vietnamese or English by
`X-Lang`):

| Rule | Error |
| --- | --- |
| `row` is between 0 and `rows - 1` | "Row n is outside the board" |
| a row appears once | "Row n appears more than once" |
| the tile id belongs to the scene | "Tile 'x' does not belong to this level" |
| a tile is used once on the whole board | "Tile 'x' is used more than once" |
| a verb tile stays on its own row | "The verb 'x' must stay in row n" |
| `col >= 0` and `col + w <= cols` | "Tile 'x' goes outside the board" |
| tiles on a row do not overlap | "Tile 'x' overlaps another tile in row n" |

Empty rows are skipped. Tiles in a row are sorted by `col` and joined with spaces. There is no indent:
column 0 is the first position of the sentence. The pinned verb is held on its row by the client
(`rows-game.js: canPlace` and `remove`) and by the server rule above; it may slide along the row.
The server does not check where in the row the verb stands.

## 3. Judging a board

`rows.run_level(level, rows, include_trace, prediction)` runs the checker on each row in order.
Nothing is executed and no AI is called.

For row `i`, `check_sentence(tiles of row i, sentences[i].check)` gives a verdict. The response is:

```json
{
  "passed": false,
  "rows_passed": [0],
  "error_group": "wrong_article",
  "row": 1,
  "tile": "t16",
  "message": "'Prüfung' là giống cái (die): hãy xem lại 'dem'.",
  "code": "Ich warte auf den Bus\nEr denkt an dem Prüfung\n",
  "actual_output": null, "expected_output": null,
  "unused_distractors": null,
  "sentences": [ {"row": 0, "sentence": "Ich warte auf den Bus.", "passed": true, "...": "..."} ]
}
```

- `passed` is true only when all rows pass. `rows_passed` lists the rows that pass, even when the board
  fails. An empty row fails with `empty`.
- `error_group`, `row`, `tile` and `message` describe the **first failing row** and its first (highest
  priority) problem. `tile` is the id of the tile to mark red, or `null` when the problem is a missing
  element. The `message` is the **rule-only** form: it names the rule and the tile to look at but not the
  right word ("check 'dem' again", not "use 'den'"). The groups and their priority are in
  [validator-and-safety.md](validator-and-safety.md#2-error-groups-and-priority).
- On a pass, `error_group` and `row` are `null`, `message` is the "correct" line and
  `unused_distractors` is the number of distractor tiles left in the tray.
- `code` is the sentences joined with newlines (the client uses it for display only).
- `actual_output` and `expected_output` are always `null` (kept for the old response shape).
- If the request carries `prediction`, the response adds `prediction: {"correct": null}`. The field is
  ignored; the web client no longer sends it.
- `sentences` has one entry per row, in board order. Each entry has `row`, `sentence` (what the learner
  built, with a capital and a full stop), `passed`, `error_group`, `message`, `phrases` (the
  breakdown, next section), `goal` (the authored `check`) and `verb_frame` (the lexicon frames of the
  goal's verb). A correct row also has `sentence_voice`, see below.

### Listening to a correct sentence

For each row that passes, the endpoint adds `sentence_voice`, if voice is configured and the tutor
daily limit is above zero:

```json
{"ticket": "<signed string>", "expires": 1796000000, "transcript": "Ich warte auf den Bus.", "lang": "de"}
```

The transcript is the authored `target` sentence of that row, never what the client sent. Failed rows
never get a ticket. The web client shows a "Nghe" button; it calls `POST /api/misaki/voice` with the
ticket. Issuing a ticket costs nothing; playing it uses the shared tutor quota. Details:
[misaki-chat.md](misaki-chat.md#listening-to-a-reply).

## 4. Sentence breakdown (trace)

With `"trace": true` the response also has `trace: {"steps": [...], "truncated": false}`. There is one
step per phrase the checker found, row by row:

```json
{"row": 0, "code": "auf den Bus", "scope": null,
 "bindings": {"vai trò": "cụm giới từ", "cách": "Akkusativ", "giống": "der", "số": "số ít"},
 "output": ""}
```

`bindings` has the role (subject, verb, object, second object, reflexive pronoun, prepositional
phrase, adverb, separable part, infinitive), and the case, gender (as the article) and number when
they apply. The keys are in the request's language. `scope` and `output` are kept for the old shape.
The web client shows the steps in the "Phân tích câu" panel and lets the learner step with the keycaps
or the arrow keys.

## 5. Practice boards

`GET /api/rows/levels/{id}/practice` returns `{"rows": [...]}`: the authored solution with one tile
swapped for a distractor (`practice: {replace, with}`). It always fails on the swapped tile's row (for
`d1`, *dem* instead of *den*). A scene without `practice` (it is optional, and custom scenes often have none)
returns 422. The practice screen
("Luyện theo lỗi") offers it as "Phân tích câu" and "Sửa lỗi trên bàn"; practice runs do not write stars
or mistake history. See [frontend.md](frontend.md#the-practice-screen).

## 6. Hint endpoints

- `GET /api/rows/levels/{id}/hint?level=1|2|3[&error_group=<group>]` returns authored text,
  `{"level": 1, "text": "...", "source": "canned"}`. `error_group` is one of the checker groups
  (all except `empty`; see [validator-and-safety.md](validator-and-safety.md#2-error-groups-and-priority)); without it you get the scene's general hint.
- `POST /api/rows/levels/{id}/hint?level=1|2|3` takes the board (`{rows, trace_step?, review?,
  previous_rows?, preview?}`). The server **re-runs the board itself**:
  - passing board and not `review`: returns the authored hint, no tutor call;
  - failing board: calls the tutor with task `coach`. The context is the sentence evidence of the failing
    row plus all rows, the scene goal, `hint_level`, `tier` (a deprecated copy of `hint_level`) and the
    authored hint as `reference`. The fallback is that authored hint. `trace_step` (zero-based, must exist in
    the breakdown, else 422) adds `current_phrase` to the context;
  - `review: true` (the "Hỏi Misaki" button after a pass): task `explain`, with `next_step` and, when
    `previous_rows` failed, `previous_attempt`. The fallback is the checker message, plus "try another
    scene" on a pass.

  The response is `{level, text, source: "ai" | "canned"}`.
- The tutor never changes `passed`, stars or score. Prompts and safety rules:
  [ai-tutor.md](ai-tutor.md), [validator-and-safety.md](validator-and-safety.md).

Input limits: 30 rows, 30 tokens per row, token id 40 characters, `level` 1 to 3.

## 7. Stars and score

Computed in the browser (`rows-game.js`) and saved in `localStorage`; the server does not know them.

- Stars: 3 for a pass on the first check with no hint. 2 for a pass within 3 checks using at most hint 1.
  Otherwise 1. A pass is always at least 1 star.
- Score for a scene: `round(300 x stars / 3) + 50 x unused distractor tiles`.
- Hints cap the stars as you open them: hint 1 caps at 2 stars, hint 2 or 3 at 1 star. The button says so.
- A scene unlocks when the one before it has at least 1 star.
- Progress is stored as `{"d1": {"stars": 3, "score": 400}}` under `syntaxstack.rows.progress`. Practice
  boards write nothing.

## 8. How to add a scene

1. Copy an existing scene file to `backend/content/levels/d6.yaml`. Keep `kind: satz`, 3 rows and
   `cols: 10` (the board layout is tuned for them).
2. Write the sentences with words the lexicon has (`backend/content/lexicon/`). Add missing nouns,
   verbs or frames to the lexicon first; every new entry needs a German-speaking reviewer.
3. For each row write `check`, `target`, `verb` and the solution row. Add distractors: other articles,
   the wrong preposition, the wrong verb form. Every swap of a distractor into the solution must fail;
   `test_every_distractor_swap` runs all of them.
4. Write 3 `hints` (concept, direction, specific) in both languages. Add `group_hints` only for groups
   where the generic hints are not good enough.
5. Add the `practice` swap.
6. Restart the server (scenes are cached on first use) and run `python -m pytest -q`. If you add a
   scene, update the id list in `tests/test_satz.py` and the practice mapping in `frontend/js/main.js`
   (`PRACTICE_LEVEL`).

Authored German must be checked by a German-speaking reviewer before it goes to learners. That review
is planned for later (see [deutsch-plan.md](deutsch-plan.md)).

## 9. Removed features

The Python version had prediction of the output, "twist" (change one tile), teach-back, and
explain-prediction. They were removed with the Python content. Their endpoints no longer exist: a `POST` to
`/api/rows/levels/{id}/twist`, `.../teach-back` or `.../explain-prediction` now answers 405 (the static
file mount catches the path). The list of all removed endpoints is in
[api-contract.md](api-contract.md#removed-endpoints).

## 10. Open questions

- The response still carries the Python-era fields `actual_output`, `expected_output`, `code`,
  `prediction` and `trace.scope`. They are harmless; removing them would change the contract.
- `docs/deutsch-misaki-report.md` (step 4) says satz teach-back is allowed. The code has no teach-back
  endpoint any more (removed in step 5); the report is history.
- The coach context carries each unsolved row's authored `check` goal, but the provider receives it trimmed to
  roles (subject, verb, shape of the objects; no preposition or nouns). The answer is now a server guarantee, not
  only a prompt rule: `tutor._run` checks Misaki's reply against the goal of every unsolved row, and a reply that
  contains a sentence passing the checker (any word order) or the corrected phrase is replaced with the authored
  hint (`canned:leak`). The guard data (`_tutor_guard`) is removed from the run response. The run response
  itself still returns the full goal of each row to the browser; that is accepted under the classroom
  fair-play bar (see [validator-and-safety.md](validator-and-safety.md#7-threat-model)).
- Scene text and hints have not been reviewed by a German teacher yet.
