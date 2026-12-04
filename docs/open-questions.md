# Open questions and follow-ups

Consolidated on **2026-12-04** from all 22 Markdown documents in `docs/`, plus the local finals deck's
slide text and speaker notes. Reconciled against targeted source reads and the committed bank/content on
2026-12-04. Duplicate mentions are tracked once. Production settings, provider terms, teacher review and
full live AI/audio/visual acceptance were not independently checked; no application test suite was rerun.

**Open** means the documents still ask for a decision, review or external information. **Follow-up** means
the documents record remaining work, evidence or a proposed improvement. **Verify** means the documents disagree or
do not establish completion. Source links identify the evidence; suggested next steps below are not new decisions.

The original F1–F13, E1–E6 and D1–D11 identifiers and decisions remain in
[open-questions-triage.md](open-questions-triage.md). Its old tables are historical, not the current backlog.

## Reviews, external information and follow-ups

| ID | Status | Question or remaining work | Source and recorded position |
| --- | --- | --- | --- |
| Q1 | Open | Who will review and sign off on the German content, and when? Confirm alignment with the learners' syllabus. | [Validator §9](validator-and-safety.md#9-open-questions), [bank §9](puzzle-bank.md#9-open-questions), [Rows §10](syntax-rows.md#10-open-questions), [plan §8](deutsch-plan.md#8-open-questions), triage E1. Review covers the lexicon, 24 templates, scenes d1–d19, cards, hints and notes. The sheet was refreshed on 2026-12-02; review does not block implementation. |
| Q2 | Open | Complete a systematic live AI review and listen to real speech output. Is the output accurate, understandable and appropriate for learners? | [Tutor §10](ai-tutor.md#10-open-questions), [validator §9](validator-and-safety.md#9-open-questions), triage E2 and D4. Owner spot-checks of replies on 2026-12-01 looked good; systematic review and speech checks remain. Reconsider an app word filter after that review if needed. |
| Q3 | Open | What does the model provider retain? | [Validator: What is not protected](validator-and-safety.md#what-is-not-protected), triage E4. Provider-side retention is not established by the repository; disabling n8n execution storage does not answer it. |
| Q4 | Open | What is the German version's deadline? | [Plan §8](deutsch-plan.md#8-open-questions), triage E5. No date is recorded. Tournament timing also depends on the finals/demo schedule (T4). |
| Q5 | Follow-up | Measure tutor latency after a week of traffic and calibrate timeouts. | [Frontend §15](frontend.md#15-open-questions), triage D11. Decision: provider 20 s, frontend 25 s; later use about 1.5 times observed p95. No measurement or recalibration is recorded. |
| Q6 | Follow-up | Review the remaining Goethe vocabulary entries and sentence-level coverage. | [Coverage: Vocabulary review](checker-coverage.md#vocabulary-review). Includes `ein paar`, `recht haben`, greetings, abbreviations and extraction artifacts such as `FahrRad`. Recognition totals are not proof of coverage for inflected sentences or thematic sections. |
| Q7 | Follow-up | Preserve the additional clause shapes supported by the tile checker when generating custom-set exercise goals. | [Coverage: Vocabulary review](checker-coverage.md#vocabulary-review). The documented generator supports a main clause with an optional trailing `weil`, `dass`, `wenn` or `ob` clause; broader preservation remains. |
| Q8 | Follow-up | Should successful uses of a skill reduce the amount of help again? | [Taxonomy: Findings, item 4](error-taxonomy-gaps.md#findings-from-the-three-downloaded-papers). Proposed longer-term improvement; the current habit rule counts repeated groups among the last 40 mistakes. No policy for reducing help is chosen. |
| Q9 | Follow-up | Close the research evidence gaps if using them to guide further feedback changes. | [Taxonomy: Reading limits](error-taxonomy-gaps.md#reading-limits), [coverage table](error-taxonomy-gaps.md#coverage-table), [sources](error-taxonomy-gaps.md#sources). The SFU thesis is unreviewed, Falko was not read directly, the Vietnamese A1/A2 connector study was not found in full, and the adjective-error study was abstract-only. These are evidence limits, not release blockers. |
| Q10 | Follow-up | Implement the agreed removal of unused legacy response fields. | [Bank §9](puzzle-bank.md#9-open-questions), [Rows §10](syntax-rows.md#10-open-questions), [API contract](api-contract.md#post-apipuzzlenext), triage D8. Verified: `bank.py` still emits `expected_output`/`actual_output`; `rows.py` also retains `twist_output`, `predictions`, `indent_cols` and related fields. Removal is agreed but unfinished. Keep `code`, `solution_code`, topic keys and type keys. |
| Q11 | Open | Align the recorded tier-1 debug policy with current selection. | [Bank §4.3](puzzle-bank.md#43-debug), triage D7. Source verification shows debug selection samples a template across tiers; the committed debug-only forms include tiers 1, 2 and 3. Choose whether to enforce the recorded tier-1 preference or revise it. This documentation update preserves existing gameplay. |

## Tournament decisions

The tournament is explicitly a **proposal, not built**. Its recommendations have not become decisions.
These questions are included here even though the older triage excluded them as “not open yet”.

| ID | Status | Question | Source and recorded recommendation |
| --- | --- | --- | --- |
| T1 | Open | Sum raw scores or award rank-based points each round? | [Tournament §12, item 1](tournament.md#12-open-decisions). Recommendation: raw scores in v1, points as a later teacher toggle. |
| T2 | Open | Include teams of 2–4 with average team scores? | [Tournament §12, item 2](tournament.md#12-open-decisions). Recommendation: v2; requires team assignment UI. |
| T3 | Open | Include a 1v1 final in v1? | [Tournament §12, item 3](tournament.md#12-open-decisions), [§9](tournament.md#9-the-final-optional). Recommendation: rounds first; a final requires PvP spectating. |
| T4 | Open | Build before the finals/demo or present it as the next step? | [Tournament §12, item 4](tournament.md#12-open-decisions). Depends on the deadline and time to validate scoring changes. |
| T5 | Follow-up | Revisit run-scoped puzzle aliases when building the tournament. | [Validator: What is not protected](validator-and-safety.md#what-is-not-protected), triage D2. Proposed aliases hide bank IDs and refuse reveal until the first answer is recorded. Current solo answer/hint lookup remains an accepted fair-play limitation. |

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
  are implemented. [The handoff](frontend-k-hij.md) and [backend acceptance notes](validator-and-safety.md#k-hj-backend-acceptance)
  now distinguish their historical slice from current status. Teacher and live acceptance checks remain Q1/Q2/V3.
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
  sustained CPU above 70% in a lesson, or a second instance for uptime. The tournament proposal also explicitly
  accepts placement points during its 5 s grace and teacher-key access on the projector
  ([§10](tournament.md#10-limits-of-the-trust-model)). No new decision is requested for these here.
- **Deferred scope:** B1 work (passive, future with `werden`, causative `lassen`), full conditional clauses,
  Plusquamperfekt, `lass uns`/`wir` imperatives, dialogue scenes, Sort/Match/Odd-one-out types and other excluded
  grammar are future ideas, not committed open tasks. See [coverage release check](checker-coverage.md#release-check),
  [validator scope](validator-and-safety.md#1-the-checker) and triage D10.
- **Historical finals deck:** `Syntax-Stack-finals.pptx.pptx` describes the Python game. Slide 14 and its notes
  propose a student pilot to measure learning and later Python levels/languages/topics; slide 16's questions
  already have prepared answers. No decision to carry that roadmap into the German game is recorded. Retain
  those as historical follow-ups, not current Satz Stack commitments.

## Coverage

Reviewed every explicit “Open questions” and “Open decisions” section, plus trust limits, architecture limits,
coverage/research gaps, handoffs, redesign acceptance and historical decision notes. The remaining Markdown
documents (`api-contract.md`, `misaki-chat.md`, `pvp.md` and `state-machines.md`) supplied contracts or existing
behavior, with no additional explicit unresolved question found. Obsidian workspace settings are editor metadata.
