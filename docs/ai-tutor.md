# Optional AI Tutor & Runtime Architecture

Misaki is Satz Stack's optional AI tutor, conversational agent, voice presenter, and live-classroom co-pilot.
**The deterministic grammar checker always decides correctness; Misaki only explains, coaches, and proposes verified activities.**
Every AI feature has an authored fallback (`source: "canned"`), so the game remains completely playable offline or over quota.

Code:
- `backend/app/tutor.py` — shared runtime core (HTTP/async pooling, re-entrant split concurrency slots, Flash-Lite + Vertex failover, quotas, cache, leak guard, logging)
- `backend/app/vertex_auth.py` — zero-dependency RS256 OAuth2 token exchange for paid Vertex AI failover
- `backend/app/tutor_prompts.py` — model routing, system prompts, JSON schemas, and chat tool declarations
- `backend/app/misaki.py` & `backend/app/misaki_agent.py` — safety checks, action validation, and the bounded multi-step direct-Gemini agent
- `backend/app/room_copilot.py` — live-classroom Teacher Co-Pilot briefings and verified follow-up sets
- `backend/app/misaki_rag.py` & `backend/app/misaki_embeddings.py` — umlaut-aware BM25 + optional Gemini Embedding 2 retrieval
- `backend/app/misaki_voice.py` & `backend/app/misaki_speech.py` — signed streaming TTS and audio transcription (+ optional pronunciation tips)
- `backend/scripts/eval_misaki.py` — offline deterministic + opt-in live LLM evaluation harness
- `deploy/n8n-tutor.json` — reference n8n webhook workflow (kept in sync by `tests/test_tutor_gemini.py`)

Related: [misaki-chat.md](misaki-chat.md) (full agent, tool, and Live2D specification), [architecture.md](architecture.md),
[validator-and-safety.md](validator-and-safety.md), [api-contract.md](api-contract.md), [operations.md](operations.md).

---

## 1. Shared AI Runtime Architecture

Every AI-backed feature passes through `tutor._run()` (or `tutor.stream_voice()`), which enforces a uniform pipeline of
privacy trimming, caching, non-blocking concurrency control, quotas, answer-leak checking, and structured fallback.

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

### Provider Routing & Model Tiering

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
    Sel -- "No (Direct Gemini primary)" --> Direct["Direct Gemini REST API<br/>(x-goog-api-key header, pooled HTTP)"]
    Sel -- "Yes (n8n mode)" --> N8N["n8n webhook (single-turn)<br/>Gemini first -> 3.7 Flash -> Vertex 3.8"]
    MTTS --> VoiceDirect["Direct Gemini Interactions API<br/>(streamed PCM) or n8n WAV"]
    MEMB --> Direct
  end
```

* `SYNTAX_STACK_GEMINI_MODEL` overrides the direct Gemini text model when set.
* Direct Gemini is required for the **multi-step `misaki_chat` agent loop**, **`room_copilot` AI briefings**, **streaming PCM speech**, **audio transcription**, and **semantic query embeddings**. When only n8n is configured, chat runs in single-turn mode with eager RAG and the synced `CHAT_TOOLS` schema, and transcription/copilot degrade cleanly to typed/canned fallbacks.

---

## 2. Supported Tasks & Request Formats

| Task | Endpoint(s) | Default Model | `maxOutputTokens` | Temp | Cache | Slot Pool | Purpose |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `misaki_chat` | `POST /api/misaki/chat`, `POST /api/misaki/chat/stream` | `gemini-3.8-flash` (`3.5-flash-lite` + Vertex failover) | `1400` | `0.60` | Yes | `_slots` (4) | Bounded 3-step direct-Gemini agent (or single-turn n8n) with 8 local tools, SSE status events, inline cards, and semantic Live2D stage direction. See [misaki-chat.md](misaki-chat.md). |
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

Every standard task envelope (non-agent) is serialized as:

```json
{"task": "<name>", "lang": "vi" | "en", "context": {...}, "content_language": "de"}
```

For `coach`, `explain`, `rematch`, `debrief`, and `misaki_puzzle`, `tutor._run()` automatically enriches `context` with:
- `grammar_cards` (`grammar_cards.summaries()`): `{key, title, rule}` in `lang` (examples and corrected mistakes are omitted to prevent leakage).
- `retrieved_context` (`misaki_rag.retrieve_for_feedback()`): up to 4 teaching excerpts matched from server-side grammar/error evidence (never from unrevealed goals or personal chat memory).

### Gameplay Task Details

- **`explain` (`POST /api/puzzle/{id}/explain`):** Rebuilds the learner's sentence from option/chunk IDs via `bank.check_answer(..., reveal=True)`. With `?coach=true&level=...` ("Hỏi Misaki"), also accepts correct answers and a `previous` attempt; dispatches `explain` when revealed/correct, otherwise `coach`.
- **`rematch` (`GET /api/puzzle/{id}/rematch`):** Selects a verified variant of the same template and tier, returning `{text, source, puzzle}`.
- **`coach` (`POST /api/rows/levels/{id}/hint`, `GET /api/puzzle/{id}/hint?coach=true`):** Re-runs the board on the server. Empty or passing boards return canned hints without calling AI. Unsolved row goals are trimmed to structural roles before leaving the server.
- **`debrief` (`POST /api/rescue/debrief`):** Accepts up to 12 `wrong` and 12 `right` attempt IDs, re-checks each against the bank, selects `focus_topic`, and returns `{text, source, focus_topic}`.
- **`misaki_puzzle` (`POST /api/misaki/puzzle`):** When `from_puzzles` is provided, builds directly from the learner's missed bank puzzle solutions with **no AI call**. Otherwise asks Gemini for 1–4 German sentences + `note`, validates through `custom.create_set()`, performs 1 checker-guided repair retry on direct Gemini if `422` occurs, and falls back to `misaki.AUTHORED[topic]` if still rejected.
- **`room_copilot` (`POST /api/rooms/{code}/copilot`):** Requires `X-Teacher-Key`. Aggregates room accuracy, weakest topic, and top 3 misconceptions from `rooms.teacher_snapshot()`. Never sends student nicknames or player IDs to Gemini. `POST /api/rooms/{code}/copilot/followup` creates a 1-click verified custom puzzle set from the room's most missed bank puzzles (falling back to `misaki.make_puzzle` on the weakest topic).

### Removed Tasks

`teach_back` (old Python task), `predict` (Python output prediction), and editorial `content_review` were removed with the Python content ([api-contract.md](api-contract.md#removed-endpoints)). Note: German **Teach it back** is now a guided activity mode (`context.activity.mode = "teach_back"`) inside `misaki_chat`.

---

## 3. Environment Variables, Pooling and Runtime Limits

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
| Concurrency | `_slots = BoundedSemaphore(4)` (re-entrant) + `_media_slots = BoundedSemaphore(4)` | Non-blocking (`acquire(blocking=False)` → `canned:busy`). Nested RAG embedding calls inside an active text slot reuse the parent slot and quota unit. |
| Timeouts | `20 s` standard calls; `28 s` total (`9 s` primary / `14 s` fallback per step) for multi-step agent; `15 s` copilot; `25 s` read timeout on voice stream; `4 s` embeddings | Frontend waits `30 s` for tutor calls (`TUTOR_TIMEOUT_MS`) and `45 s` for puzzle generation. |
| Reply cache | `128`-entry in-memory LRU (or Redis `24 h` TTL) | Checked *before* RAG enrichment; agent cache keys include `playbook_version` & `rows_completed`, and cache hits re-mint fresh 4 h voice tickets. Audio, transcription, and puzzle repair retries bypass cache. |

### Outcomes & Observability

Every attempt emits one metadata-only INFO log line (never logging prompts, replies, audio, or client IPs):

```text
tutor task=<task> outcome=<ai|cached|canned:not_configured|canned:busy|canned:limit|canned:client_limit|canned:leak|canned:blocked|canned:error> latency_ms=<n>
```

Direct-Gemini agent turns additionally log `misaki_agent steps=<1..3> tools=<n> backend=<aistudio|vertex> model=<model>`. `GET /api/health` exposes `tutor: {configured, provider, calls_today, ai_today, fallback_today, leak_today, blocked_today, limit, client_limit, store}`. Run `python -m scripts.eval_misaki` (`--mode offline` or `--mode live`) from `backend/` to verify safety, checker attribution, RAG recall, and live reply quality.

---

## 4. Privacy, Safety & Cost Controls

### What Is Sent vs. Never Sent

- **Sent:** Public bank/scene content, learner-selected option/tile IDs rebuilt into German sentences, checker evidence (with unrevealed goals trimmed to structural roles), redacted chat messages (max 12 × 500 chars), learner-reported preferences/habits/due-review keys, optional device-local recalled messages, and aggregate classroom stats (for `room_copilot`).
- **Never sent:** Real names, accounts, emails/phone numbers (redacted to `[đã ẩn]` by `misaki._redact_chat` before provider calls), `X-Device-Id`, client IPs, classroom student nicknames/IDs, or unrevealed solutions (`_tutor_guard` is stripped before serialization).

### Defense-in-Depth Guardrails

| Guardrail | Enforcement |
| --- | --- |
| Checker authority | Correctness is computed by `checker.py` before AI runs; nothing reads AI output to change `correct`, `passed`, stars, or scores. |
| Crisis interception | `misaki.is_crisis()` checks the last user message (and `custom_scenario`) before any AI call → fixed safety reply (`source: "safety"`, helpline `111` in VI, no voice/action/animation). |
| Answer-leak guard | `_provider_context()` trims unrevealed goals; `_leaks_answer()` checks every AI reply (and cache hits!) against the checker and corrected phrases → `canned:leak`. |
| Provider safety | `BLOCK_LOW_AND_ABOVE` across Harassment, Hate Speech, Sexually Explicit, and Dangerous Content → `canned:blocked`. |
| Bounded agent budget | Multi-step agent is capped at `MAX_STEPS = 3`, `MAX_TOOLS_PER_STEP = 4`, `28 s` total deadline (`9 s` primary / `14 s` fallback per step), and **1 quota unit** per user turn. |
| Safe rendering & actions | Plain text rendered via DOM text nodes (`el()`/`richText()`, never `innerHTML`); URLs stripped; every UI action validated against a server whitelist; Live2D stage directions sanitized to 4 safe semantic fields. |

---

## 5. How the Frontend Labels AI vs. Canned Text

`tutorNote({text, source, context, loading, named})` in `frontend/js/editor.js` renders:
- `source: "ai"` (or `named: true`): `role="group"` block with Misaki's avatar, **MISAKI · GIA SƯ AI** (or **MISAKI**), plain text with backtick German spans, and the AI disclaimer footer.
- `source: "canned"` (not named): muted plain note `<context>: <text>` without an AI badge.
- Chat screen: permanent footer disclaimer noting AI generation and checker authority, plus personal-data warning under the composer.

---

## 6. Setting Up the Reference n8n Workflow

When running n8n instead of (or in front of) direct Gemini:

1. Import `deploy/n8n-tutor.json` ("Satz Stack Tutor", webhook path `satz-stack-tutor`).
2. Assign Google Gemini (PaLM) API credentials to **Gemini first** and **Gemini 3.7 Flash**, and a Google service account to **Vertex Gemini 3.8 Flash** (updating `YOUR_VERTEX_PROJECT_ID`, or removing the Vertex branch).
3. Configure **Header Auth** (`X-Syntax-Stack-Token`) on the webhook node and set `SYNTAX_STACK_TUTOR_URL` and `SYNTAX_STACK_TUTOR_TOKEN` on FastAPI.
4. Keep `deploy/n8n-tutor.json` republished whenever `tutor_prompts.py` changes (`tests/test_tutor_gemini.py::test_prompts_match_the_n8n_flow` enforces exact sync for `TUTOR`, `MISAKI_CHAT`, and `CHAT_TOOLS`).

Note: `deploy/n8n-tutor.json` sets `saveDataSuccessExecution` and `saveDataErrorExecution` to `none` and routes `coach` and `misaki_chat` to `gemini-3.8-flash` (`maxOutputTokens: 1400` for chat, `512` for tutor hints) with `12 s` per upstream node timeout.

---

## 7. Open Follow-Ups

- **Live AI & speech review (Q2):** Automated suites mock provider HTTP calls; systematic listening review of live German/Vietnamese/Japanese TTS remains open.
- **Provider retention (Q3):** Model-provider retention policy is external to this repository.
- **Latency calibration (Q5):** Recalibrate `20 s` / `28 s` provider and `30 s` frontend timeouts against observed p95 after sustained classroom traffic.
- See [open-questions.md](open-questions.md) for the consolidated project backlog.
