# Architecture

This document describes how Satz Stack is put together: the components, who owns which piece of
state, how a request travels through the system, and where the trust boundaries are. Everything
here was checked against the code in `backend/app/` and `frontend/js/`.

Related documents: [validator-and-safety.md](validator-and-safety.md), [puzzle-bank.md](puzzle-bank.md),
[syntax-rows.md](syntax-rows.md), [misaki.md](misaki.md), [frontend.md](frontend.md),
[operations.md](operations.md), [api-contract.md](api-contract.md).

## 1. What the system is

Satz Stack is a browser game that teaches German to Vietnamese learners at A1 to A2. The interface and
explanations are Vietnamese (English with the VI | EN switch); the learning content is German. It has two
modes that share one grammar checker:

- **Wort Rescue**: an 8x8 block-puzzle. A full row or column is *locked* and the player must solve a short
  German puzzle (fill the gap, pick the right sentence, put the words in order, fix the mistake) to clear
  it. One wrong answer leaves an *error row* of ✕ tiles; a second one ends the run.
- **Satz Rows**: the board is a scene of three German sentences. Each row is one sentence; the verb is given
  and the learner adds the preposition, article and noun. Rows only disappear when the checker accepts
  the sentence.

Around them: Misaki (an optional AI tutor and chat character with a German voice), classroom rooms, ranked
runs and races, real-time 1v1 (against a friend or Misaki), a skill map with grammar points, a der/die/das drill,
spaced review of mistakes, listening practice and a leaderboard.

The whole thing is one FastAPI process (`backend/app/main.py`) that serves the JSON API under `/api`, the
1v1 WebSocket and the static frontend (`frontend/`) at `/`. There are no learner accounts. The server keeps
SQLite files for classroom rooms, ranked runs, races, 1v1 ratings, shared custom puzzle sets and sync codes, and
a disk cache of listening audio.

The game was a Python-learning game (Syntax Stack) until step 5 of the German plan
Satz Stack started as a Python-learning fork (Syntax Stack) and was fully migrated to German. All Python content, the Python runner, and the sandbox are gone.

## 2. Components and responsibilities

```mermaid
flowchart LR
  subgraph Browser["Browser (vanilla JS ES modules, no build step)"]
    UI["UI + input<br/>main.js, board.js, rows-*.js,<br/>puzzle-modal.js, rooms.js"]
    MisakiUI["Misaki UI + Live2D Director<br/>misaki-chat.js, misaki-cards.js,<br/>misaki-learning.js, misaki-stage.js,<br/>misaki-performance.js, misaki-voice.js"]
    State["Game state + rules<br/>game.js (Wort Rescue)<br/>rows-game.js (Satz Rows)"]
    LS[("localStorage<br/>prefs, high score, stars,<br/>mistakes, profile, memory")]
    UI --> State
    MisakiUI --> LS
    State --> LS
  end

  subgraph Server["FastAPI process (backend/app)"]
    Main["main.py<br/>routes, request models, CORS,<br/>static mount"]
    Bank["bank.py<br/>select + check puzzles"]
    Rows["rows.py<br/>scenes, assemble board,<br/>run + diagnose"]
    Custom["custom.py + custom_gen.py<br/>puzzles from pasted sentences"]
    Chk["checker.py + lexicon.py<br/>deterministic German grammar checker"]
    Hints["hints.py<br/>canned hints"]
    Copilot["room_copilot.py<br/>classroom briefing +<br/>verified follow-up sets"]
    Agent["misaki.py + misaki_agent.py<br/>bounded 3-step agent (8 local tools),<br/>safety, semantic Live2D, clinic/roleplay"]
    Tutor["tutor.py + tutor_prompts.py<br/>pooled HTTP, 4 text + 4 media slots,<br/>quotas, cache, leak guard, fallback"]
    RAG["misaki_rag.py + misaki_embeddings.py<br/>cached BM25 + optional vectors"]
    Main --> Bank
    Main --> Rows
    Main --> Custom
    Main --> Hints
    Main --> Copilot
    Main --> Agent
    Agent --> Chk
    Agent --> Bank
    Agent --> Rows
    Agent --> Custom
    Agent --> RAG
    Agent --> Tutor
    Copilot --> Tutor
    Copilot --> Custom
    Bank --> Chk
    Rows --> Chk
    Custom --> Chk
  end

  DB[("data/puzzles_de.sqlite<br/>read-only at play time")]
  CDB[("custom.sqlite<br/>30-day sets")]
  Levels[("content/levels/d1..d19.yaml")]
  Lex[("content/lexicon/*.yaml")]
  Lib[("content/misaki_library.json<br/>+ misaki_embeddings.sqlite")]
  Gen["scripts/generate_bank_de.py<br/>(offline)"]
  Tpl[("content/templates_de/*.yaml<br/>content/mistakes_de.yaml")]
  LLM["Direct Gemini 3.8 / 3.5<br/>or n8n webhook (optional)"]

  UI -- "fetch /api/..." --> Main
  MisakiUI -- "fetch /api/misaki/*" --> Main
  Bank --> DB
  Custom --> CDB
  Rows --> Levels
  Chk --> Lex
  RAG --> Lib
  Tpl --> Gen
  Gen --> Chk
  Gen -- "writes" --> DB
  Tutor -- "pooled HTTPS POST" --> LLM
```

| Component | File(s) | Responsibility |
| --- | --- | --- |
| HTTP layer | `backend/app/main.py` | Routes, pydantic request models, error-to-status mapping, CORS, security headers, body limit, static mount. Builds the context that is sent to the tutor. |
| Puzzle bank access | `backend/app/bank.py` | Opens `data/puzzles_de.sqlite` read-only, selects a puzzle (filters, weights), builds the public view, rebuilds the learner's sentence from ids and checks it. |
| Satz Rows engine | `backend/app/rows.py` | Loads `content/levels/d1..d19.yaml` (kind `satz` only), turns a board payload into sentences, checks each row, builds the breakdown, practice boards and tutor context. |
| Custom puzzle sets | `backend/app/custom.py`, `custom_gen.py` | "Make puzzles from a sentence": validates 1 to 5 pasted sentences with the checker, builds four puzzle types per sentence and a Satz Rows scene, keeping only options the checker verifies. Stores the sets in `custom.sqlite` for 30 days, with a rate limit of 10 per client per hour. Puzzle ids `c-<set>-<n>` and scene id `c-<set>` are routed to it by `main.py`; answers still go through `bank.check_answer` and `rows.run_level`. |
| Grammar checker | `backend/app/checker.py`, `backend/app/lexicon.py` | `check_sentence(tokens, goal)`: the only judge of German. No AI, no I/O. See [validator-and-safety.md](validator-and-safety.md). |
| Hints | `backend/app/hints.py` | Authored three-level hints (`source: "canned"`). |
| Tutor runtime | `backend/app/tutor.py`, `tutor_prompts.py` | Optional AI runtime: pooled `httpx.Client`, split concurrency (`4` text + `4` media slots), quotas, Redis/memory cache, answer-leak guard, and canned fallbacks. Routes `misaki_chat`, `coach`, and `room_copilot` to `gemini-3.8-flash`. See [misaki.md](misaki.md#1-shared-ai-runtime-and-model-routing). |
| Misaki agent, RAG, voice & Live2D | `misaki.py`, `misaki_agent.py`, `misaki_animation.py`, `misaki_learning.py`, `misaki_profile.py`, `misaki_rag.py`, `misaki_embeddings.py`, `misaki_voice.py`, `misaki_speech.py` | Crisis check, bounded 3-step direct-Gemini agent with 8 local deterministic tools (`check_german`, `lookup_word`, `pick_bank_puzzle`, `lookup_grammar`, `search_teaching_notes`, `inspect_scenes`, `diagnose_habits`, `validate_puzzle_sentences`), preset/custom roleplay, Sentence Clinic, 1-retry `make_puzzle` self-repair, semantic Live2D stage directions, signed streaming PCM TTS, and audio transcription. See [misaki.md](misaki.md#2-multi-step-agent-architecture). |
| Grammar points, drill | `backend/app/grammar.py`, `grammar_cards.py`, `drill.py`, `content/grammar_points.yaml` | The catalogue of 26 grammar points (`GET /api/grammar-points`), bilingual grammar cards (`GET /api/grammar`), and the practice-only article drill samples (`GET /api/drill/articles`). |
| Listening audio | `backend/app/listen_tts.py` | Signed `/api/listen/{token}.wav` URLs, Piper synthesis with the Thorsten voice (server only), a bounded disk cache and a per-client limit. The browser voice (`speech.js`) is the fallback. |
| Sync codes | `backend/app/sync.py` | Stores an opaque browser progress object under the SHA-256 of a bearer code (`sync.sqlite`, 180-day expiry). The merge happens in the browser (`sync.js`). |
| Rooms, Co-Pilot, ranked, 1v1 | `rooms.py`, `room_copilot.py`, `room_exports.py`, `ranked.py`, `rescue_engine.py`, `pvp.py`, `pvp_bot.py`, `pvp_coach.py` | Classroom dashboard data, Teacher Co-Pilot briefings and 1-click verified follow-up sets, CSV exports, verified scores by replay, live 1v1 matches. |
| Offline generator & indexers | `backend/scripts/generate_bank_de.py`, `import_misaki_library.py`, `index_misaki_library.py` | Expands 24 YAML templates into verified SQLite puzzles; imports owner teaching docs and builds optional Gemini Embedding 2 vectors. |
| Frontend | `frontend/index.html`, `css/`, `js/` | Rendering, input, game rules for Wort Rescue, Live2D director (`misaki-stage.js`, `misaki-performance.js`), inline cards (`misaki-cards.js`), local progress. See [frontend.md](frontend.md). |

## 3. Who owns which state

| State | Owner | Where it lives |
| --- | --- | --- |
| Puzzles, correct answers, distractor notes | **Server** | `data/puzzles_de.sqlite` (read-only), never sent to the client before the answer |
| Satz Rows scenes, solutions, checker goals, which tokens are distractors | **Server** | `content/levels/*.yaml`; `GET /api/rows/levels/{id}` omits solution, goals and `is_distractor` |
| Custom puzzle sets (the pasted sentences, puzzles, scene) | **Server** | `custom.sqlite`, 30 days; a shared link (`GET /api/custom/sets/{id}`) never returns the sentences |
| The lexicon | **Server** | `content/lexicon/*.yaml` |
| Whether an answer or a board is correct | **Server** | `checker.py` via `bank.check_answer` / `rows.run_level` |
| Error group, error row and tile, sentence breakdown | **Server** | Returned in the run / answer response |
| Tutor text (AI or canned) | **Server** | `tutor.feedback()` |
| Ranked scores, race results, 1v1 matches and ratings | **Server** | replayed from the move list (`ranked.sqlite`) or live in process memory |
| Classroom rooms and their answer logs | **Server** | `rooms.sqlite` |
| Sync code and the progress object behind it | **Server** (opaque), merged by the **browser** | `sync.sqlite`; only a hash of the code is stored |
| Listening clips | **Server** | disk cache `SATZ_TTS_CACHE` (300 MB) |
| Grid, tray, score, streak, items, mistakes, error rows, phase of a solo game | **Browser** | In-memory object from `game.newGame()` (`frontend/js/game.js`) |
| Which puzzles were seen this run, last 3 templates | **Browser** | `seenIds`, `recentTemplates`; sent back as `exclude_ids` / `exclude_templates` |
| Number of attempts at a puzzle (1 in Rescue, 3 in practice) | **Browser** | `maxAttempts` in `puzzle-modal.js`; the server only sees `reveal` |
| Satz Rows stars, score, number of checks, hints used | **Browser** | `rows-game.js` (`starsFor`, `scoreFor`); best values saved in `localStorage` |
| High score, preferences, scene progress, mistake history, skill map, grammar point results, the spaced-review schedule | **Browser** | `localStorage` (keys in [frontend.md](frontend.md#localstorage)); a linked sync code copies the allowlisted keys to the server |

Consequence: in solo play the server never counts attempts, so the "one answer only" rule and the
star and score rules are enforced by the client. Anyone calling the API directly can retry a puzzle as
often as they like. Only ranked runs, races and 1v1 matches have server-verified scores.

## 4. Core principle: the checker decides, the AI explains

Correctness is decided in exactly two places, both deterministic and both server-side:

1. **Wort Rescue**: `bank.check_answer()`. It rebuilds the learner's sentence from option ids or the chunk
   order (the client never sends sentence text), then runs `check_sentence(tokens, goal)` with the goal
   stored in the puzzle. `fill_blank`, `predict_output`, `parsons` and `find_bug` all go through the checker;
   `find_bug` adds the ids rule for `wrong_line` and `wrong_fix`. Every stored answer passed and every
   distractor failed the same checker when the bank was generated.
2. **Satz Rows**: `rows.run_level()` assembles the board into sentences, one per row, and runs
   `check_sentence` on each against the row's authored goal.

Custom puzzle sets use the same two functions: the generator only stores an answer the checker accepts and
options it rejects, so answers to `c-` puzzles and scenes are judged exactly like the bank's.

The tutor (`tutor.py`) never takes part in either decision:

- It is only called *after* the result is known (`/explain`, `/rematch`, `/rescue/debrief`, POST
  `/rows/levels/{id}/hint`, `/misaki/chat`).
- Its output is a string that is displayed. No code path reads it to set `correct`, `passed`,
  `error_group`, stars or score.
- If it is not configured, slow, busy, or returns something invalid, the endpoint returns authored
  text with `source: "canned"` and the game plays identically.
- The tutor receives the checked evidence as input (sentence, error group, phrase breakdown, goal, verb
  frames); it does not produce a verdict.

Details and the safety rules: [validator-and-safety.md](validator-and-safety.md), [misaki.md](misaki.md).

## 5. Trust boundaries

```
 [ Player's browser ] ──(1)──> [ FastAPI ] ──(2)──> [ checker.check_sentence ]
                                  │                     (pure function over authored data)
                                  └───(3)──> [ n8n webhook / Gemini ] ──(4)──> [ LLM provider ]
```

| # | Boundary | What crosses | What protects it |
| --- | --- | --- | --- |
| 1 | Browser to API | JSON bodies: option ids, chunk orders, board placements (tile ids and columns), chat messages (12 messages of 500 characters), and the pasted sentences of a custom set (600 characters). Untrusted: a caller can send anything. | pydantic models in `main.py`; `bank.py` rejects unknown option ids, wrong chunk sets and non-zero indents (422); `rows.assemble()` rejects unknown tile ids, duplicates, overlaps, out-of-range cells and a verb off its row (422). 64 KB body limit. |
| 2 | API to the checker | Tile texts. The player never types a sentence for judging: it is built only from stored text (puzzle option, chunk or scene tile). The one exception is a custom set: `custom_gen.py` checks the pasted sentences once, when the set is made, and only the stored, verified puzzles are judged afterwards. | The checker only reads data. An unknown word raises `LexiconError`; for a pasted sentence `custom_gen.py` catches it and answers 422 with the unknown words, so it cannot reach a learner as a server error. Nothing is executed. |
| 3 | API to Direct Gemini or n8n | Structured JSON context (or alternating native `user`/`model`/`functionResponse` turns for the direct-Gemini agent) with checked game data and redacted chat text. | Pooled `httpx.Client` (`trust_env=False`), `x-goog-api-key` or `X-Syntax-Stack-Token`, `20 s` standard / `18 s` agent timeout, `4` text + `4` media concurrent slots, daily and per-visitor quotas, `BLOCK_LOW_AND_ABOVE` safety settings. |
| 4 | Provider to the model | The same JSON as a user message plus a system prompt that treats it as data. | The prompts live in `backend/app/tutor_prompts.py` and `deploy/n8n-tutor.json` and are kept identical by a test. |

Two further notes:

- The browser-to-API boundary is not an authentication boundary. There is no per-user identity.
- The frontend inserts all server text with `textContent` / text nodes (see `el()` in `ui.js` and
  `richText()` in `editor.js`), so tutor text cannot inject HTML.

## 6. Sequence: Wort Rescue, from lock to clear or error row

```mermaid
sequenceDiagram
  autonumber
  actor P as Player
  participant FE as Browser (main.js, game.js)
  participant API as FastAPI (main.py)
  participant B as bank.py + SQLite
  participant C as checker.py
  participant T as tutor.py

  P->>FE: place a piece
  FE->>FE: Game.place(): row or column is full
  FE->>FE: findLock(): majority colour = topic, count = tier (4+ = boss)
  FE-->>P: row glows (phase "locked"), "Giải đố" button
  P->>FE: press "Giải đố"
  FE->>API: POST /api/puzzle/next {topic, tier, level, kind:"rescue", exclude_ids, exclude_templates}
  API->>B: select_puzzle() filter by topic/tier, weight by type and level
  B-->>API: stored row
  API-->>FE: public puzzle (no answer)
  opt player asks for a hint
    FE->>API: GET /api/puzzle/{id}/hint?level=1..3
    API-->>FE: {text, source:"canned"}
  end
  P->>FE: choose option / order chunks, then press "Chốt" (or "Kiểm tra")
  FE->>API: POST /api/puzzle/{id}/answer {option_id or order, reveal:true}
  API->>B: rebuild the learner's sentence from ids
  B->>C: check_sentence(tokens, goal)
  C-->>B: ok or error_group, message
  API-->>FE: {correct, error_group, message, solution_code, explanation, gender_marks?, sentence_voice?}
  alt correct
    FE->>FE: Game.applyCorrect(): points, streak, items
    FE-->>P: cells pop, score rolls, "Nghe" button for the sentence
  else wrong, first mistake
    FE->>FE: Game.applyWrong(): the row becomes an error row (✕), light NGUY
    FE-->>P: sentence comparison + explanation
    opt "Vì sao mình sai?"
      FE->>API: POST /api/puzzle/{id}/explain {same attempt}
      API->>T: feedback("explain", checked evidence, canned explanation)
      T-->>API: {text, source: "ai" or "canned"}
      API-->>FE: {text, source}
    end
  else wrong, second mistake
    FE->>FE: light SẬP, end screen
  end
```

"Sửa lỗi" is the same flow with `kind:"debug"` and the failed puzzle's `template_id` (tapping an error row).
"Cơ hội cuối" (Last Chance) uses `kind:"last_commit"`, tier 3. After a run ends, the end screen can call
`GET /api/puzzle/{id}/rematch` to get a different verified variant of the same template and tier
plus a tutor sentence.

## 7. Sequence: Satz Rows, from check to diagnosis to hint

```mermaid
sequenceDiagram
  autonumber
  actor P as Player
  participant FE as Browser (rows-screen.js)
  participant API as FastAPI (main.py)
  participant R as rows.py
  participant C as checker.py
  participant T as tutor.py
  participant N as n8n or Gemini

  P->>FE: press "Kiểm tra"
  FE->>API: POST /api/rows/levels/{id}/run {rows, trace:true}
  API->>R: run_level()
  R->>R: assemble(): validate ids, overlaps, columns, verb on its row
  loop each row
    R->>C: check_sentence(tiles, goal of the row)
    C-->>R: ok / error_group, tile, rule-only message, phrases
  end
  R-->>API: {passed, rows_passed, error_group, row, tile, message, sentences, trace}
  API->>API: sentence_voice ticket for each correct row (if voice is configured)
  API-->>FE: result
  FE-->>P: red row and checker line, or the compile animation and "Nghe" buttons on pass
  P->>FE: press "Hỏi Misaki" (hint 1/3, optionally with a breakdown step selected)
  FE->>API: POST /api/rows/levels/{id}/hint?level=1 {rows, trace_step?}
  API->>R: run_level() again (the server re-diagnoses the board)
  API->>API: canned = hints.rows_hint(level, error_group)
  alt board empty or passing
    API-->>FE: {level, text: canned, source:"canned"}
  else failing board
    API->>T: feedback("coach", {sentence, error_group, message, phrases, goal, verb_frame, hint_level, reference, current_phrase?}, canned)
    alt tutor configured and a slot is free
      T->>N: POST {task:"coach", lang, context}
      N-->>T: {text}
      T-->>API: {text, source:"ai"}
    else not configured, busy, over quota, timeout, bad reply
      T-->>API: {text: canned, source:"canned"}
    end
    API-->>FE: {level, text, source}
  end
  FE-->>P: "MISAKI" block
```

The hint endpoint does not trust the client's description of the failure. It receives the board,
re-runs it, and builds the tutor context from the fresh diagnosis (`main.py: rows_coach`).

## 7b. Sequence: Misaki Chat Agent & Live2D

On direct Gemini, `POST /api/misaki/chat` and `POST /api/misaki/chat/stream` (SSE) run a bounded 3-step agent loop (`misaki_agent.py`) that invokes local
deterministic tools on demand before calling `respond`, attaches verified Word Cards / Check Cards / Inline Puzzles,
and streams audio + semantic Live2D stage directions to the browser. See [misaki.md](misaki.md#2-multi-step-agent-architecture)
for the complete tool table and Live2D director diagram.

```mermaid
sequenceDiagram
  autonumber
  actor L as Learner
  participant FE as misaki-chat.js + misaki-stage.js
  participant API as misaki.py + misaki_agent.py
  participant Local as Local Tools (checker / lexicon / bank / RAG)
  participant G as Gemini 3.8 Flash (+ Failover)

  L->>FE: send message (or Sentence Clinic / Custom Roleplay)
  FE->>API: POST /api/misaki/chat/stream (SSE)
  API->>API: crisis check + redaction (+ clinic batch check)
  loop 1..3 steps (28 s budget, 1 quota unit)
    API->>G: native contents + AGENT_TOOLS + respond
    alt internal tool calls
      G-->>API: functionCall[] (with thoughtSignature)
      API-->>FE: SSE event: status (tool name)
      API->>Local: execute_tool() -> deterministic JSON + UI cards
      Local-->>API: functionResponse[]
    else respond(...)
      G-->>API: text, mood, semantic animation, optional action
    end
  end
  API-->>FE: SSE event: done (reply + cards + voice ticket)
  FE-->>L: render cards, stream 120 ms PCM audio, drive Live2D pose/gesture
```

## 8. Live classroom

A teacher opens a room (`POST /api/rooms`), students join with a nickname, and the dashboard keeps a read
open on `GET /api/rooms/{code}/updates`. A committed room change wakes the read and returns a new summary.
The endpoint also resnapshots periodically to update time-based presence and expiry. The code lives in `backend/app/rooms.py` with its own SQLite file,
`rooms.sqlite`, in the same folder as `SYNTAX_STACK_CUSTOM_DB` (the custom-sets database, `custom.sqlite`; the folder is the data volume).

A room can be opened for a **custom set** instead of a level (`set_id` in `POST /api/rooms`). The room keeps a copy
of the set's puzzles; students get them in order from `POST /api/puzzle/next` and their answers are logged like any
other. The teacher can download the class as two CSV files (`GET /api/rooms/{code}/export/students.csv` and
`answers.csv`, `room_exports.py`; the key goes in the `X-Teacher-Key` header, cells that start with `=`, `+`, `-` or
`@` are neutralised).

- **Verified data.** `/api/puzzle/{id}/answer` checks the answer against the bank as always and then, if the
  request carries a valid `room` and `player_token`, records the result (`correct`, named mistake or error
  group) in one cheap insert wrapped in try/except: logging can never fail or slow the answer. Nothing the
  client says about correctness is ever stored; only the leaderboard (`score`, `status`, `bugs_fixed`) is
  client-reported, and the server caps it: `record_progress` stores `min(score, score_ceiling)`, a ceiling computed
  from the correct answers it logged for that player (the answer log keeps the puzzle's tier), and caps `bugs_fixed`
  by the same count. The ceiling comes from the Wort Rescue rules (the 8x8 board bounds the placement points, each
  lock or bug-fix reward needs a verified answer), is an upper bound for every legal game (a test plays about a
  thousand against it) and never clips an honest score; it does not replay the game, that is what ranked runs do.
  Satz Rows has no room plumbing.
- **Names.** A room's `names` mode is `random` (default) or `free`. In `random` mode every student gets a
  generated nickname (`"<animal> <adjective> <NN>"`, `backend/app/nicknames.py` with the friendly word lists in
  `backend/content/nickname_words.yaml`), so no student can type anything onto a projector and no real name is
  needed. In `free` mode the nickname is checked against `backend/content/name_blocklist.yaml` (diacritics,
  look-alikes and repeated letters normalised); that list is never complete, so the teacher can also remove a
  player (`POST /api/rooms/{code}/players/{player_id}/kick`, which deletes the player and their answers).
- **Privacy.** Nicknames only: no names, accounts, emails or IPs are stored (the IP and the `X-Device-Id` header
  are hashed for the 5-rooms-per-hour rate limit only, in memory or, with Redis, as hashed keys with a TTL). A room expires 12 hours after the last student activity and
  is purged lazily (on create, join and lookup); the teacher can delete it at once.
- **Secrets.** The teacher key and each player token are 128-bit random values returned once; only their
  SHA-256 is stored. The teacher key (header `X-Teacher-Key`) gates summary, updates, Teacher Co-Pilot (`POST /api/rooms/{code}/copilot` and `/copilot/followup` in `room_copilot.py`), CSV exports, close and delete. Co-Pilot briefings send only aggregate accuracy and misconception counts to Gemini—never student nicknames or IDs—and 1-click follow-up sets are verified through `custom.create_set`.
- **Limits.** 60 players per room, 1000 logged answers per player and 20000 per room.
- **Join link.** `SYNTAX_STACK_PUBLIC_URL`, else the proxy's `X-Forwarded-Proto` / `X-Forwarded-Host`, else
  the request's own host; `GET /api/rooms/{code}/qr.svg` renders it with `segno` (pure Python).

## 8b. Ranked runs and races

Ranked play never trusts a score from the browser (`backend/app/ranked.py`, `backend/app/rescue_engine.py`,
contract in [`ranked-and-race.md`](ranked-and-race.md)). A run has a server-chosen seed: the browser deals
the pieces with `mulberry32(seed)` and the server picks every puzzle from the same seed, recording the
puzzle served, the hints opened and the checked answer in `ranked.sqlite` (beside `rooms.sqlite` on the
volume). At the end the browser sends only its move list and `rescue_engine.replay` replays the whole game
with a Python port of `game.js` / `pieces.js`, so the score, locks and streaks are computed on the server.
An illegal move list, or a puzzle the server did not serve for that exact situation, is stored as
`rejected` and never ranked. Races are runs that share one seed (so every racer faces the same pieces and
puzzles) and are kept out of the leaderboard. A Node harness (`backend/tests/js_harness/play.mjs`) plays
hundreds of games with the real `game.js` and the test suite requires the Python replay to match, so the
two implementations cannot drift unnoticed.

## 8c. Real-time 1v1 (Đối kháng)

Contract: [`pvp.md`](pvp.md); code: `backend/app/pvp.py` (matches, tickets, WebSocket), `pvp_bot.py` (the bot's
decisions), `rescue_engine.py` (`RescueGame(mode="pvp")`, the rules), `frontend/js/game.js` (`mode: 'pvp'`).

- **The server is authoritative.** A match owns two `RescueGame`s dealt from one seed. The browser sends only
  intentions over `GET /api/pvp/ws` (place, bomb, shuffle, undo, resign) and renders the `state` the server
  pushes after every change. Puzzles, hints and answers use the existing HTTP endpoints with `match_id` +
  `match_token`; the server picks the puzzle for the player's current lock deterministically from the match seed,
  checks the answer and applies the outcome to that player's game (the same code path the bot uses).
- **Everything live is in memory, in one process.** Tickets, the quick-match queue, private duel codes and live
  matches are Python objects guarded by one re-entrant lock; one asyncio task ticks all matches every 0.1 s
  (countdown, overtime, bots, 20 s disconnect grace, 4 opponent pushes per second). The puzzle endpoints run in the
  thread pool and hand messages to the socket's asyncio queue with `call_soon_threadsafe`. So the game must run
  with **one worker** (`uvicorn` without `--workers`), as `compose.yaml` does. Only the Elo ratings are stored
  (`pvp_ratings` in `ranked.sqlite`).
- **When to move live matches out of the process** (decision of 2026-12-01, with pub/sub and sticky routing as the
  likely way). Do it when one of these happens: more than about 3 classrooms play at once, CPU stays above 70% for a
  sustained stretch during a lesson, or a second instance is wanted for uptime. Until then one worker is enough.
  Rate limits, tutor quotas and counters and the tutor reply cache are already in the optional Redis store (below); that does not move live matches.
- **Optional Redis store** (`backend/app/store.py`, `SYNTAX_STACK_REDIS_URL`). It sits behind the existing seams:
  `client_limits.take` (all hourly rate limits) and `tutor.py` (daily quotas, counters, reply cache). The callers
  keep their in-memory objects and locks. Each call asks `store` to do the operation in Redis and falls back to
  the memory object for that call on any Redis error. Keys are `satz:`-prefixed, hashed and always have a TTL.
  Multi-bucket checks run as one Lua script, so device and IP buckets are charged together or not at all. Unset
  URL: pure memory, as before. `/api/health` reports `"store": "redis"` or `"memory"`. Memory and Redis counts are
  separate during an outage. Operations: [operations.md](operations.md#environment-variables).
- **What a deploy does.** Restarting the container drops every live match: players see a closed socket and
  `bad_ticket` on reconnect (the app also ends matches with `server_restart`, no rating change, when it still can).
  `deploy/update.sh` restarts the container only when a new commit arrives, but it runs from cron, so push while
  nobody plays. Queued tickets and private duel codes are lost too.
- **Two implementations of the rules, one test.** `backend/tests/js_harness/play.mjs <n> <seed> pvp` plays pvp games
  with the real `game.js` (random incoming rows, cancels, landings, top-outs, undo, overtime-style single rows) and
  `test_pvp_rules.py` requires `rescue_engine.replay_pvp` to reach the same final state for 400 games.
- **Limits.** 200 live matches, messages up to 4 KB, 10 messages per second per player, rate limit per IP on
  matchmaking (60 per hour).

## 9. Directory map

```
sextax-deutsch/
├── README.md                         project overview and quick start
├── Dockerfile, compose.yaml          container build and run (Linux host)
├── .dockerignore                     whitelist of files that enter the image
├── deploy/
│   ├── n8n-tutor.json                importable n8n workflow for the tutor webhook
│   └── update.sh, server-setup.sh    pull-from-GitHub deploy (see operations.md)
├── docs/                             this documentation (see docs/README.md)
├── backend/
│   ├── app/                          FastAPI package: main, bank, rows, custom, custom_gen, grammar, grammar_cards, drill, checker, lexicon,
│   │                                 hints, tutor, tutor_prompts, misaki, misaki_agent, misaki_animation, misaki_learning, misaki_profile,
│   │                                 misaki_rag, misaki_embeddings, misaki_voice, misaki_speech, listen_tts, sync, rooms, room_copilot,
│   │                                 room_exports, ranked, rescue_engine, pvp, pvp_bot, pvp_coach, nicknames, store, client_limits, i18n
│   ├── content/
│   │   ├── lexicon/*.yaml            nouns, verbs, words (prepositions, adverbs, contractions, phrases)
│   │   ├── grammar_points.yaml       the 26 grammar points
│   │   ├── templates_de/*.yaml       24 Wort Rescue templates (+ README.md author guide)
│   │   ├── levels/d1..d19.yaml       19 Satz Rows scenes
│   │   ├── mistakes_de.yaml, mistake_labels.yaml   named mistakes: notes and short labels
│   │   ├── misaki_coach.yaml         Misaki's authored coaching lines
│   │   └── nickname_words.yaml, name_blocklist.yaml
│   ├── data/                         puzzles_de.sqlite (generated), generator-de-report.txt; custom, rooms, ranked and sync SQLite files at run time
│   ├── scripts/                      generate_bank_de.py (and a test-only temp-dir helper)
│   ├── tests/                        pytest suite (incl. tests/js_harness/play.mjs, the Node golden harness for the replay engine)
│   ├── requirements.txt, pytest.ini, README.md
│   └── MIGRATION_REPORT.md, GREP_REPORT.md   reports of the step 5 migration
└── frontend/
    ├── index.html                    all screens as <section> elements; loads js/main.js
    ├── css/                          base, game, rows, modal, features, drill, rooms, ranked, pvp, misaki
    └── js/                           ES modules (see frontend.md for the module map)
```

## 10. Known limits of this architecture

- Single process. Throughput is bounded by one Python interpreter; live 1v1 matches need exactly one worker.
  Trigger for changing this: more than about 3 classrooms at once, CPU sustained above 70% in a lesson, or a second
  instance for uptime (see section 8c).
- Tutor concurrency slots and live matches remain per process. With `SYNTAX_STACK_REDIS_URL` configured,
  rate-limit buckets, daily quotas, counters and the tutor reply cache share Redis (section 8c). Without Redis
  or during an outage they use process memory; Redis and fallback histories are separate. Redis does not
  make multiple workers safe for live matches.
- Solo progress is browser-only unless a sync code is linked. Clearing site data resets stars, high score, the skill
  map, grammar results, reviews and mistake history; a sync code restores them. Rooms, ranked runs and ratings are
  server-side.
- The checker supports the documented A1/A2 constructions, including adjective endings, genitive, subordinate
  and relative clauses, infinitives, coordination, questions, imperatives, selected past forms and polite requests.
  It is a lexicon-bounded tile checker, not unrestricted German. The exact limits are in
  [validator-and-safety.md](validator-and-safety.md#1-the-checker); custom-set generation preserves a narrower
  range of clause shapes ([validator-and-safety.md](validator-and-safety.md#vocabulary-review-and-release-check)).
