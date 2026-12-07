# Open questions and follow-ups

Consolidated from all active Markdown documents in `docs/` (updated **2026-12-08**). Duplicate mentions are tracked once. Production settings, provider terms, teacher review and full live AI/audio/visual acceptance are not independently checked by this checkout.

**Open** means the documents still ask for a decision, review or external information. **Follow-up** means
the documents record remaining work, evidence or a proposed improvement. **Verify** means the documents disagree or
do not establish completion. Source links identify the evidence; suggested next steps below are not new decisions.

## Reviews, external information and follow-ups

| ID | Status | Question or remaining work | Source and recorded position |
| --- | --- | --- | --- |
| Q1 | Open | Who will review and sign off on the German content, and when? Confirm alignment with the learners' syllabus. | [Validator §10](validator-and-safety.md#10-open-questions), [bank §9](puzzle-bank.md#9-open-questions), [Rows §11](syntax-rows.md#11-open-questions). Review covers the lexicon, 24 templates, scenes d1–d19, 26 cards, hints and notes; does not block implementation. |
| Q2 | Open | Complete a systematic live AI review and listen to real speech output. Is the output accurate, understandable and appropriate for learners? | [MISAKI §12](misaki.md#12-open-follow-ups), [validator §10](validator-and-safety.md#10-open-questions). `backend/scripts/eval_misaki.py --mode live` supports repeatable live reply checks; systematic human listening review of German/VI/EN/JA TTS remains open. |
| Q3 | Open | What does the model provider retain? | [Validator: What is not protected](validator-and-safety.md#what-is-not-protected). Provider-side retention is external to the repository. |
| Q4 | Open | What is the German version's deadline? | No date is recorded. The tournament no longer depends on it (T4 decided). |
| Q5 | Follow-up | Measure tutor latency after a week of traffic and calibrate timeouts. | [Frontend §15](frontend.md#15-open-questions). Current timeouts: `20 s` standard / `28 s` multi-step agent, `30 s` frontend (`TUTOR_TIMEOUT_MS`); later calibrate to ~1.5× observed p95. |
| Q6 | Follow-up | Review the remaining Goethe vocabulary entries and sentence-level coverage. | [Validator §9](validator-and-safety.md#vocabulary-review-and-release-check). Includes `ein paar`, `recht haben`, greetings, abbreviations and extraction artifacts such as `FahrRad`. |
| Q9 | Follow-up | Close the research evidence gaps if using them to guide further feedback changes. | [Taxonomy: Reading limits](error-taxonomy-gaps.md#reading-limits), [coverage table](error-taxonomy-gaps.md#coverage-table), [sources](error-taxonomy-gaps.md#sources). Evidence limits, not release blockers. |
| Q12 | Follow-up | Wire verified Satz Rows runs into classroom tournament rounds (game picker per round). | [Rows §8](syntax-rows.md#8-verified-satz-rows-runs), [Tournament](tournament.md). Server-verified Satz Rows runs are built and merged; tournament UI currently runs Wort Rescue rounds only. |

## Closed follow-ups (2026-12-08)

- **Q7 (Custom-set clause preservation):** `backend/app/custom_gen.py` now preserves all declarative clause shapes supported by `checker.py` — fronted and trailing subordinate clauses (`weil`, `dass`, `wenn`, `ob`, `obwohl`, `damit`, `als`, `bevor`), indirect W-questions, bare `zu` and `um`/`ohne`/`statt`/`anstatt` ... `zu` infinitive clauses, coordinating/adverb-joined clauses (`und`, `aber`, `oder`, `denn`, `sondern`, `deshalb`, `deswegen`, `darum`, `trotzdem`, `dann`), trailing and embedded relative clauses, reply prefixes (`Ja`/`Nein`/`Doch`), and coordinated noun lists — with full puzzle and Satz Rows generation (`test_custom_puzzles.py::test_additional_clause_shapes_preserved`).
- **Q8 (Habit help decay on success):** `frontend/js/step-feedback.js` (`habitGroups`) now clears habit acceleration back to normal stepped feedback (Hint → Rule → Offer answer) once the group's mapped grammar achieves 3 consecutive verified passes after the latest mistake for that group (`storage.js` timestamps mistakes; `puzzle-modal.js` and `rows-screen.js` pass `getReinforcementState().skills`; covered in `frontend/tools/step-feedback.test.mjs`).
- **Q10 (Legacy Python-era response field cleanup):** Removed unused `expected_output` and `actual_output` from `bank.py` (`public_puzzle`, `check_answer`, `attempt_context`) and `rows.py` (`public_level`, `run_level`), plus `twist_output`, `predictions`, and `indent_cols` from `rows.py`, along with frontend mocks (`mock-api.js`, `mock-rows.js`), API docs, and tests. Retained `code`, `solution_code`, topic keys, type keys, and existing SQLite schema columns.
- **Q11 (Debug-tier selection policy):** Revised the old D7 tier-1 wording to match [Bank §4.3](puzzle-bank.md#43-debug) and `bank.select_puzzle`: `kind="debug"` intentionally samples across tiers 1–3 because several A2 grammar points (`possessiv`, `plural`, `konjunktionen`, `fragen`, `zu_infinitiv`, `verb_praeposition`, `modalverben`, `trennbare_verben`) only exist at tiers 2–3 (`test_rescue_api.py::test_debug_samples_across_tiers`).

## Shipped tournament & security work (closed 2026-12-07)

All classroom tournament tracks (T1–T5) are built, hardened, and merged on `main`:

- **T1 (Scoring):** Rank points per round (10/8/6/5/4/3/2/1, shared ties), side awards, teacher-only fair-play flags and per-round void/undo ([Tournament §3, §5](tournament.md)).
- **T2 (Team mode):** 2–4 shape-marked teams (`random` or `teacher` pick), fractional round averages, min-2 team validation ([Tournament §3](tournament.md#team-mode)).
- **T3 (1v1 final & Misaki exhibition):** Top-2 unrated PvP final with tie-boundary picker, champion vs Misaki exhibition, and live read-only projector spectator WebSocket ([Tournament §4](tournament.md#4-1v1-final-misaki-exhibition--projector-watch)).
- **T5 (Run-scoped puzzle aliases + reload resume):** Per-serve `r_<hmac>` aliases on all scored runs/PvP matches, pre-answer `/explain` guard, live-round block, and `sessionStorage` reload resume preserving open puzzles and opened hints ([Tournament §2, §5](tournament.md), [Ranked & Race §3](ranked-and-race.md#3-run-lifecycle)).

## Completion and documentation checks

These external or acceptance checks still lack completion evidence. Implemented repository work is
listed separately below rather than kept open because an older document called it unfinished.

| ID | Status | Check | Source and missing evidence |
| --- | --- | --- | --- |
| V1 | Verify | Has the Live2D model been copied to the production server? | [Operations §9](operations.md#9-open-questions), triage E3. Files are intentionally outside git; deployment completion is not established by this checkout. |
| V2 | Verify | Is the Cloudflare `/api/*` rate-limit rule configured for shared school IPs, with WebSocket upgrades excluded? | [Operations: Things to know before going live](operations.md#things-to-know-before-going-live), triage D5. Dashboard action; the repo cannot show whether it is set. |
| V3 | Verify | Has the full Bauhaus visual acceptance pass been completed and signed off? | [Frontend §15](frontend.md#15-open-questions), [spec done criteria](satz-redesign-spec.md#done-when), triage E6. Styling, themes, gender marks and checked-in social artwork are implemented. The complete light/dark screenshot tour, overflow/accessibility checks and director sign-off are not established by this pass. |

### Closed documentation checks (2026-12-04)

- **V4, content/frontend handoffs:** verified in source and committed content: 74 Transform and 50 Reply
  puzzles, 26 cards, scenes d1–d19, and at least 25 playable puzzles for each new H–J/L grammar point.
  Frontend panels, listening opt-out, encountered grammar, local tips, imperative punctuation and example audio
  are implemented ([validator-and-safety.md](validator-and-safety.md#11-transform-listen-reply-and-hj-checker-invariants)). Teacher and live acceptance checks remain Q1/Q2/V3.
- **V5, stale bank/Rows questions:** source sections now reflect persisted seen IDs, `count: 4`, actual variant
  counts and historical teach-back removal. Confirmed remaining implementation work is tracked as Q10/Q11.
- **V6, architecture/plan/count summaries:** Redis and checker capability summaries now match source;
  current counts are 2,494 playable plus 512 debug-only forms, 26 grammar points/cards, 24 authored templates,
  19 scenes, 655 nouns and 276 verbs. Original migration phase-1 text is explicitly historical.

## Already settled or intentionally limited

Keep these out of the open-decision count; they explain unresolved-looking lines in the source documents.

- **F1–F13:** the old cleanup list records every item done or closed. In particular, F11 deliberately retains
  the small Rows mock and easy default practice scenes; it is not a request to expand them.
- **D1–D5:** answer leak guard, open solo reveal/hints, chat privacy notice and redaction, provider safety
  settings, and Redis/rate-limit direction were decided. External checks Q2/Q3/V2 and tournament follow-up T5 remain.
- **D6–D11:** seen-ID persistence, field cleanup scope (Q10 closed), twist removal, grammar phases, debug-tier selection (Q11 closed) and timeout policy were decided. Remaining timeout calibration is Q5.
- **Name/domain:** Satz Stack at `satz.screepai.moe`; the plan now records it as resolved. The historical Misaki report,
  n8n's use of the product name and backtick rendering were already closed in triage; the source sections now say so.
- **Trust limits:** outside answer lookup, client-chosen device IDs, browser progress without sync, one worker
  for live matches, Redis outage fallback, and possible odd AI output remain documented limitations. The
  [scaling trigger](architecture.md#10-known-limits-of-this-architecture) is more than about three classrooms,
  sustained CPU above 70% in a lesson, or a second instance for uptime. Tournament play also explicitly
  accepts placement points during its 5 s grace, teacher-key access on the projector, and fair-play signals
  that only flag and never prove ([Tournament §5](tournament.md#5-fair-play--trust-model)). No new decision is requested for these here.
- **Deferred scope:** B1 work (passive, future with `werden`, causative `lassen`), full conditional clauses,
  Plusquamperfekt, `lass uns`/`wir` imperatives, dialogue scenes, Sort/Match/Odd-one-out types and other excluded
  grammar are future ideas, not committed open tasks. See [validator coverage](validator-and-safety.md#9-a1a2-checker-coverage-and-goethe-vocabulary-baseline) and
  [validator scope](validator-and-safety.md#1-the-checker).
- **Historical finals deck:** `Syntax-Stack-finals.pptx.pptx` describes the Python game. Slide 14 and its notes
  propose a student pilot to measure learning and later Python levels/languages/topics; slide 16's questions
  already have prepared answers. No decision to carry that roadmap into the German game is recorded. Retain
  those as historical follow-ups, not current Satz Stack commitments.

## Coverage

Reviewed every explicit “Open questions” and “Open decisions” section, plus trust limits, architecture limits,
coverage/research gaps, handoffs, redesign acceptance and historical decision notes. The remaining Markdown
documents (`api-contract.md`, `pvp.md`, and `state-machines.md`) supplied contracts or existing
behavior, with no additional explicit unresolved question found. Obsidian workspace settings are editor metadata.
