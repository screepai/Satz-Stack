# Open questions and follow-ups

Consolidated from all active Markdown documents in `docs/` (updated **2026-12-06** after doc consolidation). Duplicate mentions are tracked once. Production settings, provider terms, teacher review and full live AI/audio/visual acceptance are not independently checked by this checkout.

**Open** means the documents still ask for a decision, review or external information. **Follow-up** means
the documents record remaining work, evidence or a proposed improvement. **Verify** means the documents disagree or
do not establish completion. Source links identify the evidence; suggested next steps below are not new decisions.

## Reviews, external information and follow-ups

| ID | Status | Question or remaining work | Source and recorded position |
| --- | --- | --- | --- |
| Q1 | Open | Who will review and sign off on the German content, and when? Confirm alignment with the learners' syllabus. | [Validator §10](validator-and-safety.md#10-open-questions), [bank §9](puzzle-bank.md#9-open-questions), [Rows §10](syntax-rows.md#10-open-questions). Review covers the lexicon, 24 templates, scenes d1–d19, 26 cards, hints and notes; does not block implementation. |
| Q2 | Open | Complete a systematic live AI review and listen to real speech output. Is the output accurate, understandable and appropriate for learners? | [MISAKI §12](misaki.md#12-open-follow-ups), [validator §10](validator-and-safety.md#10-open-questions). `backend/scripts/eval_misaki.py --mode live` supports repeatable live reply checks; systematic human listening review of German/VI/EN/JA TTS remains open. |
| Q3 | Open | What does the model provider retain? | [Validator: What is not protected](validator-and-safety.md#what-is-not-protected). Provider-side retention is external to the repository. |
| Q4 | Open | What is the German version's deadline? | No date is recorded. The tournament no longer depends on it (T4 decided). |
| Q5 | Follow-up | Measure tutor latency after a week of traffic and calibrate timeouts. | [Frontend §15](frontend.md#15-open-questions). Current timeouts: `20 s` standard / `28 s` multi-step agent, `30 s` frontend (`TUTOR_TIMEOUT_MS`); later calibrate to ~1.5× observed p95. |
| Q6 | Follow-up | Review the remaining Goethe vocabulary entries and sentence-level coverage. | [Validator §9](validator-and-safety.md#vocabulary-review-and-release-check). Includes `ein paar`, `recht haben`, greetings, abbreviations and extraction artifacts such as `FahrRad`. |
| Q7 | Follow-up | Preserve the additional clause shapes supported by the tile checker when generating custom-set exercise goals. | [Validator §9](validator-and-safety.md#vocabulary-review-and-release-check). Generator currently preserves a main clause + optional trailing `weil`/`dass`/`wenn`/`ob` clause. |
| Q8 | Follow-up | Should successful uses of a skill reduce the amount of help again? | [Taxonomy: Findings, item 4](error-taxonomy-gaps.md#findings-from-the-three-downloaded-papers). Level 2 transfer tracks mastery/regression in Misaki chat; main game habit rule still counts repeated groups among the last 40 mistakes. |
| Q9 | Follow-up | Close the research evidence gaps if using them to guide further feedback changes. | [Taxonomy: Reading limits](error-taxonomy-gaps.md#reading-limits), [coverage table](error-taxonomy-gaps.md#coverage-table), [sources](error-taxonomy-gaps.md#sources). Evidence limits, not release blockers. |
| Q10 | Follow-up | Implement the agreed removal of unused legacy response fields. | [Bank §9](puzzle-bank.md#9-open-questions), [Rows §10](syntax-rows.md#10-open-questions), [API contract](api-contract.md#post-apipuzzlenext). `bank.py` still emits `expected_output`/`actual_output`; `rows.py` retains `twist_output`, `predictions`, `indent_cols`. Keep `code`, `solution_code`, topic keys and type keys. |
| Q11 | Open | Align the recorded tier-1 debug policy with current selection. | [Bank §4.3](puzzle-bank.md#43-debug). Debug selection currently samples a template across tiers 1–3; decide whether to enforce tier-1 preference or revise policy. |

## Tournament decisions

The tournament spec was approved in a design review on **2026-12-07**; it is not built yet. The full
decision list is in [Tournament §13](tournament.md#13-decisions).

| ID | Status | Question | Source and decision |
| --- | --- | --- | --- |
| T1 | Decided | Sum raw scores or award rank-based points each round? | [Tournament §6](tournament.md#6-scoring). Rank points per round (10/8/6/5/4/3/2/1, then 1 for any verified run); shared places on ties. |
| T2 | Decided | Include teams of 2–4 with average team scores? | [Tournament §16](tournament.md#16-v2-approved-7-dec-2026). v2: random balanced teams marked by shape, average of members' round points. |
| T3 | Decided | Include a 1v1 final in v1? | [Tournament §16](tournament.md#16-v2-approved-7-dec-2026). Not in v1; v2 adds a top-two PvP final with a projector spectator view. |
| T4 | Decided | Build before the finals/demo or present it as the next step? | [Tournament §1](tournament.md#1-goal). Build now; there is no deadline (the BTEC finals are over). |
| T5 | Follow-up | Revisit run-scoped puzzle aliases when building the tournament. | Approved for v2 ([Tournament §16](tournament.md#16-v2-approved-7-dec-2026)): aliases for every scored run kind. [Tournament §7](tournament.md#7-fair-play), [Validator: What is not protected](validator-and-safety.md#what-is-not-protected), triage D2. v1 ships a live-round block: reveal and open hints refuse ids served in a live room round. Run-scoped aliases stay a follow-up; solo lookup outside live rounds remains an accepted limitation. |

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
- **D6–D11:** seen-ID persistence, field cleanup scope, twist removal, grammar phases and timeout policy were decided.
  Remaining timeout/field work is Q5/Q10. D7's tier-1 wording conflicts with current selection and is Q11.
- **Name/domain:** Satz Stack at `satz.screepai.moe`; the plan now records it as resolved. The historical Misaki report,
  n8n's use of the product name and backtick rendering were already closed in triage; the source sections now say so.
- **Trust limits:** outside answer lookup, client-chosen device IDs, browser progress without sync, one worker
  for live matches, Redis outage fallback, and possible odd AI output remain documented limitations. The
  [scaling trigger](architecture.md#10-known-limits-of-this-architecture) is more than about three classrooms,
  sustained CPU above 70% in a lesson, or a second instance for uptime. The tournament spec also explicitly
  accepts placement points during its 5 s grace, teacher-key access on the projector, and fair-play signals
  that only flag and never prove ([§11](tournament.md#11-limits-of-the-trust-model)). No new decision is requested for these here.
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
