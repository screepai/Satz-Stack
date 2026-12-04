# Open questions: triage

For the consolidated 2026-12-04 inventory, including tournament decisions and documentation conflicts, see
[open-questions.md](open-questions.md). The tables and decisions below preserve the original triage history;
read their later status notes before treating an item as open.

Historical snapshot of the original 2026-12-01 triage, with subsequent decision notes. The original
classification and identifiers are retained for traceability; old “still true”, queued and phase-status text
below describes that snapshot, not the current backlog.

**Reconciliation 2026-12-04:** all F items are recorded done/closed; D1–D6 and D9–D10 have decisions and
implemented work. D8 field removal is decided but still unfinished (Q10); D11 latency measurement is still
pending (Q5). D7's tier-1 preference is not enforced by current debug selection (Q11). Grammar phases,
cards, scenes and K/H–J frontend handoffs are implemented; teacher/live reviews and visual sign-off remain.
Current bank/content counts are in [puzzle-bank.md](puzzle-bank.md).

Original categories:

- **Fix**: a clear change with no real choice in it. Just do it (a bug fix or a doc edit).
- **External**: waits on a person, a key or a step outside the code. Nothing to decide here; it needs scheduling.
- **Decide**: a real trade-off. These are the ones to run through `/grilling`, one topic per session.

Items marked *stale* are already answered by the current code or docs; the fix is to delete or update the line.

## Fix

| # | Item | Source | Note |
| --- | --- | --- | --- |
| F1 | `rooms.GROUP_LABELS` only has Python-era groups; every checker group shows as "Lỗi khác" on the dashboard | validator-and-safety §9 | Checked: still true (`rooms.py:62`). Add labels for the 18 checker groups (the Vietnamese labels already exist in the §2 table and `MESSAGES`). |
| F2 | *Stale:* name and domain of the German version | deutsch-plan §8 | Answered: Satz Stack, `satz.screepai.moe`. |
| F3 | *Stale:* `deutsch-misaki-report.md` mentions satz teach-back, which was removed | syntax-rows §10 | Mark the report as history at its top. |
| F4 | n8n prompts still say "Satz Stack" after the workflow rename | ai-tutor §10 | Check whether this is wrong at all; the product is still called Satz Stack. Probably *stale*. |
| F5 | `api.health` is defined but unused in the UI | frontend §15 | Checked: still unused. Remove it or leave it; not worth a discussion. |
| F6 | `kasus_fill` block 1 asks for five variants but has only four combinations | puzzle-bank §9 | Set `count` to 4. |
| F7 | Spec says 30 to 50 variants per template; real counts are 24 to 159 | puzzle-bank §9 | Update the spec line to match. |
| F8 | Dockerfile installs `pytest` and `httpx` at runtime and has no `CMD` or health check | operations §9 | Checked: still true. Split dev requirements, add `CMD` and a `HEALTHCHECK` on `/api/health`. |
| F9 | `requirements.txt` has no upper bounds or lock file | operations §9 | Add a lock file (or upper bounds) so a Starlette release can't change behaviour. |
| F10 | No check that the committed `puzzles_de.sqlite` equals a fresh generation | operations §9 | Add a test that regenerates and compares. |
| F11 | Satz Rows mock has only scene `d1`; practice items hard-code `d1` to `d5` in `main.js` | frontend §15 | Closed 2026-12-02: kept on purpose. The practice scenes stay the easy `d1` to `d5` (the first articles scene after them, `d6`, is too hard for practice); see frontend.md §15. |
| F12 | Fonts from `fonts.googleapis.com` never tested offline | frontend §15 | One manual check with the network off. |
| F13 | Tutor markdown backticks render as emphasised German words | ai-tutor §10 | Doc says this is probably wanted. Confirm and drop the open question. |

**Status 2026-12-01:**
- **Done:** F1 (labels for every checker group; the Python-era group keys are deleted, not kept), F5, F6, F7,
  F10 (`tests/test_bank_fresh.py`).
- **Closed:** F2, F3 (the report already says it is historical), F4, F13.
- **Done:** F12. Be Vietnam Pro (400, 600, 800; latin and vietnamese, about 99 KB) is in `frontend/vendor/fonts/`
  with its OFL licence; the CSP allows fonts only from the site. `tools/social/og-card.html` still uses Google
  Fonts, which is fine for an offline build tool.
- **Done:** F8 and F9: Python 3.14 image, pinned runtime `requirements.lock`, separate `requirements-dev.txt`,
  default uvicorn command and image/compose health checks. `httpx` remains a runtime dependency for the tutor.
- **Queued:** F11 is closed (kept on purpose, see its row).

## External

| # | Item | Source | Waits on |
| --- | --- | --- | --- |
| E1 | German teacher review of the lexicon, 24 templates, scenes d1–d19, grammar cards, hints and notes | validator §9, deutsch-plan §8, puzzle-bank §9, syntax-rows §10 | A teacher. Four docs list the same thing; track it once. The review sheet was refreshed on 2026-12-02 (content of `2378105`). |
| E2 | Live AI replies and real speech output never heard or reviewed | validator §9, ai-tutor §10 | Live replies spot-checked by the owner (2026-12-01) and look good. Still open: speech output and a systematic review. |
| E3 | Live2D model files not in git; copy to the server once | operations §9 | A deploy step. |
| E4 | What the model provider retains | validator §7 | The provider's terms. Outside the repo. |
| E5 | Deadline for the German version | deutsch-plan §8 | The owner. |
| E6 | Visual redesign (Bauhaus look, new share image, icons, gender colours) | frontend §15 | Already planned in `satz-redesign-spec.md`. |

## Decide (candidates for `/grilling`)

Ordered by how much they matter. D1 to D4 are about safety and trust; D5 onward are product scope.

| # | Decision | Source | Why it is a real trade-off |
| --- | --- | --- | --- |
| D1 | ~~**Does the server or the prompt keep the answer back from Misaki?**~~ **Decided 2026-12-01**, see below. | validator §7, §9; ai-tutor §10; syntax-rows §10 | |
| D2 | ~~**Should `reveal: true` and the hint endpoints stay open to anyone?**~~ **Decided 2026-12-01**, see below. | validator §7; ranked-and-race §7; tournament §10; D1 | |
| D3 | ~~**Should the chat UI warn learners not to type personal details?**~~ **Decided 2026-12-01**, see below. | ai-tutor §10; validator §7 | |
| D4 | ~~**Is prompt injection in chat covered well enough?**~~ **Decided 2026-12-01**, see below. | validator §7 | |
| D5 | ~~**One process for everything** and no general rate limit~~ **Decided 2026-12-01**, see below. | validator §7; ai-tutor §10 | |
| D6 | **Remember seen puzzles across games?** | puzzle-bank §9 | Checked: `seenIds` resets each game. Better variety vs. more stored state (local storage or sync). |
| D7 | **Tie a debug puzzle's difficulty to the failed puzzle?** | puzzle-bank §9 | Pedagogy choice. |
| D8 | **Remove the Python-era field names** (`expected_output`, `code`, `actual_output`, `trace.scope` ...) | puzzle-bank §9; syntax-rows §10 | Cleaner contract vs. a breaking API change. |
| D9 | **Twist rule:** up to two changed tiles, or one tile and fewer twist levels | deutsch-plan §8 | Content design. |
| D10 | **Adjective endings:** phase 2 or later? | deutsch-plan §8 | Scope. They are in "out of scope for phase 1" already; the question is when. |
| D11 | **Slow tutor call** keeps the loading state up to 45 s | frontend §15 | Shorter timeout with an authored fallback vs. more real answers. |

### D1 decision

- **"The answer"** is the full corrected sentence or the right form of the wrong tile. Naming the rule and the
  tile to look at is allowed (the same line as the checker's rule-only messages).
- **Trimming the goal is not a guarantee** on its own: the model knows German. The guarantee is a server check
  of Misaki's reply.
- **Reply check:** before a reveal or pass, a reply is replaced with the authored text (`canned:leak`) if any
  sentence in it passes the checker against the goal (any word order; every unsolved row in Satz Rows), or if it
  contains the corrected phrase (*den Bus*). A bare *den* or *mit* is allowed. It runs once in `tutor._run`, for
  both providers and every call, chat included.
- **Trimmed goal:** before a reveal or pass Misaki gets the subject, the verb and the role shape, not the
  preposition or noun. `verb_frame` and the learner-language goal stay.
- AI coach hints stay in ranked runs and races. The prompt rule stays as the first line of defence.
- The browser-set `reveal` flag in chat moved to D2.

### D2 decision

- **The bar for every mode is a classroom fair-play deterrent, not anti-cheat.** A learner can always paste the
  sentence into an outside AI, so server secrecy can't do better than that.
- **Solo play:** `reveal: true` stays open. Solo scores live in the browser; there is nothing to protect.
- **Scored modes:** a second tab can call the answer API without a `run_id` and with `reveal: true` for the puzzle
  being played. Accepted for now (it needs devtools). Revisit with the tournament: run-scoped puzzle aliases, so
  the browser never sees the bank id in a run and the alias refuses a reveal until the first answer is recorded.
- **Hint endpoints** (free authored hints from a second tab) and **the browser-set `reveal` flag in chat**:
  accepted on the same grounds. Without the flag, the D1 reply check stops leaks.

### D3 decision

- A one-line notice, always visible under the chat input: "Đừng nhập thông tin cá nhân (tên thật, số điện thoại,
  địa chỉ)." / "Don't type personal details (real name, phone number, address)."
- Chat messages have emails and phone numbers replaced with `[đã ẩn]` on the server, after the crisis check and
  before the provider call. Names and addresses are not matched. Chat only: pasted custom-set sentences go
  through the lexicon, which already rejects them.

### D4 decision

- The remaining gap is inappropriate content for minors; leaks (D1), cost (quotas) and hijacking (whitelisted
  actions, plain text, no URLs) are covered.
- Set the provider's safety settings explicitly at the strictest threshold (harassment, hate, sexual, dangerous),
  on direct Gemini and in the n8n flow. A blocked or empty reply shows the authored line (`canned:blocked`). The
  crisis check stays first.
- No word filter of our own for now (false positives across three languages). Revisit after a systematic E2 review.

### D5 decision

- **Shared school IPs:** every per-client limit is keyed on IP, so a class behind one IP shares 40 Misaki calls a
  day and 30 ranked runs an hour. Key limits on IP plus device id, with a higher ceiling per IP (for example
  Misaki 40 a day per device and 250 per IP; runs 30 an hour per device and 300 per IP). The per-IP Misaki ceiling
  stays below the global daily cap (500), so one class can't use up the site's tutor for the day. Raise the global
  cap only after the real cost per call is known.
- **Redis** (already on the server): counters, limits and the tutor reply cache move to Redis (built 2026-12-01, commit `22b103c`, in use on the server since 2026-12-02; see operations.md), through
  `SYNTAX_STACK_REDIS_URL`, keys prefixed `satz:`, a TTL on every key. Unset or unreachable: in-memory as today, one
  warning. Tests use a fake Redis.
- **Still one worker:** live 1v1 matches stay in the process. Move them out (pub/sub, sticky routing) when one of
  these happens: more than about 3 classrooms at once, CPU sustained above 70% in a lesson, or a second instance
  for uptime. Record the trigger in `architecture.md`.
- **Cloudflare:** a rate-limiting rule for `/api/*` sized for a shared school IP (about 600 requests a minute per
  IP), WebSocket upgrades excluded. Owner's dashboard step.

### D6 to D11 decisions

The phase details below preserve the original implementation plan. All phases A–L, 26 grammar cards and
scenes d1–d19 are now represented in the repository; see the reconciliation above for remaining work.

- **D6:** keep the last 500 seen puzzle ids in localStorage and in the sync-code progress, and send them as
  `exclude_ids`. Done: `/api/puzzle/next` repeats a seen puzzle when every match is excluded (ranked runs and live
  matches keep their own rules).
- **D7 (recorded decision):** debug puzzles stay at tier 1 on purpose: easier practice of the same pattern
  right after a mistake. Originally closed. **2026-12-04 verification:** `bank.select_puzzle` ignores tier for
  debug and samples the template across tiers; the tier-1 preference is not implemented. Track this mismatch
  as Q11 in [open-questions.md](open-questions.md).
- **D8:** remove the always-null or unused fields (`expected_output`, `actual_output`, `twist_output`,
  `predictions`, `prediction`, `indent_cols`, `trace.scope`); keep `code` and `solution_code`. Update
  `api-contract.md`.
- **D9:** stale; the twist feature was removed. Closed.
- **D10:** extend the checker now, in four phases (A to D), each ending with the full suite green and an approved
  commit. The teacher review (E1) follows phase D and covers everything.
  - **A. Adjectives** (checker and lexicon built 2026-12-01, commit `22b103c`; grammar point, `artikel_*` / `kasus_*` blocks, scenes and the bank-variant report are still to do; phases B to D are open):
    - Attributive endings: weak, mixed and strong (strong reuses the existing `mass` flag, plus bare plurals).
    - Predicative after *sein* and *werden*, with no ending.
    - Several adjectives in one phrase.
    - Comparatives and superlatives: *als* / *so … wie* / *am -sten*, attributive with endings, and irregular and
      umlaut forms in the lexicon.
    - About 40 A1–A2 adjectives, with a `stem` field where the stem changes.
    - New groups: `adjective_ending` (ranked right after `wrong_article`), `comparative_form`, `comparison_word`.
    - New grammar point `adjektivendungen`; blocks in `artikel_*` and `kasus_*`; scenes d6 "Shopping" and
      d7 "Describing".
    - Report the bank variants dropped because a distractor now passes.
  - **B. Genitive:**
    - Articles with the noun's *-s* / *-es* ending; weak nouns use `oblique`.
    - A genitive attribute after a noun.
    - *wegen, trotz, während, statt*.
    - Works with adjectives. No names with *-s*.
    - Detail (decided 2026-12-01): one level of genitive attribute only; *wegen/trotz/während/statt* + dative is
      `wrong_case`, with a mistake note that it is spoken usage; both listed forms accepted (*Tisches/Tischs*),
      puzzles use the first; new group `genitive_ending` right after `adjective_ending`; scene d8 "Whose is it?".
  - **C. Subordinate clauses:**
    - *wenn, ob, als, obwohl, damit, bevor*.
    - The subordinate clause first, with the main clause starting with its verb.
    - Relative clauses last.
    - Detail (decided 2026-12-01):
      - At most one subordinate clause per sentence (a relative clause counts), before or after the main clause.
      - A non-inverted main clause is `verb_position`; a missing comma is `missing_comma`.
      - New group `wrong_conjunction` (*als/wenn*, *ob/dass*; *als* only with *war/hatte* and the Perfekt), right
        after `wrong_preposition`.
      - `dass_needs_verb` becomes `clause_needs_verb` and also covers *ob* (*fragen*, negated *wissen*).
      - Relative clauses: *der/die/das/den/dem/denen*, preposition + pronoun, at the end or embedded with two
        commas; no *dessen/deren* or *was/wo*; new group `relative_pronoun`.
      - Scenes d9 "Why and when" and d10 "People I know".
  - **D. Infinitive clauses with *zu*** (added 2026-12-01):
    - *um … zu*, *ohne … zu*, *(an)statt … zu*, and *zu* + infinitive after *versuchen, vergessen, anfangen,
      aufhören, hoffen, Lust haben, Zeit haben*; separable verbs take *zu* inside (*aufzustehen*).
    - *um … zu* vs *damit* by the subject rule, reported as `wrong_conjunction`.
    - New group `zu_infinitive` (missing, extra or misplaced *zu*) right after `sub_verb_position`; an infinitive
      not at the end stays `verb_position`.
    - Scene d11 "What for?".
  - **Vocabulary gap** (measured 2026-12-01 against the Goethe-Institut A1 and A2 word lists; the list is the
    "Missing words" tab of the review sheet):
    - Nouns and verbs are nearly complete (35 nouns, 2 verbs missing). 256 adjectives, adverbs and small words are
      missing, and about 450 nouns and 180 verbs are in the lexicon but in no puzzle or scene.
    - Plain vocabulary (adjectives, nouns, verbs, adverbs) is added after phase B, with glosses written for the game;
      the teacher review covers it.
    - Words that need grammar get their own checker phases after D: E and F below. E and F add their own words
      (joining words, question words, *ja/nein*); the plain vocabulary step skips them.
    - Every phase's new blocks and scenes use unused lexicon words. One extra pass fills the thinnest grammar
      points: `possessiv`, `trennbare_verben`, `akkusativ`, `modalverben`.
  - **E. Joining clauses** (decided 2026-12-01):
    - *und, aber, oder, denn*, and *sondern* only after *nicht*/*kein*.
    - Two main clauses. The repeated subject may be left out after *und/oder/aber* (*Ich gehe nach Hause und
      esse*); after *denn* a missing subject is `missing_element`.
    - Two nouns or pronouns in one slot; a joined subject takes a plural verb (*Anna und ich gehe* is
      `wrong_conjugation`).
    - Same-kind joins only: two adjectives (attributive with their own endings, or predicative), two participles
      or infinitives sharing one auxiliary or modal (*hat gekocht und gegessen*), two prepositional phrases with
      the same role. No mixed kinds.
    - Lists of up to three nouns or adjectives (*Brot, Milch und Käse*); clauses and verb forms join only two.
    - Commas: required before *aber/denn/sondern* (`missing_comma`); optional between clauses joined by
      *und/oder*; in lists between items but not before *und*; a comma between two joined words is `extra_word`.
    - Word order: the joining word sits outside the clause, so the verb stays second; mistakes stay
      `verb_position` with a joining-word message. *weil* with the verb second stays `sub_verb_position`.
    - *denn/weil* and *aber/sondern* mix-ups, and a joining word that contradicts the goal, reuse
      `wrong_conjunction` from phase C.
    - At most two main clauses and one subordinate clause per row.
    - Grammar point `konjunktionen` (vi "Nối câu: und, aber, oder, denn, sondern", en "Joining clauses"), blocks
      in `satzbau_*`, at least 25 puzzles.
    - Scenes d12 "Kế hoạch cuối tuần / Weekend plans" and d13 "Không phải cái này mà là cái kia / Not this but
      that", 12 columns, checked at 375 px before shipping.
  - **F. Questions** (decided 2026-12-01):
    - W-questions with *wer, was, wo, wohin, woher, wann, warum, wie, wie viel, welcher*; yes/no questions with
      the verb first. Out: statement order with a question mark (*Du kommst?* is `verb_position`),
      *was für ein*, the *doch* answer.
    - The game adds the question mark itself, like the full stop; there is no *?* tile.
    - *wer/wen/wem* follow the case rules (`pronoun_case`). *wo/wohin/woher* checked against the verb's frame
      (place, direction, origin): new group `question_word`, right after `wrong_preposition`.
    - *Ja,* / *Nein,* before a statement, outside the clause; the comma is required (`missing_comma`).
    - Indirect W-questions (*Ich weiß nicht, wo er wohnt*) after *wissen, fragen, sagen, verstehen*, built on
      phase C's subordinate clauses.
    - Grammar point `fragen` (vi "Câu hỏi", en "Questions"), blocks in `satzbau_*`, at least 25 puzzles.
    - Scenes d14 "Ở quầy thông tin / At the information desk" and d15 "Làm quen / Getting to know you",
      10 columns.
  - **H. Imperative** (decided 2026-12-01):
    - du, ihr and Sie forms (*Komm!*, *Kommt!*, *Kommen Sie!*), separable verbs with the particle last (*Mach die
      Tür auf!*), irregular forms (*Sei leise!*, *Nimm!*, *Iss!*), *bitte* in its usual places. The game adds the
      "!" itself; there is no "!" tile. Out for now: *lass uns …* and *wir*-imperatives (*Gehen wir!* reads like
      a yes/no question once the game adds the punctuation); either can be a small follow-up.
    - Goals carry `mood: imperative` and the person. New group `imperative_form` right after `wrong_conjugation`
      (wrong form for the person, a missing e→i change, a subject added to a du/ihr form); verb not first and a
      particle not last stay `verb_position`; a missing *Sie* is `missing_element`. Imperative forms come from
      the lexicon (du-stem, e→i verbs flagged).
    - Grammar point `imperativ` (vi "Câu mệnh lệnh", en "Imperative"), blocks in `verben_*`, at least 25 puzzles,
      a grammar card. Scene d16 "Lời dặn của mẹ / Mum's notes", 10 columns.
  - **I. Past: modals and *es gab*** (decided 2026-12-01):
    - *konnte, musste, wollte, durfte, sollte* with the infinitive last, and *es gab* + accusative, next to the
      existing *war/hatte*. Ordinary verbs stay Perfekt-only: no Präteritum forms for them in the lexicon, no tiles,
      no puzzles (that would be its own phase). No Plusquamperfekt.
    - Goals carry `tense: past`. No new group: *ich musstest* is `wrong_conjugation`, the infinitive not last is
      `verb_position`, a present form for a past goal is `wrong_meaning` with a past-tense message, *es gab ein
      Bus* is `wrong_case`.
    - Grammar point `praeteritum` (vi "Quá khứ: war, hatte, musste, es gab", en "Past: war, hatte, modals, es
      gab"), blocks in `verben_*`, at least 25 puzzles, a grammar card. Scene d17 "Hôm qua / Yesterday".
  - **J. Polite forms** (decided 2026-12-01):
    - *hätte gern* (ordering), *würde gern* + infinitive (wishes), *könnte* (*Könnten Sie mir helfen?*, on phase
      F's questions), *wäre* in fixed phrases (*Das wäre schön*). Out: the full Konjunktiv II conditional (B1).
    - No new group: a plain form where the goal is polite (*Ich habe gern …*, *Ich will …*) is `wrong_meaning`
      with a polite-form message; *würde* without the infinitive last is `verb_position`; *ich hättest* is
      `wrong_conjugation`.
    - Grammar point `hoeflichkeit` (vi "Nói lịch sự: hätte gern, würde, könnte", en "Polite forms"), blocks in
      `verben_*`, at least 25 puzzles, a grammar card. Scene d18 "Ở quán cà phê / At the café".
  - H, I and J each add their own words (e.g. *gestern*, *leise*, *gern*, the modal past forms); the plain
    vocabulary step skips them.
  - **K. New puzzle types** (decided 2026-12-01):
    - Three new bank types, in `templates_de/<topic>_<type>.yaml` like the existing four, sharing the queue,
      scoring, streaks, hints, mistakes review, grammar cards and Misaki. Answers are tiles only, with 2–3
      distractors; no typing.
    - **Transform:** the learner rebuilds a shown sentence according to an instruction. At launch: make it a question,
      put it in the Perfekt, join it with *weil*/*dass*, negate it with *nicht*/*kein*, swap a noun for a pronoun.
      H, I and J add "tell your friend", "yesterday" and "say it politely". Graded by the target goal; rebuilding
      the source unchanged gets its own message. Distractors are the source's own forms or near misses.
    - **Listen and build:** play and slow buttons with unlimited replays; no text or gloss before the answer, then
      the text, gloss and audio together. Uses the existing TTS. If there is no sound (or the learner taps "I can't
      listen now"), another type is swapped in with no penalty and no lost streak, and Listen stays off for the
      session. Generated automatically from the parsons sentences. Hints and Misaki never show the text before the
      answer (replay slowly → word count → first word → verb); the leak guard covers the hidden text.
    - **Reply:** a German bubble with tap-to-translate and optional audio; the learner builds a reply graded by a
      meaning goal (an off-topic but grammatical reply is `wrong_meaning`). Bank puzzle only; scenes stay as they
      are (turning scenes into dialogues is a later idea).
    - Ranked: Transform and Reply count; Listen does not.
    - Mix: about 20% Transform, 15% Listen, 15% Reply; a type only appears for grammar already met.
    - Volume at launch: at least 40 Transform and 30 Reply, written by hand across the four topics.
    - Misaki shows a one-line tip the first time each type appears; seen tips are kept in localStorage.
    - Later: Sort, Match halves, Odd one out.
    - Built after F and before H, I and J.
  - **L. Negation, word order and stepped feedback** (decided 2026-12-01; background in docs/error-taxonomy-gaps.md):
    - Built after J, in one go, as two commits: **L1** (negation family) and **L2** (middle-field order and stepped
      feedback), each tested and checked on its own.
    - **L1, negation:** *kein* for a noun with an indefinite or zero article (*Ich habe keine Zeit*), *nicht* for
      the rest. *nicht* goes at the end for a whole clause, and before a predicate adjective, a prepositional
      phrase, a separable particle, an infinitive or a participle. *nichts, nie, niemand* are plain words.
      - New group `negation`: the wrong choice (*nicht Zeit*), *nicht* in the wrong place, *nicht* before the finite
        verb (*Ich nicht komme*, with a message comparing it to Vietnamese *không*), and *nicht* + *kein* in one
        clause. A wrong ending on *kein* stays `wrong_article`.
      - *Ich komme nicht morgen* is `negation` ("nicht usually goes at the end") unless *sondern* follows (phase E).
      - Goals carry `negated: true`; a correct sentence without negation is `wrong_meaning` with a negation message.
      - *doch* as a Reply pattern: a negative question bubble ("Kommst du nicht?") answered with *Doch, …*;
        *Ja* there is `negation`.
      - A message for a missing *sein* or article written for Vietnamese speakers (*Ich Student*), and *viel/viele*.
      - Grammar point `negation` (vi "Phủ định: nicht và kein", en "Negation"), at least 25 puzzles, a card,
        Transform "negate it" puzzles, scene d19 "Không, cảm ơn / No, thanks", 10 columns.
    - **L2, middle-field order:** after the verb, time → reason → manner → place, and dative before accusative when
      both are nouns; *gern* right after the verb and pronoun subject; *auch/schon* before what they modify.
      - Only the clear A1 mistakes are errors: place before time (*nach Berlin morgen*), *gern* at the end
        (*Ich spiele Fußball gern*). New group `word_order` right after `verb_position`, with a message naming the
        rule. Unusual but valid orders stay accepted.
    - **L2, stepped feedback (after Heift):** the same mistake group is counted per puzzle (per row in scenes).
      First miss: the hint as today. Second: the rule line plus the card link. Third: a "Show answer" button,
      never automatic. The count resets on the next puzzle. In ranked, races and duels the answer step never
      appears; in Listen, showing the answer reveals the text, as after any answer.
  - **G. Grammar cards** (decided 2026-12-01, from a learner's request for a grammar section):
    - One short card per grammar point, in `backend/content/grammar/<key>.yaml`; all of them readable from the
      start, nothing locked behind scenes.
    - Content: title, one-sentence rule, a pattern line, 2–4 German examples with Vietnamese glosses, one common
      mistake (wrong → right), related cards, and an optional line comparing with Vietnamese. Fits one phone
      screen without scrolling.
    - Text follows the app language (vi/en); examples are always German. Tapping an example plays it with the
      existing TTS.
    - Where a sentence has two correct orders (a subordinate clause before or after the main clause), the card
      shows both side by side.
    - Entry points: the Skills row, a "Xem ngữ pháp" / "See grammar" link in feedback after a wrong answer (also
      in rule-only mode), and Satz Rows hints. Bottom sheet on phone, modal on desktop.
    - Each mistake group names its grammar point key in `mistake_labels.yaml`; a test fails when a group has no
      card.
    - Card examples are checker tests, and a bank-wide test makes sure no example is a puzzle's exact solution.
    - Served by one read-only `GET /api/grammar` (all cards, both languages), fetched once per session.
    - Misaki gets each card's summary and an open-card action.
    - Opened cards are kept only in the browser's localStorage, to show a "new" dot on unopened cards; nothing
      goes to the server, the dashboard or Misaki.
    - Claude drafts the cards; the teacher and the learner who asked review them in a "Grammar cards" tab of
      the review sheet.
  - **Order** (decided 2026-12-01, revised the same day): finish A, speed up the test suite, B, C, grammar cards
    (G), plain vocabulary, D, E, F, new puzzle types (K), H, I, J, negation (L). The teacher review (E1) blocks no phase: a teacher may take a while
    to find, so work continues, and the teacher reviews whatever exists when they are available (the review
    sheet is regenerated first); anything added later gets a second pass.
  - **Who:**
    - Codex sol / high: checker, lexicon schema, generator, checker tests.
    - Codex luna / low: kaikki.org extraction.
    - Claude sonnet / high: content and scenes.
    - frontend-designer: labels, the scene list in `main.js` (F11), mocks.
    - Director: review and docs.
- **D11:** provider timeout 20 s, frontend tutor timeout 25 s. After a week of traffic, set it to about 1.5× the
  p95 latency from the tutor log lines.

### Originally excluded tournament scope

`tournament.md` is a design that has not been built (no `tournament.py` or tests). The original triage
excluded its decisions until feature planning. They are now included as T1–T5 in the consolidated inventory;
its teacher-key/projector and 5 s grace limits remain explicit proposal assumptions.

## Suggested order (historical)

The original cleanup and decision rounds are complete. Do not restart F1–F13 or D1–D11 from their old
question tables. Use [open-questions.md](open-questions.md) for the remaining reviews, unfinished field
cleanup, debug-policy mismatch, measurements and tournament planning.
