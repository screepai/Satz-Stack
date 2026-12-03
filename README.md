# Satz Stack

Satz Stack is a browser game that teaches German to Vietnamese learners at CEFR A1 to A2. It is the German
fork of Syntax Stack, a Python-learning game by team Le Rouge at BTEC FPT; the Python content was removed.
Play it at **https://satz.screepai.moe**.

- **Wort Rescue**: an 8x8 block puzzle. Every full row or column locks until the player solves a short German
  puzzle (fill the gap, pick the right sentence, put the words in order, fix the mistake) on one of four topics:
  Mạo từ (articles), Cách & giới từ (cases and prepositions), Động từ (verbs) and Trật tự câu (word order).
  One wrong answer leaves an error row of ✕ tiles; the second ends the run with a study plan. The bank covers
  26 **grammar points**, including adjectives, the genitive, personal pronouns by case, the Perfekt and
  weil/dass clauses. The checker accepts subordinate clauses in either order and final or embedded relative
  clauses; `clause_needs_verb`, `wrong_conjunction` and `relative_pronoun` explain clause errors. The level switch
  has two choices: **Dễ** (3 answer options, first hint free) and **Chuẩn** (4 options).
- **Satz Rows**: each board row is one German sentence. The verb is given; the learner adds the preposition,
  article and noun. Scenes cover travel, presents, the weekend, shopping, descriptions and possession.
  A row only clears when the grammar checker accepts the sentence.
- **Misaki**: the Live2D German tutor. She explains what the checker found, suggests what to play, chats about
  German, writes **custom puzzle sets** on request (or from your recent mistakes; the checker verifies every
  sentence), and reads correct sentences aloud with a German voice (the "Nghe" button). She is advisory only.
  Her voice for explanations can be Vietnamese, English or Japanese, separate from the **VI | EN** text setting.
- **Play together**: real-time 1v1 duels (against a friend or Misaki, who has four levels and a training mode),
  a ranked leaderboard and friend races whose scores the server verifies by replaying the moves, and a **live
  classroom** where a teacher opens a room (for a level, or for a custom set), students join by QR code, checked
  answers update the class dashboard, and the teacher can download the class as CSV files.
- **Make puzzles from a sentence**: paste one to five German sentences (the "Tạo câu đố từ câu" button in the
  teacher column, `Ctrl+Alt+2`). The checker verifies the sentences and every wrong option, and the game builds
  up to four puzzles per sentence plus a Satz Rows scene with one row per sentence. A `?set=` link shares the set
  for 30 days. No AI and no code execution are involved.
- **Practice tools**: a **der/die/das drill** (60 seconds, practice only); **Ôn tập**, a spaced review that brings
  mistakes back after 1, 3, 7 and 14 days (at most 10 a day); a **skill map** with an "Điểm ngữ pháp" section where
  each grammar point has a "Luyện" run of 5 puzzles; and **listening** practice, where a word-order puzzle can be
  heard first, read by a German server voice (Piper, Thorsten) or, failing that, by the browser.
- **Sync codes**: no accounts. A code like `01AB-CDEF-GHJK` carries your progress between devices ("Đồng bộ
  thiết bị"); the server stores only a hash of the code, plus your progress data until the code has been
  unused for 180 days.
- **More**: practice by your own mistakes, generated friendly nicknames, a **VI | EN** language switch
  (Vietnamese by default; `?lang=en` also works) and a light | dark theme switch beside it (it follows the
  system until you choose).

A deterministic German grammar checker, not an AI, decides what is correct. One FastAPI process serves the JSON
API, the 1v1 WebSocket and the plain HTML/CSS/JS frontend. The German content is A1 to A2 and has not been
reviewed by a German teacher yet; a mentor will review it later.

## Try it

Open [Chat with Misaki](https://satz.screepai.moe/?demo=misaki&lang=en) or run it locally
as below and open `http://localhost:8000/?demo=misaki`. Ask her to open Wort Rescue, then a Satz Rows scene.

## Quick start

Requires Python 3.12 or newer. Commands start in the repository root.

**Windows (PowerShell)**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\generate_bank_de.py     # optional: data\puzzles_de.sqlite is already committed
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

**macOS / Linux**

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/generate_bank_de.py         # optional: data/puzzles_de.sqlite is already committed
.venv/bin/python -m uvicorn app.main:app --port 8000
```

Open **http://localhost:8000/**. Set `SYNTAX_STACK_API_DOCS=1` to enable the API explorer at `/docs`. The
`GET /api/health` endpoint reports the playable puzzle count and tutor status.

**Run the tests** (from `backend/`):

```bash
.venv/bin/python -m pytest -n 4 --dist worksteal -m "not slow" -q -p no:cacheprovider
```

The golden tests replay games in Node.js and compare the results with the Python engine. From the repository root,
`node --test frontend/tools/*.test.mjs` runs the frontend tests and `node frontend/tools/i18n-coverage.mjs` checks translations.
Run `docker build --target checks .` for the full backend and frontend checks used by CI and deploy.
For Windows setup and test options, see [the operations guide](docs/operations.md#5-tests).

Enable the optional tutor with `SYNTAX_STACK_TUTOR_URL` and `SYNTAX_STACK_TUTOR_TOKEN` for n8n, or
`SYNTAX_STACK_GEMINI_API_KEY` for direct Gemini. A server-side Gemini key also enables streaming speech when n8n
handles chat. The game has authored hints and explanations for when the AI is unavailable. See
[tutor setup and deployment](docs/operations.md#environment-variables). The variable names still start with
`SYNTAX_STACK_`; they were kept on purpose.

Run uvicorn with **one worker**: 1v1 matches live in the server process.

Listening audio is optional locally: it needs the Piper voice files and `SATZ_LISTEN_SECRET` (the server's `.env`
in production); without them the browser voice reads the sentence
([docs/operations.md](docs/operations.md#offline-listening-audio)).

UI work without the backend: `python -m http.server 5173 -d frontend`, then open
`http://localhost:5173/?mock=1` ([docs/frontend.md](docs/frontend.md#14-mock-mode-and-demo-hooks)).

## Deploying

Satz Stack runs on the owner's own server **beside** the live Syntax Stack, never replacing it, at
`satz.screepai.moe`. It uses the same pull-from-GitHub process: **push to `main`** and the server picks it up
on its next five-minute check. It runs the regression suite before deploying, then checks `/api/health` and rolls back if startup fails. The
defaults are the folder `/opt/stacks/satz-stack`, port 8001, the compose project `satz-stack` and the n8n
webhook `satz-stack-tutor`. Details, the checklist before the first deploy, and manual commands:
[docs/operations.md](docs/operations.md#production-server-satz-stack-beside-the-live-syntax-stack).

## Repository layout

```
sextax-deutsch/
├── README.md                          this file
├── Dockerfile, compose.yaml           container build and run (Linux host)
├── .dockerignore                      whitelist of files that go into the image
├── deploy/
│   ├── n8n-tutor.json                 importable n8n workflow for the tutor webhook (German tutor)
│   ├── update.sh                      server: pull main from GitHub and redeploy (cron, every 5 min)
│   └── server-setup.sh                one-time server setup: git checkout + cron job
├── docs/                              documentation (index: docs/README.md)
│   ├── deutsch-plan.md                the plan for the German version, with its status
│   └── satz-redesign-spec.md          the "Bauhaus blocks" redesign (in progress)
├── backend/
│   ├── app/
│   │   ├── main.py                    FastAPI routes, request models, CORS, static mount
│   │   ├── i18n.py                    X-Lang middleware and vi/en text helpers
│   │   ├── checker.py, lexicon.py     the deterministic German grammar checker and its lexicon loader
│   │   ├── bank.py                    Wort Rescue: select puzzles, build public view, check answers
│   │   ├── rows.py                    Satz Rows: scenes, board assembly, per-sentence checking, practice
│   │   ├── custom.py, custom_gen.py   "make puzzles from a sentence": storage, rate limit, verified puzzle generation
│   │   ├── grammar.py, drill.py       grammar point catalogue; der/die/das drill samples
│   │   ├── listen_tts.py              listening audio: signed URLs, Piper voice, disk cache
│   │   ├── sync.py                    sync codes (hashed bearer codes, opaque progress)
│   │   ├── room_exports.py            classroom CSV exports
│   │   ├── hints.py                   authored (canned) hints
│   │   ├── rescue_engine.py           Python port of game.js for server-side replay
│   │   ├── ranked.py                  ranked runs, races and leaderboards (verified by replay)
│   │   ├── pvp.py                     real-time 1v1 matches over WebSocket
│   │   ├── pvp_bot.py, pvp_coach.py   Misaki as opponent (search) and as training coach
│   │   ├── rooms.py                   live classroom rooms and the teacher dashboard data
│   │   ├── nicknames.py               generated friendly nicknames (vi and en)
│   │   ├── misaki.py, misaki_voice.py chat safety, actions, puzzle sets, authored replies, signed speech tickets
│   │   └── tutor.py, tutor_prompts.py n8n and Gemini client, German prompts, cache and quotas
│   ├── content/
│   │   ├── lexicon/*.yaml             nouns, verbs and word classes the checker knows (with vi and en glosses)
│   │   ├── grammar_points.yaml        the 26 grammar points (key, topic, vi and en names)
│   │   ├── templates_de/*.yaml        24 Wort Rescue templates (4 topics x 6 types), vi + *_en text
│   │   ├── levels/d1..d19.yaml        19 Satz Rows scenes
│   │   ├── mistakes_de.yaml, mistake_labels.yaml  named common mistakes and their short labels
│   │   ├── misaki_coach.yaml          Misaki's authored coaching lines
│   │   └── nickname_words.yaml, name_blocklist.yaml  nickname words, free-name filter
│   ├── data/
│   │   ├── puzzles_de.sqlite          generated German puzzle bank (committed output)
│   │   ├── generator-de-report.txt    report of the last bank build
│   │   └── custom.sqlite              custom puzzle sets, created at run time (not committed)
│   ├── scripts/
│   │   └── generate_bank_de.py        offline bank generator and verifier
│   ├── tests/                         pytest suite (test_custom_puzzles.py: custom sets); js_harness/ plays the real game.js in Node
│   ├── requirements.txt, pytest.ini, README.md
│   └── MIGRATION_REPORT.md, GREP_REPORT.md   what step 5 removed, and the leftover old names
└── frontend/
    ├── index.html                     all screens; loads js/main.js
    ├── css/                           base, game, rows, modal, features, ranked, rooms, pvp, misaki
    ├── tools/i18n-coverage.mjs        checks every Vietnamese UI string has an English translation
    └── js/                            ES modules, no build step
        ├── main.js                    boot, screens, Wort Rescue controller, demo shortcuts
        ├── i18n.js, i18n-core.js, i18n-en.js  language switch and the English dictionary
        ├── game.js, pieces.js, rng.js Wort Rescue rules, block shapes, seeded RNG (no DOM)
        ├── board.js                   Wort Rescue board, tray, drag, animations
        ├── puzzle-modal.js            puzzle panel (4 puzzle types, hints, "Chốt", result, "Nghe")
        ├── rows-game.js, rows-board.js, rows-screen.js  Satz Rows rules, board, screens
        ├── sentence-voice.js          the "Nghe" button for a German sentence
        ├── pvp.js, pvp-screen.js, pvp-match.js, misaki.js  1v1 lobby, match UI, Misaki
        ├── misaki-chat.js, misaki-stage.js, misaki-voice.js  Live2D tutor, chat and playback
        ├── ranked.js, race.js, leaderboard.js, runlog.js, rank-ui.js  ranked play and races
        ├── rooms.js                   live classroom (teacher and student)
        ├── skills.js, puzzle-run.js   skill map with grammar points; shared runner for short puzzle sequences
        ├── drill.js                   der/die/das drill
        ├── reviews.js, review-session.js  spaced review "Ôn tập": schedule and session
        ├── sync.js, sync-ui.js        sync codes: allowlist and merge rules (pure), screen and auto sync
        ├── speech.js                  listening: server audio first, browser voice as fallback
        ├── custom.js                  "Tạo câu đố từ câu" screen: paste, play, share link
        ├── theme-init.js, theme.js    light | dark theme: set before first paint, and the switch
        ├── identity.js                nicknames and device id
        ├── editor.js                  panel components (label tab, sentence list, tutor note)
        ├── keycap.js, icons.js, ui.js, sound.js  shared UI, motion helper, sound and haptics
        ├── strip.js, start.js, title.js  header strip, start screen and backdrop, page titles
        ├── api.js, storage.js         fetch/WebSocket client (sends X-Lang), localStorage
        └── mock-*.js                  fake API for ?mock=1
```

## Credits and licences

- **Vocabulary.** The A1 to A2 lexicon (`backend/content/lexicon/`, 650 nouns, 276 verbs, 173 adjectives, 28 prepositions, 98 adverbs, 23 number words,
  2 conjunctions and 8 contractions) was extended with the Goethe-Institut A1 to A2 word lists as headwords. Its
  grammar facts (gender, plural, verb forms, participles) come from English Wiktionary via
  [kaikki.org](https://kaikki.org), licensed **CC BY-SA 4.0**; the Vietnamese and English glosses and the verb frames
  were written for this game.
- **Listening voice.** Piper 1.8.0 (GPL-3.0-or-later) runs only on the server and is not shipped to browsers. The
  German voice is Thorsten (medium), whose dataset is CC0.
- Third-party browser libraries: `frontend/vendor/LICENSES.txt`.

## Documentation

| Document | Purpose |
| --- | --- |
| [docs/README.md](docs/README.md) | Index of all documents and a glossary |
| [docs/deutsch-plan.md](docs/deutsch-plan.md) | The plan for the German version and its status |
| [docs/architecture.md](docs/architecture.md) | Components, state ownership, diagrams, trust boundaries |
| [docs/state-machines.md](docs/state-machines.md) | State machine owners, transitions, and verification |
| [docs/validator-and-safety.md](docs/validator-and-safety.md) | The grammar checker, error groups, Misaki's safety rules, quotas, threat model |
| [docs/puzzle-bank.md](docs/puzzle-bank.md) | Templates, generator pipeline, selection, adding content |
| [docs/pvp.md](docs/pvp.md) | Real-time 1v1 rules and protocol, Misaki as opponent and coach |
| [docs/ranked-and-race.md](docs/ranked-and-race.md) | Ranked runs, races, leaderboards, server replay |
| [docs/syntax-rows.md](docs/syntax-rows.md) | Satz Rows scenes, assembly, breakdown, stars, adding a scene (file keeps its old name) |
| [docs/ai-tutor.md](docs/ai-tutor.md) | The optional AI tutor, privacy, cost, n8n setup |
| [docs/misaki-chat.md](docs/misaki-chat.md) | Chat actions, checked reviews, German voice, Live2D |
| [docs/frontend.md](docs/frontend.md) | Frontend modules, state machines, drag, design system, motion, accessibility |
| [docs/operations.md](docs/operations.md) | Setup, environment variables, tests, deployment, troubleshooting |
| [docs/api-contract.md](docs/api-contract.md) | HTTP API contract, including the removed endpoints |
| [docs/design-brief.md](docs/design-brief.md) | Visual design brief (Keycap) and the pointer to the redesign spec |
| [docs/satz-redesign-spec.md](docs/satz-redesign-spec.md) | The "Bauhaus blocks" redesign (in progress) |
| [backend/README.md](backend/README.md) | Backend quick reference |
