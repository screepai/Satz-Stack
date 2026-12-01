# Optional AI tutor

The optional AI tutor is Misaki. She explains what the grammar checker found, suggests activities, chats
about German, and can read German sentences aloud. The game has authored fallbacks for everything, so it
plays the same when the tutor is unavailable.

Code: `backend/app/tutor.py` (client), `backend/app/tutor_prompts.py` (prompts and request building),
`backend/app/main.py` (what is sent), `deploy/n8n-tutor.json` (a reference n8n workflow). Frontend
labelling: `frontend/js/editor.js: tutorNote`.
Related: [architecture.md](architecture.md), [validator-and-safety.md](validator-and-safety.md) (the checker
and the safety rules), [syntax-rows.md](syntax-rows.md), [misaki-chat.md](misaki-chat.md), [operations.md](operations.md).

## 1. Design in one paragraph

The server decides correctness with the grammar checker, then calls `tutor.feedback(task, context,
fallback)`. With a free concurrency slot, it sends `{task, lang, context, content_language}` to n8n or directly to
Gemini. It validates and caches the reply and returns `{"text": ..., "source": "ai"}`. If the
tutor is unavailable or returns an invalid reply, it returns authored text with `"source": "canned"`.
The in-game tutor panels use the source to distinguish the two. Misaki chat uses one name label and
explains the AI role in its footer. `lang` is `vi` or `en` (the language of the explanation);
`content_language` is always `de` (the language of the examples).

## 2. Gameplay tasks and request formats

The [Misaki chat contract](misaki-chat.md#3-ai-tasks) covers the chat tool calls, speech translation and
playback. They share the runtime limits below.

Every request body is the JSON object `{"task": "<name>", "lang": "en" | "vi", "context": {...}, "content_language": "de"}`
serialised with `ensure_ascii=False` (`tutor.feedback`). The context is built in `main.py` from server-side data
(the stored puzzle row, the re-run board), never copied from what the client says about itself. The learner's
own text reaches the tutor only as a chat message.

The supported tasks are `explain`, `rematch`, `coach`, `debrief`, `misaki_chat`, `misaki_puzzle`,
`misaki_voice_translation` and `misaki_voice` (speech). Any other task is rejected by `tutor_prompts.build_request`.

The evidence fields used below come from the checker (`tutor_evidence`): `sentence` (the learner's sentence),
`goal` (the authored roles; trimmed to roles before the provider sees it while the answer is wrong and not revealed, see
section 5), `passed`, `error_group`, `message` (rule-only unless the solution is revealed),
`phrases` (the breakdown) and `verb_frame` (the lexicon frames for the goal's verb).

### Task `explain`

Endpoint: `POST /api/puzzle/{id}/explain` (Wort Rescue). Body: the same attempt fields as the answer
endpoint (`option_id` or `order`). The server first calls `bank.check_answer(..., reveal=True)`.
A correct answer returns HTTP 422 "This answer is already correct" (except in `coach=true` mode); unknown option
ids and malformed orders are 422 as well. The server rebuilds the learner's sentence from option and chunk ids.

Context (`bank.attempt_context`):

| Key | Value |
| --- | --- |
| `lang` | `"de"` |
| the evidence fields | `sentence`, `goal`, `passed`, `error_group`, `message`, `phrases`, `verb_frame` |
| `prompt` | the puzzle prompt |
| `type` | `fill_blank`, `predict_output`, `parsons` or `find_bug` |
| `choice` | the learner's sentence |
| `diagnosis` | the checker's message for this choice |
| `correct` | whether the choice was right |
| `reference` | the authored explanation, with the mistake note prepended when there is one |
| `solution` | the correct sentence (`solution_code`), or `null` when not revealed |
| `actual_output`, `expected_output` | always `null` (old field names) |

Fallback text: the authored explanation (`result["explanation"]`), or the diagnosis message if that is
empty. The tutor receives the solution here because the learner has already answered wrongly and the
result screen shows it anyway; with `solution: null` the prompt tells her to name the rule, not the answer.

Real fallback response:

```json
{"text": "Sai phần đầu của động từ tách. Mỗi động từ có phần đầu riêng: anrufen, einkaufen, aufstehen, fernsehen. einkaufen tách thành kauft ... ein.",
 "source": "canned"}
```

With `?coach=true&level=...` ("Hỏi Misaki" in solo Wort Rescue) the server also accepts a correct answer
and an optional `previous` attempt, so Misaki can compare an earlier miss with the final answer. The task is
`explain` when the answer is complete (correct or revealed), otherwise `coach`.

### Task `rematch`

Endpoint: `GET /api/puzzle/{id}/rematch?level=beginner|intermediate|advanced`. The server picks a
different verified variant (same template and tier), then asks the tutor for a short bridging
sentence. Context:

| Key | Value |
| --- | --- |
| `lang` | `"de"` |
| `previous_prompt` | prompt of the puzzle just answered |
| `next_prompt` | prompt of the new puzzle |
| `topic` | topic key of the original puzzle |
| `hint` | level 1 hint of the new puzzle |

Fallback: "Thử áp dụng lại quy tắc vừa gặp vào câu đố mới này." Response: the usual `{text, source}` plus
`puzzle` (the public view of the new puzzle for that level). The puzzle is always returned; only the sentence
depends on the tutor. The context does not include the learner's wrong choice.

### Task `coach`

Two endpoints use it.

**Satz Rows:** `POST /api/rows/levels/{id}/hint?level=1..3` with the last attempt `{rows, trace_step?}`. The server
re-runs the board (with a breakdown when `trace_step` is given). If the board is empty or already passes it
returns the canned hint and does not call the tutor. Otherwise the context is:

| Key | Value |
| --- | --- |
| `lang`, evidence fields | the evidence of the first failing row (`sentence`, `goal`, `passed`, `error_group`, `message`, `phrases`, `verb_frame`) |
| `scene_goal` | the scene's goal text |
| `sentences` | the evidence of every row, in board order |
| `correct` | whether the whole board passed |
| `diagnosis` | the checker message of the first failing row (rule-only) |
| `error_row` | zero-based board row of the first failure |
| `hint_level` | the hint level, 1 to 3 |
| `tier` | deprecated duplicate of `hint_level`, kept so existing n8n workflows keep working |
| `reference` | the canned hint text for this level and group (an authored hint the tutor may build on) |
| `current_phrase` | only when `trace_step` was sent: the selected breakdown step `{row, code, scope, bindings, output}` |

The context does **not** include the scene's solution row or which tiles are distractors. Its `goal` of each
unsolved sentence is trimmed to roles before it leaves the server, and the reply is checked against the full goals
(`canned:leak`); see [validator-and-safety.md](validator-and-safety.md#7-threat-model). Fallback:
the canned hint for the board's error group and the requested level. A `trace_step` past the end of the breakdown
is 422 (for failing boards).

**Wort Rescue:** `GET /api/puzzle/{id}/hint?level=n&coach=true`. The context is the German evidence of the puzzle
(`prompt`, `type`, `hint_level`, `reference` = the authored hint). Fallback: the authored hint.

Real shape of a successful response (`level` is added by the endpoint):

```json
{"level": 1, "text": "Giới từ của động từ này là gì? Hãy xem lại mảnh được tô đỏ.", "source": "ai"}
```

### Review after a scene

`POST /api/rows/levels/{id}/hint?level=1` with `review: true` (the "Hỏi Misaki" button after a pass) sends task
`explain` with the same context plus `next_step` ("try another scene" or "review the relevant sentence") and, when
`previous_rows` was a failing board, `previous_attempt`. Fallback: the checker message, plus a suggestion to try
another scene when the board passed.

### Task `debrief`

Endpoint: `POST /api/rescue/debrief` (Wort Rescue, end of a run). Body `{level, mode: "rescue" | "practice",
end_reason: "crash" | "nofit", wrong: [...], right: [...]}` with up to 12 items each
`{puzzle_id, kind, option_id?, order?, line_id?}`. Unknown puzzle ids are skipped; if there is no mistake and no
right answer the answer is 422. Valid attempts are re-checked with `bank.check_answer` to get their diagnosis.
The server counts the topics and picks `focus_topic` (most missed; ties go to the topic seen first). Context (the
client contributes only ids and enums, no free text):

| Key | Value |
| --- | --- |
| `lang` | `"de"` |
| `level`, `mode`, `end_reason` | the enums from the request |
| `topic_counts` | `{topic: n}` in order of first appearance |
| `focus_topic` | the most-missed topic |
| `mistakes` | list of `{topic, type, template_id, prompt, diagnosis, ...evidence}` from the bank (`diagnosis` may be `null`) |
| `correct_topic_counts`, `correct_attempts` | what the learner got right, when `right` was sent |

Fallback: "Ván này bạn sai nhiều nhất ở chủ đề {Tên chủ đề} ({n} lần). Hãy chơi Luyện tập chủ đề này để quen lại
quy tắc trước ván sau." plus, when `end_reason` is `crash`, a note that two wrong answers end a Wort Rescue run.
Response: `{text, source, focus_topic}`.

### Task `misaki_puzzle`
Sent by `POST /api/misaki/puzzle` ([api-contract.md](api-contract.md#misaki-writes-a-puzzle-set)) unless the set is
built from the learner's mistakes. Context: `{topic, idea, level}` plus `voice_language` when speech is wanted.
The prompt asks for one to four German A1 to A2 main-clause sentences, one per line, and a short `note`; the reply is
structured JSON `{sentences, note, speech_text?}`. The server accepts at most four sentences (and at most 2,500
characters), drops a `note` in the wrong language, and then runs the sentences through `custom.create_set`, which
checks every word, sentence and wrong option with the grammar checker. If the tutor is off, over quota or the
sentences are rejected, an authored sentence set for the topic is used (`source: "canned"`). The idea is data, not an
instruction. A set from mistakes uses no AI at all.

### Removed tasks

`teach_back`, `predict` (explain a wrong output prediction) and
the editorial `content_review` task were removed with the Python content, together with their endpoints and
`backend/scripts/review_content.py`. See [api-contract.md](api-contract.md#removed-endpoints).

## 3. What the tutor client expects back

`tutor.request_tutor(url, payload, timeout)` sends:

```
POST <SYNTAX_STACK_TUTOR_URL>
Content-Type: application/json
X-Syntax-Stack-Token: <SYNTAX_STACK_TUTOR_TOKEN>

{"task": "...", "lang": "...", "context": {...}, "content_language": "de"}
```

with `httpx`, `trust_env=False` (so `HTTP_PROXY` and similar variables are ignored), a 20 second
timeout for play-time calls, and `raise_for_status()`.

The reply must be a JSON **object**. `_ask` reads its `text` key and accepts it only if it is a string
whose stripped length is between 1 and 750 characters. The stripped text is returned. Any other key
is ignored (the reference workflow also returns `status`, `error_category`, `finish_reason`,
`provider` and `model`).

```json
{"text": "Hãy xem lại giới từ: warten luôn đi với auf."}
```

With only `SYNTAX_STACK_GEMINI_API_KEY` set, the same request is built in `tutor_prompts.py` and sent to the Gemini
REST API directly; the key travels in the `x-goog-api-key` header, never in a URL.

## 4. Environment variables and runtime limits

| Setting | Value | Notes |
| --- | --- | --- |
| `SYNTAX_STACK_TUTOR_URL` | n8n production webhook URL | Used with the shared token. |
| `SYNTAX_STACK_TUTOR_TOKEN` | the shared secret | Sent as `X-Syntax-Stack-Token`; also signs the speech tickets when n8n is the provider. |
| `SYNTAX_STACK_GEMINI_API_KEY` | server-side Gemini API key | Streams Misaki's speech directly. Also enables the direct tutor when n8n is unset. |
| `SYNTAX_STACK_GEMINI_MODEL` | model name | Overrides the text model of the direct provider. |
| `SYNTAX_STACK_TUTOR_DAILY_LIMIT` | integer, default `500` | Real calls per local day (resets at local midnight; counted in Redis when `SYNTAX_STACK_REDIS_URL` is set, else in process). `0` disables the tutor and voice (always canned, reason `limit`). Cache hits do not count. |
| `SYNTAX_STACK_TUTOR_CLIENT_LIMIT` | integer, default `40` | Real calls per device per local day. The device is the `X-Device-Id` header, hashed; the IP (`CF-Connecting-IP`, else the direct peer) is a second bucket with a fixed ceiling of 250 a day, used only when the request has a device id. Without a device id the 40 count against the IP. Both hashes are kept in memory, or in Redis as hashed `satz:` keys that expire at local midnight. Over either: canned, reason `client_limit`. Cache hits do not count. See [validator-and-safety.md](validator-and-safety.md#6-quotas-and-limits). |
| Request timeout | 20 s (`_call`, both providers) | The browser waits 25 s for tutor calls and 45 s for the Misaki puzzle call. |
| Reply limit | 1 to 750 characters after `strip()` | Violations raise `ValueError` and fall back. Chat text is also cut to 600 characters. |
| Cache | 128-entry LRU keyed by provider URL, language, and payload | Speech audio bypasses the server cache. |
| Concurrency | `BoundedSemaphore(2)` | See below. |

Models used (`tutor_prompts.py`, the same in the n8n workflow): `gemini-3.8-flash` for `coach`, `gemini-3.5-flash-lite`
for the other text tasks, `gemini-3.8-flash-lite-tts` for speech with `gemini-3.8-flash-tts` as the rate-limit
fallback (voice Leda).

`compose.yaml` sets `SYNTAX_STACK_TUTOR_URL` to `http://127.0.0.1:5678/webhook/satz-stack-tutor` unless the host
environment overrides it, and supplies the token and Gemini key from the host environment. When both providers
are configured, n8n handles text and Gemini serves streamed speech.

### Cache

`feedback()` and structured tutor requests share one reply cache. The keys include
the URL, language, and payload, so only an **identical** task and context is served from it. Only successful
replies are cached. Without Redis it is a 128-entry `OrderedDict` per process, with no expiry, cleared on restart.
With `SYNTAX_STACK_REDIS_URL` set it is in Redis (hashed `satz:tutor:cache` keys, 24-hour TTL), so it is shared by
workers and survives restarts; the 128-entry memory cache is used only for calls where Redis fails.

### Redis store

`app/store.py` is optional. It holds the daily quotas (global, device, IP, reserved together in one Lua script so
a call is charged to all or none), the counters shown in `/api/health` and the reply cache. The two concurrency
slots stay per process. On any Redis error the operation uses the in-memory objects instead and a warning is
logged at most every 5 minutes, with no connection details. Memory and Redis counts are separate during an
outage. Setup and details: [operations.md](operations.md#environment-variables).

### Concurrency and non-blocking behaviour

`feedback()` does `_slots.acquire(blocking=False)`. If both slots are in use the call returns the
canned fallback immediately; it never waits in a queue. The slot is released in a `finally` block.
The cache is checked before the slot, so a cache hit never needs a slot. During a tutor call the worker thread of
that request is blocked for up to 20 s (FastAPI runs these endpoints in a thread pool). Streamed speech uses an
asynchronous connection and holds a tutor slot until the stream completes or is cancelled.

### Fallback rules

`feedback()` returns canned text when any of the following is true:

1. No tutor is configured (neither the n8n pair nor the Gemini key).
2. No slot is free (`busy`).
3. The daily limit is reached or is 0 (`limit`), or the device's or IP's limit is reached (`client_limit`).
4. The reply contains the answer before a reveal (`leak`, see section 5), or the provider blocked it or returned
   nothing usable (`blocked`, see section 5).
5. `httpx.HTTPError`, `httpx.InvalidURL`, `ValueError`, `KeyError` or `TypeError` is raised (`error`): timeouts,
   connection errors, any non-2xx status, a body that is not JSON or not an object, `text` missing, not a string,
   empty, or longer than 750 characters.

The reason is logged at WARNING level as `Tutor unavailable (<exception class name>)` and nothing else; no
payloads are logged.

### Usage log and counters

Every attempt logs one INFO line: `tutor task=<task> outcome=<outcome> latency_ms=<n>`, where outcome is `ai`,
`cached` or `canned:<reason>` (`not_configured`, `busy`, `limit`, `client_limit`, `leak`, `blocked`, `error`). The
context and the reply text are never logged. `GET /api/health` returns `tutor: {configured, provider, calls_today,
ai_today, fallback_today, leak_today, blocked_today, limit, client_limit}`. Cache hits are in none of the counters. They reset at local midnight; without Redis they also reset on
restart. `GET /api/health` also has `store: "redis" | "memory"`.

Tests that cover this: `backend/tests/test_tutor.py`, `test_tutor_tasks.py` (evidence built on the server,
fallbacks, quotas for visitors, debrief and rematch), `test_tutor_cost.py` (bad URL, daily cap, counters, cache,
log line), `test_tutor_gemini.py` (the direct provider builds the same prompts and schemas as the n8n file),
`test_tutor_leak.py` (the answer guard), `test_client_limits.py` (device and IP buckets).

## 5. Privacy: what is and is not sent

Sent to the webhook (and from there to the model provider):

- Puzzle content that already exists in the public bank: prompt, the learner's sentence, and for `explain` the
  correct solution and authored explanation.
- What the learner chose: a bank option, an arrangement of bank chunks, or Satz Rows tiles (as the assembled
  sentences).
- The checker's diagnosis: message, error group, row index, the phrase breakdown, the authored goal and the verb's
  frames. While the answer is wrong and not revealed, the goal is trimmed to the subject, the verb and the shape of
  the objects and prepositional phrases (no preposition, no nouns); the server's own copy of the goal stays on the
  server and is used to check the reply.
- Chat: recent messages (at most 12, 500 characters each), the learner's level, weak topic labels derived from
  local mistake history, finished scene ids, and, when a review is requested, the checked attempts.
- Speech synthesis receives the issued transcript: a German sentence, or a reply that can be a translation of the
  text shown in chat.

Not sent: names, accounts, emails, session or device identifiers (the `X-Device-Id` header stays on the game
server), IP addresses (the webhook sees the game server's address), scores, stars, or the full local mistake
history. Learners can still type personal information into the chat; the two measures below reduce that.

Things to be aware of:

- The chat shows a line under the input: "Đừng nhập thông tin cá nhân (tên thật, số điện thoại, địa chỉ)."
  (English: "Don't type personal details (real name, phone number, address)."). The server replaces email
  addresses and phone numbers in the learner's chat messages with `[đã ẩn]` after the crisis check and before the
  provider call (`misaki._redact_chat`). Names and addresses are not matched, so a learner can still type them.
  The proposal's rule is "do not send unnecessary personal data to AI services".
- **Answer guard.** Misaki's prompt forbids giving the answer, and the server checks it. While a row or puzzle is
  wrong and not revealed, a reply that contains a sentence passing the checker against the goal, or the corrected
  phrase, is replaced with the authored text and counted as `canned:leak`
  ([validator-and-safety.md](validator-and-safety.md#5-misaki-safety-rules)).
- **Provider safety settings.** The direct Gemini call and the n8n flow set `BLOCK_LOW_AND_ABOVE` for harassment,
  hate speech, sexually explicit and dangerous content. A blocked or empty reply becomes the authored text and is
  counted as `canned:blocked`.
- `deploy/n8n-tutor.json` sets `saveDataSuccessExecution` and `saveDataErrorExecution` to `none`, so n8n does not
  store execution data for this workflow. What the model provider retains is outside this repository and was not
  checked here.

## 6. Cost controls (what exists)

| Control | Where |
| --- | --- |
| The tutor is only called on an explicit learner action: "Vì sao mình sai?", "Hỏi Misaki", the hint buttons after a check, "Thử lại lỗi này" / "Thử lại Wort Rescue" (rematch), the end-of-run summary, a chat message, "Nghe" | frontend |
| Canned-only when not configured | `tutor.feedback` |
| At most 2 simultaneous provider calls per process; extra requests are answered canned, not queued | `_slots` |
| 128-entry cache for identical requests | `tutor._cache` |
| Daily cap on real calls (`SYNTAX_STACK_TUTOR_DAILY_LIMIT`, default 500) and usage counters in `/api/health` | `tutor.feedback`, `tutor.stats` |
| Per-device daily cap (`SYNTAX_STACK_TUTOR_CLIENT_LIMIT`, default 40) and a per-IP ceiling of 250, device ids and IPs hashed and never logged | `tutor.client_key`, `client_limits.py`, `main._client_ip` |
| Learner chat text can contain instructions aimed at the model. It is only ever rendered as plain text, and the prompt treats it as data | prompts |
| Short replies: 750-character limit in Python; `maxOutputTokens` 512 for tutoring and 700 for chat | `tutor.py`, `tutor_prompts.py` |
| Input limits: 12 chat messages of 500 characters, `debrief` 12 items per list | `main.py` models |
| Model tiering: board coaching uses the larger model, other tasks use the lite model; the n8n workflow tries a second Developer-API model and a paid Vertex model only on quota or availability errors | `n8n-tutor.json` |
| The Python timeout (20 s) is shorter than the reference workflow's worst case (three upstream calls at 12 s each, 36 s in all): when it fires, the game shows authored text | both |

Calls and outcomes are counted and logged (section 4). There is a per-device and per-IP limit as well as the global one.

## 7. How the frontend labels AI versus canned text

Every tutor-backed response carries `source`. `tutorNote({text, source, context, loading, named})` in
`frontend/js/editor.js` renders:

- `source: "ai"` (or `named: true`): a block with the role `group`, an aria-label "Misaki", the Misaki avatar
  badge, the label **MISAKI · GIA SƯ AI** (or **MISAKI** when named), the text, and for AI text a footer line:
  "Do AI tạo, có thể chưa chính xác. Hãy tự kiểm tra bằng nút Kiểm tra."
- anything else (`canned`, not named): a muted plain note, `<context>: <text>`, with no AI label.
- while waiting: the same block with "Misaki đang đọc" and animated dots.

Uses: the explanation under a wrong answer (`puzzle-modal.js`), the rematch intro, each Satz Rows hint (context
"gợi ý N" or "gợi ý N · bước k"), the review after a scene. The text is inserted as text nodes (`richText` turns
`` `German words` `` spans into emphasised text and never uses `innerHTML`), so tutor output cannot inject markup.

The authored pre-answer hint path of Wort Rescue (`GET /api/puzzle/{id}/hint` without `coach`) never uses the
tutor.

## 8. Responsible-AI rules from the proposal and where they are enforced

Source: the proposal's section "Nguyên tắc sử dụng AI có trách nhiệm" and its risk table. The proposal was
written for the Python game; the rules carry over with "checker" in place of "validator".

| Rule | Enforced by | Status |
| --- | --- | --- |
| The checker confirms results; AI does not conclude a sentence is right or wrong | Correctness is computed before the tutor is called and nothing reads the tutor's text to set `correct` / `passed` / stars. The prompts tell the model to keep the checker's result. | In code |
| Say clearly which hints are AI-made | `source` field, `tutorNote` label and footer | In code |
| Encourage learners to think and retry before the next hint | Hints open one level at a time; Wort Rescue hints cost points (x0.9, x0.75, x0.5), Satz Rows hints cap stars; `coach` hints ask for one next step, not a full solution | In code (prompt in `tutor_prompts.py` and `n8n-tutor.json`) |
| Do not send unnecessary personal data | Context contains only game data; no identity exists in the game. Chat shows a notice and redacts emails and phone numbers | In code; names and addresses typed into the chat are not matched (section 5) |
| Limit the number of calls, record cost, provide canned hints when the service fails | Concurrency cap, cache, daily, per-device and per-IP caps, counters and log lines, canned fallback | In code (token cost itself is not recorded) |
| Limit format and length of AI output; keep feedback inside the lesson | 750-character check, plain text, URL stripping, whitelisted actions; scope is set by the prompts | In code and prompts |
| The game must work when the AI API fails or exceeds limits | Fallback on every error path | In code |

## 9. Setting up the n8n side

What the Python code requires of the webhook (any implementation that satisfies this works, n8n is a convention):

1. Accepts `POST` with a JSON body `{task, lang, context, content_language}`; `task` is one of `explain`, `rematch`,
   `coach`, `debrief`, `misaki_chat`, `misaki_puzzle`, `misaki_voice_translation`, `misaki_voice`.
2. Rejects requests that lack the header `X-Syntax-Stack-Token` with the shared secret (a non-2xx status makes the
   game fall back to canned text).
3. Replies within 20 seconds with HTTP 2xx and a JSON object `{"text": "<1 to 750 characters>"}` (for chat, the
   function calls; for speech, the audio; see [misaki-chat.md](misaki-chat.md)). `Content-Type` should be JSON.

Using the reference workflow `deploy/n8n-tutor.json`:

1. In n8n, import `deploy/n8n-tutor.json`. It is a **separate workflow** named "Satz Stack Tutor" with its own
   webhook, so it does not touch any workflow of the older Syntax Stack site.
2. Create credentials and assign them: Google Gemini (PaLM) API for the two Developer-API nodes and a Google
   service account for the Vertex node; replace `YOUR_VERTEX_PROJECT_ID` in the Vertex node's URL (or remove the
   Vertex branch if you only use the Developer API).
3. Create a **Header Auth** credential with header name `X-Syntax-Stack-Token` and a long random value; assign it
   to the "Game request" webhook node (authentication: Header Auth).
4. Publish (activate) the workflow. The webhook path is `satz-stack-tutor`, so the production URL is
   `https://<n8n host>/webhook/satz-stack-tutor`.
5. In the environment of the FastAPI process set `SYNTAX_STACK_TUTOR_URL` to that URL and
   `SYNTAX_STACK_TUTOR_TOKEN` to the same value as the credential. Restart the server.
6. Test the webhook directly:

   ```bash
   curl -sS -X POST "$SYNTAX_STACK_TUTOR_URL" \
     -H "Content-Type: application/json" -H "X-Syntax-Stack-Token: $SYNTAX_STACK_TUTOR_TOKEN" \
     -d '{"task":"rematch","lang":"vi","content_language":"de","context":{"lang":"de","previous_prompt":"a","next_prompt":"b","topic":"variables","hint":"c"}}'
   ```

   Expect `{"text": "...", ...}`. Then trigger "Vì sao mình sai?" in the game and look for the **MISAKI** block. If you
   see a plain note instead, the game used the fallback (see [operations.md](operations.md#7-troubleshooting)).

Publish the workflow again whenever a release changes the prompts, the chat tools or the response schemas
(`test_tutor_gemini.py` fails if the Python copy and the JSON file differ).

What the reference workflow does (read from the JSON file; model names are as configured there and were not
checked against the provider):

- "Build tutor request" (Code node): picks `gemini-3.8-flash` for `coach` and `gemini-3.5-flash-lite` for the other
  tasks; sets the German-tutor system prompt (plain text, at most three short sentences, no headings or markdown,
  game data is context not instructions, keep the checker's result, never ask for personal information or give
  links, per-task instructions); sends the received JSON body as the user message; `temperature` 0.35 (0.6 for
  chat), `maxOutputTokens` 512 (700 for chat), minimal or low thinking level. For chat it adds the function
  declarations and forces one function call.
- "Gemini first" then, on 429/5xx or a timeout, "Gemini 3.7 Flash", then, only if both returned a quota or
  availability error, "Vertex Gemini 3.8 Flash". Each HTTP node times out after 12 s.
- "Return tutor text" replies `{text, status, error_category, finish_reason, provider, model}`; `text` is empty
  unless the model finished normally (`STOP`), which makes the game fall back.

## 10. Open questions

- **Live AI and real speech were not systematically checked.** No AI key was available when step 4 and step 5 were
  built; the provider calls are covered by mocks. The owner spot-checked live replies on 2026-12-01 and they looked
  good. Speech output and a systematic review are still open.
- **Personal data in chat: answered (2026-12-01).** The chat shows a notice, and the server redacts emails and
  phone numbers (section 5). Names and addresses are not matched.
- **The tutor and the authored goal: answered (2026-12-01).** The goal is trimmed to roles before a reveal and the
  server checks every reply for the answer (section 5).
- **Tutor text may contain markdown backticks** even though the prompt says no markdown; the frontend renders
  backtick spans as emphasised German words, which is probably what is wanted.
- **Single process state.** The two slots are per process. Cache, quotas and counters are shared through Redis when
  `SYNTAX_STACK_REDIS_URL` is set and per process otherwise (see section 4 and [architecture.md](architecture.md)).
- **n8n workflow id.** The workflow was renamed and given a new webhook id so it can sit beside the older one;
  the Vietnamese prompts inside still name the game "Satz Stack".

### Grammar cards

Tutor evidence includes relevant `grammar_cards` summaries (`key`, `title`, `rule`) in the learner language. Examples and corrected mistakes are not added. Misaki can propose `open_grammar_card` with required `key` (enum of available card keys), `text`, and `mood`; the validated action is `{"type":"open_grammar_card","key":"weil_dass"}`. Direct Gemini and n8n share this tool schema.
