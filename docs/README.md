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
| [design-brief.md](design-brief.md) | Visual design brief v2 ("Keycap"): tokens, keycap component, layout, motion rules; points to the redesign spec. |
| [satz-redesign-spec.md](satz-redesign-spec.md) | The director's spec for the "Bauhaus blocks" redesign (in progress). |

Outside `docs/`:

| File | Purpose |
| --- | --- |
| [../README.md](../README.md) | Project overview, quick start, repository layout. |
| [../backend/README.md](../backend/README.md) | Backend install, bank generation, tests, running, tutor note, template writing guide. |
| [../backend/MIGRATION_REPORT.md](../backend/MIGRATION_REPORT.md) | What step 5 removed (endpoints, files, tests) and how it was verified. |
| [../backend/GREP_REPORT.md](../backend/GREP_REPORT.md) | The leftover old names in the code and why each remains. |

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
- Counts are from the repository state at the time of writing: 2,458 playable puzzles plus 512 debug-only
  forms in the bank, 26 grammar points, 24 templates, 19 Satz Rows scenes, a lexicon of 650 nouns and 276 verbs.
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
| **Lexicon** | The nouns, verbs and word classes the checker knows (`backend/content/lexicon/`): 650 nouns, 276 verbs, 173 adjectives, 28 prepositions, 98 adverbs, 23 number words, with Vietnamese and English glosses. |
| **Topic** | One of four keys with a colour: `variables` = Mạo từ (Matcha), `conditions` = Cách & giới từ (Mustard), `loops` = Động từ (Coral), `functions` = Trật tự câu (Ice). The puzzle topic is the majority colour in the locked line. |
| **Type** (puzzle type) | `fill_blank` (Điền chỗ trống, fill the gap), `predict_output` (Chọn câu đúng, pick the right sentence), `parsons` (Sắp xếp câu, put the words in order), `find_bug` (Sửa lỗi, fix the mistake). |
| **Chunk** | One tile of a word-order puzzle; it can be several words (*mit dem Bus*). |
| **Tier** | Puzzle difficulty 1 to 3 = number of rows cleared at once (3 means 3 or more). A Boss clear (4+) asks two tier 3 puzzles. Not the same as level. |
| **Level (player level)** | Two choices in the game: **Dễ** (`beginner`: 3 options, first hint free) and **Chuẩn** (`intermediate`: 4 options). The API still accepts `advanced` (shown as Chuẩn; ranked boards merge it into Chuẩn). Decides how many options are shown and which puzzle types are favoured. |
| **Scene** | One authored Satz Rows challenge, `d1` to `d19`, defined in a YAML file. The code and API still call it a "level". |
| **Custom set** | Puzzles and one Satz Rows scene made from one to five German sentences, pasted by the learner ("Tạo câu đố từ câu") or written by Misaki (`POST /api/misaki/puzzle`). Puzzle ids are `c-<set>-<n>`, the scene is `c-<set>`; sets live 30 days in `custom.sqlite`. A classroom room can be opened for one. |
| **Grammar point** | One of 14 authored skills (`genus`, `perfekt`, `weil_dass`, ...) from `backend/content/grammar_points.yaml`. Every template block and bank row has a `grammar` key; the skill map's "Điểm ngữ pháp" section practises one point with the `grammar` filter of `POST /api/puzzle/next`. |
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
| **Error group** | The category of a failure, in priority order: `empty`, `missing_comma`, `clause_needs_verb`, `split_particle_in_sub`, `sub_verb_position`, `missing_element`, `verb_position`, `wrong_auxiliary`, `participle_position`, `participle_form`, `extra_word`, `wrong_preposition`, `wrong_conjunction`, `comparison_word`, `wrong_case`, `pronoun_case`, `relative_pronoun`, `pronoun_order`, `wrong_article`, `adjective_ending`, `genitive_ending`, `comparative_form`, `wrong_conjugation`, `wrong_meaning`; puzzles add `wrong_line` and `wrong_fix`. |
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
