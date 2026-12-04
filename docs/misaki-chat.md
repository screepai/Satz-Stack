# Misaki: Agent, Guided Practice, Voice & Live2D

Misaki is Satz Stack's interactive German A1–A2 tutor for Vietnamese and English learners. She combines:
- a **bounded multi-step direct-Gemini agent** (`backend/app/misaki_agent.py`) backed by **8 deterministic local tools** (grammar checker, lexicon lookup, bank puzzle picker, grammar cards, hybrid RAG, unlocked scene inspector, habit detective, sentence validator);
- **interactive in-chat cards** (`frontend/js/misaki-cards.js`): authoritative **Word Cards** with German audio, per-sentence **Check Cards**, and 1-tap **Inline Quick-Puzzles**;
- **five guided learning activities** (`backend/app/misaki_learning.py`, `frontend/js/misaki-learning.js`): preset & **custom roleplay**, **Sentence Clinic**, **Teach it back**, **5-minute adaptive lesson**, and **Speaking practice**;
- **streamed multilingual speech** (`misaki_voice.py`, `misaki-voice.js`, `misaki-pcm.js`) with 120 ms first-chunk startup and a 6-clip LRU tab cache; and
- a **semantic Live2D stage director** (`misaki_animation.py`, `misaki-performance.js`, `misaki-stage.js`) driving the DeepSeek-chan rig with 12 curated poses, reactive typing/recording attention, autonomous idle gaze drift, and audio-driven lip sync.

Core rule: **the deterministic checker decides; Misaki only explains, coaches, and proposes server-validated activities.**

Related: [ai-tutor.md](ai-tutor.md) (shared quotas, pooling, n8n), [validator-and-safety.md](validator-and-safety.md),
[misaki-library.md](misaki-library.md) (teaching library attribution), [api-contract.md](api-contract.md),
[frontend.md](frontend.md), [pvp.md](pvp.md).

---

## 1. Multi-Step Agent Architecture

When direct Gemini is active (`SYNTAX_STACK_GEMINI_API_KEY` without n8n), `POST /api/misaki/chat` runs
`misaki_agent.run_chat_agent()` on **`gemini-3.8-flash`** (`thinkingLevel: LOW`, `maxOutputTokens: 1400`) using native
alternating Gemini `user`/`model` turns (`build_contents()`) and a compact `<context>` envelope—avoiding eager RAG/embedding
latency on simple turns.

```mermaid
sequenceDiagram
  autonumber
  actor L as Learner (Browser)
  participant UI as misaki-chat.js / misaki-cards.js
  participant API as FastAPI (main.py + misaki.py)
  participant AG as misaki_agent.py
  participant Tools as Deterministic Local Tools
  participant G as Gemini 3.8 Flash
  participant V as Voice + Live2D Stage

  L->>UI: type or record message
  UI->>V: setAttention(thinking), mood=loading
  UI->>API: POST /api/misaki/chat (messages, context, voice, voice_language)
  API->>API: 1. is_crisis(last + custom_scenario) returns safety reply (no AI)
  API->>API: 2. redact emails/phones and pre-check sentences when mode=clinic
  API->>AG: run_chat_agent() inside 1 tutor._run() slot + 1 quota unit
  loop Up to 3 steps (18 s total deadline, 15 s/step)
    AG->>G: native alternating contents + AGENT_TOOLS + respond (final step: respond only)
    alt Model calls internal tools (1..4 in parallel)
      G-->>AG: model parts (preserving thoughtSignature) + functionCall[]
      AG->>Tools: execute_tool(): check_german / lookup_word / pick_bank_puzzle / ...
      Tools-->>AG: deterministic JSON + capture word_cards / sentence_checks
      AG->>AG: append model parts + functionResponse[] to contents
    else Model calls respond(...)
      G-->>AG: respond (text, mood, animation?, speech_text?, action?)
    end
  end
  AG->>API: validate_chat_reply() + expand inline_puzzle + sanitize animation
  API->>API: attach word_cards, sentence_checks, signed voice ticket
  API-->>UI: JSON reply
  par Fetch and stream voice
    UI->>V: playVoice(ticket) - 120 ms first-chunk PCM + visemes
  and Render UI cards and Live2D stage
    UI->>UI: render text, Check Cards, Word Cards, Inline Puzzle or Action
    UI->>V: setMood(mood) + setPerformance(animation, expectSpeech)
  end
```

### Guardrails & Budget
- **Step & tool caps:** `MAX_STEPS = 3`, `MAX_TOOLS_PER_STEP = 4` (deduplicated per step), `DEADLINE_SECONDS = 18.0`, `STEP_TIMEOUT = 15.0`. On the final step, `allowedFunctionNames: ["respond"]` guarantees clean termination.
- **Single quota & cache unit:** The entire multi-step loop runs inside one `tutor._run()` invocation—spending **1 daily quota unit** and **1 `_slots` concurrency slot**, with cache hits served free.
- **Gemini 3.x thinking continuity:** Exact raw `candidate.content.parts` (including any `thoughtSignature`) are appended untouched to `contents` between tool turns.
- **n8n compatibility:** When `SYNTAX_STACK_TUTOR_URL` + `SYNTAX_STACK_TUTOR_TOKEN` are set, chat runs single-turn through `deploy/n8n-tutor.json` with eager `misaki_rag.retrieve()` and the synced semantic `CHAT_TOOLS` schema.

---

## 2. Internal Agent Tools & Auto-Attached Cards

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
| `check_german` | `sentence` (`<= 140` chars) | `checker.check_sentence()` | Attaches up to 4 `sentence_checks` cards (unless an unrevealed review is active); passing sentences receive signed German `"Nghe"` voice tickets. |
| `lookup_word` | `word` (`<= 60` chars; handles articles, inflections, participles, VI/EN glosses) | `lexicon.load_lexicon()` | Attaches up to 2 `word_cards` with gender/plural/Perfekt/verb-frame metadata and signed German `"Nghe"` tickets. |
| `pick_bank_puzzle` | `grammar?`, `topic?`, `focus_word?` | `puzzles_de.sqlite` (read-only) | Returns puzzle metadata without `solution_code`; pairs with `action: {type: "inline_puzzle", puzzle_id}` to embed a live 1-tap drill. |
| `lookup_grammar` | `key` (26 `KEYS` enum) | `grammar_cards.CARDS` | Returns rule, pattern, examples, and common mistake in `lang`. |
| `search_teaching_notes` | `query` (`<= 200` chars) | `misaki_rag.retrieve()` (cached BM25 + optional Gemini Embedding 2 RRF) | Returns up to 4 grounded lesson/document excerpts (title, source, page, text). Never includes learner memory. |
| `inspect_scenes` | `topic?` | `rows.list_levels()` + `rows_completed` | Returns unlocked `d1`–`d19` scenes plus `next_playable`, preventing locked-scene offers. |
| `diagnose_habits` | *(none; reads learner context)* | `misaki_profile.patterns()`, `rooms.mistake_label()`, `bank.review_label()` | Returns `top_habits`, `recurring_grammar`, `due_reviews`, and a deterministic 3-step `recommended_plan`. |
| `validate_puzzle_sentences` | `sentences` (`1..4` strings) | `custom_gen.make_puzzles()` | Verifies lexicon & grammar coverage before referencing examples. |

---

## 3. Guided Learning Activities

Five tabs above the conversation (`frontend/js/misaki-learning.js`, `backend/app/misaki_learning.py`) start a focused
practice session. During any active activity, the `respond` tool omits `action` so Misaki cannot hijack the session;
she can still invoke internal tools like `check_german`, `lookup_word`, and `lookup_grammar` to ground her feedback.

```mermaid
flowchart TD
  Tabs["Activity Bar (misaki-learning.js)"] --> R["Nhập vai (Roleplay)"]
  Tabs --> C["Sửa câu (Sentence Clinic)"]
  Tabs --> TB["Giải thích lại (Teach it back)"]
  Tabs --> L["Bài học 5 phút (Adaptive Lesson)"]
  Tabs --> SP["Luyện nói (Speaking)"]

  R --> RP1["3 Starter Presets<br/>bakery · tickets · directions<br/>(3 goals each)"]
  R --> RP2["Custom Scenario (custom_scenario)<br/>Any learner A1–A2 situation<br/>(crisis-checked before AI)"]
  C --> CL["Optional grammar focus<br/>Server pre-checks 1–4 sentences<br/>with check_sentences_batch()"]
  CL --> CLCard["Renders Check Cards<br/>(works online & offline) +<br/>1-click Sửa lại revision loop"]
  TB --> TBC["26 bilingual grammar cards<br/>Advisory explanation feedback +<br/>optional checked bank puzzle"]
  L --> LS["Step 1: Due review / warm-up puzzle<br/>Step 2: Teach-back explanation<br/>Step 3: Final challenge puzzle<br/>(only 1st puzzle tries affect progress)"]
  SP --> Rec["15 s MediaRecorder -> POST /api/misaki/transcribe<br/>Editable transcript -> explicit Send<br/>(advisory feedback, no pronunciation score)"]
```

- `GET /api/misaki/activities` returns localized presets, all 26 grammar cards, and `speaking_available`.
- `context.activity` shapes validated by `ActivitySpec`:
  - `{mode: "roleplay", scenario: "bakery"|"tickets"|"directions", step: 0..2}`
  - `{mode: "roleplay", custom_scenario: "<1..120 chars>", step: 0..2}`
  - `{mode: "clinic", grammar?: "<card key>"}`
  - `{mode: "teach_back", grammar: "<card key>", step?: 0..2}`
  - `{mode: "lesson", grammar: "<card key>", step: 0..2}`
  - `{mode: "speaking"}`
- `POST /api/misaki/transcribe` accepts `{audio: "<base64>", mime: "audio/webm|ogg|mp4|wav"}` (350 KB route body cap; 256 KB decoded cap with container magic-byte validation; direct Gemini Flash-Lite on `_media_slots`; uncached and unlogged; returns `503` with typed fallback when unavailable).

---

## 4. Live2D Semantic Stage Director, Presence & Voice

Rather than asking Gemini to output 21 raw Cubism rig floats (which caused joint guesswork, mood double-stacking, and
fatal validation fallbacks), Gemini selects **4 compact semantic fields** on any reply (including action offers). The
browser maps them deterministically onto verified DeepSeek-chan rig parameters.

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

### Reactive Presence & Accessibility
- **Typing / recording / thinking attention:** `stage.setAttention()` gently tilts toward the composer while typing (relaxing after `1.8 s`), leans in eagerly while recording audio, and glances up while waiting for Gemini.
- **Autonomous idle gaze:** After `3.5 s` without pointer input (and on touch devices), smooth multi-sine gaze drift keeps Misaki alive without fighting desktop mouse tracking.
- **`prefers-reduced-motion`:** Preserves facial expressions and safe toggles (such as `professor` glasses) while suppressing head/body lean, idle gaze drift, arm motions, and waving.

### Streaming Speech Playback
- Every chat reply requests a signed speech ticket (`voice: true` by default; `voice: false` supported for text-only API clients). Tickets expire in `4 h` and bind `(text, lang, translate_to?)` with HMAC-SHA256.
- `misaki-chat.js` overlaps voice fetching with DOM rendering. `misaki-pcm.js` flushes the first 24 kHz mono PCM chunk at **`120 ms`** (using a `240 ms` cushion only on mid-stream underruns), and `misaki-voice.js` keeps a **6-clip LRU cache** in tab memory for instant 0 ms replay.
- `POST /api/puzzle/{id}/answer`, `POST /api/rows/levels/{id}/run`, `word_cards`, and passing `sentence_checks` attach German (`lang: "de"`) `"Nghe"` tickets played via `frontend/js/sentence-voice.js`.

---

## 5. HTTP API Contract Summary

### `POST /api/misaki/chat`

Request fields:
- `messages`: `1..12` items (`{role: "user"|"misaki", text: 1..500 chars}`), ending in `role: "user"`.
- `voice` (default `true`), `voice_language` (`"vi"|"en"|"ja"`), `defer_voice_translation` (`bool`).
- `context` (optional):
  - `level` (`easy|standard`), `weak_topics` (`0..4`), `recent_mistakes` (`bool`), `rows_completed` (`0..40` scene IDs)
  - `profile` (`LearnerProfile`: `goal`, `practice`, `feedback`, `focus_grammar`)
  - `activity` (`ActivitySpec`: roleplay preset/custom, clinic, teach_back, lesson, speaking)
  - `mistake_habits` (`0..8` `{error_group, count, topic?}`), `due_reviews` (`0..6` `{grammar, prep?, verb?, conjunction?}`)
  - `grammar_history` (`0..26` `{key, recent[1..10]}`), `memory` (`0..48` redacted earlier user messages)
  - `reinforcement` (`ReinforcementSnapshot`: device-local `preferred_strategies`, `avoid_strategies`, `explore_strategy`, `strategy_stats`, `transfer_skills`)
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
- `sentence_checks?`: up to 4 deterministic checker cards (`{sentence, checked, ok, error_group?, message?, unknown_words?, voice?}`)
- `voice?`: `{ticket, expires, transcript, lang}`

### `POST /api/misaki/reinforce/outcome`

Strictly enum-only, zero-PII endpoint (`204 No Content`) called fire-and-forget when a learner completes a deterministic checker or puzzle check:
- Request: `{mode: "puzzle"|"rows"|"clinic"|"roleplay", grammar?, error_group?, strategy?, passed: bool}` (no free text, no learner IDs).
- Appends one anonymized row to `backend/data/reinforce.sqlite` (`reinforce_store.py`) to feed Levels 3 & 4.

### Validated Actions (`misaki.validate_action`)

| `type` | Fields | Client Behavior |
| --- | --- | --- |
| `inline_puzzle` | `puzzle` (expanded from `puzzle_id` on server) | Embeds a 1-tap `fill_blank`/`predict_output` drill inline in chat (or modal button for tile types); triggers Live2D reaction on answer. |
| `open_grammar_card` | `key` (one of 26 grammar cards) | Opens the bilingual grammar card drawer. |
| `rescue` | `mode` (`rescue\|practice`), `level`, `focus_topic?` | Launches Wort Rescue. |
| `rows` | `level_id` (`d1`–`d19`, auto-redirected if locked) | Opens the Satz Rows scene. |
| `make_puzzle` | `topic`, `idea` (`<= 200`), `from_mistakes?` | Calls `POST /api/misaki/puzzle` (with 1-retry checker self-repair on direct Gemini) and opens the custom set. |
| `retry_puzzle` | `puzzle`, `focus` | Opens standalone practice after a checked review and reports result back to chat. |
| `article_drill` | *(none)* | Opens the 60-second `der`/`die`/`das` drill. |
| `practice_tray` | *(none)* | Opens mistake-based practice tray. |
| `skills` | *(none)* | Opens the skill map & grammar points screen. |
| `pvp_training` | `misaki` (`1..4`) | Opens 1v1 training duel against Misaki. |
| `review` *(local nudge only)* | *(none)* | Opens spaced review (`Ôn tập`). |

*(Internal model helpers `repeat_offer` and `follow_up_puzzle` resolve on the server into `previous_action` or `make_puzzle`.)*

---

## 6. 4-Level Verifier-Gated Recursive Self-Reinforcement

Misaki never grades her own prose or feeds raw chat outputs back into RAG. Instead, all four reinforcement loops are strictly gated by the deterministic German checker (`checker.py`) and puzzle answers:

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

- **Level 1 — Strategy Bandit (`frontend/js/misaki-reinforcement.js`, `backend/app/misaki_reinforcement.py`):** Misaki tags teaching moves (`contrast_pair`, `hint_first`, `step_by_step`, `vi_analogy`, `inline_drill`, `word_anchor`) and `focus_grammar`. Subsequent checker/puzzle passes/fails update decayed Beta-Bernoulli weights (`max_tries = 24`) to compute `preferred_strategies`, `avoid_strategies`, and `explore_strategy` per learner.
- **Level 2 — Recursive Mastery & Cross-Mode Transfer (`misaki-reinforcement.js`, `diagnose_habits()`):** Tracks outcomes across `puzzle`, `rows`, `clinic`, and `roleplay` with a 14-day confidence half-life. Skills proved only in passive puzzles enter `transfer_due` until verified in productive free-write (`clinic`/`roleplay`) or delayed (>24 h) checks; any later miss re-opens the skill as `regressed`.
- **Level 3 — Verifier-Gated Content Flywheel (`reinforce_store.py`, `reinforce_flywheel.py`, `scripts/reinforce_flywheel.py`):** Mines anonymized struggle clusters from `reinforce.sqlite`, proposes targeted contrast drills (offline cards or Gemini), and enforces 4 deterministic gates (valid target sentence, playable `custom_gen` puzzle, genuinely invalid `contrast_wrong`, clean bilingual tips) before promoting to `backend/content/verified_drills.yaml` (retrieved automatically by `misaki_rag.py`).
- **Level 4 — Offline Playbook Evolution (`misaki_playbook.py`, `reinforce_evolve.py`, `scripts/reinforce_evolve.py`):** Reflects on anonymized struggle gaps & strategy win rates, proposes bounded rules for `backend/content/misaki_playbook.yaml`, evaluates safety/anti-injection/invariant/budget gates against the baseline, and promotes only strict score winners (`--promote`). Safety, crisis, answer-leak, and checker-authority rules remain immutable in `tutor_prompts.py`.
- **Docker Production Persistence:** `Dockerfile` ships `misaki_playbook.yaml`, `verified_drills.yaml`, and both offline CLIs into the runtime image and sets `SYNTAX_STACK_REINFORCE_DB=/var/lib/syntax-stack/reinforce.sqlite` so anonymized telemetry persists in the `custom-sets` volume across `deploy/update.sh` rebuilds. Run offline dry-runs on the server via `docker compose exec game python -m scripts.reinforce_flywheel` or `docker compose exec game python -m scripts.reinforce_evolve` (from `backend/` or with `PYTHONPATH=/app/backend`). Direct Gemini multi-step agent mode (with Level 1 strategy tagging & Level 4 playbook) is active whenever `SYNTAX_STACK_GEMINI_API_KEY` is set and `SYNTAX_STACK_TUTOR_TOKEN` is unset.

---

## 7. Knowledge Retrieval, Memory & Learner Profile

- **Cached BM25 + Semantic RRF (`misaki_rag.py`, `misaki_embeddings.py`):** Per-document tokenization is memoized via `@lru_cache` (`_doc_counts`, 4,096 entries). On direct Gemini, teaching retrieval runs **on demand** via `search_teaching_notes` (combining BM25 + optional 768-dim `gemini-embedding-2` SQLite index via reciprocal-rank fusion, 4 s timeout, 60 s outage cooldown). On n8n single-turn mode and gameplay feedback tasks (`coach`, `explain`, `rematch`, `debrief`, `misaki_puzzle`), retrieval runs automatically from server evidence.
- **Bundled & Owner Teaching Library:** Ships with 20 CC BY 4.0 Grimm Grammar bilingual notes in `backend/content/misaki_library.json` ([misaki-library.md](misaki-library.md)). Owners can import PDF/DOCX/TXT/Markdown into `backend/data/misaki_library.json` via `backend/scripts/import_misaki_library.py` and build vectors with `backend/scripts/index_misaki_library.py`.
- **Device-Local Memory & Profile:** Opt-in chat memory (`misaki-memory.js`, max 60 redacted user messages, zero-HTTP `recall_memory()`) and explicit learner preferences (`misaki-profile.js`, `goal`/`practice`/`feedback`/`focus_grammar`) stay on-device with independent Forget/Delete controls.

---

## 8. Live Classroom Teacher Co-Pilot

In live classrooms (`backend/app/room_copilot.py`, `frontend/js/rooms.js`), Misaki assists the teacher from the projector dashboard:
- `POST /api/rooms/{code}/copilot` (`X-Teacher-Key` required): summarizes room accuracy, weakest topic, and top 3 misconceptions via `gemini-3.8-flash` (with deterministic offline fallback) without sending any student nicknames or player IDs.
- `POST /api/rooms/{code}/copilot/followup` (`X-Teacher-Key` required): builds a 1-click checker-verified follow-up custom puzzle set from the room's most missed bank puzzles, ready to open in a new classroom or share via `?set=`.

---

## 9. Offline Fallbacks, Safety & Live2D Model Setup

- **Without AI (`canned_chat`):** Lazy-computed rule-based Vietnamese/English fallback covers topic practice, article drills, mistake sets, boredom (`pvp_training`), stuck state (`practice_tray`), recommendations, and small talk; Sentence Clinic still runs the full deterministic checker and renders per-sentence Check Cards offline.
- **Safety:** `misaki.is_crisis()` runs before any AI call on both the latest user message and any `custom_scenario` (accent-insensitive VI/EN/JA crisis patterns → fixed helpline reply `source: "safety"`, no voice, no action, no animation). Emails and phone numbers are redacted to `[đã ẩn]` before leaving the server.
- **Live2D Model Assets (DeepSeek-chan):** Illustration/PSD by Kamiya Ryoko; Live2D rigging by 霓虹猫_NeonNeko. Files are **not committed** to git; run `python -I tools/setup_live2d.py <model_folder>` to generate `frontend/live2d/misaki/` (downscaled 2048 px textures, ASCII expression/motion names, portrait fallback). Without the folder, the stage gracefully displays the keycap avatar `"M"`. Production mounts `./frontend/live2d:/app/frontend/live2d:ro` in `compose.yaml`.
