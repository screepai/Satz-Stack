# Step 4: German Misaki

Misaki explains German for Vietnamese A1–A2 learners in the requested UI language (`vi` or `en`),
preserving German examples. Checker verdicts remain authoritative. German chat offers bank practice
and scenes d1–d5; Python custom puzzle generation and Python tutor prompts remain available for
Python content. Crisis handling, privacy restrictions and untrusted-message handling are preserved.

## Frontend handoff

`POST /api/puzzle/{puzzle_id}/answer` adds an optional `sentence_voice` for German puzzles when
the answer is correct or `reveal: true`:

```json
{
  "sentence_voice": {
    "ticket": "opaque signed string",
    "expires": 1796000000,
    "transcript": "Ich warte auf den Bus.",
    "lang": "de"
  }
}
```

The transcript comes from the server's solution sentence. Tickets are omitted when voice is not
configured or the tutor daily limit is zero. Issuing a ticket does not call TTS or spend the quota.
Redeeming it uses the existing shared quota and may return 503 if speech is unavailable.

`POST /api/rows/levels/{level_id}/run` for `kind: satz` adds `sentences`, in board-row order:

```typescript
{
  sentences: Array<{
    row: number;                 // zero-based board row
    sentence: string;            // learner's assembled sentence, normalized punctuation
    passed: boolean;
    error_group: string | null;
    message: string;             // checker message in vi/en; rule-only on failure
    phrases: Array<{
      start: number;             // inclusive tile index
      end: number;               // exclusive tile index
      role: string;
      lemma: string;
      case: string | null;
      gender: string | null;
      number: string | null;
      prep: string | null;
    }>;
    goal: object;                // authored checker roles for this sentence
    verb_frame: object[];        // lexicon frames for the goal's verb
    sentence_voice?: {
      ticket: string;
      expires: number;           // Unix seconds, four-hour expiry
      transcript: string;        // server's authored target sentence only
      lang: "de";
    };
  }>;
}
```

Each correct row can have its own ticket, even if other rows fail. Failed rows never have a ticket.
Satz has no reveal endpoint; this change issues its tickets on correct rows. Existing verdict and
trace fields are retained, and Python run responses are unchanged.

For either ticket location, use the existing endpoint:

```http
POST /api/misaki/voice
Content-Type: application/json

{"ticket":"opaque signed string","stream":false}
```

This returns WAV (`audio/wav`). With `stream: true` and a direct Gemini key, it returns the existing
24 kHz mono 16-bit PCM stream (`application/octet-stream`). The frontend sends only the ticket
and stream preference; text and speech language are taken from the signed ticket. The voice remains
Leda. German-only tickets request German pronunciation; mixed replies request German pronunciation
for German words/sentences and the selected language for explanations. Old unexpired tickets remain
readable. Existing chat `voice` objects can now also include `lang: "vi" | "en" | "ja"`.

The end-of-level **Hỏi Misaki** review uses the existing call:

```http
POST /api/rows/levels/d1/hint?level=1

{"rows":[...],"review":true,"previous_rows":[...]}
```

`previous_rows` is optional. The response remains `{level, text, source}`. Satz teach-back is now
allowed after the checker passes the full board: `POST /api/rows/levels/d1/teach-back` with
`{rows, reflection}` returns `{text, source}`. Prediction and twist remain unavailable for satz.
Use `X-Lang: vi` or `X-Lang: en` as before.

German `make_puzzle` and follow-up intents return the existing practice action shape:
`{type: "rescue", mode: "practice", level, focus_topic}`. The topic keys remain
`variables` (Mạo từ), `conditions` (Cách & giới từ), `loops` (Động từ), `functions` (Trật tự câu).
No frontend changes are included.

## Changed files

- `backend/app/tutor_prompts.py`: German/Python prompt and chat-tool selection, bilingual speech instructions.
- `backend/app/tutor.py`: content language in provider requests and language-aware streaming speech.
- `backend/app/checker.py`: shared, reveal-aware evidence projection; no verdict changes.
- `backend/app/bank.py`: shared German answer reconstruction and checker evidence for tutor calls.
- `backend/app/rows.py`: per-sentence checker evidence and scene tutor context.
- `backend/app/main.py`: German hint/explain/debrief/scene paths, satz review/teach-back, sentence tickets.
- `backend/app/misaki.py`: German canned replies, topic recognition, scene recommendations and practice mapping.
- `backend/app/misaki_voice.py`: signed speech language, decoding and synthesis.
- `deploy/n8n-tutor.json`: matching German/Python prompts, tools and voice instructions for the existing webhook provider.
- `backend/tests/test_misaki_de.py`: German acceptance tests and mocked TTS checks.
- `backend/tests/test_satz.py`, `test_misaki_chat.py`, `test_tutor_tasks.py`, `test_tutor_gemini.py`,
  `test_i18n.py`: existing assertions updated for the changed contracts.
- `docs/deutsch-misaki-report.md`: this handoff.

The n8n provider needs the updated flow imported when deployed. No new dependency, service,
configuration option, database migration or provider was added.

## Validation and limits

Final full backend run: **1,425 passed, 1 warning in 173.34 seconds**, including all **58 new
German acceptance tests**. The warning is the existing Starlette/httpx deprecation. From `backend/`:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) '.test-support-de')
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -p pytest_temp_de --basetemp=.test-tmp-misaki-step4-finished
```

The named temp folder is `backend/.test-tmp-misaki-step4-finished`. Tests use the existing local
`backend/.test-support-de/pytest_temp_de.py` workaround because Python 3.14's mode-0700 temporary
directories are inaccessible in this Windows sandbox. A direct Node smoke check of the n8n flow's
German/Python prompt/tool selection and German voice instructions also passed.

One earlier full run had a PvP training timeout with exhausted Debug variants in its logs
(`test_training_matches_never_count_or_unlock`): 1,424 passed, 1 failed. That test passed in isolation
and in the final full run. Its random training/puzzle-selection behavior was left unchanged.

Live AI and real pronunciation listening were not checked: no local API key is available. TTS
requests, streamed fallback and WAV responses are mocked. Frontend work, deletion of Python content,
and commits are outside this change. The protected files listed in the request were not edited.
