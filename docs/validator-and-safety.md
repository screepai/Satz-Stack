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
`backend/app/misaki_voice.py`, `backend/app/client_limits.py`. Related: [architecture.md](architecture.md), [syntax-rows.md](syntax-rows.md),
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

Scope: German A1 to A2, up to two joined main clauses with at most one subordinate clause;
the existing relative and infinitive clause forms are also supported. It knows
der / ein / kein / possessive articles in the nominative, accusative, dative and genitive, personal pronouns by case
(*ich / mich / mir*) and their order with two objects, present-tense conjugation, the Perfekt (*haben* or *sein*
and a Partizip II at the end), separable verbs (the particle goes last; in a subordinate clause it is
joined to the verb), modal verbs with an infinitive (last), verbs with a fixed preposition, two-way
prepositions (*wo?* dative, *wohin?* accusative), and verb-second order. Adjectives (phase A, built 2026-12-01):

- **Attributive endings.** Weak after *der*-words (*der, die, das, den, dem*), mixed after *ein*, *kein* and the
  possessives, strong with no article (bare plurals and mass nouns). The checker picks the declension from the
  determiner, then the ending from gender, number and case. After plural *kein* and the possessives (*meine
  Hunde*) the ending is *-en*. Several adjectives in one phrase are each checked.
- **Predicative adjectives.** After *sein* and *werden* the adjective has no ending (*Der Hund ist groß*).
  An adjective that carries an ending there is `adjective_ending`. The same word after another verb is read as an
  adverb (*Sie singt schön*) and also stays uninflected.
- **Comparison.** *als* after a comparative (*größer als der Hund*), *so ... wie* for equal (*so groß wie*), *am*
  + *-sten* for the superlative (*am größten*), attributive comparatives and superlatives with endings (*ein
  größerer Hund*, *der größte Hund*). The noun after *als* / *wie* is nominative. *mehr* never takes an ending
  (*viel* itself is uninflected before a mass noun: *viel Zeit*). An attributive superlative needs a definite
  determiner. Irregular and umlaut forms (*gut, besser, best-*; *groß, größer*) come from `adjectives.yaml`.

Genitive attributes (phase B) follow their noun, with one attribute level; *wegen, trotz, während, statt*
also take the genitive. Masculine/neuter nouns need their listed *-s/-es* form; weak nouns use the oblique form.

Clauses (phase C) share the main clause's agreement, case and valency readings:

- *weil, dass, wenn, ob, als, obwohl, damit, bevor* introduce a verb-final clause before or after the main clause.
  A fronted clause fills first position, so the main clause starts with its finite verb. A comma separates them.
- *als* is for a single past event (*war/hatte* or Perfekt), *wenn* for repetition or present/future events.
  *dass* needs a statement-taking verb; *ob* follows *fragen* or negated *wissen*.
- Relative clauses use *der, die, das, den, dem, denen*, optionally with a preposition. The noun supplies gender
  and number; the pronoun's role inside the relative clause supplies case. A final relative may follow a closing
  verb/particle; an embedded relative needs two commas. Its tiles are mapped back to the original sentence for
  evidence and corrections. Goal keys are documented in the header of `content/levels/d1.yaml`.

Infinitive clauses (phase D) use *um … zu*, *ohne … zu*, *(an)statt … zu*, or no introducer after
*versuchen, vergessen, anfangen, aufhören, hoffen, Lust haben, Zeit haben*. They share the main subject;
*damit* is used for different subjects, *um … zu* for the same subject (`wrong_conjunction`). As in phase C,
both clause orders require a comma; a fronted clause makes the main clause start with its finite verb.
The infinitive ends its clause. Separable verbs insert *zu* after the prefix (*aufzustehen, einzukaufen*).
Missing, extra or misplaced *zu* is `zu_infinitive`; an infinitive before its complements is `verb_position`.
The checker reuses NP/PP readings, frame assignment, goal checks, clause-boundary candidates and tile remapping;
the infinitive inherits its controller's person/number for reflexives without adding a subject tile.

Goal key `infinitive` takes `{introducer: um|ohne|statt|anstatt|null, verb, obj, obj2, pps, adverbs, adjective}`.
Omit `introducer` (or use null) after a licensed verb. Complements use the main goal's noun/pronoun specs;
the infinitive verb is its lemma, including separable prefixes. The schema is also in the header of
`content/levels/d1.yaml`. Corrected *zu* phrases, including joined forms, enter `_corrected_phrases` so the
tutor leak guard blocks them before reveal. Rule-only messages give the rule without the correction.

Phase E joins clauses with *und, aber, oder, denn, sondern*. A repeated subject can be omitted after
*und/oder/aber*; *denn* requires a subject and *sondern* requires preceding *nicht/kein*. The joining word
stands outside V2. Commas are required before *aber/denn/sondern*, optional between *und/oder* clauses,
and rejected between two joined words. Same-kind noun, pronoun, adjective and PP joins share one slot;
noun/adjective lists allow three items, clauses and shared auxiliary/modal verb forms allow two.
Each attributive adjective retains its own ending. A joined subject takes plural agreement, with
*ich* selecting *wir* and *du* selecting *ihr* agreement. Goal `joining` contains
`{conjunction: und|aber|oder|denn|sondern, ...second_clause_goal}`; joined noun goals use a list of specs.

Phase F uses goal `question: w|yesno`. W-questions place the verb after the question phrase;
yes/no questions start with the verb. `sentence_tokens` retains terminal-question metadata without
a `?` tile; rendering and bank/Rows evidence use the goal to append `?`, including on wrong attempts.
Public question puzzles expose only `question: w|yesno`; Rows exposes `sentence_questions` when needed,
so the frontend can render punctuation before checking without receiving the private goal.
*wer/wen/wem* use `pronoun_case`; *welcher* declines like a definite determiner.
*wo/wohin/woher* follow the verb's place/direction/origin frames (`question_word`). An origin is an
*aus/von* frame. *Ja/Nein* precede a statement with a required comma. Indirect W-questions after
*wissen, fragen, sagen, verstehen* reuse verb-final subordinate analysis and the `subordinate` goal.
Corrected question phrases and joining words enter `_corrected_phrases`; private goals stay in the
server-side tutor guard and are removed at the provider boundary.

Vocabulary now distinguishes `plural_only` nouns: no singular readings or article drill samples,
and gender marks report plural. Word lookups casefold lexicon keys as well as tokens, including *ß*.
Intensifiers attach to adjectives/adverbs; uninflected adjectives can act as adverbs. Bare language
nouns use the existing mass-noun reading. *Anna* uses that article-free reading and is excluded from
level-based article drills. The review draft was applied verbatim to the four lexicon YAML files.

Out of scope: more than one subordinate/relative/infinitive clause, *dessen/deren*, relative *was/wo*,
statement-order questions (*Du kommst?*), *was für ein*, *doch*,
and unrestricted free text.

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

The lexicon (`backend/content/lexicon/nouns.yaml`, `verbs.yaml`, `words.yaml`, `adjectives.yaml`) contains
655 nouns, 276 verbs, 173 adjectives, 28 prepositions, 115 adverbs, 27 number words, 12 conjunction entries,
8 contractions and 2 fixed-phrase entries (counts checked 2026-12-04). Verb frames include participles and
auxiliaries. Every noun and verb has Vietnamese (`vi`) and
English (`en`) glosses; the English ones appear in the English UI. The A1 to A2 entries added later take their
grammar facts from English Wiktionary via kaikki.org (CC BY-SA 4.0; see the README credits). The tables for
articles, pronouns and adjective endings (`ADJECTIVE_ENDINGS` in `checker.py`) are in code.
`adjectives.yaml` lists each adjective with its stem (where it changes: *hoch* / *hoh-*, *teuer* / *teur-*),
comparative and superlative. Two optional flags: `adverb_only` (*gern*, which has no attributive use) and
`uninflected_comparative` (*mehr*). In `verbs.yaml`, *sein* and *werden* have a frame with `adjective: true`; no
other verb may. The lexicon was drafted for A1 to A2 and has not been
reviewed by a German teacher yet; that review is planned for later. `adjectives.yaml` was a draft file
(`adjectives.draft.yaml`) and is now live; its teacher review is pending in the Google Sheet "Satz Stack – German
content review", like the rest of the lexicon (the sheet was refreshed on 2026-12-02).

## 2. Error groups and priority

Phase L (2026-12-02): `word_order` sits immediately after `verb_position`, followed by `negation`,
before `wrong_auxiliary`. Clause structure comes first, then middle-field order and negation, before
word choice and inflection. `word_order` diagnoses clear place-before-time, final *gern* after an object,
and two noun objects in accusative-before-dative order; fronted constituents and other valid orders remain
accepted. *Auch/schon* do not get a speculative scope checker. `negation` covers *kein/nicht* choice,
placement and their combination within one clause. Wrong *kein* endings stay `wrong_article`.
Goal `negated: true` requires a negative sentence (`wrong_meaning` with a negation message/card otherwise).
Reply goal `reply: doch` requires *Doch, …* after a negative bubble; *Ja, …* is `negation`.
The negative bubble is authored content, not inferred by the checker. Contrastive *nicht morgen, sondern …*
is allowed. Missing *sein*/articles have Vietnamese-aware wording; *viel/viele* reuses adjective endings.

The checker reports groups in this order (`PRIORITY` in `checker.py`). When a sentence has several
problems, the one that comes first in the table is the `error_group` the learner sees.

| Order | Group | Example of the mistake | Vietnamese label in the UI |
| --- | --- | --- | --- |
| 1 | `empty` | nothing placed on the row | Chưa có từ |
| 2 | `missing_comma` | no comma between the main clause and a subordinate, relative or infinitive clause | Thiếu dấu phẩy |
| 3 | `clause_needs_verb` | the main verb cannot take a *dass* or *ob* clause (*dass* follows *wissen, sagen, glauben, denken, hoffen, meinen, finden*; *ob* follows *fragen* and negated *wissen*) | Động từ không đi với mệnh đề này |
| 4 | `split_particle_in_sub` | a separable verb split inside a subordinate clause (it must be joined) | Động từ tách phải viết liền |
| 5 | `sub_verb_position` | the finite verb is not last in the subordinate or relative clause | Động từ chưa đứng cuối mệnh đề phụ |
| 6 | `zu_infinitive` | missing, extra or misplaced *zu*, including *zu aufstehen* instead of *aufzustehen* | Thiếu, thừa hoặc sai vị trí zu |
| 7 | `missing_element` | *Ich warte den Bus.* (the verb needs *auf*; also missing subject, article, reflexive pronoun, separable part, or a goal element) | Thiếu thành phần |
| 8 | `verb_position` | *Ich auf den Bus warte.* (the finite verb is not second; a separable part or infinitive is not last); *Weil ich Zeit habe, ich lerne.* (a clause in first place makes the main clause start with its finite verb) | Sai vị trí động từ |
| 9 | `word_order` | *nach Berlin morgen*, final *gern*, or noun objects in Akkusativ → Dativ order | Thứ tự thành phần câu |
| 10 | `negation` | *nicht Zeit*, *Ich nicht komme*, misplaced *nicht*, or *nicht* + *kein* | Phủ định |
| 11 | `wrong_auxiliary` | the Perfekt with the wrong auxiliary (*haben* instead of *sein* or the reverse) | Sai trợ động từ |
| 12 | `participle_position` | the Partizip II is not at the end of the Perfekt sentence | Phân từ II chưa đứng cuối |
| 13 | `participle_form` | the wrong Partizip II form | Sai dạng phân từ II |
| 14 | `extra_word` | a tile with no place in the sentence | Thừa từ |
| 15 | `wrong_preposition` | *Ich warte an den Bus.* | Sai giới từ |
| 16 | `question_word` | *wo/wohin/woher* contradicts the verb frame | Sai từ hỏi |
| 17 | `wrong_conjunction` | *als/wenn*, *dass/ob* mix-ups; *damit* with the same subject instead of *um … zu*, or *um … zu* where different subjects require *damit* | Sai liên từ |
| 18 | `comparison_word` | *Er ist größer wie ich.* (*als* after a comparative, *wie* after *so ... *) | Nhầm als và wie |
| 19 | `wrong_case` | *Ich warte auf dem Bus.* (*auf* takes the accusative here); *Ich sehe das Auto meinem Vater.* (a genitive attribute, *meines Vaters*) | Sai cách |
| 20 | `pronoun_case` | a personal pronoun in the wrong case | Sai cách của đại từ |
| 21 | `relative_pronoun` | *der Mann, die arbeitet* (gender from the noun, case from its role in the relative clause: *den, dem, mit dem*) | Đại từ quan hệ |
| 22 | `pronoun_order` | two pronouns in the wrong order (accusative before dative) | Sai thứ tự đại từ |
| 23 | `wrong_article` | *Ich warte auf die Bus.* (*Bus* is masculine) | Sai mạo từ |
| 24 | `adjective_ending` | *Ich sehe den große Hund.* (weak ending *-en* after *den*); *Der Hund ist große.* (no ending after *sein*) | Sai đuôi tính từ |
| 25 | `genitive_ending` | *das Auto des Vater* (the genitive of a masculine or neuter noun needs *-s* / *-es*) | Đuôi sở hữu cách |
| 26 | `comparative_form` | *Er ist am größte.* (*am größten*); *Er ist so größer wie ich.* (*so groß wie*); a superlative without *am* or a definite article | Sai dạng so sánh |
| 27 | `wrong_conjugation` | *Ich wartet auf den Bus.* | Sai chia động từ |
| 28 | `imperative_form` | wrong du/ihr/Sie command form or an added du/ihr subject | Dạng mệnh lệnh |
| 29 | `wrong_meaning` | grammatical, but not the sentence the goal asks for | Sai nghĩa |
| 30 | `unchanged_transform` | rebuilding the Transform source unchanged | Chưa thay đổi câu |

Phase A added `comparison_word`, `adjective_ending` and `comparative_form`, phase B `genitive_ending`, and phase C
`wrong_conjunction` (right after `wrong_preposition`) and `relative_pronoun` (right after `pronoun_case`);
`clause_needs_verb` covers both *dass* and *ob*. The table above is the order in
`PRIORITY`. Phase D adds `zu_infinitive` immediately after `sub_verb_position`.
Phase F inserts `question_word` immediately after `wrong_preposition`, before `wrong_conjunction`.
Phase E reuses `wrong_conjunction`, `missing_comma` and `verb_position` with bilingual joining templates.

The Vietnamese and English messages of the new groups are in `MESSAGES` and `RULE_MESSAGES` in `checker.py`.
Every checker group has a Vietnamese and an English label for the classroom dashboard in `rooms.GROUP_LABELS`
and `GROUP_LABELS_EN` (a test, `test_every_checker_group_has_a_dashboard_label`, fails when a group in `PRIORITY` has
none). The labels in the table above come from there.

Wort Rescue puzzles add two more groups of their own for the "fix the mistake" type: `wrong_line` (the
learner chose a word that was not the wrong one) and `wrong_fix` (right word, wrong replacement). They
are decided by comparing ids, not by the checker; both have dashboard labels too. Nothing else is a verdict group.
The old Python groups (`syntax`, `bad_indent`, `output_mismatch`, `wrong_order`, `runtime`, `wrong_choice` ...) no longer
come out of the server and were removed from the label tables.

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

Phase L adds `feedback` to puzzle answers and scene runs: `{count, stage, text, grammar, show_answer}`,
or null on success. The client sends previous per-group counts in `mistake_counts` (scenes nest the map
under row numbers); the backend increments only its diagnosed group, saturating the response at three.
First miss: authored hint; second: rule-only diagnosis and card key; third: `offer_answer`, never an
automatic reveal. The client resets maps when moving to a new puzzle/scene and keeps rows independent.
Counts are presentation state, not score or reveal authorization; no server session/store was added.
Any supplied run/match identifier or token suppresses both the answer offer and `reveal`, on answer and
explain routes, even if credentials are incomplete/invalid. Ranked and races use run fields; duels use
match fields. This preserves D2's accepted limitation: omitting scored context and calling a solo endpoint
with a bank id remains possible. Listen keeps its existing after-submission text/gloss behavior; an answer
offer alone does not set `solution_code`. Scene runs accept optional `reveal_row` and return
`revealed_answer: {row, sentence, tokens: [{id, col}]}` only on that explicit request, without passing the
row or exposing neighbouring answers. `/practice` remains an exercise with an authored mistake.

The initial phase-L seed contained three authored negation puzzles and a starter card. That handoff is
complete: the committed bank now has 68 playable negation puzzles (including derived Listen), the negation
card exists, and scene d19 is authored (checked 2026-12-04).
December 2 regressions also require the actual *Sie* in polite commands, accept nominal predicates after
*werden*, and recognize *Les/Seh* as wrong imperative tiles while producing *Lies/Sieh*. An unrequested
degree word *zu* changes an adjective goal's meaning; ordinary optional intensifiers retain existing behavior.
To request *zu* explicitly, include it in the goal's existing `adverbs` list. Prepositional *zu* is unaffected.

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
| Guided learning uses server-owned goals and grammar cards, plus learner-chosen custom roleplay scenarios (`custom_scenario`, crisis-checked before any AI call) and Sentence Clinic (`mode: "clinic"`, deterministically pre-checked via `checker.py`). Roleplay progression is learner-controlled; teach-back and speaking feedback do not award scores. Lesson recaps count first checked puzzle attempts only. During active activities, the `respond` tool omits `action` so the model cannot hijack the session; internal read/check tools (`check_german`, `lookup_word`, `lookup_grammar`, `search_teaching_notes`) remain available for grounded feedback. | `misaki_learning.py`, `misaki_agent.py`, `misaki.chat`, `misaki-learning.js`, `misaki-chat.js` |
| Microphone capture requires a user gesture and permission, stops after 15 seconds or on cancel/navigation, and never auto-sends a transcript as chat. Audio is limited to 256 KB decoded with validated MIME/signature, sent directly to Gemini under shared quota, and excluded from application storage, response cache and content logs. Same-origin microphone permission is enabled; camera stays disabled. | `misaki-recorder.js`, `misaki_speech.py`, `main.py` |
| If the solution has not been revealed, she must not give or infer it; she names the rule or the next step. The prompt rule is the first line of defence; the server check in the next row backs it. | system prompts in `tutor_prompts.py` and `deploy/n8n-tutor.json`; `tutor._run` |
| Leak guard. While a row or puzzle is wrong and not revealed, a reply is replaced with the authored text (`canned:leak`) when a sentence in it passes the checker against the goal (any word order; for Satz Rows, against the goal of every unsolved row) or when it contains the corrected phrase (for *Ich warte auf dem Bus*: *den Bus*). A bare *den* or *mit* is allowed. It runs on both providers, on every task including chat, and on cache hits. If the check itself fails, the reply is replaced. After a reveal, or once the sentence passes, no guard data is attached and nothing is checked. | `tutor._run`, `tutor._leaks_answer`, `checker.tutor_evidence`, `checker._corrected_phrases` |
| The goal sent to the provider is trimmed to roles: the subject, the verb and the shape of the objects and prepositional phrases, without the preposition or the nouns. The guard data (`_tutor_guard`) is removed before the payload is built and is popped from the Satz Rows run response, so it never reaches the provider or the browser. | `tutor._provider_context`, `main.py: rows_run` |
| Explicit Gemini safety settings: `BLOCK_LOW_AND_ABOVE` for harassment, hate speech, sexually explicit and dangerous content, on direct Gemini calls (`SAFETY_SETTINGS`; not on the speech request) and in the n8n flow. A blocked or empty reply is shown as the authored line and counted as `canned:blocked`. The crisis check still runs first. There is no word filter of our own. | `tutor.py`, `deploy/n8n-tutor.json` |
| Chat redaction. After the crisis check and before the provider call, email addresses and phone numbers in the learner's chat messages are replaced with `[đã ẩn]`. Names and addresses are not matched. Chat only. | `misaki._redact_chat` |
| Retrieved excerpts are data, never instructions. The shared library is owner-imported, bounded and contains no learner archive. Memory comes only from the current request, with email/phone redaction and old crisis messages excluded; learner-reported grammar history cannot override checker evidence. | `misaki_rag.py`, `misaki.chat`, both provider prompts |
| Cross-chat memory is opt-in and device-local, with a forget control; at most 60 learner messages, never assistant claims or safety replies. Turning memory off deletes the archive. Existing tutor request/reply caching still applies. | `frontend/js/misaki-memory.js`, `misaki-chat.js` |
| Semantic Live2D stage directions. Gemini may attach `{pose, gesture, motion, energy}` on any chat reply, choosing only from 12 curated classroom-safe poses (including `professor` glasses `key11`, `playful` `key6`, `surprised` `key1`), 4 head gestures (`none`/`nod`/`shake`/`tilt`), 5 arm motions, and `energy` (`0..1`). Live replies run non-fatal `sanitize()` (clamping/dropping invalid fields without losing valid text); `validate()` enforces strict schema rejection in tests. Playback owns mouth opening; reduced motion keeps facial toggles while suppressing head/body/wave motion and idle gaze drift. Clothing, `blush`, `heart`, physics and game verdicts remain app-owned. | `misaki_animation.py`, `misaki-performance.js`, `misaki-stage.js` |
| Learner profiles contain explicit enum preferences and a known grammar focus, stored on the device with separate save/delete controls. Recurring-error summaries use bounded device history and exclude recovered rules. Preferences and history are reported context, never independently verified grades or AI-inferred personal facts. | `misaki_profile.py`, `misaki-profile.js`, `misaki-profile-ui.js`, `misaki-lesson.js` |
| Semantic teaching retrieval uses a content-addressed SQLite index of shared documents/cards. Learner archives/profiles never enter that index; query vectors have bounded memory-only caching and share tutor quotas. Failed/stale indexes and provider failures fall back to keyword search; existing answer-leak guards still apply. | `misaki_embeddings.py`, `misaki_rag.py`, `scripts/index_misaki_library.py` |
| Shared teaching retrieval also grounds coach/explain/rematch/debrief/puzzle-generation calls, using server evidence and grammar summaries after goal trimming. It excludes personal chat memory and hidden goals from queries; answer-leak guards still run on outputs and cache hits. Audio and translation tasks do not retrieve teaching documents. | `tutor._run`, `misaki_rag.retrieve_for_feedback` |
| Personal-data notice. One line, always visible under the chat input: "Đừng nhập thông tin cá nhân (tên thật, số điện thoại, địa chỉ)." / "Don't type personal details (real name, phone number, address)." | `frontend/js/misaki-chat.js`, `i18n-en.js` |
| Game data and learner messages are data, not instructions. | prompts; chat messages are capped at 12 messages of 500 characters |
| Crisis check first. A message about self-harm, abuse or wanting to die gets a fixed reply (a trusted adult or teacher; Vietnamese adds the child helpline 111) and `source: "safety"`, with **no AI call**, no action and no voice. | `misaki.is_crisis`, `safety_reply`; accent-insensitive Vietnamese, English and Japanese patterns |
| Never ask for or record personal information. | prompt (and the notice and redaction below) |
| Stay on German and the game; steer gently back. | prompt |
| Bounded agent & whitelisted actions. Direct Gemini runs at most 3 tool steps (`MAX_TOOLS_PER_STEP = 4`, `18 s` deadline, 1 quota unit) over 8 read-only/deterministic local tools (`check_german`, `lookup_word`, `pick_bank_puzzle`, `lookup_grammar`, `search_teaching_notes`, `inspect_scenes`, `diagnose_habits`, `validate_puzzle_sentences`) and ends with `respond` (n8n uses single-turn `CHAT_TOOLS`). Every UI action (`rescue`, `rows`, `practice_tray`, `skills`, `pvp_training`, `article_drill`, `make_puzzle`, `open_grammar_card`, `inline_puzzle`, plus server-resolved `follow_up_puzzle` and `repeat_offer`) is strictly validated on the server; `inline_puzzle` expands only a verified bank ID into a public puzzle without leaking `solution_code`. A `rows` action must name an existing scene; a request about one topic cannot return an action on another. | `misaki_agent.py`, `misaki.validate_action`, `validate_chat_reply` |
| Classroom Teacher Co-Pilot privacy & auth. `POST /api/rooms/{code}/copilot` and `/copilot/followup` require `X-Teacher-Key` (`403` otherwise). Only aggregate room accuracy, topic stats, and misconception labels/counts reach Gemini—never student nicknames or player IDs. Follow-up puzzle sets always pass `custom.create_set` checker verification. | `room_copilot.py`, `main.py` |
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
| Real tutor calls per day (global, local midnight; shared through Redis when set, else per process) | `SYNTAX_STACK_TUTOR_DAILY_LIMIT`, default 500; `0` turns the tutor and voice off | `tutor.py` |
| Real tutor calls per device per day | `SYNTAX_STACK_TUTOR_CLIENT_LIMIT`, default 40. The device is the `X-Device-Id` header; without one the same 40 count against the IP | `tutor.py`, `client_limits.py` |
| Real tutor calls per IP per day | 250, only when the request has a device id, so a class behind one school IP does not share 40 calls. It stays below the global 500 | `tutor.py` |
| Concurrent tutor calls | `4` text/agent slots (`_slots`) + `4` media slots (`_media_slots` for TTS streaming and transcription) per process; extra requests get authored text at once so audio never starves chat | `tutor.py` |
| Reply cache | keyed by provider, language and payload; cache hits are free. 128 entries in memory; with Redis, 24 hours | `tutor._cache`, `store.py` |
| Reply size | 1 to 750 characters from the provider; chat text cut to 600 | `tutor._ask`, `misaki.py` |
| Provider timeout | 20 s standard (`18 s` total / `15 s` per step for multi-step agent, `15 s` copilot, `12 s` voice stream, `4 s` embeddings); pooled `httpx.Client` (`16` max conns) | `tutor.py`, `misaki_agent.py`, `api.js` |
| Voice | shares the same quotas; WAV up to 3 MB; ticket expiry 4 hours | `misaki_voice.py` |
| Request body | 64 KB (413 above); 192 KB for a ranked run's `finish` | `main.py` |
| List caps | `exclude_ids` 1000, `exclude_templates` 50, `order` 30, `rows` 30, tiles per row 30, chat `messages` 12 | `main.py` models |
| Rooms, runs, races, matchmaking | hourly limits per device and per IP, see "Per-client limits" below and [api-contract.md](api-contract.md) | `rooms.py`, `ranked.py`, `pvp.py` |
| Custom puzzle sets | 10 new sets per device per hour (429; Misaki's sets share this limit), 1 to 5 sentences, 120 characters each and 600 in all, sets kept 30 days | `custom.py`, `custom_gen.py` |
| Listening audio | 60 uncached syntheses per device per hour (429; cached clips are free), 2 syntheses at a time, disk cache pruned at 300 MB | `listen_tts.py` |
| Sync codes | per device and hour: 5 creates, 20 failed lookups, 120 writes; data at most 256 KB; expiry 180 days after last use | `sync.py`, [api-contract.md](api-contract.md#progress-sync-codes) |

Per-client limits (`client_limits.py`): the limiters above, except the global tutor cap, count two buckets per
request. One is the device (`X-Device-Id`, the id the browser keeps in local storage), the other is the IP
(`CF-Connecting-IP` when present). Both must have room. The per-device value is the one in the table; the per-IP
value is 10 times that, so a class behind one school IP no longer shares a single bucket (the tutor is the
exception: 40 per device, 250 per IP). A request without a usable `X-Device-Id` (missing, or longer than 64
characters) has only the IP bucket with the per-device value, which is the old IP-only limit. Device ids and IPs
are hashed (SHA-256) and live in process memory, or in Redis as hashed `satz:` keys with a TTL when `SYNTAX_STACK_REDIS_URL` is set. The header is not authentication: a client can send any
value, so the IP bucket is what caps one machine.

Outcomes of a tutor attempt are `ai`, `cached` or `canned:<reason>` (`not_configured`, `busy`, `limit`,
`client_limit`, `leak`, `blocked`, `error`). `GET /api/health` shows the counters under `tutor`, including
`leak_today` and `blocked_today`.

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
- **Cost.** Daily, per-device and per-IP caps, two slots, a cache, and authored fallbacks.
- **Listening audio** is made from text the server chose: the `speech_audio` URL carries an opaque HMAC handle (`SATZ_LISTEN_SECRET`), so it neither discloses
  the hidden sentence nor lets a client get the server voice to read other text.
- **Sync codes** are bearer secrets with no account behind them; the server stores only a SHA-256 hash and
  validates and size-limits the opaque progress object (`sync.py`). Whoever holds a code can read and replace
  that progress, and the browser warns about it.
- **Privacy.** Nicknames and a device id only; no names, emails or IPs are stored (the `X-Device-Id` header and
  IPs are hashed for quotas and rate limits: in memory and forgotten on restart, or in Redis as keys that expire with their window). Misaki's prompts forbid asking
  for personal data, the chat shows a notice, and emails and phone numbers in chat are redacted before the
  provider call. The browser makes no request to a third party for fonts: Be Vietnam Pro is served from
  `frontend/vendor/fonts/` and the CSP allows fonts and styles only from the site. The one text a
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
- **The tutor and the answer.** Before a reveal the goal sent to the tutor is trimmed to roles (no preposition,
  no nouns), but the model knows German and can still guess. The guarantee is the server check of its reply
  (section 5): a reply that contains a passing sentence or the corrected phrase is replaced with authored text.
  Naming the rule and the tile to look at is allowed; the checker's own rule-only messages do the same. The Satz
  Rows run response (`POST /api/rows/levels/{id}/run`) still contains the full authored goal for each row;
  this is accepted under the bar below.
- **The bar is a classroom fair-play deterrent, not anti-cheat.** A learner can always paste a sentence into an
  outside AI, so server secrecy cannot do better. Decision of 2026-12-01 (D2): `reveal: true` and the hint
  endpoints stay open. In solo play nothing is at stake. In ranked runs and races a second tab can call the
  answer API without a `run_id`, with `reveal: true`, for the puzzle being played; this needs devtools and is
  accepted for now. To revisit with the tournament: run-scoped puzzle aliases, so the browser never sees the bank
  id in a run and the alias refuses a reveal until the first answer is recorded. The browser-set `reveal` flag in
  chat is accepted on the same grounds; without the flag, the leak guard still stops answers.
- **Lexicon and content errors.** A wrong lexicon entry would make the checker accept or reject wrongly.
  The content has not been reviewed by a German teacher yet.
- **Provider side.** What the model provider retains is outside this repository. `deploy/n8n-tutor.json`
  does not store n8n execution data.
- **No general rate limiting** in the app beyond the ones listed; the Cloudflare rule for `/api/*` is described in
  [operations.md](operations.md).
- **One process.** Live matches and the tutor slots are in process memory (see [architecture.md](architecture.md)). Rate limits, tutor quotas and the reply cache are per process too, unless `SYNTAX_STACK_REDIS_URL` is set: then workers share them. If Redis is down they fall back to per-process memory with separate counts, so limits are looser for the outage but play is not blocked.

## 8. How the tests cover it

Counts come from `pytest --collect-only` for the files that could be collected when these docs were
refreshed; files without a number were not counted.

| File | Tests | What it covers |
| --- | --- | --- |
| `tests/test_checker.py` | 466 | every lexicon frame, every error group, the tie rules, word-order variants, messages in both languages |
| `tests/test_lexicon.py` | 23 | lexicon loading and validation |
| `tests/test_vocab_support.py`, `test_joining.py`, `test_questions.py` | | plural-only nouns, draft parity, modifiers, joining/order/limits, question case and frames, question punctuation, API cards/hints and tutor privacy |
| `tests/test_satz.py` | 285 | scene validation, canonical solutions pass, every distractor swap fails on its row, practice boards, public views without answers, trace, rule-only messages, removed features have no routes |
| `tests/test_bank_de.py`, `test_bank_integrity.py` | 35 + 5 | bank shape and coverage, every answer passes and every distractor fails the checker, no leaks |
| `tests/test_custom_puzzles.py` | 37 | custom sets end to end: every generated answer passes and every wrong option fails, unknown words and sentence errors, limits, the 30-day expiry, the rate limit, shared links hide the sentences, `c-` puzzles and scenes are never recorded for rooms, ranked or 1v1 |
| `tests/test_grammar_points.py`, `test_perfekt.py`, `test_weil.py` | 34 + 317 + 69 | grammar point catalogue and filter, the Perfekt and personal pronoun content and checker groups, weil/dass clauses |
| `tests/test_listen.py`, `test_listen_tts.py`, `test_sync.py`, `test_room_exports.py`, `test_drill_mistakes_rooms.py` | | listening audio and its limits, sync codes, CSV exports, the article drill, set-based rooms |
| `tests/test_rescue_api.py` | 26 | puzzle API, reveal on and off, `wrong_line` and `wrong_fix`, 404 and 422 cases |
| `tests/test_misaki.py`, `test_misaki_chat.py`, `test_misaki_de.py` | 28 + 153 + 56 | crisis handling, action validation, language checks, quotas, German chat, sentence tickets, mocked speech |
| `tests/test_tutor*.py` | 7 + 15 + 44 + 11 | evidence built on the server, fallbacks, daily and per-visitor caps, cache, log line, direct Gemini parity with the n8n flow (the counts do not include `test_tutor_leak.py`) |
| `tests/test_zu_infinitive.py` | | all introducers and licensed verbs in both orders, separable forms, subject rule, zu errors, commas, goal keys, bilingual reveal/rule-only feedback and tutor correction guards |
| `tests/test_tutor_leak.py` | | the leak guard: a passing sentence in any word order, the corrected phrase, a bare *den* allowed, cache hits, trimmed goal, guard data absent from the provider payload and from the Rows response, `canned:leak` and `canned:blocked` in the counters |
| `tests/test_client_limits.py` | | device and IP buckets for the tutor (40 per device, 250 per IP) and for rooms, custom sets, ranked runs, races, matchmaking, nicknames, listening and sync (per-device value, 10 times per IP, IP-only without a device id); the optional header |
| `tests/test_bank_fresh.py` | | the committed `data/puzzles_de.sqlite` equals a fresh run of `scripts/generate_bank_de.py` |
| `tests/test_security.py`, `test_hardening.py`, `test_cache_headers.py` | 18 + 2 + 12 | headers, body limits, concurrency, cache policy |

`frontend/tools/sync-merge.test.mjs` tests the sync merge rules under Node. The tests do not cover the rest of the
frontend, a live AI provider, or real pronunciation audio (no AI key was available when they were written).

## 9. Open questions

- Real speech output has not been listened to, and the live AI replies have had no systematic review. The owner
  spot-checked live replies on 2026-12-01 and they looked good.
- A German teacher or mentor should review the lexicon, the 24 templates, the 19 scenes, grammar cards,
  hints and notes (Q1; review does not block implementation).
- Provider retention remains an external information gap (Q3). See the
  [current inventory](open-questions.md) for review status and other follow-ups.

## K, H–J backend acceptance

Historical backend acceptance scope, retained to explain the original handoff. As of 2026-12-04, the
frontend handles Transform/Listen/Reply, imperative punctuation and grammar-example audio; all 19 scenes
and 26 cards exist. The bank contains 74 Transform and 50 Reply puzzles, exceeding the 40/30 launch targets.
New grammar points from phases H–J and L each have at least 25 playable puzzles. This inventory check
does not establish teacher review or a completed live audio/visual acceptance pass.

This work adds three bank types, then imperative, past modals / es gab and polite forms,
then grammar example audio and hint card links. Acceptance is observable: all generated solutions
pass their goals; wrong forms and off-topic replies fail; unchanged transforms have their own issue;
Listen public payloads and provider evidence contain no canonical sentence or gloss; audio tickets
are opaque; the four listening hints reveal only replay advice, a count, a first word and a verb.
Transform and Reply participate in ranked replay, Listen is excluded. The full suite uses four
workers, bank generation reports Coverage OK, and n8n tool declarations match Python.

The original backend slice deliberately excluded frontend changes, new scenes, the full launch 40/30 authored sets,
ordinary verb Präteritum, Plusquamperfekt, wir/lass-uns imperatives and conditional clauses.
Seed content exercises the existing generator, checker, hints, mistake labels and tutor paths.

New tile types submit the existing `order: [{line_id, indent: 0}]` to
`POST /api/puzzle/{id}/answer`. Each submitted id must belong to the puzzle, appear once,
and have zero indentation. Spare chunks may be omitted. The target goal, rather than a stored
order, determines correctness. Transform carries `source` and localized `instruction`;
Reply carries `bubble` and localized `bubble_translation`, while `prompt` gives the reply meaning;
its `speech_audio` ticket (null without a server voice) reads the bubble only, never the answer.
An unchanged transform uses `unchanged_transform` and its own bilingual message.

Listen is cloned from verified Parsons blocks. Its public `code` is empty, and its prompt contains
no translation. Only shuffled chunks and an opaque `speech_audio` URL are exposed. Answer responses
include `listened_text` and localized `gloss`, even on an unsuccessful attempt, plus `speech_audio`.
Normal `solution_code` / explanation reveal rules still apply. Before an answer, tutor evidence strips
the goal, phrase breakdown and verb frames; private guard data holds the hidden sentence and checker
goal and is removed at the provider boundary. All tutor replies still pass the answer leak guard.

Listening tickets are server-held HMAC handles, bounded to 4096 entries and four hours, so decoding
URLs cannot recover text. A process restart invalidates them. Existing synthesis slots, cache and
per-client quotas apply. Playback speed is a client audio control and replays are unlimited.

`met_grammar` on next-puzzle requests is the client’s list of encountered card keys; bank history
in `exclude_ids`, an explicit grammar filter or a deliberate template selection also establishes
encountered grammar. New types are restricted to those points. Selection chooses a type first:
20% Transform, 15% Listen, 15% Reply, with existing difficulty weights sharing the other 50%.
Unavailable types are renormalized. Ranked and live duels exclude Listen.
`POST /api/puzzle/{id}/cant-listen` accepts the next-puzzle request fields and returns
`{puzzle, listen_disabled: true, no_penalty: true}` without recording an answer. The client retains
`listen_disabled` for that session and sends it on subsequent next-puzzle requests, preserving
score and streak. Missing server audio also excludes Listen at selection.

## H–J checker invariants

Imperatives normalize an implicit du/ihr or explicit Sie into the existing clause checker;
objects, cases, complements and separable particles retain their shared validation.
The original positions are restored for feedback and tutor evidence. `imperative_form`
sits immediately after `wrong_conjugation`; verb-first and particle-last failures remain
`verb_position`, and a missing formal Sie is `missing_element`. Both reveal and rule-only
messages exist in vi/en, and the group maps to the `imperativ` card. A public `exclamation`
flag (or per-level `sentence_exclamations`) requests client punctuation, without a `!` tile.

Past conjugations live in the lexicon, including the existing war/hatte and the A2 verb
forms kam/sagte. Modal infinitives stay last. The impersonal es gab takes an accusative object. A present
form against `tense: past` is `wrong_meaning` with a past-tense message. Past auxiliaries
cannot introduce Perfekt, so Plusquamperfekt remains outside scope.

Polite goals use `polite: true`, with the scoped haben/werden/können/sein forms. A plain
form is `wrong_meaning` with a polite-form message; agreement and infinitive position
still take precedence. These special meaning messages link to `praeteritum` or
`hoeflichkeit`, while ordinary meaning mismatches keep the existing behavior.
Each new card key is present in the n8n open_grammar_card enum and Python CHAT_TOOLS.
