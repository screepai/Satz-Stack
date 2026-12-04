# Documentation index

Technical documentation for Satz Stack, the German-learning game for Vietnamese A1 to A2 learners,
written for the team that maintains it and for judges who want to read the technical side. Start with
[architecture.md](architecture.md).

The game was a Python-learning game (Syntax Stack) until step 5 of [deutsch-plan.md](deutsch-plan.md). The
documents below describe the German game. Two file names were kept from the Python version so that old links
keep working: `syntax-rows.md` (Satz Rows) and `validator-and-safety.md` (the checker and the safety rules).

## Documents

| Document | Purpose |
| --- | --- |
| [open-questions.md](open-questions.md) | Consolidated open questions, follow-ups and completion checks, with source links; separates resolved decisions and historical scope. |
| [open-questions-triage.md](open-questions-triage.md) | Original F/E/D triage and decision history; the current inventory is in `open-questions.md`. |
| [deutsch-plan.md](deutsch-plan.md) | The plan for the German version, its status, and the history of steps 1 to 5. |
| [deutsch-misaki-report.md](deutsch-misaki-report.md) | Step 4 handoff report: the German Misaki and the `sentence_voice` tickets (history). |
| [architecture.md](architecture.md) | Components, who owns which state, request flows (Mermaid diagrams), trust boundaries, the "checker decides, AI explains" principle, directory map. |
| [state-machines.md](state-machines.md) | Lifecycle owners, transitions, and guardrails across gameplay, live sessions, persistence, and release. |
| [validator-and-safety.md](validator-and-safety.md) | The deterministic German grammar checker, error groups and priority, reveal versus rule-only messages, Misaki's safety rules, quotas, threat model, test coverage. |
| [puzzle-bank.md](puzzle-bank.md) | Wort Rescue content: the 24 German templates, the 26 grammar points, the offline generator, SQLite schema, selection rules (including the `grammar` filter), how to add content. |
| [syntax-rows.md](syntax-rows.md) | Satz Rows: scene YAML schema, board assembly, per-sentence checking, sentence breakdown, practice, hints, stars and score, how to add a scene. |
| [ai-tutor.md](ai-tutor.md) | Optional n8n and Gemini tutor: request formats per task (including Misaki's puzzle sets), runtime limits, fallbacks, privacy and setup. |
| [misaki-chat.md](misaki-chat.md) | Misaki's Live2D chat, game actions (including custom puzzle sets and the article drill), checked reviews, German sentence voice, VI / EN / JA voice playback. |
| [frontend.md](frontend.md) | Module map, screens, game state machines, rendering, drag system, puzzle panel, design system, motion, accessibility, local storage and what sync codes carry, mock mode and demo hooks. |
| [operations.md](operations.md) | Setup, running, environment variables (including the listening voice and sync), regenerating the bank, tests, deployment beside the live Syntax Stack, troubleshooting. |
| [api-contract.md](api-contract.md) | HTTP endpoints, request and response formats (grammar points, drill, listening audio, custom sets, Misaki's puzzle sets, sync codes, classroom CSV exports), the removed endpoints, and links to feature-specific contracts. |
| [pvp.md](pvp.md) | Real-time 1v1 ("Đối kháng"): rules, protocol, Misaki as opponent and training coach, rating. |
| [ranked-and-race.md](ranked-and-race.md) | Ranked runs, races, leaderboards and the server replay that verifies scores. |
| [tournament.md](tournament.md) | Proposal (not built): classroom tournament with timed, server-verified rounds on a shared seed, projector results, optional 1v1 final. |
| [design-brief.md](design-brief.md) | Historical Keycap design brief, superseded visually by the Bauhaus spec. |
| [satz-redesign-spec.md](satz-redesign-spec.md) | Bauhaus design spec; styling, gender marks and social assets are implemented; visual acceptance remains to confirm. |

Outside `docs/`:

| File | Purpose |
| --- | --- |
| [../README.md](../README.md) | Project overview, quick start, repository layout. |
| [../backend/README.md](../backend/README.md) | Backend install, bank generation, tests, running, tutor note, template writing guide. |

## Suggested reading order

- **New maintainer:** `README.md` (root), [architecture.md](architecture.md), then the document for the
  area you are changing, then [operations.md](operations.md).
- **Judge, technical side:** [architecture.md](architecture.md) (principle and trust boundaries),
  [validator-and-safety.md](validator-and-safety.md), [ai-tutor.md](ai-tutor.md) (sections 5 to 8),
  [puzzle-bank.md](puzzle-bank.md) (verification pipeline).
- **Adding content:** [puzzle-bank.md](puzzle-bank.md) section 7 or [syntax-rows.md](syntax-rows.md) section 8;
  the lexicon is in `backend/content/lexicon/`.

## Conventions used in these documents

- Paths are relative to the repository root, for example `backend/app/checker.py`.
- In-game strings are Vietnamese and are quoted as they appear in the product. German is quoted as German.
- A claim in these documents was checked in the code (or the tests) when they were written. Where the
  code, the contract or the specs disagree, or something looks unfinished, it is listed under an
  "Open questions" heading at the end of the relevant document instead of being guessed.
  [open-questions.md](open-questions.md) consolidates the current status; the original triage preserves decisions.
- `backend/MIGRATION_REPORT.md` and `backend/GREP_REPORT.md` are historical references in older text;
  neither file is present in this checkout.
- Counts checked on 2026-12-04: 2,494 playable puzzles plus 512 debug-only forms in the committed bank,
  26 grammar points and cards, 24 authored templates (28 stored families including Listen), 19 Satz Rows scenes,
  and a lexicon of 655 nouns and 276 verbs. Current bank detail is in [puzzle-bank.md](puzzle-bank.md).
  The full test count was not refreshed (see [validator-and-safety.md](validator-and-safety.md#8-how-the-tests-cover-it)).
- The environment variables still start with `SYNTAX_STACK_`, and so do the browser storage keys
  (`syntaxstack.*`). They were kept on purpose so deploy files and saved progress keep working.
- Some identifiers keep Python-era names (`variables`, `conditions`, `loops`, `functions` for the four topics;
  `fill_blank`, `predict_output`, `parsons`, `find_bug` for the puzzle types; `bugLines`, `debugger`,
  `last_commit` in the game engine). The tables below say what they mean now.

## Glossary

| Term | Meaning |
| --- | --- |
| **Satz Stack** | The game (German fork of Syntax Stack). The repository folder is still `sextax-deutsch`. |
| **Wort Rescue** | Mode 1: 8x8 block puzzle. A full row or column is locked until a German puzzle is solved. |
| **Satz Rows** | Mode 2: each board row is one German sentence; the verb is given and the learner adds the rest. |
| **Misaki** | The AI tutor and chat character. She explains and suggests; the checker decides. |
| **Checker** | `backend/app/checker.py`: the deterministic German grammar checker. The only judge of German. |
| **Lexicon** | The nouns, verbs and word classes the checker knows (`backend/content/lexicon/`): 655 nouns, 276 verbs, 173 adjectives, 28 prepositions, 115 adverbs, 27 number words, with Vietnamese and English glosses. |
| **Topic** | One of four keys with a colour: `variables` = Mạo từ (blue), `conditions` = Cách & giới từ (yellow), `loops` = Động từ (red), `functions` = Trật tự câu (ink). The puzzle topic is the majority colour in the locked line. |
| **Type** (puzzle type) | `fill_blank` (Điền chỗ trống, fill the gap), `predict_output` (Chọn câu đúng, pick the right sentence), `parsons` (Sắp xếp câu, put the words in order), `find_bug` (Sửa lỗi, fix the mistake), plus `transform` (change a sentence), `reply` (build a reply) and derived `listen` (listen and build). |
| **Chunk** | One tile of a word-order puzzle; it can be several words (*mit dem Bus*). |
| **Tier** | Puzzle difficulty 1 to 3 = number of rows cleared at once (3 means 3 or more). A Boss clear (4+) asks two tier 3 puzzles. Not the same as level. |
| **Level (player level)** | Two choices in the game: **Dễ** (`easy`: 3 options, first hint free) and **Chuẩn** (`standard`: 4 options). Decides how many options are shown and which puzzle types are favoured. |
| **Scene** | One authored Satz Rows challenge, `d1` to `d19`, defined in a YAML file. The code and API still call it a "level". |
| **Custom set** | Puzzles and one Satz Rows scene made from one to five German sentences, pasted by the learner ("Tạo câu đố từ câu") or written by Misaki (`POST /api/misaki/puzzle`). Puzzle ids are `c-<set>-<n>`, the scene is `c-<set>`; sets live 30 days in `custom.sqlite`. A classroom room can be opened for one. |
| **Grammar point** | One of 26 authored skills (`genus`, `perfekt`, `weil_dass`, ...) from `backend/content/grammar_points.yaml`. Every template block and bank row has a `grammar` key; the skill map's "Điểm ngữ pháp" section practises one point with the `grammar` filter of `POST /api/puzzle/next`. |
| **Ôn tập** | Spaced review of mistakes in the browser: a wrong bank puzzle comes back after 1, 3, 7 and 14 days (at most 10 a day), then is retired. |
| **Drill (der/die/das)** | A 60-second practice-only round on noun gender (`GET /api/drill/articles`). |
| **Sync code** | A bearer code (`ABCD-EFGH-JKMN`) that lets a learner carry browser progress to another device without an account. The server keeps only a hash and an opaque object for 180 days of inactivity. |
| **Template** | A hand-written YAML puzzle family with parameters. There are 24 (4 topics x 6 types). |
| **Variant** | One concrete puzzle generated from a template by filling in parameters. Stored in SQLite with an id like `artikel_fill__004`. |
| **Block** | One entry in a template's `blocks` list: a sentence skeleton with `params`, a checker goal, distractors and a `count`. |
| **Goal** | The checker's description of the sentence a puzzle or row asks for: subject, verb, objects, prepositional phrases, adverbs. |
| **Distractor** | A deliberately wrong option. Every distractor is verified to fail the checker. |
| **Ambiguous variant** | A variant in which a distractor also passes the checker. The generator drops it. |
| **Debug-only form** | A `find_bug` variant derived from a `fill_blank` puzzle (`debug_only = 1`), used only for the "Sửa lỗi" puzzle. |
| **Lock** | State of a full row or column that must be cleared by solving a puzzle. |
| **Error row** (hàng lỗi) | A locked line after the first wrong answer: dark, stays on the grid, shown as ✕ tiles. Engine name: bug line. |
| **Sửa lỗi** | The puzzle shown when the player taps an error row: another variant of the failed template; one answer in Rescue, three in practice. Fixing it gives +150 and returns to play. Protocol name: debug. |
| **Cơ hội cuối** (Last Chance) | One-time puzzle offered when no piece fits; correct clears the 3 fullest rows. Protocol name: `last_commit`. |
| **Soi lỗi** | An item that makes hint 2 free for the next puzzle. Engine name: `debugger`. |
| **ỔN / NGUY / SẬP** | The three status lights in the header in Wort Rescue: stable, warning, crash. In Satz Rows the lights read KIỂM / SAI / ĐÚNG (checking, wrong, right). |
| **Rescue / Luyện tập** | The two Wort Rescue play modes. Rescue: one answer per puzzle, two mistakes lose. Practice: three answers per puzzle, no losing. |
| **Chốt** / **Kiểm tra** | "Lock in the answer" (the confirm key in Rescue) and "check" (submit in practice, and the check key in Satz Rows). |
| **Nghe** | "Listen": the button that plays a correct German sentence with a German voice. In practice, a switch that lets you hear a word-order sentence first (server voice, browser voice as a fallback). |
| **Streak** | Consecutive correct answers without a penalised hint; multiplies points. |
| **Keycap** | The UI building block: every block, tile and button is drawn as a keyboard key (skirt, cap, legend). |
| **Legend** | The text or glyph printed on a keycap (`der`, `mit`, `V`, `SVO`, ✕). |
| **1u / 2u / 3u** | Width of a Satz Rows tile in grid columns, by word length. Field `w` in the scene YAML. |
| **Socket** | An empty board cell, drawn as an empty key well. |
| **Pinned verb** | The verb tile of a Satz Rows row: it starts on its row and cannot leave it. |
| **Error group** | The checker's diagnostic category, ordered by `PRIORITY` in `backend/app/checker.py`; puzzle checking also uses `wrong_line`, `wrong_fix` and `unchanged_transform`. See [the diagnostic table](validator-and-safety.md#2-error-groups-and-priority) for the groups and feedback rules. |
| **Reveal** | Request flag on the answer endpoint; `true` on the final attempt so the server returns the solution and explanation of a wrong answer and names the right form in the message. |
| **Rule-only message** | A checker message that names the rule and the tile to look at but not the right word. Used in Satz Rows and before a reveal. |
| **Sentence breakdown** (trace) | Per-phrase record of a Satz Rows check: row, phrase text, role, case, gender and number. |
| **Practice board** | A board with one authored mistake (`GET .../practice`) used by the practice screen. |
| **Tutor** | The optional AI layer (`backend/app/tutor.py`) that phrases feedback. It never decides correctness. |
| **canned vs ai** | The `source` field of tutor responses. `canned`: authored text. `ai`: text from the provider. The UI labels `ai` text "MISAKI · GIA SƯ AI". |
| **Task** | The `task` name sent to the provider: `explain`, `rematch`, `coach`, `debrief`, `misaki_chat`, `misaki_puzzle`, `misaki_voice_translation`, `misaki_voice`. |
| **Rematch** | A different verified variant of the same template and tier, with a short tutor sentence, offered after a mistake. |
| **Sentence voice** | The signed `sentence_voice` ticket the server issues for a correct German sentence; played through `POST /api/misaki/voice`. |
| **Bank** | The SQLite file of generated puzzles, `backend/data/puzzles_de.sqlite`. |
| **Mock mode** | `?mock=1`: the browser uses built-in fake API data for UI work. |
| **Hint levels** | Three levels: concept, direction, specific. Each costs points (Wort Rescue) or caps stars (Satz Rows). |
