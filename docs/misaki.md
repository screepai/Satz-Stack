# MISAKI — Meta-Inference System for Adaptive Knowledge Internalization

**MISAKI** is Satz Stack's optional AI tutor, conversational agent, voice presenter, and live-classroom co-pilot for Vietnamese and English learners of A1–A2 German. She has two names, and both spell M-I-S-A-K-I.

**Official name: *Meta-Inference System for Adaptive Knowledge Internalization*** (the one that sounds like a final boss), for how she thinks:

- **Meta-Inference:** Combines a bounded multi-step direct-Gemini agent (`misaki_agent.py`) backed by 8 deterministic local tools with a 4-level verifier-gated recursive reinforcement loop—inferring which teaching strategy works per learner and evolving her teaching playbook offline without ever grading her own prose.
- **Adaptive Knowledge Internalization:** Moves learners from rule recognition to active production through dynamically tailored, server-verified practice—authoritative Word Cards with German audio, per-sentence Check Cards, 1-tap Inline Quick-Puzzles, checker-verified custom puzzle sets (`make_puzzle`), Sentence Clinic, roleplay, adaptive 5-minute lessons, and cross-mode transfer drills.

**Off-duty name: *Multimodal Interactive Speaking And Knowledge Instructor***, for what the learner sees:

- **Multimodal Interactive Speaking:** Text chat, push-to-talk pronunciation feedback, real-time Live voice conversation, photo questions, and a Live2D presenter that lip-syncs and reacts to each reply.
- **Knowledge Instructor:** Explains grammar from the checker's evidence, runs guided activities (roleplay, Sentence Clinic, Goethe mock exams, teach-back, 5-minute lessons), and keeps the learner's word deck and diary.

When asked who she is or what her name stands for, Misaki gives the official name, jokes that it sounds like a final boss, then gives the off-duty name. The names live in `tutor_prompts.py` (`MISAKI_CHAT`, `MISAKI_AGENT`), the canned reply `_who_are_you()` in `misaki.py`, the Live voice prompt in `misaki_live.py`, and the copy of `MISAKI_CHAT` in `deploy/n8n-tutor.json`. Tests check both names in the prompts and the canned reply, and that the n8n copy matches, so a rename touches all of them.

Core rule: **the deterministic grammar checker always decides correctness; Misaki only explains, coaches, and proposes server-validated activities.** Every AI feature has an authored fallback (`source: "canned"`), so the game stays fully playable offline or over quota.

Code map:
- `backend/app/tutor.py` & `backend/app/vertex_auth.py` — shared AI runtime (HTTP/async pooling, re-entrant split concurrency slots, AI Studio → Flash-Lite → Vertex failover, quotas, cache, answer-leak guard, logging)
- `backend/app/tutor_prompts.py` — model routing, system prompts, JSON schemas, and chat tool declarations
- `backend/app/misaki.py` & `backend/app/misaki_agent.py` — crisis/safety checks, action validation, and the bounded multi-step agent loop
- `backend/app/misaki_learning.py`, `misaki_profile.py`, `misaki_animation.py` — guided activities (including Goethe A1/A2 mock exams), learner profile validation, and 4-field semantic Live2D stage directions
- `backend/app/misaki_rag.py` & `backend/app/misaki_embeddings.py` — umlaut-aware BM25 + optional Gemini Embedding 2 RRF retrieval
- `backend/app/misaki_voice.py`, `misaki_speech.py`, `misaki_live.py`, `misaki_vision.py` — signed streaming 24 kHz PCM TTS (with server-side German PCM cache), audio transcription, Gemini 3.8 Live bidirectional voice WebSocket relay, and Snap & Learn Photo Clinic
- `backend/app/misaki_reinforcement.py`, `misaki_playbook.py`, `reinforce_store.py`, `reinforce_flywheel.py`, `reinforce_evolve.py` — 4-level verifier-gated reinforcement system
- `backend/app/lexicon_api.py` — read-only A1–A2 dictionary catalog (`GET /api/lexicon`) exposing all 1,296 structured lexicon entries and on-demand German audio tickets (`GET /api/lexicon/audio/{entry_id}`)
- `backend/app/stories.py` & `backend/content/stories_de.yaml` — 10 graded A1–A2 Hören & Lesen dialogues/stories (`GET /api/stories`, `GET /api/stories/{id}`, `POST /api/stories/{id}/check`, `GET /api/stories/{id}/audio/{line_index}`)
- `backend/app/room_copilot.py` — live-classroom Teacher Co-Pilot briefings (with AI Studio → Flash-Lite → Vertex failover) and verified follow-up sets
- `backend/scripts/eval_misaki.py` — offline deterministic + opt-in live LLM evaluation harness
- `frontend/js/misaki-*.js`, `frontend/js/lexicon-screen.js`, `frontend/js/stories-screen.js`, `frontend/js/daily-path.js`, & `frontend/js/sentence-voice.js` — chat UI, SSE streaming client, surgical interactive cards (error highlights, grammar-card links, revision diffs), built-in A1–A2 Dictionary & Anki SM-2 Word Vault (`misaki-vault.js`), graded Hören/Lesen Stories (`stories-screen.js`, `stories-store.js`), Daily Guided Path (`daily-path.js`), Study Radar, Study Diary, Gemini Live voice client, unified audio bus, Live2D stage director, visemes, VAD recorder, memory, profile, and device-local reinforcement
- `deploy/n8n-tutor.json` — reference n8n webhook workflow (kept in sync by `tests/test_tutor_gemini.py`)

Related: [architecture.md](architecture.md), [validator-and-safety.md](validator-and-safety.md), [api-contract.md](api-contract.md), [frontend.md](frontend.md), [operations.md](operations.md), [pvp.md](pvp.md).

---

## 1. Shared AI Runtime and Model Routing

Every AI-backed feature passes through `tutor._run()` (or `tutor.stream_voice()`), which enforces a uniform pipeline of privacy trimming, caching, non-blocking concurrency control, quotas, answer-leak checking, and structured fallback.

```mermaid
flowchart TD
  Call["Caller: main.py / misaki.py / misaki_agent.py / room_copilot.py / misaki_speech.py"] --> Cfg{"Provider configured?"}
  Cfg -- "None" --> Canned["Return authored fallback (canned:not_configured)"]
  Cfg -- "Direct Gemini or n8n" --> Guard["Trim hidden goal -> _tutor_guard<br/>Attach grammar_cards"]
  Guard --> Cache{"Reply cache hit?<br/>(128 LRU / Redis 24h)"}
  Cache -- "Hit" --> LeakHit{"Unrevealed answer leak?"}
  LeakHit -- "Yes" --> LeakDrop["canned:leak"]
  LeakHit -- "No" --> ServeHit["Return cached AI reply (free, no slot/RAG)"]
  Cache -- "Miss" --> Slot{"Acquire non-blocking slot<br/>_slots(4) re-entrant · _media_slots(4)"}
  Slot -- "Full" --> Busy["canned:busy (never queues)"]
  Slot -- "Acquired" --> Quota{"Reserve daily quota<br/>Global 500 · Device 40 · IP 250"}
  Quota -- "Exceeded" --> Over["canned:limit / canned:client_limit"]
  Quota -- "OK" --> Exec["Attach RAG (teaching tasks) + execute<br/>(AI Studio 3.8 -> 3.5-lite -> Vertex failover)"]
  Exec --> Safe{"Blocked / Error?"}
  Safe -- "Yes" --> Err["canned:blocked / canned:error"]
  Safe -- "No" --> LeakOut{"_leaks_answer(reply, guards)?"}
  LeakOut -- "Yes" --> LeakDrop
  LeakOut -- "No" --> Store["Save to cache (if cacheable)<br/>Log INFO: task, outcome, latency_ms"]
  Store --> Out["Return validated response (source: ai)"]
```

### Provider Routing and Model Tiering

```mermaid
flowchart LR
  subgraph Tasks["AI Tasks & Model Routing"]
    T1["misaki_chat (multi-step agent)<br/>coach (Satz Rows / Rescue hints)<br/>room_copilot (teacher briefing)"] --> M38["gemini-3.8-flash<br/>thinkingLevel: LOW"]
    T2["explain, rematch, debrief<br/>misaki_puzzle (+ 1 self-repair)<br/>misaki_voice_translation<br/>misaki_transcribe"] --> M35["gemini-3.5-flash-lite<br/>thinkingLevel: MINIMAL"]
    T3["misaki_voice (TTS)"] --> MTTS["gemini-3.8-flash-lite-tts<br/>429 fallback -> gemini-3.8-flash-tts<br/>(Voice: Leda, 24 kHz PCM)"]
    T4["misaki_embedding (optional RAG)"] --> MEMB["gemini-embedding-2<br/>768-dim normalized vectors"]
  end

  subgraph Transport["Transport Selection (per call)"]
    M38 --> Sel{"SYNTAX_STACK_TUTOR_URL<br/>+ TOKEN set?"}
    M35 --> Sel
    Sel -- "No (Direct Gemini primary)" --> Direct["Direct Gemini REST API<br/>(AI Studio first -> paid Vertex failover)"]
    Sel -- "Yes (n8n mode)" --> N8N["n8n webhook (single-turn)<br/>Gemini first -> 3.7 Flash -> Vertex 3.8"]
    MTTS --> VoiceDirect["Direct Gemini Interactions API<br/>(streamed PCM) or n8n WAV"]
    MEMB --> Direct
  end
```

- `SYNTAX_STACK_GEMINI_MODEL` overrides the direct Gemini text model when set.
- Direct Gemini is required for the **multi-step `misaki_chat` agent loop**, **SSE streaming**, **`room_copilot` AI briefings**, **streaming PCM speech**, **audio transcription**, and **semantic query embeddings**. When only n8n is configured, chat runs in single-turn mode with eager RAG and the synced `CHAT_TOOLS` schema, and transcription/copilot degrade cleanly to typed/canned fallbacks.

### Supported Tasks

| Task | Endpoint(s) | Default Model | `maxOutputTokens` | Temp | Cache | Slot Pool | Purpose |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `misaki_chat` | `POST /api/misaki/chat`, `POST /api/misaki/chat/stream` | `gemini-3.8-flash` (`3.5-flash-lite` + Vertex failover) | `1400` | `0.60` | Yes | `_slots` (4) | Bounded 3-step direct-Gemini agent (or single-turn n8n) with 8 local tools, SSE status events, inline cards, and semantic Live2D stage direction. |
| `coach` | `POST /api/rows/levels/{id}/hint`, `GET /api/puzzle/{id}/hint?coach=true`, `POST /api/puzzle/{id}/explain?coach=true` | `gemini-3.8-flash` | `512` | `0.35` | Yes | `_slots` (4) | Progressive 3-level coaching hints on unrevealed boards/puzzles; protected by goal trimming + `_leaks_answer`. |
| `room_copilot` | `POST /api/rooms/{code}/copilot` | `gemini-3.8-flash` | `600` | `0.40` | Yes | `_slots` (4) | Live classroom teacher briefing (`{summary, teaching_tip}`) from aggregate room stats only (no student names/IDs). |
| `explain` | `POST /api/puzzle/{id}/explain`, `POST /api/rows/levels/{id}/hint` (`review=true`) | `gemini-3.5-flash-lite` | `512` | `0.35` | Yes | `_slots` (4) | Explains a checked attempt or compares a corrected board with `previous_attempt`. |
| `rematch` | `GET /api/puzzle/{id}/rematch` | `gemini-3.5-flash-lite` | `512` | `0.35` | Yes | `_slots` (4) | Short bridging line connecting a just-finished puzzle to a fresh verified variant. |
| `debrief` | `POST /api/rescue/debrief` | `gemini-3.5-flash-lite` | `512` | `0.35` | Yes | `_slots` (4) | 2–3 sentence end-of-run Wort Rescue summary naming one `focus_topic`. |
| `misaki_puzzle` | `POST /api/misaki/puzzle`, `POST /api/rooms/{code}/copilot/followup` | `gemini-3.5-flash-lite` | `1200` | `0.50` | Yes (repair: No) | `_slots` (4) | Proposes 1–4 A1–A2 German sentences (`{sentences, note, speech_text?}`), verified by `custom.create_set`. On direct Gemini, performs **1 bounded self-repair retry** feeding back `checker_error` if rejected (`422`). |
| `misaki_voice_translation` | `POST /api/misaki/voice` (deferred) | `gemini-3.5-flash-lite` | `512` | `0.35` | Yes | `_slots` (4) | Translates a written reply into the selected spoken language (`vi`, `en`, `ja`) while keeping German examples intact. |
| `misaki_voice` | `POST /api/misaki/voice` | `gemini-3.8-flash-lite-tts` (`-tts` fallback) | — | — | No | `_media_slots` (4) | Streams 24 kHz 16-bit mono PCM (or WAV) for signed speech tickets (`4 h` TTL). |
| `misaki_transcribe` | `POST /api/misaki/transcribe` | `gemini-3.5-flash-lite` | `512` | `0.00` | No | `_media_slots` (4) | Uncached 15 s German speech-to-text (`<= 256 KB` decoded, validated container header) + optional non-graded `pronunciation_tip`. |
| `misaki_embedding` | Internal (`misaki_rag.py`) | `gemini-embedding-2` | — | — | 256-entry mem LRU (15 m) | `_slots` (4, re-entrant) | Ephemeral 768-dim query vectors for hybrid semantic teaching retrieval (`4 s` timeout, `60 s` outage cooldown). Reuses active parent slot inside chat/feedback calls. |

Every standard (non-agent) task envelope is serialized as `{"task": "<name>", "lang": "vi" | "en", "context": {...}, "content_language": "de"}`. For `coach`, `explain`, `rematch`, `debrief`, and `misaki_puzzle`, `tutor._run()` attaches `grammar_cards` (`{key, title, rule}` only, omitting examples/mistakes to prevent leakage) and, on cache miss, `retrieved_context` from `misaki_rag.retrieve_for_feedback()`.

- **`explain` (`POST /api/puzzle/{id}/explain`):** Rebuilds the learner's sentence from option/chunk IDs via `bank.check_answer(..., reveal=True)`. With `?coach=true&level=...` ("Hỏi Misaki"), also accepts correct answers and a `previous` attempt; dispatches `explain` when revealed/correct, otherwise `coach`.
- **`rematch` (`GET /api/puzzle/{id}/rematch`):** Selects a verified variant of the same template and tier, returning `{text, source, puzzle}`.
- **`coach` (`POST /api/rows/levels/{id}/hint`, `GET /api/puzzle/{id}/hint?coach=true`):** Re-runs the board on the server. Empty or passing boards return canned hints without calling AI; unsolved row goals are trimmed to structural roles before leaving the server.
- **`debrief` (`POST /api/rescue/debrief`):** Accepts up to 12 `wrong` and 12 `right` attempt IDs, re-checks each against the bank, selects `focus_topic`, and returns `{text, source, focus_topic}`.
- **`misaki_puzzle` (`POST /api/misaki/puzzle`):** When `from_puzzles` is provided, builds directly from the learner's missed bank puzzle solutions with **no AI call**. Otherwise asks Gemini for 1–4 German sentences + `note`, validates through `custom.create_set()`, performs 1 checker-guided repair retry on direct Gemini if `422` occurs, and falls back to `misaki.AUTHORED[topic]`.
- **Removed legacy tasks:** Python-era `teach_back`, `predict`, and `content_review` were removed ([api-contract.md](api-contract.md#removed-endpoints)). German **Teach it back** is now a guided activity mode (`context.activity.mode = "teach_back"`) inside `misaki_chat`.

---

## 2. Multi-Step Agent Architecture

When direct Gemini is active (`SYNTAX_STACK_GEMINI_API_KEY` without n8n), `POST /api/misaki/chat` and the SSE streaming endpoint `POST /api/misaki/chat/stream` run `misaki_agent.run_chat_agent()` on **`gemini-3.8-flash`** (`thinkingLevel: LOW`, `maxOutputTokens: 1400`) using native alternating Gemini `user`/`model` turns (`build_contents()`) and a compact `<context>` envelope—avoiding eager RAG/embedding latency on simple turns. On transient `429`/`5xx`/timeout errors, routing fails over automatically from `gemini-3.8-flash` → `gemini-3.5-flash-lite` (60 s cooldown) and then to paid Vertex AI when configured (`vertex_auth.py`).

```mermaid
sequenceDiagram
  autonumber
  actor L as Learner (Browser)
  participant UI as misaki-chat.js / misaki-cards.js
  participant API as FastAPI (main.py + misaki.py)
  participant AG as misaki_agent.py
  participant Tools as Deterministic Local Tools
  participant G as Gemini 3.8 Flash (+ Failover)
  participant V as Voice + Live2D Stage

  L->>UI: type or record message (with VAD + mic meter)
  UI->>V: setAttention(thinking), mood=loading
  UI->>API: POST /api/misaki/chat/stream (SSE, /api/misaki/chat JSON also available)
  API->>API: 1. is_crisis(last + custom_scenario) returns safety reply (no AI)
  API->>API: 2. redact emails/phones and pre-check German sentences when mode=clinic
  API->>AG: run_chat_agent() inside 1 tutor._run() slot + 1 quota unit
  loop Up to 3 steps (28 s total deadline, 9 s primary / 14 s fallback per step)
    AG->>G: native alternating contents + AGENT_TOOLS + respond (final step: respond only)
    alt Model calls internal tools (1..4 in parallel)
      G-->>AG: model parts (preserving thoughtSignature) + functionCall[]
      AG-->>UI: SSE status event (active tool name)
      AG->>Tools: execute_tool(): check_german / lookup_word / pick_bank_puzzle / ...
      Tools-->>AG: deterministic JSON + capture word_cards / sentence_checks
      AG->>AG: append model parts + functionResponse[] to contents
    else Model calls respond(...)
      G-->>AG: respond (text, mood, animation?, speech_text?, action?) + optional sibling tools
    end
  end
  AG->>API: validate_chat_reply() + expand inline_puzzle + sanitize animation
  API->>API: attach word_cards, sentence_checks (with grammar_key), fresh voice tickets
  API-->>UI: SSE event: done (JSON reply)
  par Fetch and stream voice (when autoplay enabled)
    UI->>V: playVoice(ticket) - 120 ms first-chunk PCM + dt-smoothed visemes
  and Render UI cards and Live2D stage
    UI->>UI: render text, Check Cards, Word Cards, Inline Puzzle or Action
    UI->>V: setMoodAndPerformance(mood, animation, expectSpeech)
  end
```

### Guardrails and Budget

- **Step and tool caps:** `MAX_STEPS = 3`, `MAX_TOOLS_PER_STEP = 4` (deduplicated per step), `DEADLINE_SECONDS = 28.0`, `PRIMARY_STEP_TIMEOUT = 9.0`, `STEP_TIMEOUT = 14.0`. On the final step, `allowedFunctionNames: ["respond"]` guarantees clean termination. Sibling non-terminal tool calls emitted in the same batch as `respond` are executed before returning so Word/Check cards are never dropped. If `respond` fails schema/language/action validation, the agent performs at most **1 bounded self-repair step** within the same slot and quota unit. Early deterministic `word_cards` and `sentence_checks` stream immediately over SSE (`event: cards`) while Gemini composes its reply.
- **Single quota and cache unit:** The entire multi-step loop runs inside one `tutor._run()` invocation—spending **1 daily quota unit** and **1 `_slots` concurrency slot**. Nested embedding lookups from `search_teaching_notes` reuse the active parent slot without deadlocking or burning a second quota unit. Cache keys include `playbook_version` and `rows_completed`, and cache hits re-mint fresh 4 h HMAC voice tickets on `word_cards` and `sentence_checks`.
- **Gemini 3.x thinking continuity:** Exact raw `candidate.content.parts` (including any `thoughtSignature`) are appended untouched to `contents` between tool turns. `MAX_TOKENS` is handled as a retryable/fallback error rather than miscounted as a safety block.
- **n8n compatibility:** When `SYNTAX_STACK_TUTOR_URL` + `SYNTAX_STACK_TUTOR_TOKEN` are set, chat runs single-turn through `deploy/n8n-tutor.json` with eager `misaki_rag.retrieve()` and the synced semantic `CHAT_TOOLS` schema.

---

## 3. Internal Agent Tools and Auto-Attached Cards

```mermaid
flowchart LR
  Agent["Misaki Agent<br/>(gemini-3.8-flash)"]

  subgraph LocalTools["Deterministic Local Tools (in-process Python)"]
    T1["check_german(sentence)"]
    T2["lookup_word(word)"]
    T3["pick_bank_puzzle(grammar?, topic?, focus_word?)"]
    T4["lookup_grammar(key)"]
    T5["search_teaching_notes(query)"]
    T6["inspect_scenes(topic?)"]
    T7["diagnose_habits()"]
    T8["validate_puzzle_sentences(sentences)"]
  end

  subgraph Sources["Authoritative Server Data"]
    S1[("checker.py")]
    S2[("lexicon.py<br/>655 nouns, 276 verbs...")]
    S3[("puzzles_de.sqlite<br/>2,494 puzzles")]
    S4[("grammar_cards.py<br/>26 cards")]
    S5[("misaki_rag.py +<br/>misaki_embeddings.py")]
    S6[("rows.py<br/>d1..d19 scenes")]
    S7[("misaki_profile.py +<br/>rooms.mistake_label")]
    S8[("custom_gen.py")]
  end

  subgraph Cards["Auto-Attached Browser Cards (misaki-cards.js)"]
    C1["sentence_checks[]<br/>✓/✕ + diagnosis + Nghe + Sửa lại"]
    C2["word_cards[]<br/>gender badge + plural/Perfekt/frames + Nghe"]
    C3["action: inline_puzzle<br/>1-tap options -> /api/puzzle/{id}/answer"]
  end

  Agent --> T1 & T2 & T3 & T4 & T5 & T6 & T7 & T8
  T1 --> S1 --> C1
  T2 --> S2 --> C2
  T3 --> S3 --> C3
  T4 --> S4
  T5 --> S5
  T6 --> S6
  T7 --> S7
  T8 --> S8
```

| Tool | Inputs | Authoritative Source | Side Effect / UI Attachment |
| --- | --- | --- | --- |
| `check_german` | `sentence` (`<= 140` chars) | `checker.check_sentence()` + `grammar_cards.feedback_card()` | Attaches up to 4 `sentence_checks` cards with exact `grammar_key` (`dativ`, `akkusativ`, `verb_praeposition`, etc., unless an unrevealed review is active); passing sentences receive signed German `"Nghe"` voice tickets. |
| `lookup_word` | `word` (`<= 60` chars; handles articles, ALL-CAPS, inflections, participles, VI/EN glosses across nouns/verbs/adjectives/prepositions/adverbs/conjunctions/phrases) | `lexicon.load_lexicon()` | Attaches up to 2 `word_cards` with gender/plural/Perfekt/verb-frame metadata and signed German `"Nghe"` tickets. |
| `pick_bank_puzzle` | `grammar?`, `topic?`, `focus_word?` | `puzzles_de.sqlite` (read-only; `debug_only = 0`) | Returns puzzle metadata (`fill_blank`, `predict_output`, `reply`, `transform`, `parsons`, `find_bug`) without `solution_code`; pairs with `action: {type: "inline_puzzle", puzzle_id}` to embed a live 1-tap drill. |
| `lookup_grammar` | `key` (26 `KEYS` enum) | `grammar_cards.CARDS` | Returns rule, pattern, examples, common mistake, and `compare_vi` Vietnamese contrastive note in `lang`. |
| `search_teaching_notes` | `query` (`<= 200` chars) | `misaki_rag.retrieve()` (umlaut-aware BM25 + title boost + optional Gemini Embedding 2 RRF) | Returns up to 4 grounded lesson, authored note, verified drill, or document excerpts. Never includes learner memory. |
| `inspect_scenes` | `topic?` | `rows.list_levels()` + `rows_completed` | Returns unlocked `d1`–`d19` scenes plus `next_playable`, preventing locked-scene offers. |
| `diagnose_habits` | *(none; reads learner context)* | `misaki_profile.patterns()`, `rooms.mistake_label()`, `bank.review_label()` | Returns `top_habits`, `recurring_grammar`, `due_reviews`, and a deterministic 3-step `recommended_plan`. |
| `validate_puzzle_sentences` | `sentences` (`1..4` strings) | `custom_gen.make_puzzles()` | Verifies lexicon & grammar coverage before referencing examples. |

---

## 4. Guided Learning Activities

Five tabs above the conversation (`frontend/js/misaki-learning.js`, `backend/app/misaki_learning.py`) start a focused practice session. During any active activity, the `respond` tool omits `action` so Misaki cannot hijack the session; she can still invoke internal tools like `check_german`, `lookup_word`, and `lookup_grammar` to ground her feedback.

```mermaid
flowchart TD
  Tabs["Activity Bar (misaki-learning.js)"] --> R["Nhập vai (Roleplay)"]
  Tabs --> C["Sửa câu (Sentence Clinic)"]
  Tabs --> TB["Giải thích lại (Teach it back)"]
  Tabs --> L["Bài học 5 phút (Adaptive Lesson)"]
  Tabs --> SP["Luyện nói (Speaking)"]

  R --> RP1["6 Starter Presets (A1 & A2)<br/>bakery · tickets · directions<br/>doctor · restaurant · apartment"]
  R --> RP2["Custom Scenario (custom_scenario)<br/>Any learner A1–A2 situation<br/>(crisis-checked before AI)"]
  C --> CL["Optional grammar focus<br/>Server pre-checks 1–4 German sentences<br/>with check_sentences_batch()"]
  CL --> CLCard["Renders Check Cards<br/>(works online & offline) +<br/>1-click Sửa lại revision loop"]
  TB --> TBC["26 bilingual grammar cards<br/>Advisory explanation feedback +<br/>optional checked bank puzzle"]
  L --> LS["Step 1: Due review / warm-up puzzle<br/>Step 2: Teach-back explanation<br/>Step 3: Final challenge puzzle<br/>(only 1st puzzle tries affect progress)"]
  SP --> Rec["15 s MediaRecorder (mic meter + 2.4 s VAD)<br/>POST /api/misaki/transcribe<br/>Editable transcript + optional pronunciation_tip"]
```

- `GET /api/misaki/activities` returns localized presets, 4 Goethe A1/A2 mock exams (`a1_schreiben`, `a2_schreiben`, `a1_sprechen`, `a2_sprechen`), all 26 grammar cards, the lesson's step ids (`lesson_steps`), input `limits`, `speaking_available`, `photo_available`, and `live_available`.
- **The catalogue is the single source of activity structure.** `ROLEPLAYS` and `EXAMS` in `misaki_learning.py` define every script and its steps; `ActivitySpec` derives the allowed `scenario`/`exam_id` values from them and rejects a `step` past the end of the chosen script (`step_count()`), and the lesson's length comes from `LESSON_STEPS`. Adding a scenario, an exam, or a fourth step needs no change anywhere else. In the browser, `misaki-learning.js` is a table of activities (`ACTIVITIES`: `begin` / `render` / `context` per mode); roleplay and exam share one scripted renderer (`SCRIPTED`), and the lesson's per-step UI is a table keyed by the catalogue's step ids (`LESSON_STEPS`).
- `context.activity` shapes validated by `ActivitySpec` (`N` = the chosen script's step count):
  - `{mode: "roleplay", scenario: <a ROLEPLAYS id>, step: 0..N-1}`
  - `{mode: "roleplay", custom_scenario: "<1..120 chars>", step}`
  - `{mode: "exam", exam_id: <an EXAMS id>, step: 0..N-1}`
  - `{mode: "clinic", grammar?: "<card key>"}`
  - `{mode: "teach_back", grammar: "<card key>", step?}`
  - `{mode: "lesson", grammar: "<card key>", step?: 0..len(LESSON_STEPS)-1}`
  - `{mode: "speaking"}`
- `POST /api/misaki/transcribe` accepts `{audio: "<base64>", mime: "audio/webm|ogg|mp4|wav"}` (350 KB route body cap; 256 KB decoded cap with container magic-byte validation; direct Gemini Flash-Lite with Vertex failover on `_media_slots`; uncached and unlogged; returns `{transcript, pronunciation_tip?, source}` or `503` with typed fallback when unavailable).
- `POST /api/misaki/photo` (Snap & Learn Photo Clinic) accepts `{image: "<base64>", mime: "image/jpeg|image/png|image/webp", note?}` (1.4 MB route body cap; 900 KB decoded cap with magic-byte validation; `_media_slots`; uncached), extracts visible German text, runs `checker.py` + `lookup_word` deterministically, and returns `{summary, extracted_text, sentence_checks, word_cards, action, source}`.
- `WS /api/misaki/live/ws?lang=vi|en&scenario=...` relays real-time bidirectional 16 kHz → 24 kHz PCM voice through `gemini-3.8-live` (`Leda` voice, barge-in interruption, server-side API key, 5-minute session cap), running `checker.py` silently on finalized learner transcripts to emit verified Check Cards live into chat.
  - **Admission:** the socket is refused (`1008`) when its `Origin` is not this site (missing Origin and localhost dev are allowed). Each session holds one `_live_slots` slot (`SYNTAX_STACK_LIVE_SLOTS`, default `2`), so long voice calls never starve transcription or photo requests on `_media_slots`.
  - **Explicit session phases:** server `LiveSession` and browser `createLiveClient` both move `connecting → live → closing` (browser: `idle → connecting → live → closing → idle`, legal moves listed in `TRANSITIONS`). Audio flows only while `live`; the first close reason wins (`client_stop`, `client_gone`, `upstream_ended`, `upstream_error`, `safety`, `timeout`) and is logged. The chat paints each phase from one table (`LIVE_PHASE_VIEW`). A failure stops the session before reporting, so the error stays on screen. Stopping or switching the activity (or its scenario) also ends its Live call (`mountLearning({ onLeave })`), so a call never outlives its Stop button or keeps running on an old scenario.
  - **Streaming crisis check:** `misaki.is_crisis()` runs on the learner's transcript as each chunk arrives, so a crisis ends the session with the safety reply mid-turn instead of after it.
  - **Mic capture** runs in an AudioWorklet (`misaki-live-capture.worklet.js`, batches of 4096 frames) instead of the deprecated `ScriptProcessorNode`; Live is offered only where `AudioWorkletNode` exists.

---

## 5. Live2D Semantic Stage Director and Voice

Rather than asking Gemini to output raw Cubism rig floats, Gemini selects **4 compact semantic fields** on any reply (including action offers). The browser maps them deterministically onto verified DeepSeek-chan rig parameters.

```mermaid
flowchart LR
  subgraph Server["Server (misaki_animation.py)"]
    LLM["Gemini respond.animation<br/>pose, gesture, motion, energy"] --> San["sanitize()<br/>non-fatal clamp & whitelist<br/>(never drops valid text)"]
  end

  subgraph Browser["Browser Director (misaki-performance.js + misaki-stage.js)"]
    San --> Dir["POSE_PRESETS (12 rig-verified poses)<br/>+ ATTENTION_PRESETS (typing/recording/thinking)"]
    UIEvt["Composer input / Recorder / Busy"] --> Att["stage.setAttention(state)"] --> Dir
    Audio["misaki-voice.js (6-clip LRU)<br/>misaki-pcm.js (120 ms first chunk)"] --> Vis["misaki-visemes.js<br/>(A/I/U/E/O -> mouth sliders)"]
    Audio --> Env["Speech envelope<br/>(150 ms attack / 900 ms release)"] --> Dir
    Dir --> Gest["Gestures: nod / shake / tilt / wave<br/>(speech-onset if voiced, visual beat if muted)"]
    Dir --> Blend["Non-doubling face blend +<br/>EyeSmile override guard (key2/3/5/6)"]
    Gaze["Pointer focus OR<br/>autonomous idle gaze drift"] --> Phys["DeepSeek-chan Cubism Physics<br/>(AngleX/Y/Z, PositionX/Y/Z, LeanInput, ParamBreath)"]
    Blend --> Phys
    Gest --> Phys
    Vis --> Mouth["ParamMouthOpenY / Form / Pucker / Funnel<br/>(audio-owned, beforeModelUpdate)"]
  end
```

### Curated Semantic Vocabulary (`misaki_animation.py`)

| Field | Allowed Values | Rig Mapping / Notes |
| --- | --- | --- |
| `pose` | `default`, `curious`, `encourage`, `celebrate`, `explain`, `gentle`, `lean_in`, `greet`, `shrug`, `professor`, `playful`, `surprised` | `professor` toggles `key11` (black-frame glasses); `playful` toggles `key6` (confident eyes); `surprised` toggles `key1` (comic shadow). Negative `LeanInput` leans forward (`-6` to `-14`). Clothing (`Clothes*`), `blush` (`key7`), and `heart` (`key4`) are never exposed. |
| `gesture` | `none`, `nod`, `shake`, `tilt` | Short head impulse (`1.1–1.4 s`). Synced to first spoken syllable when `expectSpeech: true`, or triggered after an `80 ms` visual beat when muted / text-only. |
| `motion` | `auto`, `none`, `raise_hand`, `point`, `wave` | Drives DeepSeek-chan arm clips (`Raise` / `Finger` + return clips); `wave` adds procedural wrist oscillation on `Param62` after Cubism saves base parameters. |
| `energy` | `0.0` – `1.0` (default `0.35`) | Scales speech-beat head/body sway, gesture amplitude, and wave amplitude. |

### Reactive Presence and Accessibility

- **Typing / recording / thinking attention:** `stage.setAttention()` gently tilts toward the composer while typing (relaxing after `1.8 s`), leans in eagerly while recording audio, and glances up while waiting for Gemini.
- **Autonomous idle gaze:** After `3.5 s` without pointer input (and on touch devices), smooth multi-sine gaze drift keeps Misaki alive without fighting desktop mouse tracking.
- **`prefers-reduced-motion`:** Preserves facial expressions and safe toggles (such as `professor` glasses) while suppressing head/body lean, idle gaze drift, arm motions, and waving.

### Streaming Speech Playback and Stage Lifecycle

- Every chat reply requests a signed speech ticket (`voice: true` by default; `voice: false` supported for text-only API clients). Tickets expire in `4 h` and bind `(text, lang, translate_to?)` with HMAC-SHA256.
- `misaki-voice.js` coordinates a unified `stopAllVoice()` bus across both chat TTS and `sentence-voice.js` card/sentence clips so players never overlap or leak across screen/tab switches. Users can toggle auto-play independently in the Options Sheet (`loadMisakiAutoplay()` / `saveMisakiAutoplay()`, synced via `sync.js`).
- `misaki-chat.js` overlaps voice fetching with DOM rendering. `misaki-pcm.js` flushes the first 24 kHz mono PCM chunk at **`120 ms`** (with 4 ms underrun fade-ins), `misaki-visemes.js` uses frame-rate-independent (`dt`) smoothing over the newest 512 samples, `misaki-voice.js` keeps a **16-clip LRU cache** in tab memory, and `tutor.py` keeps a bounded **96-clip (16 MB) server-side PCM LRU cache** for short deterministic German clips (`lang: "de"`, `<= 160` chars) with automatic `429`/`5xx`/timeout fallback from `gemini-3.8-flash-lite-tts` to `gemini-3.8-flash-tts`.
- Live2D resets `Mouthpucker`/`MouthFunnel` when speech stops, caps `PIXI.Ticker.shared.maxFPS = 60`, pauses on `visibilitychange`, falls back to `portrait.webp` on `webglcontextlost`, unblocks queued gestures via `cancelExpectedSpeech()` if TTS fails/times out, and collapses `.mk-stage` on short mobile viewports (software keyboard open).
- `POST /api/puzzle/{id}/answer`, `POST /api/rows/levels/{id}/run`, `word_cards`, and passing `sentence_checks` attach German (`lang: "de"`) `"Nghe"` tickets played via `frontend/js/sentence-voice.js`.

---

## 6. 4-Level Verifier-Gated Recursive Self-Reinforcement

Misaki never grades her own prose or feeds raw chat outputs back into RAG. All four reinforcement loops are strictly gated by the deterministic German checker (`checker.py`) and verified puzzle answers:

```mermaid
flowchart LR
  subgraph Online["Online Loops (Device-Local localStorage)"]
    L1["Level 1: Strategy Bandit<br/>misaki-reinforcement.js<br/>Beta-Bernoulli over 6 teaching moves"]
    L2["Level 2: Cross-Mode Transfer<br/>puzzle / rows / clinic / roleplay<br/>fragile -> transfer_due -> mastered / regressed"]
  end

  subgraph Verify["Deterministic Verifier Gate (Zero Hallucination)"]
    CHK["checker.py + bank answers<br/>+ custom_gen.make_puzzles()"]
  end

  subgraph Offline["Offline CLI Loops (Zero-PII reinforce.sqlite)"]
    SQL[("reinforce.sqlite<br/>enums + pass/fail only")]
    L3["Level 3: Content Flywheel<br/>scripts/reinforce_flywheel.py<br/>4-gate checker verification"]
    L4["Level 4: Playbook Evolution<br/>scripts/reinforce_evolve.py<br/>Reflect -> Mutate -> Eval -> Promote"]
    DRILL[("content/verified_drills.yaml<br/>loaded by misaki_rag.py")]
    PB[("content/misaki_playbook.yaml<br/>loaded by misaki_playbook.py")]
  end

  Agent["Misaki Agent<br/>(misaki_agent.py)"] --> L1
  CHK --> L1
  CHK --> L2
  L1 --> Agent
  L2 --> Agent
  CHK -- "POST /api/misaki/reinforce/outcome" --> SQL
  SQL --> L3 --> CHK
  L3 -- "--promote" --> DRILL --> Agent
  SQL --> L4 -- "safety & score gates" --> PB --> Agent
```

- **Level 1 — Strategy Bandit (`frontend/js/misaki-reinforcement.js`, `backend/app/misaki_reinforcement.py`):** Misaki tags teaching moves (`contrast_pair`, `hint_first`, `step_by_step`, `vi_analogy`, `inline_drill`, `word_anchor`) and `focus_grammar`. Subsequent grammar-matched checker/puzzle passes/fails update decayed Beta-Bernoulli weights (`max_tries = 24`) to compute overall and per-grammar (`grammar_preferred_strategies`) preferences without cross-grammar contamination.
- **Level 2 — Recursive Mastery and Cross-Mode Transfer (`misaki-reinforcement.js`, `misaki-lesson.js`, `diagnose_habits()`):** Tracks outcomes across `puzzle`, `rows`, `clinic`, `roleplay`, and `speaking` with a 14-day confidence half-life and a 42-day productive freshness window. Skills proved only in passive puzzles enter `transfer_due` until verified in productive free-write/speech (`clinic`/`roleplay`/`speaking`) or delayed (>24 h) checks; any later miss re-opens the skill as `regressed`, which is prioritized by both the 5-minute lesson planner and chat suggestion chips. Every threshold lives in one table in `misaki-reinforcement.js` (`POLICY` for windows, priors and bandit cut-offs; `STAGE_RULES` for stage thresholds, checked in order). The vocabulary both languages share (strategies, modes, stages, stage priority, snapshot sizes, grammar keys, error-group map) is defined once in `misaki_reinforcement.py` and generated into `frontend/js/misaki-reinforcement-vocab.js`; see [Shared limits and generated modules](#shared-limits-and-generated-modules).
- **Level 3 — Verifier-Gated Content Flywheel (`reinforce_store.py`, `reinforce_flywheel.py`, `scripts/reinforce_flywheel.py`):** Mines anonymized struggle clusters from `reinforce.sqlite`, proposes targeted contrast drills (offline cards or Gemini via `gemini_route_candidates()` with automatic offline fallback), and enforces 4 deterministic gates—including verifying `contrast_wrong` triggers the target grammar rule—before promoting to `backend/content/verified_drills.yaml`.
- **Level 4 — Offline Playbook Evolution (`misaki_playbook.py`, `reinforce_evolve.py`, `scripts/reinforce_evolve.py`):** Reflects on anonymized struggle gaps, strategy win rates, and `outcomes_by_playbook` regressions; prunes resolved rules when approaching `MAX_RULES`; proposes bounded rules for `backend/content/misaki_playbook.yaml`; verifies safety/anti-injection/EN+VI+voice prompt budgets and checker-grounding of any backticked `` `wrong` vs `right` `` contrast examples; and promotes only strict winners (`--promote`). Safety, crisis, answer-leak, and checker-authority rules remain immutable in `tutor_prompts.py`.
- **Docker Production Persistence and Golden Evals:** `Dockerfile` ships `misaki_playbook.yaml`, `verified_drills.yaml`, and both offline CLIs into the runtime image and sets `SYNTAX_STACK_REINFORCE_DB=/var/lib/syntax-stack/reinforce.sqlite` so anonymized telemetry persists in the `custom-sets` volume across `deploy/update.sh` rebuilds. Run offline evals with `python -m scripts.eval_misaki` (or `--mode live` with a Gemini key) from `backend/`.

---

## 7. Knowledge Retrieval, Teaching Library and Attribution

- **Umlaut-Aware BM25 + Semantic RRF (`misaki_rag.py`, `misaki_embeddings.py`):** Per-document tokenization folds German `ä/ö/ü ↔ ae/oe/ue`, `ß → ss`, and light plural `-en` stems, boosts title tokens 2x, expands the pre-RRF pool (`limit * 3`), and exposes `compare_vi` Vietnamese contrastive notes on all authored grammar lessons. On direct Gemini, teaching retrieval runs **on demand** via `search_teaching_notes` (reusing the active chat slot for optional 768-dim `gemini-embedding-2` query vectors).
- **Authored Supplementary Notes (`backend/content/misaki_notes.json`):** Ships 13 Satz Stack bilingual notes covering German pronunciation for Vietnamese learners (`ä/ö/ü`, `ei/ie`, `ch`/`sch`/`sp`/`st`, final devoicing, separable verb stress) and the 11 grammar topics not included in the Grimm Grammar bundle.
- **Grimm Grammar Starter Library (`backend/content/misaki_library.json`, CC BY 4.0):** Contains 20 concise English/Vietnamese adaptations grounded in [Grimm Grammar](https://coerll.utexas.edu/gg/) by Zsuzsanna Abrams and contributors (UT Austin / COERLL, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [credits](https://coerll.utexas.edu/gg/gr/credits.html)). Exercises, answer keys, media, navigation, and narratives were omitted; no university endorsement is implied.

| Teaching note | Original reference |
| --- | --- |
| Noun gender · Plurals · Articles | [Genus](https://coerll.utexas.edu/gg/gr/no_02.html) · [Plural](https://coerll.utexas.edu/gg/gr/no_03.html) · [Artikel](https://coerll.utexas.edu/gg/gr/det_01.html) |
| Accusative · Dative · Two-way prepositions | [Akkusativ](https://coerll.utexas.edu/gg/gr/cas_03.html) · [Dativ](https://coerll.utexas.edu/gg/gr/cas_07.html) · [Wechselpräpositionen](https://coerll.utexas.edu/gg/gr/cas_09.html) |
| Negation · Coordination · Subordination | [Negation](https://coerll.utexas.edu/gg/gr/con_02.html) · [Koordinierend](https://coerll.utexas.edu/gg/gr/con_03.html) · [Subordinierend](https://coerll.utexas.edu/gg/gr/con_04.html) |
| Present · Separable · Modals | [Präsens](https://coerll.utexas.edu/gg/gr/v_02.html) · [Trennbar](https://coerll.utexas.edu/gg/gr/v_04.html) · [Modalverben](https://coerll.utexas.edu/gg/gr/vm_01.html) |
| Perfekt · Partizip II · Perfekt mit *sein* | [Perfekt](https://coerll.utexas.edu/gg/gr/vcp_01.html) · [Regelmäßig](https://coerll.utexas.edu/gg/gr/vcp_02.html) · [Unregelmäßig/sein](https://coerll.utexas.edu/gg/gr/vcp_04.html) |
| Questions · Word order | [Fragen](https://coerll.utexas.edu/gg/gr/con_05.html) · [Wortstellung](https://coerll.utexas.edu/gg/gr/con_06.html) |
| Clock time · Weekdays · Months & dates | [Uhrzeiten](https://coerll.utexas.edu/gg/gr/cas_04.html) · [Wochentage](https://coerll.utexas.edu/gg/gr/cas_05.html) · [Monate](https://coerll.utexas.edu/gg/gr/cas_06.html) |

- **Owner-Managed Teaching Library:** Import local PDF/DOCX/TXT/Markdown into `backend/data/misaki_library.json` (preserving paragraph structure; pass `--append` to add/update incrementally) with `python -m scripts.import_misaki_library <files...>` (needs `requirements-rag.txt` for PDFs), and build semantic vectors with `python -m scripts.index_misaki_library`. Removing an owner import never removes the bundled references.
- **Device-Local Memory, Profile and Sync:** Opt-in chat memory (`misaki-memory.js`, max 60 redacted user messages, zero-HTTP `recall_memory()`) stays strictly local to the browser. Structured learner profile (`misaki-profile.js`), reinforcement state (`misaki-reinforcement.js`), Anki SM-2 Word Vault (`misaki-vault.js`), Study Diary (`misaki-diary.js`), and voice/stage preferences sync across devices via `sync.js` (with independent Forget/Delete controls).
- **Built-in A1–A2 Dictionary & Anki SM-2 Deck (`lexicon_api.py`, `lexicon-screen.js`, `misaki-vault.js`):** Exposes all 1,296 structured bilingual entries (nouns, verbs with 6-person present + `Perfekt` + `Präteritum` + frames, adjectives, prepositions, contractions, conjunctions, adverbs, numbers, phrases) via cacheable `GET /api/lexicon` and signed German TTS via `GET /api/lexicon/audio/{entry_id}`. Supports umlaut-/accent-insensitive search across lemmas, inflections, and VI/EN glosses; grammar-aware Anki SM-2 flashcard review (`Again`/`Hard`/`Good`/`Easy` with interval previews, `Space` + `1`–`4` shortcuts, and Anki Desktop TSV export); 1-tap capture from Misaki Word Cards and Article Drill misses (`drill.js`); and automatic leech feedback (`lapses >= 3` → `context.leeches`) so Misaki weaves stubborn words into Roleplay or custom drills.
- **Graded Hören & Lesen Stories (`stories.py`, `stories_de.yaml`, `stories-screen.js`, `stories-store.js`):** 10 strictly Pydantic-validated A1–A2 dialogues and short stories with blind-listening *Hören* mode, interactive *Lesen* tap-to-lookup dictionary integration, sequential audio playback (`0.8×` slow mode via Piper/browser fallback + signed Misaki German PCM), server-verified comprehension quizzes with highlighted evidence lines (`POST /api/stories/{id}/check`), 1-tap Anki saving, cross-device progress sync (`syntaxstack.stories.v1`), and Misaki discussion handoff.
- **Daily Guided Path (`daily-path.js`, `start.js`):** Home-screen 4-step ~10-minute autopilot loop automatically chaining Vocab (Anki due deck or 60s `der/die/das` drill) → Core Grammar (regressed rule, spaced review, or next Satz Rows scene) → Graded Hören/Lesen Story → Active Misaki Output (`transfer_due` Clinic, leech practice, or Roleplay), with automatic step completion hooks and synced daily streak tracking (`syntaxstack.daily.path.v1`). The deck is table-driven: `SM2` holds the scheduler settings, `RATINGS` has one row per button (ease change, pass/fail, interval rule) and drives both grading and the Lexicon's buttons and `1`–`4` keys, `CARD_FIELDS` / `PROGRESS_FIELDS` declare what a card stores and how two devices' copies merge, card keys fold like the server's lexicon ids (lower case, `ß → ss`, so `Straße` saved from chat and from the Dictionary is one card; older `ß` keys are combined on load), and `cardState()` is the one place a card's state is named (`new`, `learning`, `review`, `leech`; the due queue orders them leech → studied → new).

---

## 8. Live Classroom Teacher Co-Pilot

In live classrooms (`backend/app/room_copilot.py`, `frontend/js/rooms.js`), Misaki assists the teacher from the projector dashboard:
- `POST /api/rooms/{code}/copilot` (`X-Teacher-Key` required): summarizes room accuracy, weakest topic, and top 3 misconceptions via `gemini-3.8-flash` (with deterministic offline fallback) without sending any student nicknames or player IDs.
- `POST /api/rooms/{code}/copilot/followup` (`X-Teacher-Key` required): builds a 1-click checker-verified follow-up custom puzzle set from the room's most missed bank puzzles, ready to open in a new classroom or share via `?set=`.

---

## 9. HTTP API Contract Summary

### `POST /api/misaki/chat` and `POST /api/misaki/chat/stream`

Both accept the same request body; `/api/misaki/chat` returns JSON directly, while `/api/misaki/chat/stream` returns `text/event-stream` emitting `event: status` (`{"tool": "..."}`) as internal tools run, followed by `event: done` (the full JSON reply) or `event: error`.

Request fields:
- `messages`: `1..12` items (`{role: "user"|"misaki", text: 1..500 chars}`), ending in `role: "user"`.
- `voice` (default `true`), `voice_language` (`"vi"|"en"|"ja"`), `defer_voice_translation` (`bool`).
- `context` (optional):
  - `level` (`easy|standard`), `weak_topics` (`0..4`), `recent_mistakes` (`bool`), `rows_completed` (`0..40` scene IDs)
  - `profile` (`LearnerProfile`: `goal`, `practice`, `feedback`, `focus_grammar`)
  - `activity` (`ActivitySpec`: roleplay preset/custom, clinic, teach_back, lesson, speaking)
  - `mistake_habits` (`0..8` `{error_group, count, topic?}`), `due_reviews` (`0..6` `{grammar, prep?, verb?, conjunction?}`)
  - `grammar_history` (`0..26` `{key, recent[1..10]}`), `memory` (`0..48` redacted earlier user messages), `leeches` (`0..8` stubborn Word Vault / Anki deck words woven into practice)
  - `reinforcement` (`ReinforcementSnapshot`: device-local `preferred_strategies`, `avoid_strategies`, `explore_strategy`, `strategy_stats` [overall + per-grammar], `transfer_skills`)
  - `puzzle_review`, `rows_review`, `puzzle_request` (`review|follow_up`), `previous_action`

Response fields:
- `text` (`<= 600` chars plain text, URLs stripped, backtick German allowed)
- `source`: `"ai"` | `"canned"` | `"safety"`
- `mood`: `neutral | happy | excited | thinking | worried | sad | shy | dizzy`
- `animation?`: sanitized `{pose, gesture, motion, energy}`
- `strategy?`: whitelisted teaching move (`contrast_pair | hint_first | step_by_step | vi_analogy | inline_drill | word_anchor`)
- `focus_grammar?`: whitelisted German grammar key taught or corrected on this turn
- `action`: `null` or one server-validated action below
- `word_cards?`: up to 2 authoritative lexicon cards (`{kind, word, ..., voice?}`)
- `sentence_checks?`: up to 4 deterministic checker cards (`{sentence, checked, ok, error_group?, grammar_key?, message?, unknown_words?, voice?}`)
- `voice?`: `{ticket, expires, transcript, lang}`

### `POST /api/misaki/reinforce/outcome`

Strictly enum-only, zero-PII endpoint (`204 No Content`, rate-limited to `60/min` per device and `150/min` per IP → `429`) called fire-and-forget when a learner completes a deterministic checker or puzzle check:
- Request: `{mode: "puzzle"|"rows"|"clinic"|"roleplay"|"chat"|"teach_back"|"lesson"|"speaking", grammar?, error_group?, strategy?, passed: bool}` (no free text, no learner IDs).
- Appends one anonymized row to `backend/data/reinforce.sqlite` (`reinforce_store.py`) to feed Levels 3 & 4.

### Validated Actions (`misaki.validate_action`)

| `type` | Fields | Client Behavior |
| --- | --- | --- |
| `inline_puzzle` | `puzzle` (expanded from `puzzle_id` on server; `debug_only = 0`) | Embeds a 1-tap `fill_blank`/`predict_output`/`reply`/`transform` drill inline in chat (or modal button for tile types), persists the answered state across navigation, and triggers a Live2D reaction. |
| `open_grammar_card` | `key` (one of 26 grammar cards) | Opens the bilingual grammar card drawer. |
| `rescue` | `mode` (`rescue\|practice`), `level`, `focus_topic?` | Launches Wort Rescue. |
| `rows` | `level_id` (`d1`–`d19`, auto-redirected if locked) | Opens the Satz Rows scene. |
| `make_puzzle` | `topic`, `idea` (`<= 200`), `from_mistakes?` | Calls `POST /api/misaki/puzzle` (with 1-retry checker self-repair on direct Gemini) and opens the custom set. |
| `retry_puzzle` | `puzzle`, `focus` | Opens standalone practice after a checked review and reports result back to chat. |
| `article_drill` | *(none)* | Opens the 60-second `der`/`die`/`das` drill. |
| `stories` | `story_id?` (validated against `stories_de.yaml`) | Opens the graded A1–A2 Hören & Lesen Stories screen (optionally straight to a specific story). |
| `practice_tray` | *(none)* | Opens mistake-based practice tray. |
| `skills` | *(none)* | Opens the skill map & grammar points screen. |
| `pvp_training` | `misaki` (`1..4`) | Opens 1v1 training duel against Misaki. |
| `review` *(local nudge only)* | *(none)* | Opens spaced review (`Ôn tập`). |

*(Internal model helpers `repeat_offer` and `follow_up_puzzle` resolve on the server into `previous_action` or `make_puzzle`.)*

---

## 10. Environment Variables, Runtime Limits, Safety and Privacy

| Setting | Value / Default | Notes |
| --- | --- | --- |
| `SYNTAX_STACK_GEMINI_API_KEY` | Gemini API key | Enables direct Gemini agent, streaming PCM voice, transcription, semantic embeddings, and Teacher Co-Pilot AI. Key travels only in `x-goog-api-key` header. |
| `SYNTAX_STACK_GEMINI_MODEL` | Optional override | Overrides the direct Gemini text model for all text tasks. |
| `SYNTAX_STACK_VERTEX_*` | Optional paid failover (`PROJECT`, `LOCATION`, `SA_FILE` or `API_KEY`) | Paid Vertex AI failover used *only* after free AI Studio candidates fail transiently (`429`/`5xx`/timeout), with 60 s per-route cooldown (`vertex_auth.py`). |
| `SYNTAX_STACK_TUTOR_URL` + `SYNTAX_STACK_TUTOR_TOKEN` | n8n webhook URL + shared secret | Preferred for single-turn text when both are set; token sent as `X-Syntax-Stack-Token` and signs voice tickets when n8n is primary. |
| `SYNTAX_STACK_REDIS_URL` | Optional Redis URL | Shares daily quotas, `/api/health` counters, rate limits, and 24 h reply cache across restarts. Falls back to process memory on error. |
| `SYNTAX_STACK_TUTOR_DAILY_LIMIT` | Integer, default `500` | Global real outbound calls per local day (resets at local midnight). `0` disables AI and voice completely. Cache hits are free. |
| `SYNTAX_STACK_TUTOR_CLIENT_LIMIT` | Integer, default `40` | Per-device (`X-Device-Id`, hashed) daily limit; accompanied by a `250`/day per-IP ceiling when `X-Device-Id` is present (so shared school Wi-Fi does not starve a class). |
| HTTP pooling | Persistent `httpx.Client` (`16` max conns) + per-loop `httpx.AsyncClient` for TTS | Eliminates per-request TCP+TLS handshakes across sync calls and streaming voice. |
| Concurrency | `_slots = BoundedSemaphore(4)` (re-entrant) + `_media_slots = BoundedSemaphore(4)` + `_live_slots` (`SYNTAX_STACK_LIVE_SLOTS`, default `2`) | Non-blocking (`acquire(blocking=False)` → `canned:busy`). Nested RAG embedding calls inside an active text slot reuse the parent slot and quota unit. Live voice sessions use their own pool so a few long calls cannot block transcription or photos. |
| Timeouts | `20 s` standard calls; `28 s` total (`9 s` primary / `14 s` fallback per step) for multi-step agent; `15 s` copilot; `25 s` read timeout on voice stream; `4 s` embeddings | Frontend waits `30 s` for tutor calls (`TUTOR_TIMEOUT_MS`) and `45 s` for puzzle generation. |
| Reply cache | `128`-entry in-memory LRU (or Redis `24 h` TTL) | Checked *before* RAG enrichment; agent cache keys include `playbook_version` & `rows_completed`, and cache hits re-mint fresh 4 h voice tickets. Audio, transcription, and puzzle repair retries bypass cache. |

### Shared limits and generated modules

Size limits of the Misaki API (message length and count, context list sizes, reply and note lengths, word cards and Check Cards per reply, sentence length, and so on) are defined once in `backend/app/misaki_limits.py`. The request models in `main.py` and the reply builders in `misaki.py`, `misaki_agent.py`, `misaki_speech.py` and `misaki_vision.py` read them; the browser reads a generated copy, so it never sends more than the server accepts or keeps more than the server sends.

| Python source | Generated browser module | Contents |
| --- | --- | --- |
| `backend/app/misaki_limits.py` | `frontend/js/misaki-limits.js` | `LIMITS` |
| `backend/app/misaki_reinforcement.py` | `frontend/js/misaki-reinforcement-vocab.js` | strategies, modes, stages, stage priority, snapshot sizes, grammar keys, error-group map |

After changing either Python file, regenerate with `backend/.venv/Scripts/python.exe backend/scripts/gen_misaki_vocab.py`. Never edit the generated files by hand: `tests/test_misaki_ultimate.py::test_misaki_limits_have_one_source` and `tests/test_misaki_reinforcement.py::test_browser_vocabulary_module_is_generated_from_python_source` fail when they are stale.

### Outcomes and Observability

Every attempt emits one metadata-only INFO log line (never logging prompts, replies, audio, or client IPs):

```text
tutor task=<task> outcome=<ai|cached|canned:not_configured|canned:busy|canned:limit|canned:client_limit|canned:leak|canned:blocked|canned:error> latency_ms=<n>
```

Direct-Gemini agent turns additionally log `misaki_agent steps=<1..3> tools=<n> backend=<aistudio|vertex> model=<model>`. `GET /api/health` exposes `tutor: {configured, provider, calls_today, ai_today, fallback_today, leak_today, blocked_today, limit, client_limit, store}`. Run `python -m scripts.eval_misaki` (`--mode offline` or `--mode live`) from `backend/` to verify safety, checker attribution, RAG recall, and live reply quality.

### Privacy and Defense-in-Depth Guardrails

- **Sent:** Public bank/scene content, learner-selected option/tile IDs rebuilt into German sentences, checker evidence (with unrevealed goals trimmed to structural roles), redacted chat messages (max 12 × 500 chars), learner-reported preferences/habits/due-review keys, optional device-local recalled messages, and aggregate classroom stats (for `room_copilot`).
- **Never sent:** Real names, accounts, emails/phone numbers (redacted to `[đã ẩn]` by `misaki._redact_chat` before provider calls), `X-Device-Id`, client IPs, classroom student nicknames/IDs, or unrevealed solutions (`_tutor_guard` is stripped before serialization).

| Guardrail | Enforcement |
| --- | --- |
| Checker authority | Correctness is computed by `checker.py` before AI runs; nothing reads AI output to change `correct`, `passed`, stars, or scores. |
| Crisis interception | `misaki.is_crisis()` checks the last user message and any `custom_scenario` (accent-insensitive VI/EN/DE/JA patterns) before any AI call → fixed safety reply (`source: "safety"`, helpline `111` in VI, no voice/action/animation). |
| Answer-leak guard | `_provider_context()` trims unrevealed goals; `_leaks_answer()` checks every AI reply (and cache hits!) against the checker and corrected phrases → `canned:leak`. |
| Provider safety | `BLOCK_LOW_AND_ABOVE` across Harassment, Hate Speech, Sexually Explicit, and Dangerous Content → `canned:blocked`. |
| Bounded agent budget | Multi-step agent is capped at `MAX_STEPS = 3`, `MAX_TOOLS_PER_STEP = 4`, `28 s` total deadline (`9 s` primary / `14 s` fallback per step), and **1 quota unit** per user turn. |
| Safe rendering and actions | Plain text rendered via DOM text nodes (`el()`/`richText()`, never `innerHTML`); URLs stripped; every UI action validated against a server whitelist; Live2D stage directions sanitized to 4 safe semantic fields. |

### Frontend Labeling of AI vs. Canned Text

`tutorNote({text, source, context, loading, named})` in `frontend/js/editor.js` renders:
- `source: "ai"` (or `named: true`): `role="group"` block with Misaki's avatar, **MISAKI · GIA SƯ AI** (or **MISAKI**), plain text with backtick German spans, and the AI disclaimer footer.
- `source: "canned"` (not named): muted plain note `<context>: <text>` without an AI badge.
- Chat screen: permanent disclaimer noting AI generation and checker authority, plus personal-data warning under the composer.

### Offline Fallbacks and Live2D Model Setup

- **Without AI (`canned_chat`):** Lazy-computed rule-based Vietnamese/English fallback covers topic practice, article drills, mistake sets, boredom (`pvp_training`), stuck state (`practice_tray`), recommendations, and small talk; Sentence Clinic still runs the full deterministic checker and renders per-sentence Check Cards offline.
- **Live2D Model Assets (DeepSeek-chan):** Illustration/PSD by Kamiya Ryoko; Live2D rigging by 霓虹猫_NeonNeko. Files are **not committed** to git; run `python -I tools/setup_live2d.py <model_folder>` to generate `frontend/live2d/misaki/` (downscaled 2048 px textures, ASCII expression/motion names, portrait fallback). Without the folder, the stage gracefully displays the keycap avatar `"M"`. Production mounts `./frontend/live2d:/app/frontend/live2d:ro` in `compose.yaml`.

---

## 11. Setting Up the Reference n8n Workflow

When running n8n instead of (or in front of) direct Gemini:

1. Import `deploy/n8n-tutor.json` ("Satz Stack Tutor", webhook path `satz-stack-tutor`).
2. Assign Google Gemini (PaLM) API credentials to **Gemini first** and **Gemini 3.7 Flash**, and a Google service account to **Vertex Gemini 3.8 Flash** (updating `YOUR_VERTEX_PROJECT_ID`, or removing the Vertex branch).
3. Configure **Header Auth** (`X-Syntax-Stack-Token`) on the webhook node and set `SYNTAX_STACK_TUTOR_URL` and `SYNTAX_STACK_TUTOR_TOKEN` on FastAPI.
4. Keep `deploy/n8n-tutor.json` republished whenever `tutor_prompts.py` changes (`tests/test_tutor_gemini.py::test_prompts_match_the_n8n_flow` enforces exact sync for `TUTOR`, `MISAKI_CHAT`, and `CHAT_TOOLS`).

Note: `deploy/n8n-tutor.json` sets `saveDataSuccessExecution` and `saveDataErrorExecution` to `none` and routes `coach` and `misaki_chat` to `gemini-3.8-flash` (`maxOutputTokens: 1400` for chat, `512` for tutor hints) with `12 s` per upstream node timeout.

---

## 12. Open Follow-Ups

- **Live AI and speech review (Q2):** Automated suites mock provider HTTP calls; `scripts/eval_misaki.py --mode live` covers live text replies, while systematic listening review of live German/Vietnamese/Japanese TTS remains open.
- **Provider retention (Q3):** Model-provider retention policy is external to this repository.
- **Latency calibration (Q5):** Recalibrate `20 s` / `28 s` provider and `30 s` frontend timeouts against observed p95 after sustained classroom traffic.
- See [open-questions.md](open-questions.md) for the consolidated project backlog.
