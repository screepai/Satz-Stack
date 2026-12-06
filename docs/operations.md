# Operations

How to set up, run, test, regenerate content for and deploy Satz Stack, and what to check when
something goes wrong. Related: [architecture.md](architecture.md), [puzzle-bank.md](puzzle-bank.md),
[ai-tutor.md](ai-tutor.md), `backend/README.md`.

## 1. Requirements

- **Python 3.14** for development, tests and the Docker image (`python:3.14-slim`).
- Runtime dependencies are declared in `backend/requirements.txt` and pinned, including transitive dependencies,
  in `backend/requirements.lock`. They include `httpx` for the tutor, `redis` for the optional shared store and
  `piper-tts==1.8.0` (the German listening voice; GPL-3.0-or-later, used on the server only).
  `backend/requirements-dev.txt` includes the runtime set plus `pytest`, `pytest-xdist` and `fakeredis[lua]`.
- A browser. No build step. Node.js is only needed for the golden tests of the game rules (`tests/js_harness/play.mjs`).
- The tutor needs an n8n webhook or a Gemini key. The browser needs no internet access beyond the site itself:
  the font is served from `frontend/vendor/fonts/`. The Docker build also downloads the German voice (about 63 MB, from Hugging Face, checksum-verified), so it
  needs network access. Locally, listening audio is optional (see "Offline listening audio" in section 6).

## 2. Setup

Run these from the repository root.

### Windows (PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt -c requirements.lock
```

Call `.venv\Scripts\python` directly; there is no need to activate the environment (which avoids the
PowerShell execution-policy prompt).

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt -c requirements.lock
```

(In Git Bash on Windows the interpreter is `.venv/Scripts/python`.)

### Runtime lock

The pip-tools-style lock targets Linux x86-64 and Python 3.14, matching production. From `backend/`,
install the resolver and regenerate it (on Windows use `.venv\Scripts\python`):

```bash
.venv/bin/python -m pip install uv==0.13.10
.venv/bin/python -m uv pip compile requirements.txt --python-version 3.14 --python-platform x86_64-unknown-linux-gnu --output-file requirements.lock --no-emit-index-url --no-emit-find-links
```

Existing pins are retained when compatible. Add `--upgrade` only for an intentional dependency update.
Review the lock diff, install `requirements-dev.txt -c requirements.lock`, run the full suite, and rebuild the
image after updating the lock. The initial pins match the tested local environment; dev tools stay out of the image.

## 3. Running

From `backend/`:

```bash
# Windows:        .venv\Scripts\python -m uvicorn app.main:app --port 8000
# macOS / Linux:  .venv/bin/python -m uvicorn app.main:app --port 8000
```

Or from the repository root (this is what `.claude/launch.json` does):

```bash
backend/.venv/Scripts/python -m uvicorn app.main:app --port 8000 --app-dir backend
```

Then open `http://localhost:8000/`. Also available with `SYNTAX_STACK_API_DOCS=1`: `http://localhost:8000/docs`
(FastAPI's interactive API page). `GET /api/health` returns `{"ok": true, "puzzles": 448, "tutor": {...}, "store": "memory"}` with the
committed German bank (`puzzles: 0` means the database file is missing). `store` is `"redis"` when the optional
Redis store answers a ping, else `"memory"` (see `SYNTAX_STACK_REDIS_URL`).

The frontend is served from `../frontend` (mounted last so it never shadows `/api`) only if that
folder exists. All frontend requests use relative URLs, so any port works.

Do not use `--reload` in production: Satz Rows scenes are cached after first use, so edits to
`content/levels/*.yaml` need a restart anyway. Run uvicorn with **one worker**: 1v1 matches live in the process (Redis does not change that).

### Environment variables

The variable names still start with `SYNTAX_STACK_` from the first version of the game. They stay the same on
purpose, so deploy files and the server's `.env` keep working.

| Variable | Used by | Default | Meaning |
| --- | --- | --- | --- |
| `SYNTAX_STACK_DB` | `app/bank.py` (read at import) | `backend/data/puzzles_de.sqlite` | Path of the puzzle database. It must hold German puzzles. |
| `SYNTAX_STACK_LEVELS` | `app/rows.py` (read at import) | `backend/content/levels` | Folder with Satz Rows scene YAML files (all must be `kind: satz`). |
| `SYNTAX_STACK_TUTOR_URL` | `app/tutor.py` (read on every call) | unset | n8n webhook URL, used when the token is also set. |
| `SYNTAX_STACK_TUTOR_TOKEN` | `app/tutor.py` (read on every call) | unset | Shared secret, sent as header `X-Syntax-Stack-Token`; also signs speech tickets when n8n is the provider. |
| `SYNTAX_STACK_GEMINI_API_KEY` | `app/tutor.py` (read on every call) | unset | Enables direct Gemini and streamed Misaki speech. Chat prefers n8n when the pair above is set. The key travels in the `x-goog-api-key` header. |
| `SYNTAX_STACK_GEMINI_MODEL` | `app/tutor.py` (read on every call) | per task | Override for the direct provider's text model. Defaults to `gemini-3.8-flash` for `misaki_chat`, `coach`, and `room_copilot`, and `gemini-3.5-flash-lite` for other text tasks. Speech selects its own TTS models. |
| `SYNTAX_STACK_VERTEX_PROJECT`, `SYNTAX_STACK_VERTEX_LOCATION`, `SYNTAX_STACK_VERTEX_SA_FILE`, `SYNTAX_STACK_VERTEX_API_KEY` | `app/vertex_auth.py` (read on failover) | unset (`location=global`, `sa_file=/var/lib/syntax-stack/vertex-sa.json`) | Optional paid Vertex AI failover used **only** when free AI Studio returns transient 429/5xx/timeout errors (with a 60 s cooldown before retrying free AI Studio first). Uses a Google Service Account JSON (zero-dependency RS256 OAuth2 token cached ~50 min) or an Express API key. |
| `SYNTAX_STACK_TUTOR_DAILY_LIMIT` | `app/tutor.py` (read on every call) | `500` | Maximum real tutor calls per local day (counted in Redis when `SYNTAX_STACK_REDIS_URL` is set, else in process). `0` turns the tutor and voice off (always canned). An unparsable value falls back to 500. |
| `SYNTAX_STACK_TUTOR_CLIENT_LIMIT` | `app/tutor.py` (read on every call) | `40` | Maximum real tutor calls per device (`X-Device-Id`) per local day, so one visitor cannot use up the daily limit for everyone. A second bucket allows 250 a day per IP when a device id is sent; without a device id the limit counts against the IP. Over either: canned text (reason `client_limit`). |
| `SYNTAX_STACK_REDIS_URL` | `app/store.py` (read on every call) | unset | Optional Redis URL (for example `redis://127.0.0.1:6379/1`; it may contain a password, so keep it in `.env`). Set: the hourly rate limits (rooms, ranked runs, races, nicknames, 1v1 matchmaking, custom sets, listening audio, sync codes), the tutor daily quotas (global, per device and per IP), the tutor counters behind `/api/health` and the tutor reply cache (24 h) live in Redis, so workers and restarts share them. Unset or unreachable: the same state is kept in process memory, as before. See "Redis store" below. |
| `SYNTAX_STACK_PUBLIC_URL` | `app/rooms.py` (read on every call) | unset | Public base URL used for classroom, race and duel links and QR codes (e.g. `https://satz.screepai.moe`). Unset: the proxy's `X-Forwarded-Proto` / `X-Forwarded-Host`, else the request host. |
| `SYNTAX_STACK_CUSTOM_DB` | `app/custom.py`, `app/rooms.py`, `app/ranked.py`, `app/reinforce_store.py` (read at import) | `backend/data/custom.sqlite` | Path of the custom-sets database (pasted sentences and their puzzles, kept 30 days). Its **folder** is also where `rooms.sqlite`, `ranked.sqlite`, `sync.sqlite`, and `reinforce.sqlite` live. The Dockerfile sets it to `/var/lib/syntax-stack/custom.sqlite`, which is the data volume. |
| `SYNTAX_STACK_REINFORCE_DB` | `app/reinforce_store.py` (read at import) | `reinforce.sqlite` next to `SYNTAX_STACK_CUSTOM_DB` | Path of the strictly zero-PII anonymized reinforcement database (90-day retention; grammar keys, error groups, strategy tags, pass/fail outcomes, agent latency/steps). The Dockerfile sets it to `/var/lib/syntax-stack/reinforce.sqlite` on the persistent data volume. |
| `SYNTAX_STACK_MISAKI_PLAYBOOK` | `app/misaki_playbook.py` (read at import) | `backend/content/misaki_playbook.yaml` | Optional path override for the Level 4 versioned teaching playbook YAML (defaults to the git-committed file shipped in the image). |
| `SYNTAX_STACK_VERIFIED_DRILLS` | `app/reinforce_store.py` (read at import) | `backend/content/verified_drills.yaml` | Optional path override for Level 3 checker-verified contrast drills YAML loaded into `misaki_rag.py`. |
| `SYNTAX_STACK_ROOMS_DB` | `app/rooms.py` (read at import) | `rooms.sqlite` next to `SYNTAX_STACK_CUSTOM_DB` | Path of the live-classroom database (nicknames and answer log, rooms expire 12 h after last activity). |
| `SYNTAX_STACK_RANKED_DB` | `app/ranked.py` (read at import) | `ranked.sqlite` next to `SYNTAX_STACK_CUSTOM_DB` | Path of the ranked-runs database (nicknames, hashed device ids, served puzzles, scores, 1v1 ratings). Abandoned runs are purged after 3 h, finished runs after 90 days, races after 7 days. Keep it on the data volume. |
| `SATZ_LISTEN_SECRET` | `app/listen_tts.py` (read at import) | random per process | Secret that signs the `/api/listen/...wav` URLs. **Set it to a stable random value in the server's `.env`**; without it a warning is logged and every URL stops working at a restart (cached audio is fine, but old links break). |
| `SATZ_TTS_VOICE` | `app/listen_tts.py` (read at import) | `backend/data/tts-voice/de_DE-thorsten-medium.onnx` (the Docker image sets `/opt/satz-tts/de_DE-thorsten-medium.onnx`) | Path of the Piper voice model; its `.onnx.json` must sit beside it. Missing file or Piper: server audio is off and the browser voice reads instead. |
| `SATZ_TTS_CACHE` | `app/listen_tts.py` (read at import) | `/var/lib/syntax-stack/tts` if that folder exists, else `backend/data/tts-cache/` | Folder of the synthesised clips. Pruned oldest-used first above 300 MB. |
| `SATZ_SYNC_DB` | `app/sync.py` (read at import) | `sync.sqlite` next to `SYNTAX_STACK_CUSTOM_DB` | Path of the sync-code database (hashed codes and opaque progress, 180-day expiry). |
| `SYNTAX_STACK_API_DOCS` | `app/main.py` (at startup) | off | `1` turns the interactive API docs (`/docs`, `/redoc`, `/openapi.json`) back on. Leave off in production. |
| `SYNTAX_STACK_BUILD` | `app/main.py`, `compose.yaml` | hash of the frontend files | Asset version stamped on CSS/JS URLs. `deploy/update.sh` sets it to the git commit. |
| `SYNTAX_STACK_BIND` | `compose.yaml` only | `127.0.0.1` | Address uvicorn binds to inside the compose service. |
| `SYNTAX_STACK_PORT` | `compose.yaml`, `deploy/update.sh` | `8001` | Port of the satz-stack service (the older site keeps 8000). |
| `SYNTAX_STACK_BRANCH`, `SYNTAX_STACK_REPO`, `SYNTAX_STACK_DIR` | `deploy/update.sh`, `deploy/server-setup.sh` | `main`, `https://github.com/screepai/Syntax-Stack.git`, `/opt/stacks/satz-stack` | Which branch and repository the server pulls and where the checkout lives. |
| `PYTHONDONTWRITEBYTECODE` | `Dockerfile` | `1` | Avoids `.pyc` files in the image. |

Set host, port, and workers with uvicorn command-line options. The app reads its process environment. Docker
Compose can populate it from the host environment or the local `.env` file.

The n8n tutor needs **both** `SYNTAX_STACK_TUTOR_URL` and `SYNTAX_STACK_TUTOR_TOKEN`. Details and the fallback
rules: [ai-tutor.md](ai-tutor.md#3-environment-variables-pooling-and-runtime-limits).

**Local Gemini without n8n.** To try the tutor and Chat with Misaki on your own machine without running n8n, set
only `SYNTAX_STACK_GEMINI_API_KEY` (and optionally `SYNTAX_STACK_GEMINI_MODEL`) before starting uvicorn. With the
n8n pair unset, `app/tutor.py` calls the Gemini REST API directly (`generativelanguage.googleapis.com`, key in a
header, a 20 s timeout, no proxy settings read from the environment) using the same prompts and chat function
declarations as `deploy/n8n-tutor.json` (`app/tutor_prompts.py` holds the copy; a test keeps the two identical).
Quotas, the reply cache, the concurrency slots and the canned fallback are the same as with n8n. When both
providers are configured, n8n handles text requests. `GET /api/health` reports the text provider as
`tutor.provider` (`"n8n"`, `"gemini"` or `null`). Keep the key out of git, as with the n8n token.

**Misaki speech.** Set the Gemini key in the app's server environment to stream audio directly, including when
chat uses n8n. An n8n-only installation serves buffered WAV audio through its tutor workflow. Import the
repository workflow in n8n alongside app releases that change the chat tools or prompts. See
[Chat with Misaki](misaki-chat.md#streaming-speech-playback-and-stage-lifecycle). Real German pronunciation has not been listened to yet
(no AI key was available locally); do this once after the first deploy.

## 4. Regenerating the puzzle bank

The bank is generated offline from `backend/content/templates_de/*.yaml`, `backend/content/mistakes_de.yaml` and
the lexicon. `data/puzzles_de.sqlite` is committed output, and the Docker build regenerates it, so you only
regenerate by hand after changing those files.

```bash
cd backend
.venv/bin/python scripts/generate_bank_de.py          # Windows: .venv\Scripts\python scripts\generate_bank_de.py
.venv/bin/python scripts/generate_bank_de.py --out /tmp/test.sqlite --seed 7   # experiments, leaves the real file alone
```

Output (abridged): one line per template block with kept and dropped counts and every dropped variant's
reason, then per template, per topic and tier, and

```
Total: 2494 puzzles + 512 debug-only forms
Coverage OK.
```

- **Exit status**: 0 when coverage is met; 1 if a base-type template has fewer than 20 variants, a Transform/Reply
  template has no surviving variant, a topic x tier cell has fewer than 20, a derived Listen puzzle lacks its
  two distractors, or the authored template set is not 24 (four topics x six types). On failure the existing bank is **left
  untouched** and the temporary file is removed. The bank is replaced atomically only on success.
- **Deterministic?** Yes for the same seed, templates, lexicon and Python. The step 5 migration compared builds by
  SHA-256.
- Nothing is generated while the game runs. The server opens the database read-only on every request, so a
  regenerated file is picked up without a restart, though restarting is the safe habit.
- After regenerating: run the tests (section 5), commit `puzzles_de.sqlite` and `data/generator-de-report.txt`
  with the YAML change. Read the report for dropped variants. `tests/test_bank_fresh.py` regenerates the bank
  into a temporary file and fails if the committed `puzzles_de.sqlite` differs.

## 5. Tests

Before releasing a checker change, run the independent everyday-German cases and the bank checks
from `backend/`. The independent cases report failures separately for valid sentences, learner
mistakes, and unsupported custom input. When extending the set, add reviewed positive and
negative examples from outside the generated bank. See the [A1/A2 coverage baseline](validator-and-safety.md#9-a1a2-checker-coverage-and-goethe-vocabulary-baseline)
for the tested areas and vocabulary review. You can also run `python -m scripts.eval_misaki` (`--mode offline` or `--mode live`) from `backend/` to verify Misaki safety, checker attribution, RAG recall, and live reply quality.

```bash
.venv/bin/python -m pytest -n 4 -q tests/test_everyday_german.py tests/test_bank_fresh.py tests/test_bank_de.py::test_every_stored_answer_and_distractor
```

```bash
cd backend
.venv/bin/python -m pytest -n 4 --dist worksteal -m "not slow" -q -p no:cacheprovider
.venv/bin/python -m pytest -n 4 --dist worksteal -q -p no:cacheprovider
```

On Windows use `.venv\Scripts\python`. The everyday run took about two minutes on the audited Windows host.
The full run also covers bank-wide sweeps, bot matches, and engine games. Keep `-n` at 4 because each worker loads
the lexicon and puzzle bank. `pytest-xdist` is in `requirements-dev.txt`.

From the repository root, `docker build --target checks .` runs the full backend suite, every frontend test,
and the translation scan. GitHub Actions and the deploy script use this target. Its dependencies and test data
live in the checks stage.

The puzzle bank is built once per run in a session fixture (`tests/conftest.py`) and shared by the workers; each
worker gets its own copies of the room, ranked, custom and sync databases.

Real-time 1v1 tests are `tests/test_pvp_rules.py` (golden test of the pvp rules against `game.js`, needs `node`)
and `tests/test_pvp_match.py` (HTTP + WebSocket matches with an accelerated clock).

In sandboxes where Python's private temp directories are not accessible (Codex on Windows), set
`SATZ_PYTEST_INHERIT_TEMP_PERMISSIONS=1`; `tests/pytest_windows_temp.py` then creates temp folders with the Temp
directory's own permissions. It does nothing otherwise.

Configuration: `backend/pytest.ini` (`testpaths = tests`, ignores `DeprecationWarning`).
`tests/conftest.py` puts `backend/` on `sys.path` and uses the German bank and isolated player databases.

| File | Tests | What it covers |
| --- | --- | --- |
| `tests/test_checker.py`, `test_lexicon.py` | 206 + 23 | the grammar checker and the lexicon |
| `tests/test_satz.py`, `test_rows.py` | 267 + 32 | Satz Rows: scenes, boards, verdicts, practice, hints, trace, removed routes |
| `tests/test_bank_de.py`, `test_bank_integrity.py` | 34 + 5 | the generator, bank shape, answers pass and distractors fail, no leaks, determinism |
| `tests/test_rescue_api.py`, `test_rescue_engine.py` | 26 + 19 | puzzle API, the game-rules engine against the Node harness |
| `tests/test_misaki.py`, `test_misaki_chat.py`, `test_misaki_de.py` | 28 + 153 + 56 | Misaki chat, safety, actions, tickets, mocked speech |
| `tests/test_tutor.py`, `test_tutor_cost.py`, `test_tutor_gemini.py`, `test_tutor_tasks.py` | 7 + 15 + 44 + 11 | tutor client, quotas, cache, direct Gemini parity, task contexts |
| `tests/test_rooms.py`, `test_rooms_ceiling.py`, `test_ranked.py`, `test_nicknames.py` | 64 + 7 + 32 + 65 | classrooms, score ceiling, ranked runs and races, nicknames |
| `tests/test_pvp_*.py` | 11 + 43 + 19 + 24 | 1v1 matches, rules, timers, disconnects |
| `tests/test_i18n.py`, `test_cache_headers.py`, `test_security.py`, `test_hardening.py`, `test_learning_features.py` | 26 + 12 + 18 + 2 + 5 | language catalogs, cache policy, security headers and limits, concurrency, practice features |
| `tests/test_tutor_leak.py`, `test_client_limits.py`, `test_bank_fresh.py` | | the Misaki answer guard, per-device and per-IP limits, the committed bank equals a fresh generation (counts not measured; the counts in this table are older) |

The tests do not cover the frontend, a live AI provider or real audio.

## 6. Deploying

Satz Stack is one FastAPI process that serves both the API and the static frontend, so there is one thing to
deploy and no separate web server is required.

### What has to be on the server

- `backend/app/*.py`, `backend/requirements.lock`
- `backend/content/levels/*.yaml` (needed at run time), `backend/content/lexicon/*.yaml`,
  `backend/content/templates_de/` (the generator reads them), `mistakes_de.yaml`, `mistake_labels.yaml`,
  `misaki_coach.yaml`, `nickname_words.yaml`, `name_blocklist.yaml`
- `backend/scripts/generate_bank_de.py` (the image build regenerates `puzzles_de.sqlite`)
- `frontend/index.html`, `frontend/css/*.css`, `frontend/js/*.js`, `frontend/vendor/`, the icons and manifest

`.dockerignore` whitelists the paths that enter the image, so `.venv`, tests, screenshots (`frontend/_screens`)
and documents stay out.

`.dockerignore` whitelists the paths the `Dockerfile` copies. When you add a content file the app reads at
run time (for example `content/grammar_points.yaml`), add a matching `COPY` line to the `Dockerfile` as well: the
whitelist only lets the file into the build context.

### With Docker (as configured in the repository)

`Dockerfile`: `python:3.14-slim`, installs only runtime packages from `backend/requirements.lock`, **downloads and verifies the Piper voice**
(`de_DE-thorsten-medium.onnx` and its `.json`, pinned to one Hugging Face commit, about 63 MB, into the read-only
`/opt/satz-tts`; the build fails on a checksum mismatch and needs network access), copies the files above, runs
`generate_bank_de.py`, runs as user `10001`. Its default command is
`python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001`.
Its health check uses Python's `urllib.request` to GET `/api/health` every 30 s (3 s request timeout,
5 s check timeout, 30 s start period, three retries). Compose overrides the command and health-check URL
with the configured bind address and port below.

`compose.yaml`: project name `satz-stack`, one service `game`, `network_mode: host` (so it can reach n8n on the
loopback address), `restart: unless-stopped`, a named volume mounted at `/var/lib/syntax-stack` (rooms, ranked runs and ratings, custom sets, `sync.sqlite`
and the `tts/` audio cache), the Live2D folder mounted read-only, environment `SATZ_LISTEN_SECRET` (from the server's `.env`), `SYNTAX_STACK_TUTOR_URL` (default
`http://127.0.0.1:5678/webhook/satz-stack-tutor`), `SYNTAX_STACK_TUTOR_TOKEN`, `SYNTAX_STACK_GEMINI_API_KEY`,
`SYNTAX_STACK_GEMINI_MODEL`, `SYNTAX_STACK_REDIS_URL` (empty means process memory) and `SYNTAX_STACK_BUILD`, and the command:

```
python -m uvicorn app.main:app --app-dir backend --host ${SYNTAX_STACK_BIND:-127.0.0.1} --port ${SYNTAX_STACK_PORT:-8001}
```

```bash
export SYNTAX_STACK_TUTOR_TOKEN='<shared secret>'     # omit to run without the tutor
export SYNTAX_STACK_BIND=192.168.1.20                  # optional: allow LAN access
docker compose up -d --build
```

Build and verify a separate image before updating the live compose service. From the repository root on Linux:

```bash
docker build -t satz-stack:verify .
docker run -d --name satz-stack-verify satz-stack:verify
docker exec satz-stack-verify python -c "import json, urllib.request; d=json.load(urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=3)); assert d['ok'] and d['puzzles'] > 0, d; print(d)"
docker inspect --format '{{json .State.Health}}' satz-stack-verify
docker rm -f satz-stack-verify
docker compose config --quiet
```

Wait for startup before the HTTP check and for health status `healthy` before removing the container.
This checks the image's default command in a temporary container without publishing a host port,
so the live service on 8001 keeps running. The health request runs inside the container.
Docker builds and container health must be verified by the owner; Docker cannot run in the agent sandbox.

Notes: `network_mode: host` works as intended on a Linux host; on Docker Desktop (Windows, macOS) host networking
may not behave the same way (not tested), so use the plain Python route there or change the networking. With the
tutor token empty the game runs and simply uses canned text.

### Without Docker

```bash
cd backend && .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Put a reverse proxy in front for HTTPS (the app does not terminate TLS). Because the frontend uses relative URLs
and is served by the same app, no CORS setup is needed.

### Things to know before going live

- **Real-time 1v1 (Đối kháng).** Needs the `websockets` package (in `requirements.txt`) and exactly **one uvicorn
  worker**: live matches, the queue and duel codes live in that process's memory (see
  [architecture.md](architecture.md#8c-real-time-1v1-đối-kháng)). A reverse proxy must forward WebSocket upgrades on
  `/api/pvp/ws` (Cloudflare does by default; for nginx add `proxy_http_version 1.1` and the `Upgrade` / `Connection`
  headers, and a read timeout above 60 s). Restarting the container ends every live match.
  `SYNTAX_STACK_PUBLIC_URL` (else the forwarded host) is used for the duel link and for the `wss://` origin in the
  page's CSP. Elo ratings are in `ranked.sqlite` on the volume.
- **Fonts are self-hosted.** Be Vietnam Pro (weights 400, 600 and 800; latin and vietnamese subsets, about 99 KB) is
  in `frontend/vendor/fonts/be-vietnam-pro/` with its OFL licence (`OFL.txt`) and an `@font-face` file (`fonts.css`).
  `frontend/index.html` preloads the 400 latin file and links `fonts.css`. The page makes no request to Google
  Fonts, so it also renders the same with no internet access beyond the site. The latin subset covers German
  *ä ö ü ß*. Only `tools/social/og-card.html`, an offline build tool for the share image, still uses Google Fonts.
- **Several workers.** Rooms, ranked runs and ratings are in SQLite files shared by workers. With
  `SYNTAX_STACK_REDIS_URL` set, the rate limits, the tutor quotas, the counters and the reply cache are shared too.
  Live matches and the two tutor slots are still per process. Use one worker.
- **Redis store (optional).** Set `SYNTAX_STACK_REDIS_URL` to a Redis the server can reach (the host Redis on the
  loopback address works with `network_mode: host`). On the server, put it in `.env`; `compose.yaml` passes it to the
  container, and the change applies when the container is recreated (`bash deploy/update.sh --force`). Use a
  database number of its own (such as `/1`) when the Redis is shared. The live server uses Redis since 2026-12-02.
  Nothing else changes: with it unset the app behaves as before. Details:
  - **What moves.** The sliding-window rate limits (rooms, ranked, race, nickname, pvp, custom, listen, sync), the
    tutor daily quotas (global, per device, per IP), the tutor counters shown in `/api/health` and the tutor reply
    cache. Live 1v1 matches, tickets, the two tutor slots, SQLite data and the leak guard stay in the process.
  - **Keys.** Every key starts with `satz:`, the device and IP part is a SHA-256 hash, and every key has a TTL: the
    window length for rate limits, local midnight for daily counters, 24 hours for cached replies. Nothing needs
    cleaning up by hand, and the Redis can be shared with other apps.
  - **Atomic check.** A request that counts against several buckets (device and IP, or the global and the client
    quota) is checked in one Lua script: all buckets have room or none is charged.
  - **Outage.** Each operation falls back to the in-memory store when Redis raises an error (timeouts are 0.2 s,
    no retry), and tries Redis again on the next call. One warning, `Redis unavailable; using in-memory store`, is
    logged at most every 5 minutes; it never contains the URL or the error text, because the URL may hold a
    password. The memory and Redis histories are separate: while Redis is down, counts restart from zero in the
    process, and when it returns, the Redis counts (not the memory ones) apply. A short outage can therefore let a
    few extra calls through; it never blocks play.
  - **Check it.** `GET /api/health` has `"store": "redis"` or `"memory"`. A server that was set up for Redis but
    shows `memory` cannot reach it: check the URL, the Redis service and the firewall. The app also probes once at
    startup.
  - **Package.** `redis>=5` is in `requirements.txt`; tests use `fakeredis[lua]`.
- **Abuse limits built in.** Request bodies over 64 KB get `413`, lists in requests are capped (`422` past the
  cap), each device gets `SYNTAX_STACK_TUTOR_CLIENT_LIMIT` AI calls a day (and each IP 250), rooms, runs, races,
  matchmaking, custom sets, listening audio and sync codes have hourly limits per device and per IP, and the API
  docs are off. There is **no general rate limiting** in the app: on the live site add a Cloudflare
  rate-limiting rule for `/api/*` (*Security > WAF > Rate limiting rules*; the free plan includes one rule). Size
  it for a shared school IP, where a whole class sits behind one address: about 600 requests a minute per IP, with
  WebSocket upgrades (`/api/pvp/ws`) excluded from the rule. The free plan only counts over 10 seconds and matches
  on the path, not the host, so there the rule covers `/api/` on every site of the domain; allow about 300 requests
  per 10 seconds so a class that opens the game together is not blocked. This is a dashboard step on Cloudflare, not part of
  the repo, so the repo does not show whether it is set. The per-device and per-IP values are in
  [validator-and-safety.md](validator-and-safety.md#6-quotas-and-limits).
- **`X-Device-Id` header.** The frontend sends it on every API request (a random 32-character id kept in local
  storage). The server uses it, hashed, so that per-client limits count each device and a class
  behind one IP does not share them. The header is optional: without it (or if it is longer than 64 characters)
  the limits count the IP alone. A reverse proxy must pass it through.
- **Timeouts.** The server waits 20 s for standard tutor calls and 28 s total for the multi-step Misaki agent (25 s read timeout for streaming voice). The browser waits 30 s for tutor calls (`TUTOR_TIMEOUT_MS`), 45 s for the
  Misaki puzzle call and 15 s for other calls. A reverse proxy in front of the app must allow at least 45 s for a
  response (for nginx, `proxy_read_timeout`). The 1v1 WebSocket needs the read
  timeout above 60 s noted above.
- **Browser security headers** on every response: HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, `Permissions-Policy`. The page also gets a strict Content-Security-Policy
  (`content_security_policy` in `app/main.py`): scripts only from this site plus the inline import map by its exact
  SHA-256 hash and Cloudflare Web Analytics (`static.cloudflareinsights.com`, reporting to
  `cloudflareinsights.com`), the Live2D Cubism Core file by its exact path, styles only from this site (plus
  inline `style` attributes, `style-src 'self' 'unsafe-inline'`) and fonts only from this site (`font-src 'self'`).
  Cloudflare's inline bot-detection snippet (*JavaScript
  detections*) stays blocked: it changes on every request, so allowing it would need `'unsafe-inline'`. The browser
  logs one CSP message for it; the game is unaffected.
- **Visitor IPs** are read from Cloudflare's `CF-Connecting-IP` header (else the direct peer). They and the
  `X-Device-Id` header are only used, hashed, for the per-device and per-IP tutor quotas and rate limits, kept in
  memory and never logged. A device that reaches the app directly (LAN, bypassing Cloudflare) can fake that
  header, and any client can send any `X-Device-Id`.
- **No learner code runs on the server.** The old Python runner is gone; see
  [validator-and-safety.md](validator-and-safety.md#7-threat-model) for what is and is not protected.
- **Secrets.** Keep `SYNTAX_STACK_TUTOR_TOKEN` and `SYNTAX_STACK_GEMINI_API_KEY` out of git. Compose supplies both
  from the server environment (`.env` on the server, which `git reset` leaves alone).
- **Health check.** `GET /api/health`; treat `puzzles: 0` as a deployment error (database missing).
- **Caching and asset versions.** The server renders `index.html` itself (`render_index` in `backend/app/main.py`):
  every stylesheet and `js/main.js` gets `?v=<build>`, and an import map points each JS module at its versioned
  URL, so a CDN can never pair new HTML with old CSS/JS. `<build>` is `SYNTAX_STACK_BUILD` (the git commit when
  deployed by `deploy/update.sh`) or a hash of the frontend files. Response headers: versioned CSS/JS `public,
  max-age=31536000, immutable`; HTML and other code `no-cache` (revalidated with ETag); images and icons one day;
  `/api/*` `no-store`. The live page reports its build in the `X-Build` response header.
- **Cloudflare** (the live site at `satz.screepai.moe` sits behind it, as the older site does). Set *Caching > Configuration > Browser Cache TTL* to **Respect Existing Headers**; otherwise Cloudflare
  replaces the headers above with its own 4-hour TTL. Versioned URLs make deploys safe either way. No minification.
- **Live2D model.** The model files are not in git. Copy them once into the stack directory's `frontend/live2d/`
  (see [misaki-chat.md](misaki-chat.md#9-offline-fallbacks-safety-and-live2d-model-setup)); without them the chat shows the keycap avatar.

### Offline listening audio

The "Nghe" practice switch can read a word-order sentence with a server voice. The server makes the clips with
**Piper 1.8.0** (GPL-3.0-or-later, run on the server only and never sent to browsers) and the **Thorsten medium**
German voice (dataset CC0), pinned to Hugging Face commit `03b8afc6a42ab34599a268d00c874e0024f4345c`.

- Set `SATZ_LISTEN_SECRET` to a stable random secret in the server's `.env` before deploying (compose passes it
  through). Without it the URLs stop working at every restart.
- The Docker build downloads the model and its config (about 63 MB, checksums verified) into the read-only
  `/opt/satz-tts`; the build needs network access.
- Audio is cached in the existing `custom-sets` volume under `/var/lib/syntax-stack/tts` (writable by image uid
  10001; an externally provisioned volume must be owned by uid 10001 too). The cache is pruned at 300 MB, least
  recently used first. Each client may cause 60 new syntheses an hour; a cached clip is free. The same volume also
  holds `custom.sqlite`, `rooms.sqlite`, `ranked.sqlite`, `sync.sqlite`, and `reinforce.sqlite`.
- For local development download the same two files from the Dockerfile URLs into `backend/data/tts-voice/`, or set
  `SATZ_TTS_VOICE` to the `.onnx` path. `SATZ_TTS_CACHE` overrides the local default `backend/data/tts-cache/`.
- A missing Piper or model disables server audio quietly; the browser's German voice reads instead. Playback speed is
  the browser's and does not make another file.

### Production server: Satz Stack beside the live Syntax Stack

Satz Stack deploys to the owner's own server with the same pull-from-GitHub process as the older Python
site, **alongside it, never replacing it**. The site is live at https://satz.screepai.moe. These are the defaults
the scripts in `deploy/` use:

| Item | Satz Stack | Live Syntax Stack (untouched) |
| --- | --- | --- |
| Domain | `satz.screepai.moe` | `syntax.screepai.moe` |
| Repository, branch | `github.com/screepai/Syntax-Stack`, `main` | its own repository |
| Stack directory | `/opt/stacks/satz-stack` | `/opt/stacks/syntax-stack` |
| App port | 8001 (`SYNTAX_STACK_PORT`) | 8000 |
| Compose project | `satz-stack` | its own |
| Tutor webhook | `.../webhook/satz-stack-tutor` (import `deploy/n8n-tutor.json` as a separate n8n workflow) | its own workflow |
| Update log, lock | `~/satz-stack-update.log`, `/tmp/satz-stack-update.lock` | its own |
| Reverse proxy | `satz.screepai.moe` to `127.0.0.1:8001` | to `127.0.0.1:8000` |

The environment variable names stay `SYNTAX_STACK_*` for both. The two scripts refuse to run inside
`/opt/stacks/syntax-stack`, so they cannot touch the live site by mistake.

A cron job runs `deploy/update.sh` every 5 minutes (it is installed by `deploy/server-setup.sh`):

1. `git fetch` the branch (`main`); if `origin/main` has not moved, stop. Nothing is rebuilt.
2. `git reset --hard origin/main`. Untracked server files are kept: `.env` (tutor token, `SYNTAX_STACK_BIND`,
   `SYNTAX_STACK_PORT`, `SYNTAX_STACK_REDIS_URL`), the Live2D folder.
3. `docker build --target checks .` verifies the candidate while the current container serves traffic. A failure
   resets the checkout to the previous commit and leaves the container running.
4. `docker compose --project-name satz-stack up -d --build --remove-orphans` with `SYNTAX_STACK_BUILD=<commit>`.
5. Poll `/api/health` on the app port for up to 60 s. If it never answers, reset to the previous commit and redeploy
   that (automatic rollback), and exit non-zero.

**After a deploy that changes Misaki's prompts or tools, import `deploy/n8n-tutor.json` into n8n again** and publish
it: it carries the `misaki_puzzle` task (Misaki's puzzle sets) and the `article_drill` and `make_puzzle` chat tools.
Until then Misaki's chat falls back to authored text for those. Check that the container user can write to the volume
(`/var/lib/syntax-stack`, uid 10001): the first listening request creates `tts/` there.

So **deploying = pushing to `main`**. A `flock` stops two runs overlapping. Push while nobody plays: a restart ends
every live 1v1 match.

```bash
ssh <user>@<server> bash /opt/stacks/satz-stack/deploy/update.sh --force   # deploy now
ssh <user>@<server> tail -n 30 ~/satz-stack-update.log                     # what happened
```

### Difficulty ID upgrade

The browser and API use `easy` (Dễ) and `standard` (Chuẩn). Open tabs from an earlier release need a reload.
Stored rooms, races, and ranked runs are converted on first database access. Their codes, seeds, scores, and
recorded puzzle attempts are retained. A converted race uses its new difficulty for subsequent puzzle selection.
Saved browser and synced preferences are converted when loaded. If rolling back to a release that requires the
former IDs, restore pre-upgrade copies of `rooms.sqlite` and `ranked.sqlite` together with the old release.

First-time setup, when the server is ready: `ssh <user>@<host> 'bash -s' < deploy/server-setup.sh`. It clones the
repository into `/opt/stacks/satz-stack` (or, if the directory exists, backs it up to
`~/satz-stack-backup-<date>.tgz` and turns it into a checkout), deploys, and installs the cron job. It is safe to
re-run. Override `SYNTAX_STACK_REPO`, `SYNTAX_STACK_BRANCH` or `SYNTAX_STACK_DIR` if needed. Then:

1. Create `/opt/stacks/satz-stack/.env` with `SATZ_LISTEN_SECRET` (a stable random secret, for example
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`), `SYNTAX_STACK_TUTOR_TOKEN` (and
   `SYNTAX_STACK_GEMINI_API_KEY` and `SYNTAX_STACK_REDIS_URL` if used).
2. Import `deploy/n8n-tutor.json` as a new n8n workflow, set its credentials and publish it
   ([ai-tutor.md](ai-tutor.md#6-setting-up-the-reference-n8n-workflow)).
3. Copy the Live2D model into `/opt/stacks/satz-stack/frontend/live2d/`. The files must be readable by the
   container user (uid 10001): `chmod -R a+rX /opt/stacks/satz-stack/frontend/live2d`.
   `deploy/update.sh` does this on every deploy.
4. Add the reverse-proxy and DNS entries for `satz.screepai.moe` to `127.0.0.1:8001`, and the Cloudflare rules above.

## 7. Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Misaki shows the keycap avatar; the console shows 401 for /live2d/… | The Live2D folder on the server is not readable by the container user (uid 10001); Starlette answers a permission error with 401 | `chmod -R a+rX /opt/stacks/satz-stack/frontend/live2d` (no restart needed), or redeploy (`update.sh` does it). |
| `Address already in use` / `[Errno 10048]` when starting uvicorn | Another process uses the port | Pick another port (`--port 8003`); the frontend works on any port. Find the owner with `netstat -ano \| findstr :8000` (Windows) or `lsof -i :8000` (macOS / Linux). On the server, `SYNTAX_STACK_PORT` must differ from the older site's 8000. |
| The page loads but puzzles never appear; a dialog "Không tải được câu đố" with "Thử lại" | API unreachable or returning an error | Open `/api/health`. Check the server console. The dialog repeats until the request succeeds. |
| `GET /api/health` shows `"puzzles": 0`, and `POST /api/puzzle/next` returns 404 "Chưa có ngân hàng câu đố (puzzles_de.sqlite). Chạy scripts/generate_bank_de.py trước." | The database file is missing or `SYNTAX_STACK_DB` points to the wrong path | Run `scripts/generate_bank_de.py`, or fix the variable. |
| A scene edit has no effect | Scenes are cached at first use | Restart the server. |
| `Malformed: The configured bank must contain German puzzles.` | `SYNTAX_STACK_DB` points at an old non-German bank | Point it at `puzzles_de.sqlite` or rebuild it. |
| `ModuleNotFoundError: app` when running tests or uvicorn | Wrong working directory | Run from `backend/`, or add `--app-dir backend` from the repository root. |
| `UnicodeEncodeError` printing Vietnamese or German in a Windows console | Console code page is not UTF-8 | Set `PYTHONUTF8=1` (PowerShell: `$env:PYTHONUTF8='1'`) or run `chcp 65001`. Relevant to scripts that print text, such as the generator. |
| pytest cannot create its temp directory on Windows | Directory permissions under impersonation | Set `SATZ_PYTEST_INHERIT_TEMP_PERMISSIONS=1` (section 5). |
| The tutor never shows (MISAKI AI block missing, a plain note instead) | The game is using the canned fallback | Work through the checklist below. |
| Browser console shows CORS errors | The page is not served by the FastAPI app | See the CORS section below. |
| `docker compose up` starts but the tutor cannot be reached | `network_mode: host` may not behave like Linux (Docker Desktop), or n8n is not on `127.0.0.1:5678` | Change `SYNTAX_STACK_TUTOR_URL`, or run without Docker. |
| Practice "Nghe" plays the browser voice, `GET /api/listen/...` answers 503, or the log says "SATZ_LISTEN_SECRET missing" | Piper or the voice file could not be loaded (`SATZ_TTS_VOICE`), or the secret is not set | Check the log for "Listening audio unavailable"; set `SATZ_LISTEN_SECRET` in the server `.env`; in Docker the voice is at `/opt/satz-tts`. |
| The "Nghe" button never appears | No voice ticket: no tutor provider key, or the daily limit is 0 | Set the n8n pair or the Gemini key and a non-zero `SYNTAX_STACK_TUTOR_DAILY_LIMIT`. |

### Unexpected duel endings

The server writes single-line JSON diagnostics prefixed with `pvp ` through Uvicorn's INFO logger.
Read them with `docker compose logs --since 30m game | grep 'pvp '`. Group records by `match`; the
`seed` and elapsed match time are included. Logs contain no nicknames, device ids or match/socket tokens.

- `start`: match kind, game difficulty, bot/Misaki levels and training flags.
- `incoming`: receiver's side (0 or 1), source (`opponent` or `overtime`), rows, pending queue size and
  cumulative received count. Opponent attacks also identify the sender's side.
- `landing`: placement and its cells, pending/landed row count, board before and after, and end reason.
  Boards are eight strings, top row first: `.` empty, `#` normal block, `B` error tile. The before-board
  excludes the new placement; `cells` identifies the cells it added. A fatal landing leaves that placed
  board intact, so the exact cells that would have crossed the top can be inspected.
- `stale_place`: a move rejected because its received count predates an incoming attack.
- `end`: winner's side, reason, both boards and each side's sent/received/score counters.

Incoming rows destroy any block pushed above the top row; that is never fatal. A player loses only
when no tray piece fits. Overtime contributes incoming rows even if the
opponent sent none.

To autoplay locally, from `backend/` run:

```bash
python -m tests.pvp_audit --games 100 --log pvp-audit.jsonl
```

This uses the existing deterministic bot-vs-bot harness and virtual clock on the real match engine.
It checks each landing's legality, exact board shift, top-out condition, attack counts and final result;
prints a summary and appends the JSON evidence to the requested file. It does not drive a browser or
contact production. HTTP/WebSocket autoplay remains covered by `tests/test_pvp_match.py`.

### Tutor unavailable, game uses canned text

The game cannot tell a user that the tutor failed; it returns `source: "canned"`. Check in this
order:

1. Are **both** `SYNTAX_STACK_TUTOR_URL` and `SYNTAX_STACK_TUTOR_TOKEN` set in the environment of the
   *running* process? They are read per call, but a process only sees variables that existed when it
   started, so restart after changing them.
2. Does the URL answer from the game server? Use the `curl` command in
   [ai-tutor.md](ai-tutor.md#6-setting-up-the-reference-n8n-workflow). It must return JSON with a non-empty `text`
   of at most 750 characters, within 20 seconds, with HTTP 2xx.
3. Is the n8n workflow **published** and is the URL the *production* one
   (`/webhook/...`, not `/webhook-test/...`)?
4. Does the header value in n8n match `SYNTAX_STACK_TUTOR_TOKEN` exactly? A mismatch is a non-2xx
   status, which falls back.
5. Look at the server's stderr for `Tutor unavailable (<ExceptionName>)` (for example `ReadTimeout`,
   `ConnectError`, `HTTPStatusError`, `ValueError`). The repo has no logging configuration, so Python's
   default handler prints just that line.
6. Busy? Only 2 tutor calls run at once per process; extra concurrent requests get canned text
   immediately by design.
7. The same request twice returns the same text: identical requests are cached (128 entries per
   process).

### CORS

The frontend is meant to be opened through the FastAPI server (`http://localhost:8000/`). All its URLs
are relative, so there is no cross-origin request and CORS never applies. The middleware allows only
origins matching `^http://(localhost|127\.0\.0\.1)(:\d+)?$` (any port), all methods and headers, no
credentials; other origins, including a LAN IP address, get no CORS header (`test_cors_headers`).

If you serve `frontend/` from a different server (for example `python -m http.server 5173 -d
frontend`) and open it **without** `?mock=1`, its `/api/...` requests go to that static server, not to
FastAPI, and fail. Use `?mock=1` for UI work, or open the app on the FastAPI port. A genuinely
separate frontend origin would need absolute API URLs in `frontend/js/api.js`, which is not
supported today.

## 8. Maintenance checklist

- Changed a template, `mistakes_de.yaml` or the lexicon: regenerate, read the report, run tests, commit the
  database and the report.
- Changed a scene: update `tests/test_satz.py` if the id list changed, restart the server.
- Changed the checker or the lexicon: run `test_checker.py`, `test_lexicon.py`, `test_satz.py` and
  `test_bank_de.py` (the bank is re-verified with the new rules; re-run the generator too).
- Changed Misaki's prompts or tools: edit `tutor_prompts.py` and `deploy/n8n-tutor.json` together
  (`test_tutor_gemini.py` compares them) and publish the workflow again.
- Changed an API field: update `docs/api-contract.md`, `frontend/js/api.js`, the mocks and the tests.
- Before a demo: start the server, open `/api/health`, play one puzzle and one scene, and test the tutor and
  "Nghe" once if they are configured.

## 9. Open questions

- **Live2D deploy check (V1).** Model files intentionally remain outside git. Confirm that the read-only
  production model folder has been populated; this checkout does not establish deployment completion.
- **Cloudflare rule (V2).** Confirm the dashboard rate-limit rule described in section 6, including shared-IP
  sizing and the WebSocket exception. The repository cannot establish whether it is enabled.

Settled: the German site uses its own `satz-stack` project/data volume; the historical `custom-sets` volume
name and `SYNTAX_STACK_CUSTOM_DB` variable are intentional. `tests/test_bank_fresh.py` checks the committed
bank against fresh generation. Runtime dependencies are pinned in `requirements.lock`; Docker has a default
command and health checks. See the [current inventory](open-questions.md).
