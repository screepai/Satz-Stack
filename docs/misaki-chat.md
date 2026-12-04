# Chat with Misaki

The live chat supports game recommendations, German practice, checked attempt reviews, and streamed speech.
Misaki also reads correct German sentences aloud from the puzzle panel and the Satz Rows result ("Nghe").

A screen where the learner talks to Misaki, the game's AI character, drawn as a Live2D model. She is a
German tutor for Vietnamese learners at A1 to A2. She asks what is troubling them (a case, an article, word
order, a mistake that keeps coming back, being bored or stuck) and either **explains** or **recommends**
something already in the game: Wort Rescue practice on a topic, one of the five Satz Rows scenes, practice by
mistakes, the skill map, the der/die/das drill, or a practice duel with Misaki. She can also **write a custom puzzle
set** (a few German sentences that the checker verifies, as in "Tạo câu đố từ câu"), on a topic or from the
learner's recent mistakes (section 2, "Puzzle sets"). The Python "make a puzzle" feature was removed in step 5 and
this one replaces it.

The project principle still holds: **the checker decides, the AI explains.** Misaki never decides whether a
German sentence is right. Every action she proposes is checked against a fixed whitelist on the server.

Related: [ai-tutor.md](ai-tutor.md) (quota, fallback, n8n), [validator-and-safety.md](validator-and-safety.md),
[frontend.md](frontend.md), [pvp.md](pvp.md) (Misaki the character).

## Guided learning activities

Four controls above the conversation start a fresh activity:

- **Roleplay:** bakery, train tickets and directions, each with three authored goals and optional German
  examples. The learner advances after a reply. Goals are practice prompts, not graded achievements.
- **Teach it back:** choose one of the 26 bilingual grammar cards and explain an example in your own words.
  Misaki compares the explanation with the server-owned rule. Feedback is advisory; an optional bank puzzle
  provides a checked result.
- **5-minute lesson:** one due grammar review (or a warm-up), a teach-back question and a different final
  puzzle on a weak grammar rule. Five minutes is an estimate. Only the first checked answer to each puzzle
  enters the recap and grammar history; explanation quality never changes scores. Closing an unanswered
  puzzle leaves the current step ready to resume. Activity state lasts until a new activity/chat or reload.
- **Speaking practice:** record German or type a sentence, review/edit the transcript and explicitly send it.
  Conversation feedback does not score pronunciation. A secure browser with MediaRecorder and microphone
  permission is required for recording; typed practice remains available.

`GET /api/misaki/activities` returns localized scenarios, cards and `speaking_available`. Chat requests may
include `context.activity`: `{mode:"roleplay", scenario:"bakery", step:0}`, `{mode:"teach_back", grammar:"dativ"}`,
`{mode:"lesson", grammar:"dativ", step:0}` or `{mode:"speaking"}`. Unknown keys, rules and steps are rejected.
The server rebuilds rule/goal context from its catalog, runs the crisis check first, and accepts only reply
tool calls during activities. Authored guidance remains available when the tutor is unavailable.

`POST /api/misaki/transcribe` accepts `{audio:"<base64>", mime:"audio/webm"}` (also ogg/mp4/wav). The browser
stops at 15 seconds; the server enforces a 256,000-byte decoded cap and validates the container signature.
This route alone has a 350,000-byte JSON body cap; other routes retain their existing limits. A direct
`SYNTAX_STACK_GEMINI_API_KEY` enables transcription, using the default Flash Lite model and the shared tutor
quota/concurrency slot. n8n-only setups keep typed practice. Bad clips return 422; unavailable transcription
returns 503 with typed fallback. Success returns `{transcript, source:"ai"}`; silence can return an empty string.

Audio is held in browser memory and sent to Gemini for transcription, without application persistence,
response caching or audio content logging. Cancelling, hiding the tab or leaving chat stops the microphone;
pending transcription is aborted and late results ignored. Only a transcript explicitly sent as a chat
message enters normal chat history, optional memory and tutor request caching. Same-origin microphone
permission is allowed by Permissions-Policy; camera and other existing restrictions remain in place.

## 1. Scope

- **In:** German A1 to A2 (articles and gender, cases after prepositions and verbs, conjugation, verbs with a
  fixed preposition, verb-second word order, separable and modal verbs) and game troubles; light mood ("I'm
  bored", "this is hard", "I keep failing"). She answers in the language of the request (`vi` or `en`) and keeps
  German examples in German.
- **Out:** counselling. Anything that reads as a serious personal or safety issue gets a fixed, authored reply
  that points to a trusted adult or a helpline (section 5), with no AI call.
- Misaki only proposes things that exist in the game: Wort Rescue (rescue / practice, level, focus topic), Satz
  Rows scenes `d1` to `d19`, practice by mistakes, the skill map, the article drill, a custom puzzle set, and PvP
  training with Misaki.

## 2. API

### `POST /api/misaki/chat`

Request:

```json
{
  "messages": [
    {"role": "misaki", "text": "Chào bạn! Hôm nay bạn đang vướng chỗ nào?"},
    {"role": "user", "text": "Mình hay nhầm Akkusativ và Dativ"}
  ],
  "context": {"level": "easy", "weak_topics": ["conditions"], "rows_completed": ["d1"]}
}
```

- `messages`: 1 to 12 items, the last one has `role: "user"`. `role` is `user` or `misaki`, and `text`
  is 1 to 500 characters. The browser keeps chat history for the current tab. The tutor can cache
  recent requests and replies in memory.
- `voice`: boolean, default `true`. Every app reply requests a voice ticket when speech is available.
  `false` remains accepted for older text-only API clients; the app has no voice-off mode.
- `voice_language`: optional `"vi"`, `"en"`, or `"ja"` with `voice: true`. The voice selector in the chat header is
  saved in the browser. Written replies always use the game's language (`X-Lang`).
- `rehearsal`: accepted for old clients and ignored. The presenter rehearsal demo (prerecorded Python audio) was
  removed.
- `context` is optional and is a hint only. `level` is a `Level`, `weak_topics` holds 0 to 4 topics (from the
  learner's own local mistake history), and `rows_completed` lists finished scene ids (0 to 40), so Misaki does not
  offer a locked scene.
- `context.puzzle_review` and `context.puzzle_request` (`review` or `follow_up`), `context.previous_action`: the
  server still supports them. `puzzle_review` holds up to eight recent submissions of Wort Rescue puzzles
  (`puzzle_id`, `option_id` or `order`, `reveal`). With a `set_id` (8 characters) the attempts are at the `c-` puzzles
  of a set that Misaki made (any other custom set answers 422); without one they are Wort Rescue bank puzzles. The
  server re-checks each submission against the stored puzzle and gives Misaki the verdict, the learner's sentence
  and the diagnosis. The client sends it for sets Misaki made and when a learner asks about a checked solo
  Wort Rescue answer. The learner can return to the game from the chat.
- `context.rows_review` holds `level_id`, `rows`, and optionally `previous_rows` from a built-in Satz Rows scene.
  The server rechecks the board before explaining a failed row or comparing it with the corrected row.
- `context.memory` contains up to 48 older learner messages (1–500 characters each). It is optional and
  request-local. `context.grammar_history` holds up to 26 `{key, recent}` records, with 1–10 outcomes
  (`0` or `1`) per grammar point. These are learner-reported background, not checked verdicts.

Response:

```json
{
  "text": "Mit luôn đi với Dativ, nên ta nói mit dem Bus. Thử vài câu về Cách & giới từ nhé?",
  "source": "ai",
  "mood": "thinking",
  "action": {"type": "rescue", "mode": "practice", "level": "easy", "focus_topic": "conditions"}
}
```

- `source`: `ai`, `canned` (no AI, the rule-based reply in section 4) or `safety` (section 5).
- `mood`: one of `neutral`, `happy`, `excited`, `thinking`, `worried`, `sad`, `shy`, `dizzy`. Anything else becomes
  `neutral`.
- `text`: at most 600 characters, plain text, inline `German words` in backticks allowed, URLs stripped.
- `action`: `null` for a `reply` tool call or exactly one of the shapes below for a game tool call. The server
  validates the tool and its arguments. Malformed calls or actions targeting a different topic from the learner's
  request use the authored fallback.
- `voice`: optional `{ticket, expires, transcript, lang}`. The ticket authorizes speech for that reply, `expires` is
  a Unix timestamp in seconds, `transcript` is the spoken text, and `lang` is the speech language (`vi`, `en` or `ja`).

| `type` | Extra fields | Client does |
| --- | --- | --- |
| `rescue` | `mode`: `rescue` or `practice`; `level`: Level; `focus_topic`: topic or null | `startGame(...)` |
| `rows` | `level_id`: an existing scene id (`d1` to `d19`) | `openLevel(id)` |
| `practice_tray` | none | `showPractice()` |
| `skills` | none | `openSkills()` |
| `pvp_training` | `misaki`: 1 to 4 | opens 1v1 with Misaki in training mode at that level |
| `article_drill` | none | `openDrill()`: the 60-second der/die/das drill |
| `make_puzzle` | `topic`, `idea` (at most 200 characters), optional `from_mistakes: true` | calls `POST /api/misaki/puzzle`, then opens the set in the custom-set screen |
| `retry_puzzle` | `puzzle`: one public bank puzzle; `focus`: the checked grammar point and any governing word | opens standalone practice and brings checker feedback back to the chat |

The topic keys in `focus_topic` are the internal ones: `variables` (Mạo từ), `conditions` (Cách & giới từ), `loops`
(Động từ), `functions` (Trật tự câu). The client shows the validated action as one keycap button under Misaki's
bubble. A player click starts the activity. The tool call supplies the action, and the app supplies the button
label. The model's tool call `follow_up_puzzle` offers a puzzle set on the topic of the checked attempt.
`repeat_offer` repeats the previous action when the learner accepts it. A checked game review can offer one
`retry_puzzle` on the diagnosed rule. It uses a different bank sentence that keeps the governing preposition,
verb, or conjunction when the checker identified one.

**Spaced follow-up.** A recognized grammar miss in solo Wort Rescue, a built-in Satz Rows scene, or a set
Misaki made adds one review for the next day. Misses of the same rule share an item. When it is due,
`POST /api/misaki/review-puzzle` returns a fresh bank puzzle and a localized rule label. The client sends
the checked focus, the original puzzle ID or scene row, and up to four IDs of recent examples to exclude.
The delayed review records one unaided attempt. Correct results extend the normal review interval, and a
miss brings the rule back the next day. The chat can use the latest result to suggest focused practice.

**Puzzle sets.** `make_puzzle` shows the button "Viết câu đố cho mình" (or "Ôn lại lỗi sai của mình" with
`from_mistakes`). A click sends `POST /api/misaki/puzzle` ([api-contract.md](api-contract.md#misaki-writes-a-puzzle-set)).
With `from_mistakes` the client sends the ids of up to five bank puzzles it recently got wrong
(`from_puzzles`; no request at all when there are none, and Misaki says so); the server turns their solutions into
a set. Otherwise the tutor (task `misaki_puzzle`) proposes up to four sentences and the server uses authored
sentences when it cannot. The server never trusts the sentences: `custom.create_set` verifies each one and every wrong
option with the checker, so the AI cannot make a wrong puzzle. A learner click is needed; the set is not started
by the model. Once a day, while spaced reviews are due, her chat greeting adds a local nudge ("Hôm nay có N câu
cần ôn. Ôn luôn nhé?") with a local-only "Ôn ngay" button that starts "Ôn tập"; no API call is made for it.

In solo Wort Rescue and Satz Rows, **Hỏi Misaki** uses the current puzzle or board for hints and the checked
attempt for explanations. The run summary features one practice topic. Satz Rows can compare a correct board with
the previous failed board.

### Sentence tickets and `POST /api/misaki/voice`

Correct German sentences carry their own voice tickets, with the same signature as chat replies:

- `POST /api/puzzle/{id}/answer` adds `sentence_voice` when the answer is correct or `reveal` is true;
- `POST /api/rows/levels/{id}/run` adds `sentence_voice` to every correct row.

```json
{"ticket": "<signed string>", "expires": 1796000000, "transcript": "Ich warte auf den Bus.", "lang": "de"}
```

The transcript is the server's authored solution sentence, never client text. Tickets are omitted when voice is not
configured or the tutor daily limit is zero. Issuing one does not call TTS and spends no quota; playing it does.
The web client shows a "Nghe" button (`sentence-voice.js`) that sends only the ticket.

### Listening to a reply

Misaki reads generated chat replies, German sentences and checked reviews aloud. New generated replies play
automatically; text remains visible. The selector remembers Vietnamese, English or Japanese separately from the
game's text language. Previous Voice off/autoplay settings no longer disable this behavior. The game-wide mute
stops playback. Replies still carry speech tickets while muted, but synthesis and any deferred translation wait
until playback is requested, so muted replies do not spend a TTS call. German examples remain German in spoken explanations.

When the voice language differs from the text language, the tutor can include a spoken translation with its reply
(`speech_text`). If the translation is missing or unusable, the web client requests a signed ticket that lets the
server translate when the audio is requested (`defer_voice_translation: true`). Safety replies are text-only.

The browser sends `{ticket, stream: true}` to `POST /api/misaki/voice`. The signed ticket expires after four hours
and limits speech to the issued transcript and language (`lang` is part of the signature; old tickets without a
language stay readable until they expire). With a server-side `SYNTAX_STACK_GEMINI_API_KEY`, the endpoint streams
24 kHz, 16-bit little-endian mono PCM (`application/octet-stream`). A request without streaming, or an installation
without the direct key, receives a WAV through its configured tutor. Gemini 3.8 Flash-Lite TTS uses the Leda voice,
with Gemini 3.8 Flash TTS as the rate-limit fallback. Speech shares the tutor's quotas. Real pronunciation has not
been listened to yet (no AI key was available locally); the tests mock the speech provider.

The browser shows the reply and its action when they arrive. It buffers about 300 ms of audio before starting
playback and cancels autoplay if audio fails or takes longer than 15 seconds to start. While audio plays, the
current phrase is highlighted with estimated timing from the clip and transcript.

The browser estimates vowel shapes from the speech audio and blends the rig's mouth opening, form, pucker and funnel
during playback. The current expression takes over when playback ends. Sending a new message or leaving the playback
screen stops the clip. The speaker button stops or replays the reply, with the most recent completed clip cached in
the tab.

### Gemini-directed semantic expression

Chat replies (including action offers) may optionally return `animation` with four compact semantic fields:
`pose` (`default`, `curious`, `encourage`, `celebrate`, `explain`, `professor`, `playful`, `surprised`,
`gentle`, `lean_in`, `greet`, `shrug`), `gesture` (`none`, `nod`, `shake`, `tilt`), `motion` (`auto`, `none`,
`raise_hand`, `point`, `wave`) and `energy` (0–1). Exact enums live in `misaki_animation.py`. The curated
`professor` (`key11` glasses), `playful` (`key6` confident eyes), and `surprised` (`key1` comic shadow) poses
use classroom-safe toggles from the DeepSeek-chan rig while never exposing clothing or inappropriate switches.
While waiting, typing, or recording audio, the stage subtly shifts attention (`setAttention`) and applies slow
autonomous idle gaze drift when the pointer is resting (suppressed under `prefers-reduced-motion`). On live model replies, `misaki_animation.sanitize()`
clamps or drops unexpected fields instead of discarding a valid tutoring answer; `misaki_animation.validate()`
enforces strict schema rejection in tests. Animation can never write clothing/body selection, mouth opening,
scores, executable code, arbitrary motion files or raw per-frame values.

`misaki-performance.js` maps each semantic `pose` to rig-verified DeepSeek-chan parameter targets and smooths
them over the stage's 200 ms expression timescale. `misaki-stage.js` prevents mood/pose double-stacking and
suppresses `EyeSmile` over special eye toggles (`key2`/`key3`/`key5`). When voice playback is active, decoded
audio drives a fast-attack/slow-release energy envelope, subtle head/body movement, and speech-onset gestures;
when muted or text-only, gestures (`nod`, `shake`, `tilt`, `wave`) still play cleanly after a short visual beat.
Lip sync remains audio-owned, and the rig's physics receives head inputs before its update. Combined head angles
are clamped to ±30. Silence, stop, interruption and hidden screens release movement; reduced motion keeps gentler
facial/lip expression without head/body/wave movement. Replaying an older voice restores that reply's performance.
Missing model/animation/audio still leaves usable text.

### Bounded multi-step direct-Gemini agent

When using the direct Gemini API (`SYNTAX_STACK_GEMINI_API_KEY` without n8n), Misaki chat runs on
`gemini-3.8-flash` via `backend/app/misaki_agent.py` with native multi-turn `contents` and up to three bounded
tool steps (`MAX_STEPS = 3`, 18 s wall-clock budget, one shared quota unit). Simple turns complete in one step via
the unified `respond` tool. When needed, Misaki can invoke local deterministic tools in parallel before replying:
`check_german` (runs `checker.py`, attaching check cards), `lookup_word` (queries `lexicon.py`, attaching Word
Cards with German audio), `pick_bank_puzzle` (embeds a verified inline quick-puzzle), `lookup_grammar` (reads
`grammar_cards.CARDS`), `search_teaching_notes` (runs cached BM25 + optional embeddings on demand),
`inspect_scenes` (lists unlocked Satz Rows scenes), `diagnose_habits` (analyzes mistake habits, recurring
grammar misses, and due reviews into a 3-step micro-plan), and `validate_puzzle_sentences` (checks sentences
against `custom_gen.py`). Roleplay accepts custom A1–A2 scenarios (`custom_scenario`) in addition to the three
starter presets, and Sentence Clinic (`mode: "clinic"`) deterministically checks 1–4 German sentences per turn.
Custom puzzle creation (`make_puzzle`) also performs one bounded checker-guided self-repair attempt on direct
Gemini before falling back to authored sets. In live classrooms, `POST /api/rooms/{code}/copilot` and
`POST /api/rooms/{code}/copilot/followup` (`room_copilot.py`, teacher-key authenticated) provide aggregate
misconception briefings and 1-click verified follow-up puzzle sets without sending student nicknames to AI.
The n8n webhook remains supported in single-turn mode with the synced semantic `CHAT_TOOLS` schema.

References reviewed: AIRI's [model-specific control prompt](https://github.com/moeru-ai/airi/blob/main/packages/stage-ui/src/constants/prompts/live2d-act.ts),
[speech activity envelope](https://github.com/moeru-ai/airi/blob/main/packages/stage-ui/src/features/motions/live2d/speech-activity.ts)
and [MAGIC motion driver](https://github.com/moeru-ai/airi/tree/main/packages/model-driver-magic-live2d).
This is a small local procedural controller for the existing rig, not an import of AIRI's learned motion generator,
Vue runtime, model assets or memory database.

### Retrieved knowledge and optional memory

Before an AI chat call, `backend/app/misaki_rag.py` uses BM25 lexical matching to select up to four
relevant grammar cards/shared-document excerpts and up to two earlier learner messages. The query is
the latest user message, with the same email/phone redaction as chat. An explicit recall question may
use the two latest saved messages when keyword matching finds none. The provider sees these as
`context.retrieved_context`, with source titles, grammar keys/document filenames and PDF page numbers.
Document-based replies are instructed to name the title/page; this attribution is model-generated.
Both Gemini and the reference n8n workflow treat excerpts as data and preserve checker authority.
No-match document questions must say the information was not found. Authored fallback replies still
work when AI or the shared library is unavailable.

The shared tutor layer also retrieves up to four teaching excerpts for `coach`, `explain`, `rematch`, `debrief`
and `misaki_puzzle`. These searches use grammar summaries and server-built grammar/diagnostic/preposition evidence,
after hidden goal data has been trimmed. They never borrow chat memory or use an unrevealed goal/solution as a query.
Existing answer-leak guards still check generated replies, including cache hits. Translation, speech synthesis,
transcription and deterministic checking do not perform teaching retrieval. Keyword retrieval is combined with
optional semantic retrieval as described below.

The chat composer has an off-by-default **Remember messages on this device** checkbox. When enabled,
the browser saves at most 60 learner messages in localStorage across new chats; assistant replies,
offline failures and safety replies are not archived. Email addresses/phone numbers are redacted before
archiving. Names and addresses are not detected. Older messages not in the current 12-message window
are sent for retrieval when chatting. **Forget saved messages** removes that archive, disables memory
and clears the active chat. Turning the checkbox off also clears the archive. Storage failure leaves
chat usable. Memory stays on that browser/device; it is not progress-synced or stored as a server-side
learner profile. Normal tutor request/reply caching still applies, including the optional Redis cache.

### Editable learner profile and adaptive practice

**Learning profile** stores explicit preferences on the current device: A1 foundations/everyday conversation/
travel/A2 goals, balanced/grammar/speaking practice, hints-first/concise/step-by-step feedback, and an optional known
grammar focus. Save and delete controls are separate from chat-memory controls. It has no name or free-text field,
does not sync, and is sent only when chatting as `context.profile`; the server rejects unknown fields and values.
Gemini receives these preferences as `learner.reported_profile`, with up to five recurring grammar-error counts
derived from device-reported history. These are personalization hints, never independently verified mastery.

The lesson planner prioritizes explicit grammar focus, ongoing recurring mistakes, a due review, then goal-aligned
coverage and weaker topics. Three recent successful checked answers let a rule move out of the recurring-error
priority. The lesson shows why its rule was selected. Recommended practice honors the speaking/grammar preference;
balanced travel/conversation goals recommend roleplay. Only first checked puzzle attempts change practice history.
Assistant praise, teach-back text and inferred preferences never become practice results or silently edit settings.

### Semantic teaching index

`misaki_embeddings.py` adds Gemini Embedding 2 vectors (768 dimensions) to the BM25 results using reciprocal-rank
fusion. Up to four teaching excerpts are retained. The SQLite index contains content hashes and vectors for shared
teaching chunks, not learner messages or profiles. Deleted/changed chunks stop matching their old vectors.
The owner builds it with the same direct Gemini key used by the app:

```sh
cd backend
python scripts/index_misaki_library.py
# After deployment, inside the game container:
docker compose exec game python backend/scripts/index_misaki_library.py
```

The index defaults beside the player databases (`misaki_embeddings.sqlite` under `SYNTAX_STACK_CUSTOM_DB`'s
directory), or `backend/data` locally. `SYNTAX_STACK_MISAKI_EMBEDDINGS` overrides the index path. Rebuild after library
imports. The maintenance command reuses current vectors, batches new chunks, and atomically publishes the completed
index; failed builds preserve the previous file and unrelated databases are rejected before provider calls.
The generated SQLite file is ignored by Git and must be built in the persistent volume on deployment.

Runtime query embeddings use the existing tutor quotas/concurrency slots, a four-second provider timeout and
memory-only caching (at most 256 hashed-query entries, 15-minute successful lifetime). Raw query text is not written
to the vector database or content logs, and shared Redis response caching is bypassed for embedding calls. Provider
failures cool down for 60 seconds; absent/stale indexes, exhausted quota or unavailable keys keep lexical retrieval
working. Personal chat memory continues its separate bounded keyword recall. Query/document formatting follows the
[Gemini embedding documentation](https://aistudio.google.com/docs/embeddings).

Initial live check on 2026-12-04 indexed 72 bilingual teaching chunks and tried five synthetic queries. Paraphrases
about a recipient and a verb moving after “because” retrieved dative and subordinate-clause notes; an unaccented
Vietnamese politeness query was less precise, supporting the hybrid approach. This is a small smoke check, not a
retrieval-quality benchmark. Two live chat probes also returned validated `wave` and `point` plans with composed
face/head/arm values. Browser playback/gesture checks used synthetic audio, with real rig files and no renderer errors.

### Owner-managed teaching library

The app ships with 20 bilingual beginner teaching notes adapted from UT Austin's openly licensed
Grimm Grammar. They are stored in `backend/content/misaki_library.json`, including the source URL
for every note, author credits, CC BY 4.0 licence and adaptation notice. The chat footer links to the
original reference and licence. See [library sources](misaki-library.md) for selection and maintenance.
The bundled library is included in Docker and works without an owner import or network access.
Owner documents supplement these notes; the built-in grammar cards also remain searchable.

Import only documents intended to be shared with every learner. From the repository root:

```powershell
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-rag.txt
backend/.venv/Scripts/python.exe backend/scripts/import_misaki_library.py "C:/lessons/grammar.pdf" "C:/lessons/class-notes.docx"
```

The importer supports text PDFs, DOCX, UTF-8 TXT and Markdown. It writes
`backend/data/misaki_library.json` (gitignored); original files and absolute paths are not served.
Each run replaces the owner-imported portion with the supplied files, so omit a file to remove it. Failed
imports preserve the existing library. Text is split into overlapping chunks of at most 1,200
characters, bounded to 5,000 chunks and 10 MB total; input files are limited to 25 MB each.
Scanned PDFs need OCR first; image-only files are rejected. PDF extraction happens only on the owner's
machine; the game has no upload endpoint and needs no additional runtime dependency.

Local runs read the default JSON path; `SYNTAX_STACK_MISAKI_LIBRARY` can override it. Compose reads the
library from the existing persistent volume. After generating it locally, install it with:

```sh
docker compose cp backend/data/misaki_library.json game:/var/lib/syntax-stack/misaki_library.pending
docker compose exec game python -c "import os; os.replace('/var/lib/syntax-stack/misaki_library.pending', '/var/lib/syntax-stack/misaki_library.json')"
```

The backend picks up file replacements on the next chat request. Delete that JSON to remove your
imported documents; the bundled notes and built-in grammar retrieval continue. Check extracted text before deployment,
especially tables. Semantic retrieval helps with paraphrases and multilingual queries, but its confidence threshold
and relevance still need evaluation on the owner's teaching material. Keyword matching remains the fallback.

## 3. AI tasks

These tasks share the tutor client's quotas, two concurrency slots, and logging (`tutor.py`). The workflow in
`deploy/n8n-tutor.json` and the direct Gemini integration use the same prompts and function declarations. Tests keep
them in sync. n8n is preferred for chat when both providers are configured. Streamed speech goes directly to Gemini.
Publish the updated n8n workflow with changes to its prompts or tool declarations. See
[operations.md](operations.md).

- `misaki_chat`: Gemini must return one native function call. `reply` carries ordinary chat, and each game function
  (`rescue`, `rows`, `practice_tray`, `skills`, `pvp_training`, `article_drill`, `make_puzzle`, `follow_up_puzzle`, `repeat_offer`) carries Misaki's
  `text`, `mood`, and that activity's typed arguments. The workflow forwards the candidate's `function_calls` to
  the backend, which decodes the call and validates any proposed action. A review uses checked evidence. A response
  can include `speech_text` for the selected voice language. The prompt keeps her to German A1 to A2, tells her to
  take game data as data, and to leave grading to the checker.
- `misaki_puzzle`: not a chat call. `POST /api/misaki/puzzle` asks for up to four German sentences as JSON
  (`sentences`, `note`, optional `speech_text`); see [ai-tutor.md](ai-tutor.md#task-misaki_puzzle).
- `misaki_voice_translation`: translates the final written reply when a spoken translation is unavailable.
- `misaki_voice`: synthesizes the ticket's transcript as streamed PCM or a buffered WAV.

The other gameplay tasks (`explain`, `rematch`, `coach`, `debrief`) are in [ai-tutor.md](ai-tutor.md).

## 4. Without AI (canned Misaki)

When the tutor is not configured, busy or over quota, `misaki.py` answers with authored keyword rules (Vietnamese
and English, accent-insensitive). Topic words lead to a focused Wort Rescue practice: `mạo từ`, `giống`, `der`,
`die`, `das`, `article`, `plural` (Mạo từ); `cách`, `giới từ`, `Akkusativ`, `Dativ`, `Nominativ`, `preposition`
(Cách & giới từ); `động từ`, `chia động từ`, `verb`, `warten`, `helfen` (Động từ); `trật tự câu`, `word order`,
`V2`, `separable`, `modal`, `weil`, `dass`, `Satzbau` (Trật tự câu). "What should I play?" gives one concrete
pick from the learner's own weak topic, or the first Satz Rows scene for a learner on Easy, or a Wort Rescue round.
"chán" / "bored" leads to `pvp_training`. "khó" / "stuck" / "sai hoài" leads to `practice_tray`. Greetings, thanks
and "how are you" get a friendly line, and anything else gets a question that lists what she can help with. A
locked scene is replaced with the first scene the learner may play. `?mock=1` mirrors the authored chat in
`mock-api.js`. Use the configured tutor for live model-generated explanations and speech.

## 5. Safety

- Before any AI call, the last user message is checked against an authored list of crisis phrases (Vietnamese,
  English and Japanese, accent-insensitive: self-harm, suicide, abuse, being hurt, wanting to die...). On a match,
  the reply is fixed text: Misaki says she is glad they told her, that this is important and she is only a game
  character, and asks them to talk to a trusted adult or teacher now. Vietnamese adds *Tổng đài quốc gia bảo vệ trẻ
  em 111* (free, 24/7); English says "your local emergency number or a child helpline". `source: "safety"`,
  `mood: "worried"`, no action, no voice.
- The persona prompt repeats this rule for cases the list misses. It also says never to ask for personal
  information, and that the checker, not Misaki, decides whether a German sentence is right.
- Replies are plain text rendered as text nodes (never innerHTML). URLs are stripped server-side. An English reply
  that is mostly Vietnamese is rejected.
- No chat content is logged or stored, as with the tutor.
- The UI labels Misaki as AI ("Do AI tạo, có thể chưa chính xác"), as the tutor card does.

Full list of rules and quotas: [validator-and-safety.md](validator-and-safety.md#5-misaki-safety-rules).

## 6. The Live2D model

The model is **DeepSeek-chan** (illustration and PSD: Kamiya Ryoko; Live2D rigging: 霓虹猫_NeonNeko),
distributed free by Kamiya Ryoko. Its terms forbid redistributing the complete model files and require
credit, so:

- The model files are **not committed**. `tools/setup_live2d.py <model folder>` copies them into
  `frontend/live2d/misaki/` (gitignored). It downscales the 4096px textures to 2048px, gives the
  expression and motion files ASCII names, and writes `misaki.model3.json` with Expressions and Motions
  registered.
- With the folder missing, the screen shows the existing Misaki keycap avatar. Nothing breaks.
- The chat screen always shows the credit line for the model under the stage.
- The creator has given permission for the site to serve the model. The model is still not in the public
  repository: it is copied to the server once into the stack directory's `frontend/live2d/` (planned: `/opt/stacks/satz-stack/frontend/live2d/`), and
  `compose.yaml` mounts that folder read-only into the container. Deploys (`git reset`) leave the ignored
  folder alone, and the image never contains it.
  The files must be readable by the container user (uid 10001): `chmod -R a+rX /opt/stacks/satz-stack/frontend/live2d`; `deploy/update.sh` does this on every deploy.

Runtime: PixiJS + pixi-live2d-display (MIT, vendored in `frontend/vendor/`), plus Live2D Cubism Core
loaded from Live2D's official URL, which is allowed in the CSP by that exact path. They load lazily, only
when the chat screen opens and the model is present. The CSP never gains `'unsafe-eval'`.

Mood to model mapping:

| mood | expression | motion |
| --- | --- | --- |
| neutral | relaxed face | idle |
| happy | closed-mouth smile | hand on chest |
| excited | open smile | hand on chest |
| thinking | raised brow, slack-open mouth, white circle eyes | finger up |
| worried | concerned mouth and brow, sweat | idle |
| sad | lowered mouth corners, raised inner brows, tears | idle |
| shy | small smile, squeezed eyes | idle |
| dizzy | parted lips, white circle eyes | idle |

The face sliders blend into each new mood. The stage clears the outgoing arm switch and joint angles
when it changes gestures. While Misaki waits for a reply or writes a puzzle, the loading icon appears
over her thinking face. With reduced motion enabled, the face changes immediately and the arms stay idle.

The blush and heart-eye expressions are not used: on the tall form they read as flirtatious, which is
wrong for a character talking to students. Every reply is labelled "MISAKI". The chat footer explains
that Misaki uses AI and that the game checks her puzzles.

**Body type.** The model has a body-type parameter, `Clothes2` (default 0, 体型1 0.4, 体型2 1.0). The
chibi form is the default. A "Dáng" switch on the stage (Chibi / Thường) changes it and the choice is
kept in localStorage. The parameter is written directly every frame, not as an expression, so mood
expressions never reset it.

**Hide panel.** A button in the chat title bar ("Ẩn Misaki" / "Hiện Misaki") collapses the stage so the
chat fills the screen. The render loop pauses while the stage is hidden, and the choice is kept in
localStorage. The default is shown.

The model looks toward the pointer on desktop. Her eyes, head and body follow the pointer, and she
breathes and sways slowly when idle. This rig does not read `ParamAngle*`/`ParamBodyAngle*` directly: its
physics takes its own tracking inputs (`AngleX/Y/Z`, `PositionX/Y/Z`, `ParamBreath`) and writes the angles
from them. `misaki-stage.js` therefore drives those inputs before physics runs, and replaces the library's
breath cycle, which clips half of each breath at 0. `prefers-reduced-motion` keeps the idle loop, drops
mouse-follow and motions, and still shows expressions.
