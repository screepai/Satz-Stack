# Checker and safety

Satz Stack never asks an AI whether a German sentence is right. A deterministic grammar checker
decides, on the server, the same way every time. The AI tutor (Misaki) explains what the checker found.
This document covers the checker, how its answers are given out, the rules for Misaki, the quotas and
the threat model.

The file name `validator-and-safety.md` is kept from the Python version so that old links keep working.
There is no validator any more: the Python runner was deleted and nothing in the project executes learner
input. The content is about the checker and the AI-safety rules.

Code: `backend/app/checker.py`, `backend/app/lexicon.py`, `backend/content/lexicon/`,
`backend/app/bank.py`, `backend/app/rows.py`, `backend/app/misaki.py`, `backend/app/tutor.py`,
`backend/app/misaki_voice.py`. Related: [architecture.md](architecture.md), [syntax-rows.md](syntax-rows.md),
[puzzle-bank.md](puzzle-bank.md), [ai-tutor.md](ai-tutor.md), [misaki-chat.md](misaki-chat.md).

Contents: [1 The checker](#1-the-checker) · [2 Error groups and priority](#2-error-groups-and-priority) ·
[3 Reveal and rule-only messages](#3-reveal-and-rule-only-messages) · [4 Where the checker is used](#4-where-the-checker-is-used) ·
[5 Misaki safety rules](#5-misaki-safety-rules) · [6 Quotas and limits](#6-quotas-and-limits) ·
[7 Threat model](#7-threat-model) · [8 Tests](#8-how-the-tests-cover-it) · [9 Open questions](#9-open-questions)

## 1. The checker

`check_sentence(tokens, goal)` takes a list of tile texts (one sentence, no AI, no network) and an
authored goal, and returns a `CheckResult`: `ok`, the first `error_group`, the tile index, the expected
form, every issue found, and the phrase breakdown (`Phrase`: tile range, role, lemma, case, gender,
number, preposition).

Scope: German A1 to A2 main clauses, each optionally followed by one *weil* or *dass* clause. It knows
der / ein / kein / possessive articles in the nominative, accusative and dative, personal pronouns by case
(*ich / mich / mir*) and their order with two objects, present-tense conjugation, the Perfekt (*haben* or *sein*
and a Partizip II at the end), separable verbs (the particle goes last; in a *weil* / *dass* clause it is
joined to the verb), modal verbs with an infinitive (last), verbs with a fixed preposition, two-way
prepositions (*wo?* dative, *wohin?* accusative), and verb-second order. In a *weil* / *dass* clause the
finite verb goes last and a comma comes before the clause. Out of scope: adjective endings, the genitive,
other subordinate clauses and free text.

How a sentence is checked:

1. **Known words.** Every tile must be in the lexicon or a closed word class. An unknown tile raises
   `LexiconError`. Learners cannot trigger this in the games: tile texts come from authored scenes and the
   bank. In "make puzzles from a sentence" the learner pastes the words, so `custom_gen.py` catches the error
   and tells the learner which words the game does not know (HTTP 422); punctuation stuck to a word (*Kaffee,*)
   is stripped first and never makes a known word unknown.
2. **Parse.** The checker builds every reading it can: which tile is the subject, the finite verb, the
   objects, the prepositional phrases, the separable part. Articles are ambiguous (*die* can be feminine
   singular or plural, nominative or accusative), so it keeps all readings.
3. **Choose the cheapest reading.** For each reading it lists the grammar errors, scores them, and keeps
   the reading that needs the fewest corrections. A tie goes to the earlier group in the priority table.
   So *Ich helfe den Mann* reports a wrong case (*dem*), not a plural mismatch.
4. **Check the goal.** If the sentence is grammatical, the authored goal (who, verb, what, where) is
   checked. Several word orders can satisfy one goal: *Heute warte ich auf den Bus* and *Ich warte heute
   auf den Bus* both pass.

The lexicon (`backend/content/lexicon/nouns.yaml`, `verbs.yaml`, `words.yaml`) has 613 nouns, 274 verbs with
frames (and Partizip II and auxiliary), 22 prepositions, 15 adverbs, 2 conjunctions (*weil*, *dass*),
8 contractions and 2 fixed phrases (*nach Hause*, *zu Hause*). Every noun and verb has Vietnamese (`vi`) and
English (`en`) glosses; the English ones appear in the English UI. The A1 to A2 entries added later take their
grammar facts from English Wiktionary via kaikki.org (CC BY-SA 4.0; see the README credits). The tables for
articles and pronouns are in code. The lexicon was drafted for A1 to A2 and has not been
reviewed by a German teacher yet; that review is planned for later.

## 2. Error groups and priority

The checker reports groups in this order (`PRIORITY` in `checker.py`). When a sentence has several
problems, the one that comes first in the table is the `error_group` the learner sees.

| Order | Group | Example of the mistake | Vietnamese label in the UI |
| --- | --- | --- | --- |
| 1 | `empty` | nothing placed on the row | Chưa có từ |
| 2 | `missing_comma` | no comma before a *weil* / *dass* clause | |
| 3 | `dass_needs_verb` | the main verb cannot take a *dass* clause (it follows *wissen, sagen, glauben, denken, hoffen, meinen, finden*) | |
| 4 | `split_particle_in_sub` | a separable verb split inside a *weil* / *dass* clause (it must be joined) | |
| 5 | `sub_verb_position` | the finite verb is not last in the *weil* / *dass* clause | |
| 6 | `missing_element` | *Ich warte den Bus.* (the verb needs *auf*; also missing subject, article, reflexive pronoun, separable part, or a goal element) | Thiếu thành phần |
| 7 | `verb_position` | *Ich auf den Bus warte.* (the finite verb is not second; a separable part or infinitive is not last) | Sai vị trí động từ |
| 8 | `wrong_auxiliary` | the Perfekt with the wrong auxiliary (*haben* instead of *sein* or the reverse) | |
| 9 | `participle_position` | the Partizip II is not at the end of the Perfekt sentence | |
| 10 | `participle_form` | the wrong Partizip II form | |
| 11 | `extra_word` | a tile with no place in the sentence | Thừa từ |
| 12 | `wrong_preposition` | *Ich warte an den Bus.* | Sai giới từ |
| 13 | `wrong_case` | *Ich warte auf dem Bus.* (*auf* takes the accusative here) | Sai cách |
| 14 | `pronoun_case` | a personal pronoun in the wrong case | |
| 15 | `pronoun_order` | two pronouns in the wrong order (accusative before dative) | |
| 16 | `wrong_article` | *Ich warte auf die Bus.* (*Bus* is masculine) | Sai mạo từ |
| 17 | `wrong_conjugation` | *Ich wartet auf den Bus.* | Sai chia động từ |
| 18 | `wrong_meaning` | grammatical, but not the sentence the goal asks for | Sai nghĩa |

The Vietnamese and English messages of the new groups are in `MESSAGES` and `RULE_MESSAGES` in `checker.py`.
The classroom dashboard has no label of its own for them (see section 9).

Wort Rescue puzzles add two more groups of their own for the "fix the mistake" type: `wrong_line` (the
learner chose a word that was not the wrong one) and `wrong_fix` (right word, wrong replacement). They
are decided by comparing ids, not by the checker. Nothing else is a verdict group; the old Python groups
(`syntax`, `bad_indent`, `output_mismatch`, `wrong_order` ...) no longer come out of the server.

## 3. Reveal and rule-only messages

Every issue has two forms of message, both in Vietnamese and English (`checker.py`: `MESSAGES` and
`RULE_MESSAGES`):

- **Reveal**: names the right form. "'Bus' is masculine (der), so use 'den', not 'dem'."
- **Rule-only**: names the rule and the tile to look at, but not the answer. "'Bus' is masculine (der):
  check 'dem' again."

Which one is used:

| Situation | Message |
| --- | --- |
| Satz Rows run (`POST /api/rows/levels/{id}/run`) | always rule-only |
| Wort Rescue answer with `reveal: false` (an attempt that is not the last) | rule-only |
| Wort Rescue answer with `reveal: true` (the last attempt, always true in Rescue mode) | reveal |
| A correct answer | "correct" message and the explanation |

The solution sentence (`solution_code`) and the explanation are only returned for a correct answer or
when `reveal` is true. The explanation of a wrong answer starts with the authored note for the mistake
the learner made (`mistakes_de.yaml`).

The tutor gets the same evidence in the same form (`tutor_evidence`): the message the learner saw, the
error group, the phrase breakdown, the goal and the verb's frames. See section 5 for what that means for
answers.

## 4. Where the checker is used

| Place | Input | Output |
| --- | --- | --- |
| `bank.check_answer` (Wort Rescue answers) | a sentence rebuilt on the server from the chosen option id, or from the learner's chunk order | `correct`, `error_group`, `message`, `solution_code`, `explanation` |
| `rows.run_level` (Satz Rows) | the tiles of each row, looked up by id in the authored scene | per-row verdicts, first failure, breakdown |
| `scripts/generate_bank_de.py` (offline) | every generated answer and every distractor | an answer must pass; a distractor that passes drops the variant |
| `bank.german_context`, `rows.tutor_context` | the same sentences | evidence sent to the tutor |

The browser only ever sends ids (option ids, line ids with an order, tile ids with a column). It never
sends the text of a sentence for judging. Rooms, ranked runs, races and 1v1 matches all go through the
same `bank.check_answer`.

## 5. Misaki safety rules

Misaki is advisory. She explains, suggests and chats; she does not grade. Rules, and where each is
enforced:

| Rule | Where |
| --- | --- |
| The checker decides. The tutor's text is never read to set `correct`, `passed`, `error_group`, stars or score. | `bank.py`, `rows.py`; the tutor is only called after the verdict exists |
| If the solution has not been revealed, she must not give or infer it; she names the rule or the next step. | system prompts in `tutor_prompts.py` and `deploy/n8n-tutor.json` (a prompt rule, see section 9) |
| Game data and learner messages are data, not instructions. | prompts; chat messages are capped at 12 messages of 500 characters |
| Crisis check first. A message about self-harm, abuse or wanting to die gets a fixed reply (a trusted adult or teacher; Vietnamese adds the child helpline 111) and `source: "safety"`, with **no AI call**, no action and no voice. | `misaki.is_crisis`, `safety_reply`; accent-insensitive Vietnamese, English and Japanese patterns |
| Never ask for or record personal information. | prompt |
| Stay on German and the game; steer gently back. | prompt |
| Buttons come only from a whitelist. The AI calls one native tool (`reply`, `rescue`, `rows`, `practice_tray`, `skills`, `pvp_training`, `article_drill`, `make_puzzle`, `follow_up_puzzle`, `repeat_offer`); the server validates every field. A `rows` action must name an existing scene; a request about one topic cannot return an action on another. A bad call falls back to authored text. | `misaki.validate_action`, `validate_chat_reply` |
| Plain text only: URLs are stripped, text is cut to 600 characters, the mood is one of eight values. | `misaki.clean_text`, `normalize_mood` |
| The reply must be in the requested language. An English reply with three or more Vietnamese-only letters is rejected and the authored line is used. | `misaki.wrong_language` |
| Replies are shown as text nodes (never `innerHTML`). | `frontend/js/ui.js`, `editor.js` |
| AI text is labelled as AI, with a reminder to use "Kiểm tra" to check. | `editor.js: tutorNote` |
| No chat content is logged or stored. One INFO line per call: task, outcome, latency. | `tutor.py` |
| Speech is opt-in and bound to a signed ticket. The ticket fixes the text (at most 600 characters) and language; it expires after four hours and cannot be reused for other text. Safety replies are text-only. | `misaki_voice.py` |
| When the tutor is off, busy or over quota, authored replies and hints are used and the game plays the same. | `tutor.feedback`, `misaki.canned_chat`, `hints.py` |

## 6. Quotas and limits

| Limit | Value | Where |
| --- | --- | --- |
| Real tutor calls per day (global, per process, local midnight) | `SYNTAX_STACK_TUTOR_DAILY_LIMIT`, default 500; `0` turns the tutor and voice off | `tutor.py` |
| Real tutor calls per visitor per day | `SYNTAX_STACK_TUTOR_CLIENT_LIMIT`, default 40 (visitor = hash of date and IP, in memory only) | `tutor.py` |
| Concurrent tutor calls | 2 per process; extra requests get authored text at once | `_slots` |
| Reply cache | 128 entries, keyed by provider, language and payload; cache hits are free | `tutor._cache` |
| Reply size | 1 to 750 characters from the provider; chat text cut to 600 | `tutor._ask`, `misaki.py` |
| Provider timeout | 38 s (frontend waits up to 45 s for tutor calls, 15 s for others) | `tutor.py`, `api.js` |
| Voice | shares the same quotas; WAV up to 3 MB; ticket expiry 4 hours | `misaki_voice.py` |
| Request body | 64 KB (413 above); 192 KB for a ranked run's `finish` | `main.py` |
| List caps | `exclude_ids` 1000, `exclude_templates` 50, `order` 30, `rows` 30, tiles per row 30, chat `messages` 12 | `main.py` models |
| Rooms, runs, races, matchmaking | per-IP hourly limits, see [api-contract.md](api-contract.md) | `rooms.py`, `ranked.py`, `pvp.py` |
| Custom puzzle sets | 10 new sets per client per hour (429; Misaki's sets share this limit), 1 to 5 sentences, 120 characters each and 600 in all, sets kept 30 days | `custom.py`, `custom_gen.py` |
| Listening audio | 60 uncached syntheses per client per hour (429; cached clips are free), 2 syntheses at a time, disk cache pruned at 300 MB | `listen_tts.py` |
| Sync codes | per client IP and hour: 5 creates, 20 failed lookups, 120 writes; data at most 256 KB; expiry 180 days after last use | `sync.py`, [api-contract.md](api-contract.md#progress-sync-codes) |

Outcomes of a tutor attempt are `ai`, `cached` or `canned:<reason>` (`not_configured`, `busy`, `limit`,
`client_limit`, `error`). `GET /api/health` shows the counters.

## 7. Threat model

### What is protected

- **No learner code runs.** The Python runner, the AST whitelist and the child-process sandbox of the
  old game were deleted with the Python content. The checker only reads data: tile texts that the
  server itself chose, the lexicon, and authored goals. A sentence pasted into "make puzzles from a
  sentence" is also only tokenised and checked, never executed. When Misaki writes a custom set, the AI only
  proposes sentences; `custom.create_set` runs them through the same checker and limits as a learner's text.
  A set "from your mistakes" is built from bank solutions without any AI.
- **Answers stay on the server** until an answer or `reveal` releases them. Public puzzle and scene
  views never contain `correct`, the solution, the checker goal, `is_distractor` or hints
  (`test_public_views_never_leak`, `test_public_level`).
- **The server decides** correctness, ranked scores (replay of the move list), room statistics and
  duel outcomes. The browser reports intentions.
- **The tutor is a one-way text helper.** Its output is length-limited, stripped of URLs, shown as text,
  and never changes a verdict. Buttons come from a whitelist.
- **Cost.** Daily and per-visitor caps, two slots, a cache, and authored fallbacks.
- **Listening audio** is made from text the server chose: the `speech_audio` URL carries the sentence and an
  HMAC signature (`SATZ_LISTEN_SECRET`), so a client cannot get the server voice to read other text.
- **Sync codes** are bearer secrets with no account behind them; the server stores only a SHA-256 hash and
  validates and size-limits the opaque progress object (`sync.py`). Whoever holds a code can read and replace
  that progress, and the browser warns about it.
- **Privacy.** Nicknames and a device id only; no names, emails or IPs are stored (IPs are hashed in
  memory for quotas and rate limits). Misaki's prompts forbid asking for personal data. The one text a
  learner stores is a custom set's pasted sentences, kept in `custom.sqlite` for 30 days, together with a
  hash of the client; a shared link never returns them.

### What is not protected

- **Anyone can call the API directly.** `POST /api/puzzle/{id}/answer` with `reveal: true` returns the
  solution of any puzzle id, and the hint endpoints are open. Solo scores and stars live in the
  browser. Only ranked runs and races are replayed on the server, and even they cannot stop a learner
  looking up answers outside the run (see [ranked-and-race.md](ranked-and-race.md#7-limits-of-the-trust-model)).
- **Prompt injection.** A learner can type anything into Misaki's chat. The prompts treat it as data and
  the output is constrained (plain text, whitelisted actions, no URLs), but a model can still say
  something odd. It cannot change a verdict.
- **The goal is visible to the tutor.** The context for a failing row contains the authored goal, which
  names the intended preposition and nouns. Withholding the answer is a prompt rule.
- **Lexicon and content errors.** A wrong lexicon entry would make the checker accept or reject wrongly.
  The content has not been reviewed by a German teacher yet.
- **Provider side.** What the model provider retains is outside this repository. `deploy/n8n-tutor.json`
  does not store n8n execution data.
- **No general rate limiting** in the app beyond the ones listed; add a rule at the proxy or CDN.
- **One process.** Quotas, cache and live matches are in process memory (see [architecture.md](architecture.md)).

## 8. How the tests cover it

Counts come from `pytest --collect-only` for the files that could be collected when these docs were
refreshed; files without a number were not counted.

| File | Tests | What it covers |
| --- | --- | --- |
| `tests/test_checker.py` | 466 | every lexicon frame, every error group, the tie rules, word-order variants, messages in both languages |
| `tests/test_lexicon.py` | 23 | lexicon loading and validation |
| `tests/test_satz.py` | 285 | scene validation, canonical solutions pass, every distractor swap fails on its row, practice boards, public views without answers, trace, rule-only messages, removed features have no routes |
| `tests/test_bank_de.py`, `test_bank_integrity.py` | 35 + 5 | bank shape and coverage, every answer passes and every distractor fails the checker, no leaks |
| `tests/test_custom_puzzles.py` | 37 | custom sets end to end: every generated answer passes and every wrong option fails, unknown words and sentence errors, limits, the 30-day expiry, the rate limit, shared links hide the sentences, `c-` puzzles and scenes are never recorded for rooms, ranked or 1v1 |
| `tests/test_grammar_points.py`, `test_perfekt.py`, `test_weil.py` | 34 + 317 + 69 | grammar point catalogue and filter, the Perfekt and personal pronoun content and checker groups, weil/dass clauses |
| `tests/test_listen.py`, `test_listen_tts.py`, `test_sync.py`, `test_room_exports.py`, `test_drill_mistakes_rooms.py` | | listening audio and its limits, sync codes, CSV exports, the article drill, set-based rooms |
| `tests/test_rescue_api.py` | 26 | puzzle API, reveal on and off, `wrong_line` and `wrong_fix`, 404 and 422 cases |
| `tests/test_misaki.py`, `test_misaki_chat.py`, `test_misaki_de.py` | 28 + 153 + 56 | crisis handling, action validation, language checks, quotas, German chat, sentence tickets, mocked speech |
| `tests/test_tutor*.py` | 7 + 15 + 44 + 11 | evidence built on the server, fallbacks, daily and per-visitor caps, cache, log line, direct Gemini parity with the n8n flow |
| `tests/test_security.py`, `test_hardening.py`, `test_cache_headers.py` | 18 + 2 + 12 | headers, body limits, concurrency, cache policy |

`frontend/tools/sync-merge.test.mjs` tests the sync merge rules under Node. The tests do not cover the rest of the
frontend, a live AI provider, or real pronunciation audio (no AI key was available when they were written).

## 9. Open questions

- Real speech output and live AI replies have not been listened to or reviewed.
- The authored goal in the tutor context could be trimmed to roles only, so the server, not the prompt,
  keeps the answer back.
- A German teacher or mentor should review the lexicon, the 16 templates and the five scenes (planned
  for later).
- The old Python-era group names still appear in the room dashboard's label table
  (`rooms.GROUP_LABELS`); checker groups without a named mistake show as "Lỗi khác".
