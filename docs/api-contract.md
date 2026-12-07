# Satz Stack API contract (v1)

Backend: Python FastAPI in `backend/`, serves the static frontend from `frontend/` at `/` and the API under `/api`.
Run: `cd backend && python -m uvicorn app.main:app --port 8000`
The server keeps no learner accounts. Game state (grid, score, mistakes, streak) lives in the browser. The server owns puzzles, scenes and correctness; it also keeps classroom rooms, ranked runs, live 1v1 matches, shared custom puzzle sets and, for the optional device sync, an opaque progress object behind a hashed code.

All user-facing strings (prompt, message, explanation, hints) are Vietnamese with full diacritics, unless the request
asks for English (next section). German sentences, words and option texts are always German.

## Language (Vietnamese or English)

Every HTTP request may send the header `X-Lang: en` or `X-Lang: vi`. Missing or unknown means `vi`. The language only
changes display text (prompts, hints, explanations, checker `message`, `detail` of errors, scene titles and goals,
dashboard labels, canned tutor fallbacks); the German content, the options and their order, the answers, the verdicts,
the puzzle selection and every ranked / PvP replay are the same in both languages.

The PvP WebSocket takes the language per connection: `/api/pvp/ws?ticket=...&lang=en`. Messages sent to that player
(coach lines, suggestions, errors, the cancel reason, Misaki's title) are in it; the two players of a match may differ.
Without `lang` the connection keeps the language of the request that created the ticket (`X-Lang`, default `vi`).

Generated nicknames follow the language of the request too (`GET /api/nickname`, random classroom names, the "Bot" opponent): Vietnamese
"Mèo Xanh 42", English "Blue Cat 42" (`<adjective> <animal> <NN>`, same length rules). A name already chosen is never translated, and
the check that a ranked / race name is a generated one accepts both forms.

Misaki's AI tutor: the body sent to the provider for every task is `{"task", "lang": "en" | "vi", "context", "content_language": "de"}`,
and the reply cache is keyed by the language as well.

Implementation: `backend/app/i18n.py` (`LangMiddleware`, `tr(vi, en)`, `pick(obj, field)`). Authored content keeps the
English text in a sibling field with an `_en` suffix (`prompt_en`, `hints_en`, `explanation_en`, `title_en`, `goal_en`,
`group_hints_en`, and `<name>_en` keys in `mistakes_de.yaml`, `mistake_labels.yaml` and `misaki_coach.yaml`).

## Device header (`X-Device-Id`, optional)

The browser sends `X-Device-Id: <random id>` on every API request (the 32-character id it keeps in local storage).
The server uses it only to count per-client limits. Every limit that was per client IP now has two buckets: the
device and the IP (`CF-Connecting-IP` when present). Both must have room. The per-device value is the one written
for the endpoint; the per-IP value is 10 times that, so a class behind one school IP does not share one bucket.
The tutor-backed calls are the exception: 40 real calls a day per device and 250 per IP. Without the header, or when
it is empty or longer than 64 characters, only the IP bucket is used, with the per-device value (the old IP-only
limit). The header never changes a response and an unknown value is not an error; it is not authentication. The
endpoints that use it: the tutor-backed calls (coach hints, `explain`, `rematch`, `debrief`, Misaki chat, puzzle and
voice, Satz Rows hints that use the tutor), `POST /api/custom/sets`, `GET /api/listen/{token}.wav`,
`POST /api/rooms`, `GET /api/nickname`, `POST /api/runs`, `POST /api/races`, the sync-code endpoints and the
`/api/pvp` POST endpoints (these use the `device_id` of the body instead). Details and values:
[validator-and-safety.md](validator-and-safety.md#6-quotas-and-limits).

## Enums

Phase L adds checker groups `word_order` (immediately after `verb_position`) and `negation` (next).
`GET /api/grammar-points` and `GET /api/grammar` include key `negation` (topic `functions`).
Negated goals use `negated: true`; a Reply that contradicts a negative bubble uses `reply: doch`.

Puzzle answer requests accept optional `mistake_counts`, a map from error group to its **previous** count
for this puzzle, e.g. `{"negation": 1}`. Scene run requests use a per-row map,
e.g. `{"mistake_counts": {"0": {"negation": 1}, "1": {"word_order": 2}}}`. Counts must be integers
from 0 to 1,000,000; unknown group names are rejected. Default `{}` keeps existing callers working.
The client owns the maps: update only the returned error group/count, preserve other groups and rows,
and discard the map on the next puzzle/scene. Counts describe presentation, never grading.

Both responses add `feedback: null` on success, otherwise:

```json
{"count": 2, "stage": "rule", "text": "Nicht usually goes at the end…", "grammar": "negation", "show_answer": false}
```

At count 1, `stage: hint` supplies a short hint and `grammar: null`. Transform and reply puzzles use the
diagnosed subject or object for agreement, pronoun-number and case cues when available. Other puzzle
hints use the authored text or the listening cue.

Puzzle answers and scene runs may send `habit_groups`, a list of checker error groups from recent
practice. In solo practice it can select between equally small inflection repairs for the same
object when both readings fit the goal equally well. The selected repair controls feedback.
At count 2, `stage: rule` supplies the rule-only diagnosis and card key (nullable for groups with no card).
At count 3 or higher, solo receives `stage: offer_answer`, `show_answer: true`, and the same rule/card;
there is no automatic answer. Responses saturate `count` at 3. Scene feedback applies to the first failed
row, identified by existing `row`; passed rows do not increase any count. For explicit solo answer display,
resubmit the same puzzle answer with `reveal: true`. For scenes, resubmit `/run` with `reveal_row: <row>`;
the response adds `revealed_answer: {row, sentence, tokens: [{id, col}]}` for that row only. This field is
absent without an explicit reveal request. It does not pass the row or change its diagnosis.
Listen shows text/gloss after submission as before and the explicit reveal supplies `solution_code`.

Ranked/race clients must keep sending `run_id`/`run_token`; duel clients must keep sending
`match_id`/`match_token`. Presence of any of these fields suppresses `reveal` on both `/answer` and
`/explain`; the third feedback step remains `rule` with `show_answer: false`. Missing or invalid partner
credentials never enable a reveal. A correct submitted answer still returns its normal solution.

Topic keys are the original internal keys; only their names changed. They also name the block colours.

| `topic` key | Vietnamese name | English name | Colour |
| --- | --- | --- | --- |
| `variables` | Mạo từ | Articles | Matcha |
| `conditions` | Cách & giới từ | Cases & prepositions | Mustard |
| `loops` | Động từ | Verbs | Coral |
| `functions` | Trật tự câu | Word order | Ice |

- `topic`: `"variables" | "conditions" | "loops" | "functions"`
- `type`: `"parsons" | "fill_blank" | "predict_output" | "find_bug"`, shown as Sắp xếp câu (put the words in order), Điền chỗ trống (fill the gap), Chọn câu đúng (pick the right sentence) and Sửa lỗi (fix the mistake)
- `tier`: `1 | 2 | 3` (1 row cleared → 1, 2 rows → 2, 3+ rows → 3; a 4+ "Boss" clear = the client requests two tier-3 puzzles)
- `level`: `"easy" | "standard"`. The game offers two choices, **Dễ** (`easy`: 3 options, the first hint free) and **Chuẩn** (`standard`: 4 options).
- `kind`: `"rescue" | "debug" | "last_commit"`. `debug` is the "Sửa lỗi" puzzle for a ✕ error row; `last_commit` is "Cơ hội cuối" (Last Chance). The names are kept for compatibility.
- `error_group` of a checked sentence: `"empty" | "missing_comma" | "clause_needs_verb" | "split_particle_in_sub" | "sub_verb_position" | "missing_element" | "verb_position" | "wrong_auxiliary" | "participle_position" | "participle_form" | "extra_word" | "wrong_preposition" | "wrong_conjunction" | "comparison_word" | "wrong_case" | "pronoun_case" | "relative_pronoun" | "pronoun_order" | "wrong_article" | "adjective_ending" | "genitive_ending" | "comparative_form" | "wrong_conjugation" | "wrong_meaning"`, in priority order (see [validator-and-safety.md](validator-and-safety.md#2-error-groups-and-priority)). Fix-the-mistake puzzles also use `"wrong_line"` (a word that was not the wrong one) and `"wrong_fix"` (right word, wrong replacement).

## GET /api/health
```json
{ "ok": true, "puzzles": 1360,
  "tutor": { "configured": true, "provider": "n8n", "calls_today": 12, "ai_today": 10, "fallback_today": 3, "leak_today": 1, "blocked_today": 0, "limit": 500, "client_limit": 40 },
  "store": "memory" }
```
`puzzles` counts playable rows only; the debug-only `find_bug` forms are not included (`0` means the bank file is missing). `store` is `"redis"` when the optional Redis store (`SYNTAX_STACK_REDIS_URL`) answers a ping, else `"memory"`; it never includes connection details. `tutor` reports the AI tutor since local midnight (in Redis when `store` is `redis`, else in process and reset on restart): `configured` = a provider is set up; `provider` = `"n8n"`, `"gemini"` or `null`; `calls_today` = real outbound calls (cache hits are not counted); `ai_today` = those that produced an AI reply; `fallback_today` = canned replies for any reason; `leak_today` = replies replaced with authored text because they contained the answer (`canned:leak`; counted in `fallback_today` too); `blocked_today` = replies the provider blocked or left empty (`canned:blocked`; also in `fallback_today`); `limit` = `SYNTAX_STACK_TUTOR_DAILY_LIMIT` (default 500, `0` = tutor disabled); `client_limit` = `SYNTAX_STACK_TUTOR_CLIENT_LIMIT` (default 40 real calls per device per day; 250 per IP when a device id is sent).

## POST /api/puzzle/next
Request:
```json
{
  "topic": "variables",
  "tier": 1,
  "level": "easy",
  "kind": "rescue",
  "template_id": null,
  "exclude_ids": ["artikel_fill__007"],
  "exclude_templates": ["artikel_fill"],
  "grammar": null,
  "listen": false
}
```
- `kind: "last_commit"` selects like `rescue`, but `topic` is optional (a random topic is picked) and `tier` defaults to 3. `kind: "rescue"` requires `topic` and `tier`.
- `kind: "debug"` requires `template_id` (the template of the puzzle the player got wrong). Returns a different variant of that same template, as type `find_bug` if the template family has a find_bug form (the four `*_fill` templates also have debug-only forms), otherwise the same type. `topic` and `tier` are ignored for debug; the client excludes the puzzle that was just answered with `exclude_ids`.
- `exclude_templates` is a soft preference (ignored if it would leave nothing). `exclude_ids` is hard, with one exception: when `exclude_ids` is not empty and every puzzle that matches the other filters is excluded, the server repeats a seen puzzle (it picks again without `exclude_ids`) instead of answering 404. The browser keeps the last 500 puzzles it has seen across games, so a small topic and tier can run out. This applies only here. A valid `run_id` / `run_token` (ranked runs and races), a live match and a set-based room keep their own rules and never repeat a puzzle this way.
- `level` changes option count: `easy` shows up to three options and `standard` up to four.
- **Puzzle aliases.** With valid run credentials (ranked run, race, tournament attempt) or match credentials (1v1),
  `id` is a run-scoped alias such as `r_5f2c…` instead of the bank id ([tournament.md §16.1](tournament.md#16-v2-approved-7-dec-2026)).
  `answer`, `hint` and `explain` accept the alias only together with the same credentials; with any other
  credentials, or none, it is a 404. The bank id itself is still accepted with the run credentials (a browser that
  started its run before aliases existed), and the finish move log may name either. `template_id`, `topic`,
  `grammar` and the rest of the payload are unchanged.
- `grammar` (optional, a `key` from `GET /api/grammar-points`) restricts the pick to that grammar point. `topic` then defaults to the point's topic and `tier` to 3; when that tier has no puzzle, any tier of the point is used. 422 for an unknown key, or together with `set_id`, `run_id`/`run_token`, `match_id`/`match_token` or `room`/`player_token`. See [puzzle-bank.md](puzzle-bank.md#42a-the-grammar-filter).
- `different_from` excludes one source puzzle from a solo `rescue` request that sets `grammar`. The source stays excluded when seen ids are exhausted. If no alternative matches the request, the server returns 404.
- `listen: true` adds the listening fields to a `parsons` puzzle, see [Listening audio](#listening-audio).

Response (`Puzzle`, never contains the answer):
```json
{
  "id": "artikel_fill__002",
  "template_id": "artikel_fill",
  "topic": "variables",
  "type": "fill_blank",
  "tier": 1,
  "prompt": "Điền mạo từ xác định (der/die/das): Hund = con chó.",
  "code": "___ Hund ist hier.",
  "lines": null,
  "options": [ { "id": "a", "text": "Der" }, { "id": "b", "text": "Den" }, { "id": "c", "text": "Die" } ],
  "lang": "de",
  "grammar": "genus"
}
```
`code` holds the German sentence (or `""`). Legacy Python-era response fields (`expected_output`, `actual_output`) have been removed; `code`, `solution_code`, topic keys and type keys are intentionally retained.

`lang` is always `"de"`. `grammar` is the key of the puzzle's grammar point (`null` for custom `c-` puzzles).

Per type:
- `fill_blank`: `code` is a sentence with exactly one `___`. `options` = candidate fragments (an article, a preposition, a verb form).
- `predict_output` ("pick the right sentence"): `code` is `""`. `options` = candidate sentences, one correct.
- `parsons` ("put the words in order"): `code` is `""`. `lines` = shuffled chunks `[{ "id": "l1", "text": "den Nachbarn" }]`; a chunk can be several words. The player orders all chunks. Any order the checker accepts for the puzzle's goal is correct (for example the adverb first). `options` is `null`.
- `find_bug` ("fix the mistake"): `code` is the wrong sentence and `lines` = its words `[{ "id": "l1", "text": "Er", "indent": 0 }]` (`indent` is always 0). `options` = whole-word replacements, each tied to a word: `[{ "id": "a", "line_id": "l2", "text": "kaufe" }]`. Options cover at least two different words, so they never reveal which word is wrong. The player picks one option.

## POST /api/puzzle/{id}/answer
Request (one of, by type) plus `reveal`:
```json
{ "option_id": "b", "reveal": true }
{ "order": [ { "line_id": "l2", "indent": 0 }, { "line_id": "l1", "indent": 0 } ], "reveal": true }
```
`indent` must be 0 for every chunk (422 otherwise). `order` must contain every chunk exactly once (422 otherwise). `find_bug` answers with `option_id` only; a `line_id` field, if sent, is ignored. A wrong option on another word gives `wrong_line`, a wrong replacement of the wrong word gives `wrong_fix`.

`reveal: true` on the player's final attempt (always true in Rescue mode, which has one attempt). When `reveal` is false and the answer is wrong, `solution_code` and `explanation` are `null` and `message` is the rule-only form; with `reveal: true` the message names the right form ([validator-and-safety.md](validator-and-safety.md#3-reveal-and-rule-only-messages)).

Response:
```json
{
  "correct": false,
  "error_group": "wrong_line",
  "message": "Từ này không phải từ sai. 'einkaufen' là động từ tách: 'ein' phải đứng cuối câu.",
  "solution_code": "Er kauft heute ein.",
  "explanation": "Sai phần đầu của động từ tách. ... einkaufen tách thành kauft ... ein.",
  "gender_marks": [],
  "sentence": "Er kauft heute ein.",
  "sentence_voice": { "ticket": "<signed string>", "expires": 1796000000, "transcript": "Er kauft heute ein.", "lang": "de" }
}
```
- `solution_code` is the correct German sentence (old field name intentionally retained).
- `sentence` is the learner's answer rendered with correct capitals: first word capitalised; nouns keep their
  capitals; other words are lower-case elsewhere; polite *Sie/Ihnen* stay as typed; *zu Hause* / *nach Hause*
  keep *Hause* capitalised. It is the same sentence the checker saw, so the UI uses it for the diff against
  `solution_code`. `checker.sentence_text` renders it, generated Parsons `solution_code`, Satz Rows run
  `code` and `sentences[].sentence`, and tutor-context `choice`.
- `gender_marks` is present when the solution is returned (correct or revealed). Each entry is `{ "word": "Hund", "gender": "m" | "f" | "n" | "pl" }`, one per noun in the solution, in order. The UI may colour the gender only here, after the answer, because a gender colour on the board would give the answer away.
- `sentence_voice` is present only when the solution is returned and voice is configured and the tutor daily limit is above zero. Its transcript comes from the server's solution sentence. Issuing it does not call TTS or spend quota; playing it does (see [MISAKI](misaki.md#streaming-speech-playback-and-stage-lifecycle)).
- If the request carries `room`, `run_id` or `match_id` fields with valid tokens, the checked result is also recorded (rooms, ranked runs, 1v1 matches; see below).
- `puzzle_id` (the bank id) is added when the request named the puzzle by its alias. The puzzle is answered at that
  point, so the browser uses the bank id from then on for its review, rematch, debrief and mistake stores.

## GET /api/puzzle/{id}/hint?level=1|2|3
`{ "level": 1, "text": "Nhìn vào động từ: nó có đứng đúng chỗ và đúng dạng không?", "source": "canned" }`
Authored text from the template. With `coach=true` the server builds a tutor context from the puzzle and returns a tutor hint instead (`source: "ai"`, or the authored hint as `"canned"`).

## POST /api/puzzle/{id}/explain
Accepts the same attempt fields as the answer endpoint. A correct answer returns 422 "This answer is already correct" (an unknown puzzle id returns 404, invalid placements 422), except with `coach=true`, where a correct answer is allowed and `reveal` is taken from the request (query: `coach=true&level=easy|standard`). A wrong answer returns `{ "text": "...", "source": "ai" }` or `"canned"` fallback (the authored note and explanation). With `coach=true` and a correct answer after an earlier miss, the body may add `previous` (the earlier attempt) so Misaki can compare them. The server rebuilds the learner's sentence from option and chunk ids; the client sends no sentence text.

## GET /api/puzzle/{id}/rematch?level=easy
`level` is optional (default `standard`) and only affects option count. Returns `{ "puzzle": { ... }, "text": "...", "source": "ai" }`, with `"canned"` as fallback.
The puzzle is a different verified variant of the same template and tier. Its shape matches `POST /api/puzzle/next`.

## POST /api/rescue/debrief
End-of-run summary for Wort Rescue.
```json
{ "level": "standard", "mode": "rescue", "end_reason": "crash",
  "wrong": [ { "puzzle_id": "kasus_context__007", "kind": "rescue", "option_id": "b" } ],
  "right": [] }
```
`mode` is `rescue` or `practice`; `end_reason` is `crash` or `nofit`; `wrong` and `right` have up to 12 items each
`{ puzzle_id (max 80), kind: rescue|debug|last_commit, option_id?, order?, line_id? }`. Unknown puzzle ids
are skipped; if no mistake and no right answer remains the answer is 422 "There are no mistakes to sum up.". The server builds the
context from the bank (topic counts, most-missed topic, prompts, checker evidence); the client sends no free text.
Response: `{ "text": "...", "source": "ai" | "canned", "focus_topic": "conditions" }` where `focus_topic` is
`variables`, `conditions`, `loops` or `functions` (ties go to the topic seen first).

## GET /api/grammar-points
The authored catalogue of grammar points (`backend/content/grammar_points.yaml`), in display order:
```json
[ { "key": "genus", "topic": "variables", "vi": "Giống danh từ", "en": "Noun gender", "count": 55 } ]
```
`count` is the number of playable (not debug-only) bank puzzles of that point. The 14 keys are `genus`, `plural`, `possessiv`, `akkusativ`, `dativ`, `wechselpraepositionen`, `pronomen`, `konjugation`, `trennbare_verben`, `modalverben`, `perfekt`, `verb_praeposition`, `v2` and `weil_dass`. The skill map lists a point only when `count` is above 0; its "Luyện" button asks `POST /api/puzzle/next` with `grammar`.

## GET /api/drill/articles?level=&n=
Practice-only nouns for the der/die/das drill. `level` is `easy` (A1 nouns only) or `standard` (A1 and A2), default `standard`; `n` is 5 to 40, default 20 (422 outside that range). Response: `{ "nouns": [ { "lemma": "Hund", "gender": "m", "plural": "Hunde", "vi": "con chó", "en": "dog" } ] }`, a random sample of lexicon nouns that have both glosses (fewer than `n` if the lexicon has fewer). Nothing is recorded.

## Listening audio
`POST /api/puzzle/next` with `"listen": true` adds two fields to a **`parsons`** puzzle (other types, and every request that carries room, run or match credentials, get neither):

- `speech`: the correct German sentence as text (the server's solution order). The browser falls back to its own German voice with it.
- `speech_audio`: a same-origin URL `/api/listen/<token>.wav`, present only when the server voice is available (Piper and the voice file loaded).

`GET /api/listen/{token}.wav` returns `audio/wav` (`Cache-Control: public, max-age=31536000, immutable`). The token is the sentence plus an HMAC signature made with `SATZ_LISTEN_SECRET`, so only sentences the server issued can be synthesised; there is no expiry, but without a stable secret in the environment every URL stops working at a restart. `404` for a bad token, `503` when the voice is unavailable, `429` after 60 uncached syntheses per client in an hour (a cached clip is free). Clips are cached on disk (`SATZ_TTS_CACHE`, 300 MB, least recently used removed first), two syntheses run at a time. The engine is Piper 1.8.0 with the Thorsten medium voice (`SATZ_TTS_VOICE` sets the model path); see [operations.md](operations.md#offline-listening-audio).

---

# Custom puzzle sets ("Tạo câu đố từ câu")

Puzzles made from pasted German sentences. The checker verifies the sentences and every wrong option; there is no AI and nothing is executed (`backend/app/custom.py`, `custom_gen.py`).

## POST /api/custom/sets
```json
{ "text": "Wir rufen die Oma an.
Das Buch liegt im Regal.", "level": "standard" }
```
`level` is optional and defaults to `standard`. It changes the option count as in
`POST /api/puzzle/next`. `text` holds 1 to 5 sentences, one per line or separated by a
period, with up to 600 characters in total and 120 per sentence. Each sentence is a main
clause the checker accepts, optionally followed by one `weil`, `dass`, `wenn` or `ob` clause
after a comma. Periods inside `am 5. Mai`, `der 5. Mai`, and `18.30 Uhr` stay inside the
sentence. Colon times such as `18:30 Uhr` and apostrophes in supported possessive names such
as `Max’ Bruder` are also valid. Every word must be supported by the checker.

A repeated sentence is made once. Each sentence yields up to four puzzles (`parsons`,
`fill_blank`, `predict_output`, `find_bug`). Types without verified wrong options are listed
in `skipped`. The set also gets one Satz Rows scene with one row per sentence.

Response:
```json
{
  "id": "ab3d7fq2", "topic": "functions", "rows_level": "c-ab3d7fq2",
  "text": "Wir rufen die Oma an.
Das Buch liegt im Regal.",
  "sentences": ["Wir rufen die Oma an.", "Das Buch liegt im Regal."],
  "puzzles": [ { "id": "c-ab3d7fq2-1", "template_id": "custom", "topic": "functions", "type": "parsons", "tier": 1, "sentence": 1, "...": "same fields as Puzzle" } ],
  "skipped": [ { "type": "find_bug", "sentence": 2, "reason": "..." } ]
}
```
`id` is 8 characters. `topic` is the most common topic of the sentences. Puzzle ids are `c-<id>-<n>`; each puzzle also carries `sentence` (1-based). `rows_level` is `c-<id>`, or `null` when the scene could not be built (a `skipped` entry with type `rows` says so). `skipped[].reason` is in the request's language.

A `422` response contains learner-facing `detail` for invalid punctuation, unsupported or rejected sentences, unknown words, length and count limits, fewer than 3 tokens, or a sentence that produces no puzzles. With multiple sentences, the response includes the sentence number. A client can create up to 10 new sets per hour before receiving `429`. The client is identified by a hash of the IP, stored in memory or Redis with a TTL.

## GET /api/custom/sets/{set_id}?level=
The same body as the one above, but with `text` and `sentences` set to `null`: a shared link must not show the sentences, which answer every puzzle. `404` for an unknown, malformed or expired id. Sets expire after 30 days and are stored in `custom.sqlite` (`SYNTAX_STACK_CUSTOM_DB`, in the data volume). Sets from the old Python feature that may still be in that file answer 404.

## Playing a set
- Puzzles use the ordinary `GET /api/puzzle/{id}/hint`, `POST /api/puzzle/{id}/answer` and `POST /api/puzzle/{id}/explain` endpoints with a `c-` id. Answers are checked as always, but hints are always authored (`coach` is ignored), `explain` answers with the authored explanation (`source: "canned"`), no `sentence_voice` is issued, and nothing is recorded for rooms, ranked runs or 1v1. `GET /api/puzzle/{id}/rematch` answers 422 ("Custom puzzles have no rematch.").
- The scene uses the ordinary `/api/rows/levels/{rows_level}` endpoints (`GET`, `run`, `practice`, `hint`). It is not in `GET /api/rows/levels`, and an unknown or expired id answers 404. Its hints are authored: `POST .../hint` returns the static hint whatever the board, and `review: true` answers 422 ("Misaki doesn't review custom puzzle sets."). `practice` answers 422 when no swap could be authored for the scene.
- The browser records no stars, progress or mistake history for a custom set.

---

# Removed endpoints

The game used to teach Python. These endpoints were removed with the Python content (`backend/MIGRATION_REPORT.md`). A `POST` to any of them now answers 405 (the static file mount catches the path):

| Endpoint | What it did |
| --- | --- |
| `POST /api/rows/levels/{level_id}/twist` | change one token to reach a second target output |
| `POST /api/rows/levels/{level_id}/teach-back` | explain the solution in your own words |
| `POST /api/rows/levels/{level_id}/explain-prediction` | explain a wrong output prediction |

`POST /api/misaki/puzzle` and the chat action `make_puzzle` were removed with the Python content and later came back with a German meaning, see [Misaki writes a puzzle set](#misaki-writes-a-puzzle-set). Also gone: the `error_group` values `wrong_order`, `bad_indent`, `syntax`, `output_mismatch`, `runtime`, `wrong_choice`, `missing_colon`, `missing_construct`
as server output. Old clients that still call these get the errors above. `POST /api/misaki/chat` still accepts the
`rehearsal` field but ignores it.

---

# Chat with Misaki

See [MISAKI's API contract](misaki.md#9-http-api-contract-summary) for chat messages and game actions, checked reviews, signed
speech tickets, `POST /api/misaki/chat/stream` (SSE emitting `event: status` tool progress followed by `event: done` / `event: error`), and the strictly enum-only anonymized outcome endpoint `POST /api/misaki/reinforce/outcome` (`204`, rate-limited to `60/min` device / `150/min` IP → `429`, accepting `puzzle|rows|clinic|roleplay|chat|teach_back|lesson|speaking`). Chat accepts optional `voice` and `voice_language` fields, plus optional `context.reinforcement` (`ReinforcementSnapshot`), and returns optional `strategy`, `focus_grammar`, `word_cards`, `sentence_checks` (including exact `grammar_key`), and `inline_puzzle` actions (`fill_blank`, `predict_output`, `reply`, `transform`, `parsons`, `find_bug`; `debug_only = 0`). `POST /api/misaki/transcribe` returns `{transcript, pronunciation_tip?, source}`. The playback endpoint serves streamed PCM or buffered WAV.

`sentence_voice` tickets (from `POST /api/puzzle/{id}/answer` and `POST /api/rows/levels/{id}/run`) are played with the same endpoint:

```http
POST /api/misaki/voice
{"ticket":"<signed string>","stream":false}
```
It returns `audio/wav`. With `stream: true` and a server-side Gemini key it returns a 24 kHz mono 16-bit PCM stream (`application/octet-stream`). The text and the speech language come from the signed ticket (`lang: "de"` gives German pronunciation). 403 for a bad or expired ticket, 503 when speech is unavailable.

---

## Misaki writes a puzzle set
```http
POST /api/misaki/puzzle
{ "topic": "functions", "idea": "Perfekt mit sein", "level": "standard",
  "from_puzzles": ["kasus_fill__003"], "voice": false, "voice_language": "vi" }
```
`topic` is required; `idea` is optional (at most 200 characters); `level` defaults to `standard`; `voice` and `voice_language` work as in chat. `from_puzzles` (optional, 1 to 5 bank puzzle ids, each at most 80 characters) builds the set from the solutions of puzzles the learner got wrong: the web client sends up to five recent mistakes when Misaki's `make_puzzle` action has `from_mistakes: true`. Ids of custom `c-` puzzles are skipped; when no sentence can be made from them the request goes on as a normal one.

Without `from_puzzles` the server asks the tutor for 1 to 4 German main-clause sentences about the topic (task `misaki_puzzle`) and, if the tutor is off, over quota or its sentences are rejected, uses an authored sentence set for the topic. Either way the sentences go through the same creation as `POST /api/custom/sets` (checker verification, the 30-day expiry, the shared 10 sets per client per hour limit). Response:
```json
{ "set": { "...": "same body as POST /api/custom/sets" }, "source": "ai" | "canned", "note": "Mình viết sẵn vài câu ...", "voice": { "ticket": "...", "expires": 1796000000, "transcript": "...", "lang": "vi" } }
```
`source` is `canned` for authored sentences and for sets from mistakes. `note` is at most 300 characters in the request's language; `voice` is present only when requested and available. Errors: `429` when the rate limit is hit, `503` when no set could be made, `422` for a bad body.

A set made this way is marked as Misaki's. Only for such sets, `context.puzzle_review.set_id` in `POST /api/misaki/chat` lets the server re-check the attempts at the set's `c-` puzzles and let Misaki review them; any other custom set answers 422 ("Misaki doesn't review custom puzzle sets."). The chat action is `{ "type": "make_puzzle", "topic": "...", "idea": "...", "from_mistakes"?: true }`; a second action, `{ "type": "article_drill" }`, opens the der/die/das drill ([misaki.md](misaki.md#9-http-api-contract-summary)).

---

# Satz Rows API (see [syntax-rows.md](syntax-rows.md))

Scenes live in `backend/content/levels/d1.yaml` to `d19.yaml`: 19 sentence scenes, each with 3 rows (one German sentence per row) and 10 columns. Each scene file holds id, order, `kind: satz`, title and goal (vi and en), the sentence goals and their checker goals, tokens (id, text, w in 1..3, topic or `"syntax"`, is_distractor), the authored solution, 3 hints and the practice swap.

## GET /api/rows/levels
`[ { "id": "d1", "order": 1, "kind": "satz", "title": "Ở trạm xe buýt", "concept": "loops", "rows": 3, "cols": 10 } ]`
Only the five `d` scenes are listed; `GET /api/rows/levels/r3` is 404.

## GET /api/rows/levels/{id}
Never contains the solution, the checker goal, the target sentences or which tokens are distractors.
```json
{
  "id": "d1", "order": 1, "kind": "satz", "title": "Ở trạm xe buýt", "concept": "loops",
  "goal": "Ghép mỗi hàng thành một câu tiếng Đức. Động từ đã có sẵn; hãy thêm giới từ, mạo từ và danh từ.",
  "sentence_goals": ["Tôi đang đợi xe buýt.", "Anh ấy đang nghĩ về kỳ thi.", "Chúng tôi nói chuyện với cô giáo."],
  "rows": 3, "cols": 10,
  "tokens": [ { "id": "t1", "text": "Ich", "w": 1, "topic": "variables" },
              { "id": "t2", "text": "warte", "w": 2, "topic": "loops", "pinned": { "row": 0, "col": 0 } } ]
}
```
`pinned` marks the verb that is given: it starts at that position and can move only along its row.

## POST /api/rows/levels/{id}/run
```json
{ "rows": [ { "row": 0, "tokens": [ { "id": "t1", "col": 0 }, { "id": "t2", "col": 1 } ] },
            { "row": 1, "tokens": [ { "id": "t7", "col": 1 } ] } ] }
```
Server rules: a token id may appear at most once; the verb of a row must stay on its row; tokens in a row are joined by one space in column order; empty rows are skipped; overlapping tokens or `col + w > cols` → 422. There is no indent.

Response (shortened):
```json
{
  "passed": false,
  "rows_passed": [0],
  "error_group": "wrong_article",
  "row": 1,
  "tile": "t16",
  "message": "'Prüfung' là giống cái (die): hãy xem lại 'dem'.",
  "code": "Ich warte auf den Bus.\nEr denkt an dem Prüfung.\n",
  "unused_distractors": null,
  "sentences": [
    { "row": 0, "sentence": "Ich warte auf den Bus.", "passed": true, "error_group": null,
      "message": "Chính xác! Câu đúng ngữ pháp và đúng ý.",
      "phrases": [ { "start": 2, "end": 5, "role": "pp", "lemma": "Bus", "case": "akk", "gender": "m", "number": "sg", "prep": "auf" } ],
      "goal": { "subj": "ich", "verb": "warten", "pps": [ { "prep": "auf", "noun": "Bus" } ] },
      "verb_frame": [ { "pps": [ { "prep": "auf", "case": "akk" } ] } ],
      "sentence_voice": { "ticket": "<signed string>", "expires": 1796000000, "transcript": "Ich warte auf den Bus.", "lang": "de" } }
  ]
}
```
- `error_group`, `row`, `tile`, `message` describe the first failing row (the checker's first-priority problem). `message` is rule-only: it names the rule, not the answer. `tile` is the id of the tile to mark, or `null`. `rows_passed` lists the passing rows even when the board fails.
- On `passed: true`, `error_group`, `row` and `tile` are null, and `unused_distractors` = number of distractor tokens not placed.
- `sentences` has one entry per board row, in order: `row` (zero-based), `sentence` (as built, normalised punctuation), `passed`, `error_group`, `message`, `phrases` (the breakdown: `start` inclusive and `end` exclusive tile index, `role`, `lemma`, `case`, `gender`, `number`, `prep`), `goal` (the authored checker roles) and `verb_frame` (lexicon frames for the goal's verb). Each correct row can carry its own `sentence_voice`; failed rows never do.
- Set `"trace": true` alongside `rows` to include `trace: { steps, truncated }`. One step per phrase: `row`, `code` (the phrase text), `scope` (null), `bindings` (role, case, gender, number as display strings) and `output` (`""`). `truncated` is always false.
- An optional `prediction` (at most 240 characters, else 422) is accepted and ignored; the response then adds `prediction: { "correct": null }`.

## GET /api/rows/levels/{id}/practice
Returns `{ rows }`: the solution board with one authored mistake (a tile swapped for a distractor). It always fails on that row.

## GET /api/rows/levels/{id}/hint?level=1|2|3&error_group=wrong_case
`{ "level": 1, "text": "...", "source": "canned" }`. `error_group` is optional and accepts every checker group in `PRIORITY` (the `error_group` list above); unknown groups return 422. Without it, returns the scene's general hint.

## POST /api/rows/levels/{id}/hint?level=1|2|3
Send the last attempt in the same format as the run endpoint, plus optional `trace_step`, `review` and `previous_rows`. The server diagnoses that board itself and returns `{ "level": 1, "text": "...", "source": "ai" }` for contextual coaching when available. `trace_step` (zero-based, must exist in the breakdown, else 422) gives the tutor the selected phrase. `review: true` asks Misaki to look back at a finished board ("Hỏi Misaki" after a pass; `previous_rows` is the earlier failed board). An empty or passing board without `review`, or an unavailable tutor, returns the authored text with `"canned"`.

## Input limits
- `prediction`: at most 240 characters.
- `wrong` and `right` (debrief): up to 12 items each.
- `trace_step` (scene coach hint): integer >= 0 and less than the number of recorded steps.
- `level` (hint query): 1 to 3.
- `rows`: 30 rows, 30 tokens per row.

---

# Progress sync codes

No account or identity is attached to a sync code. The code is a bearer secret: anyone with it can read,
replace or delete the opaque browser progress object. Only its SHA-256 hash is stored. All responses have
`Cache-Control: no-store`; JSON requests use `Content-Type: application/json`. Optional `X-Lang: en` selects
English messages (Vietnamese by default).

| Method and path | Request JSON | Status and response JSON |
| --- | --- | --- |
| `POST /api/sync` | `{"data": {"any": "browser progress"}}` | `200 {"code": "01AB-CDEF-GHJK", "version": 1, "updated_at": 1796032800}` |
| `GET /api/sync/{code}` | none | `200 {"data": {"any": "browser progress"}, "version": 1, "updated_at": 1796032800}` |
| `PUT /api/sync/{code}` | `{"data": {"any": "replacement progress"}, "base_version": 1}` | `200 {"version": 2, "updated_at": 1796032801}` |
| `PUT /api/sync/{code}` (stale version) | same shape | `409 {"data": {"any": "current server progress"}, "version": 2, "updated_at": 1796032801}` |
| `DELETE /api/sync/{code}` | none | `204`, empty body |

`updated_at` is integer Unix seconds, changed only by create or a successful PUT; `version` starts at 1
and increments on every successful PUT, even when data is unchanged. `base_version` must be a positive
JSON integer (no string or boolean coercion). PUT replaces the whole object; the server never merges. The browser merges the two copies itself (`frontend/js/sync.js`: it only reads and writes an allowlist of its own storage keys, takes the newer entry per grammar point, the later review date per scheduled review, the best stars and score per scene and so on) and sends the result with the version it started from; a `409` makes it merge again.
The 409 body is the server copy directly, with no `detail` wrapper.

Codes contain 12 random Crockford base32 symbols (60 bits), displayed in three groups of four. Input is
case-insensitive, ignores dashes and whitespace, and maps O to 0 and I/L to 1. URL-encode spaces when used
in the path. A malformed, unknown, deleted or expired code returns `404 {"detail": "..."}`.

`data` must be a JSON object whose compact UTF-8 JSON serialization is at most **262144 bytes** (no ASCII
escaping, no spaces between fields). Invalid JSON, non-object data, missing data or invalid base_version:
`422 {"detail": "..."}`. Oversized data: `413 {"detail": "..."}`. Raw request bodies, including streamed bodies,
are capped at 1573888 bytes to allow JSON escaping plus the envelope; the regular API's 64 KB cap does not
apply to sync. Non-finite numbers and invalid Unicode are rejected with 422.

Per device (and per IP at 10 times the numbers; see [Device header](#device-header-x-device-id-optional)), rolling one-hour limits: 5 creates; 20 failed lookups across GET/PUT/DELETE; 120 write attempts
(POST/PUT/DELETE, including conflicts). The first 20 failed lookups return 404, then all lookups, including
correct codes, return `429 {"detail": "..."}` until failure slots age out. Valid reads do not consume failure
slots. Limits are process-local and reset on restart, unless the optional Redis store is on (`SYNTAX_STACK_REDIS_URL`), which shares them across workers and restarts. A successful read, write, or
conflict response refreshes the 180-day inactivity expiry. Expired rows are purged on access.

Storage is `sync.sqlite` beside `custom.sqlite` (therefore `/var/lib/syntax-stack/sync.sqlite` in Docker),
overridable with `SATZ_SYNC_DB` at startup, with the same temporary-directory fallback as classrooms.
The table and WAL are created on first use.

# Live classroom rooms

A teacher opens a room, students join with a nickname and play normally, and the teacher's dashboard
shows what the class is getting wrong. Data is server-verified: correctness and the mistake are computed
from the bank when `POST /api/puzzle/{id}/answer` checks an answer, never taken from the client. Only
nicknames are stored (no other personal data), in `rooms.sqlite`, in the same folder as the ranked database (`SYNTAX_STACK_CUSTOM_DB` sets the folder). A room
expires 12 hours after its last student activity (create, join, answer, progress) and is purged lazily.
All errors are `{ "detail": "<message in the request's language>" }`. Room codes are case-insensitive.

## POST /api/rooms
`{ "level": "easy"|"standard", "title"?: str (max 40, no control characters), "names"?: "random"|"free" (default "random"), "set_id"?: str }` ->
```json
{ "code": "K7M2Q", "teacher_key": "<32 hex, secret>", "join_url": "https://host/?room=K7M2Q",
  "level": "standard", "title": "Lớp 10A", "names": "random" }
```
A room can instead be made **from a custom set**: send `set_id` (the set's 8-character id, with or without the `c-` prefix) and no `level`; a request with both is rejected with 422. `404` when the set does not exist or has expired. The room then keeps a copy of the set's puzzles, so it stays playable after the set expires, and its response, `GET /api/rooms/{code}`, the join response and the summary carry `"set_id": "c-ab3d7fq2"`. The room level is `standard`. In such a room, `POST /api/puzzle/next` with a valid `room` and `player_token` serves the set's puzzles in order (skipping `exclude_ids`; `404` once the player has done them all), and `POST /api/puzzle/{c-id}/answer` with the room fields is logged for the dashboard.

`code` is 5 characters from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`. `title` is `""` when omitted. `join_url` is
built from the request, honouring `X-Forwarded-Proto` / `X-Forwarded-Host`; the env var
`SYNTAX_STACK_PUBLIC_URL` (e.g. `https://satz.example`) overrides it. The teacher key is shown
only here (the server keeps just its hash). Limit: 5 rooms per hour per device (50 per IP), then 429.

## GET /api/rooms/{code}
-> `{ "code", "level", "title", "open": true, "players": 12, "names": "random"|"free" }` (players = count). 404 for an unknown or expired room.

## POST /api/rooms/{code}/join
`{ "nickname"?: str }`. In a `random` room the body's nickname is optional and ignored: the server assigns a
generated name (`"<animal> <adjective> <NN>"`, see `GET /api/nickname`) that is unique in the room. In a `free`
room `nickname` is required (trimmed, 1 to 20 characters, no control or invisible-format characters; 422
otherwise) and is also checked against the name blocklist: `422 "Biệt danh này không được dùng. Hãy chọn tên khác."`.
A free nickname already in the room (case-insensitive) gets " 2", " 3", ... appended. Response:
`{ "player_id", "player_token": "<32 hex>", "nickname", "level" }`, where `nickname` is always the final name. 404 unknown
room, 410 closed room, 409 when the room already has 60 players. Keep `player_token`; it is the player's
only credential.

## POST /api/puzzle/{id}/answer (extended)
The body gains optional `room: str` and `player_token: str`. When both are valid (open room, token
belongs to that room) and the id is a bank puzzle, the server also records
`{room, player, puzzle_id, template_id, topic, type, correct, mistake_key, ts, tier}` (`tier` of the bank puzzle,
1 to 3: it bounds the leaderboard score, see `progress`). `mistake_key` is the chosen
option's named mistake if it has one, else the result's `error_group`, else `null` (correct answers).
Parsons use the `error_group`. An invalid room or token is ignored silently: the response is identical and
nothing is logged. A failed or malformed check (422) is never logged, and logging can never fail the
answer. Every call is logged, so send `room` / `player_token` only on the call that is the player's real
attempt (not on a second `reveal` call for the same attempt).

## POST /api/rooms/{code}/progress
`{ "player_token", "score": int 0..10000000, "status": "playing"|"crash"|"nofit", "bugs_fixed": int 0..1000000 }`
-> `204`. Used only for the leaderboard, and the server caps what it stores: `score` is stored as
`min(score, ceiling)`, where the ceiling is the most a Wort Rescue run could score given the correct answers the
server logged for that player, and `bugs_fixed` as `min(bugs_fixed, those correct answers)`. Nothing is rejected
and the response never changes: an honest score is stored as sent, an impossible one is lowered to the ceiling.
The ceiling is `64 + 217 * n1 + 519 * n2 + 927 * n3`, where `n1`, `n2`, `n3` are the player's correct answers to
distinct tier 1, 2 and 3 puzzles (a puzzle answered again counts once; see `rooms.score_ceiling` for the
derivation: the 8x8 board bounds the placement points, the lock and bug-fix rewards need an answer each). A new
player with nothing verified can show at most 64. It is an upper bound, not a replay: exact scores are what
ranked runs and races verify. The score is the run being played now, not a total over runs, and the browser
must report Rescue games only (a Practice game clears rows for free and has no such bound). 403 for an unknown
token; a closed room ignores it (204). Satz Rows sends nothing to a room.

## GET /api/rooms/{code}/summary   (header `X-Teacher-Key`; 403 if wrong or missing)
```json
{ "code": "K7M2Q", "title": "Lớp 10A", "level": "standard", "open": true, "created_at": 1767225600,
  "totals": { "players": 12, "answers": 140, "correct": 96 },
  "players": [ { "player_id": "p1a2b3c4", "nickname": "An", "score": 420, "status": "playing", "answers": 14, "correct": 11, "last_seen_s": 8 } ],
  "grid": { "conditions": { "fill_blank": { "answers": 9, "correct": 6 }, "predict_output": {}, "parsons": {}, "find_bug": {} } },
  "top_mistakes": [ { "key": "akk_for_dat", "label": "Cần Dativ", "count": 7, "topic": "conditions", "players": 5 } ],
  "unsolved": [ { "puzzle_id": "kasus_fill__003", "prompt": "...", "topic": "conditions", "attempts": 4, "players": 3 } ],
  "recent": [ { "nickname": "An", "topic": "conditions", "type": "fill_blank", "correct": false,
                "mistake_label": "Cần Dativ", "ago_s": 12 } ] }
```
- `created_at`: Unix seconds. `players` is sorted by `score` descending (ties by nickname); a player who
  never reported progress has `score` 0, `status` `"playing"`. `last_seen_s`: seconds since their last answer or progress.
- `grid` always has all 4 topics (`variables`, `conditions`, `loops`, `functions`) x 7 types (`fill_blank`,
  `predict_output`, `parsons`, `find_bug`, `transform`, `listen`, `reply`); empty cells are `{ "answers": 0, "correct": 0 }`.
- `top_mistakes`: top 5 wrong-answer keys by count; `topic` is the key's most frequent topic, `players` the
  number of distinct players. `label` is short Vietnamese (English with `X-Lang: en`): for a named mistake the text of
  `content/mistake_labels.yaml`, else the note in `content/mistakes_de.yaml` before the first ":" (at most 60 characters);
  for the groups, `rooms.GROUP_LABELS` (`GROUP_LABELS_EN` with `X-Lang: en`) has a label for every checker group (the 18 groups of
  `error_group` above, for example `wrong_case` "Sai cách", `wrong_article` "Sai mạo từ", `wrong_meaning` "Sai nghĩa") and for
  `wrong_fix` "Sửa sai từ" and `wrong_line` "Sửa nhầm từ"; a test fails when a checker group has none. "Lỗi khác" is only the
  fallback for a key that has no label at all. A named mistake of the wrong option wins over the group label, which is the usual
  case for bank puzzles.
- `unsolved`: puzzles with at least 2 wrong attempts and 0 correct ones, top 5 by `attempts` (wrong attempts).
- `recent`: the last 10 answers, newest first; `mistake_label` is `null` for correct answers.

## GET /api/rooms/{code}/updates

Send `X-Teacher-Key` as for the summary. Returns `{revision, snapshot}`, where `snapshot` is the current summary
and `revision` is an opaque cursor. An initial request returns immediately. A request with the last revision in
`since` waits for a committed change or a timeout, then returns the latest summary. The response is never cached.
Clearing `since` on reconnect requests a fresh snapshot.

## POST /api/rooms/{code}/copilot and /copilot/followup   (header `X-Teacher-Key`; 403 if wrong or missing)

Teacher Co-Pilot endpoints powered by `room_copilot.py` (supports `X-Lang: vi | en`).

- `POST /api/rooms/{code}/copilot`: analyzes live room answers and returns:
  `{summary, teaching_tip, source: "ai"|"canned", stats: {players, answers, correct, accuracy_pct}, focus_topic, top_misconceptions: [{key, label, count, players, topic}], can_build_followup: bool}`.
  Uses `gemini-3.8-flash` on direct Gemini (with deterministic offline fallback) and sends only aggregate stats—never student nicknames or IDs.
- `POST /api/rooms/{code}/copilot/followup`: builds a 1-click checker-verified custom puzzle set from the room's most missed bank puzzles (or generates a verified set for `focus_topic` via `misaki.make_puzzle`), returning `{set, source, note, focus_topic}`.

## GET /api/rooms/{code}/export/students.csv and /api/rooms/{code}/export/answers.csv

No request body. Send `X-Teacher-Key: <teacher_key>` exactly as for summary, and optionally `X-Lang: en`
(`vi` by default). Keys in query parameters do not authorize a download. `403 {"detail": "..."}` for a wrong
or missing key on an existing room; `404 {"detail": "..."}` for unknown, expired or deleted rooms.
Normal rooms, set-based rooms (even after their source set disappears), and closed rooms are supported
while the room still exists under the existing classroom expiry policy.

Success is `200` with these response headers:

```text
Content-Type: text/csv; charset=utf-8
Cache-Control: no-store
Content-Disposition: attachment; filename="lop-K7M2Q-hoc-sinh.csv"
```

For answers the filename is `lop-K7M2Q-cau-tra-loi.csv`; the code in both filenames is the canonical
uppercase room code. Files use UTF-8 with BOM, CRLF record endings and standard CSV quoting. Every cell
starting with `=`, `+`, `-`, `@`, tab or carriage return is prefixed with an apostrophe.

Column order and exact headers:

| File | Vietnamese (default) | English (`X-Lang: en`) |
| --- | --- | --- |
| students | `Biệt danh,Trạng thái,Điểm,Số câu trả lời,Số câu đúng,Tỷ lệ đúng (%),Số lỗi đã sửa,Lỗi thường gặp nhất` | `Nickname,Status,Score,Answers,Correct,Accuracy (%),Bugs fixed,Most common mistake` |
| answers | `Thời gian,Biệt danh,Mã câu đố,Chủ đề,Loại,Bậc,Đúng,Lỗi` | `Time,Nickname,Puzzle ID,Topic,Type,Tier,Correct,Mistake` |

Student rows are sorted by score descending, then nickname. `status` retains `playing`, `crash`, or `nofit`;
accuracy is correct / answers * 100, rounded to two decimal places (0 for no answers). Most common mistake
uses the requested language; no mistakes yields an empty cell; tied counts use mistake-key order.
Answers are oldest first. Time is ISO 8601 in the server's local timezone with a UTC offset. Topic names
are localized (`Mạo từ` / `Articles`, `Cách & giới từ` / `Cases & prepositions`, `Động từ` / `Verbs`,
`Trật tự câu` / `Word order`); type retains the API type key. Correct is `1` or `0`; correct answers have
an empty mistake cell, others have a localized label. Unknown historical tiers are empty. Exports contain
nicknames, with no player IDs or tokens.

## POST /api/rooms/{code}/players/{player_id}/kick   (header `X-Teacher-Key`; 403 if wrong or missing)
-> `204`. 404 for an unknown player. The player and all their answers disappear from every part of the summary
(players, grid, top_mistakes, unsolved, recent, totals); their `player_token` stops working (answers are not
logged, `progress` answers 403) and cannot be used to rejoin. Joining again creates a new player; to stop that,
close the room.

## GET /api/nickname
-> `{ "nickname": "Mèo Xanh 42" }`, a fresh random generated name on every call. 60 per minute per device (600 per IP), then 429.
Ranked runs and races accept only such names (`422 "Hãy dùng tên được tạo ngẫu nhiên."` otherwise).

## POST /api/rooms/{code}/close   (header `X-Teacher-Key`)
-> `{ "open": false }`. New joins and classroom puzzle requests get 410. The summary stays readable and answers stop being logged.

## DELETE /api/rooms/{code}   (header `X-Teacher-Key`)
-> `204`. Removes the room, its players and all its answers.

## GET /api/rooms/{code}/qr.svg
`image/svg+xml` QR code of the room's `join_url`: dark modules `#141518` on white (dark-on-light so phone cameras can scan it),
quiet zone 2, `Cache-Control: private, max-age=300`. 404 for an unknown room. (The page CSP already
allows it: `img-src 'self'`.)

---

# Ranked runs, leaderboard and races

Full contract and rules: [`ranked-and-race.md`](ranked-and-race.md). Summary of the endpoints (errors are
`{ "detail": "<message in the request's language>" }`):

| Endpoint | Body / query | Response |
| --- | --- | --- |
| `POST /api/runs` | `{kind: "ranked"\|"race", level?, nickname, device_id, race?}` | `{run_id, run_token, seed, level, kind, race?, practice?}`. 404 unknown race, 410 race expired or full (30 players), 409 5 practice runs already used in this race, 422 bad nickname / device id / missing level or race code, 429 over 30 runs per hour per device (300 per IP) |
| `POST /api/runs/{run_id}/finish` | `{run_token, moves: [...], client_score?}` (up to 3000 moves; body limit 192 KB) | `{status: "verified", score, locks, mistakes, bugs_fixed, best_streak, duration_s, rank, practice?, race?}` or `{status: "rejected", reason}`. 403 bad token, 404 unknown, 409 already finished, 410 older than 3 hours |
| `GET /api/leaderboard` | `level`, `period=day\|week\|all` (default `all`), `device_id?` | `{level, period, entries: [{rank, nickname, score, locks, at}], you: {rank, score} \| null}` (top 50, ranked runs only, Asia/Ho_Chi_Minh day / week) |
| `POST /api/races` | `{level, nickname, device_id}` | `{code, level, url}` (no seed: it is only returned when a run starts); 10 races per hour per device (100 per IP) |
| `GET /api/races/{code}` | `device_id?` | `{code, level, created_by, created_at, expires_at, results: [{rank, nickname, score, locks, mistakes, duration_s, finished_at, you?}], playing, practice_runs}`; results are each device's first (official) run only (`docs/ranked-and-race.md` 5.1); `you` only with a valid `device_id` |

Extended existing endpoints (all fields optional; invalid values are ignored and never change the response):

- `POST /api/puzzle/next` also accepts `run_id` + `run_token`. With a valid pair the puzzle is picked
  deterministically from the run's seed (the run's level is used and `exclude_*` are ignored), recorded, and returned with a run-scoped alias (`r_<hmac>`).
- `GET /api/puzzle/{id}/hint?level=n` also accepts `run_id` + `run_token` (query), resolves the alias for that run, and records the highest hint level.
- `POST /api/puzzle/{id}/answer` also accepts `run_id` + `run_token`, resolves the alias, records the checked result (first answer counts), and returns the real bank `puzzle_id`. Room fields keep working alongside.
- `POST /api/puzzle/{id}/explain` refuses unanswered run/match aliases (`404`) and unanswered scored bank IDs (`409`), and enforces `guard_live_round` (`409`).

## Classroom tournaments (`/api/rooms/{code}/tournament*`, full contract in [`tournament.md`](tournament.md#7-api-summary))

Teacher endpoints require `X-Teacher-Key`; student endpoints require `player_token`. Includes tournament creation (`POST .../tournament`), lobby/between-round team management (`.../teams`, `.../team`), round lifecycle (`.../round`, `.../end-round`, `.../done`), teacher-only fair-play void/undo (`.../void`), 1v1 final & Misaki exhibition (`.../final`), student long-poll (`GET .../tournament`), and attempt start (`POST .../tournament/play`).

## Verified Satz Rows runs (`/api/rows/runs*`, full contract in [`syntax-rows.md`](syntax-rows.md#8-verified-satz-rows-runs))

Server-verified multi-scene Satz Rows runs (`POST /api/rows/runs`, `POST /api/rows/runs/{run_id}/next`, `POST /api/rows/runs/{run_id}/finish`), with check/hint recording via optional `run_id` + `run_token` on `/api/rows/levels/{id}/run` and `/hint` (`reveal_row` refused `422` during open runs).

---

## Real-time 1v1 "Đối kháng" (`/api/pvp/*`, full contract in [`pvp.md`](pvp.md))

Nicknames must be generated names and `device_id` 32 hex chars (422 otherwise, as for `/api/runs`); 60 requests
per hour per `device_id` (600 per IP) across the four POST endpoints (429); 503 when 200 matches are live.

- `POST /api/pvp/queue` `{level, nickname, device_id}` → `{ticket}`. Joins the quick-match queue of that level.
- `DELETE /api/pvp/queue/{ticket}` → 204; 404 unknown ticket; 409 match already started.
- `POST /api/pvp/private` `{level, nickname, device_id}` → `{code, ticket, url}` (`url` = `<public base>/?duel=<code>`).
- `POST /api/pvp/private/{code}/join` `{nickname, device_id}` → `{ticket}`. 404 unknown, 409 full, 410 expired.
- `POST /api/pvp/bot` `{level, nickname, device_id, misaki?, training?}` → `{ticket}`. A match against the built-in bot
  (no rating). `misaki` (1..4) plays Misaki, the search-based AI opponent, of that ladder level: 403 while it is locked
  for the device, 422 for a value outside 1..4. `training` (needs `misaki`) adds coaching; nothing is ranked or
  unlocked in training. Without `misaki`: the generic "Máy <animal>" bot. See [`pvp.md`](pvp.md) section 5.
- `GET /api/pvp/misaki?device_id=` → `{unlocked: n, wins: {"1": k, ...}, games: {"1": k, ...}}` (the Misaki ladder of a
  device; 422 for a bad device id).
- `GET /api/pvp/policy` returns public timing rules in seconds for the lobby. The WebSocket reports the actual
  remaining time for a landing, lock, disconnect, or rematch window.
- `GET /api/pvp/ws?ticket=<ticket>` (WebSocket). JSON messages `{"t": ...}`; client → server `ready, place, bomb,
  shuffle, undo, resign, ping, rematch, suggest` (`suggest`: training matches only, else `error not_training`);
  server → client `lobby, start, state, opponent, sent, incoming, landed, opponent_status, end, rematch_status,
  coach, suggestion, error, pong`. Against Misaki the lobby `opponent` also has `misaki, title, training, plays_as`
  (`misaki`/`title` = the level the player chose) and `end` has `misaki: {level, unlocked_now}`. Origin-checked; same-origin only in the page's CSP (`connect-src` names `wss://<host>` explicitly).
- `GET /api/pvp/watch?token=<token>` (WebSocket, Origin-checked). Read-only classroom projector feed for 1v1 tournament finals and Misaki exhibitions; sends throttled `watch` frames (up to 4 Hz) with both boards, scores, clock, and status.

Puzzle endpoints inside a match (fields from the `start` message):

- `POST /api/puzzle/next`: extra optional body fields `match_id`, `match_token`, `bug` (id of the tapped error row,
  for `kind: "debug"`). With a valid pair the server ignores `topic`, `tier`, `level` and the exclude lists and picks
  the puzzle for the player's current lock (or for error row `bug`); 409 when there is nothing to solve.
- `POST /api/puzzle/{id}/answer`: extra optional `match_id`, `match_token`. The response is unchanged; with a valid
  pair and a puzzle served to the player for their current lock / error row the outcome is applied to their game and
  pushed on the socket.
- `GET /api/puzzle/{id}/hint?level=n`: extra optional query `match_id`, `match_token` (records the hint level).
Invalid or missing pairs are ignored: the endpoints then behave as before.

## Errors
`404 { "detail": "..." }` for unknown puzzle id or no puzzle matching the filters (rooms: see the live classroom section for 403, 404, 409, 410 and 429), `422` for a malformed body (including lists over their caps: `exclude_ids` 1000, `exclude_templates` 50, `order` 30, `rows`/`baseline` 30, `tokens` per row 30; ids up to 40 characters, `template_id` 80), `413 { "detail": "Yêu cầu quá lớn." }` for a request body over 64 KB.

### Grammar cards

`GET /api/grammar` returns an array of all authored cards, with both `vi` and `en` text, unchanged from the YAML schema. Cache-Control: `public, max-age=86400`. Missing drafts are omitted until available.

Wrong-answer puzzle checks and Satz Rows runs include `grammar`, a grammar point key (for example `"grammar": "pronomen"`), or null for success/empty rows. It contains no solution. The checker group mapping is in `mistake_labels.yaml` as `<group>_grammar` metadata.
