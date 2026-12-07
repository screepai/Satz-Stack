# Satz Stack State Machine Registry (UX · DX · AX)

This document is the single-page map of every lifecycle state machine across Satz Stack's frontend (`frontend/js/`) and backend (`backend/app/`).

## Design Standard

Satz Stack uses **zero-dependency, pure, introspectable finite-state machines** built on two tiny primitives:

- **Frontend:** `frontend/js/state-machine.js` (`createMachine({ name, initial, transitions, onTransition })`)
  - Frozen `transitions` adjacency table (`state -> allowed next states`)
  - Monotonic `generation` counter (`bump()` / `stale(token)`) for cancelling stale async continuations
  - Strict `to()` (throws on illegal transition) and guarded `tryTo()` / `is()` / `can()` / `snapshot()`
- **Backend:** `backend/app/state_machine.py` (`StateMachine.define(name, transitions)`)
  - Frozen `transitions` mapping (`state -> frozenset[next_states]`)
  - Works even under `python -O` (never relies on `assert`), raising `IllegalTransition` on invalid edges

Use these primitives whenever a module has **3+ mutually exclusive modes** or **async transitions with cancellation/cleanup**. Keep simple 2-state flags or pure stateless modules free of ceremony.

---

## 1. Explicit State Machines (Code-Enforced)

### Frontend

| Machine | Module | States & Edges | Key Invariant |
| --- | --- | --- | --- |
| **Misaki Live Client** | `frontend/js/misaki-live.js` | `idle -> connecting -> live -> closing -> idle` (`connecting -> closing`) | Single `generation` invalidates `getUserMedia` / worklet setup races. |
| **Misaki Composer Policy** | `frontend/js/misaki-composer.js` | Orthogonal sources `working`, `recording`, `live` → frozen `POLICY` intent table | Every input path queries `composer.allows(intent)` instead of combining flags. |
| **Misaki Recorder** | `frontend/js/misaki-recorder.js` | `idle -> permission -> recording -> transcribing -> idle` (any → `idle` on cancel) | `cancel()` wraps `recorder.stop()` safely, bumps generation, and is a no-op when already `idle`. |
| **Dashboard Watcher** | `frontend/js/dashboard-watch.js` | `idle <-> polling -> backoff -> polling`; any → `paused` / `stopped` | `onSnapshot()` runs outside the network `try/catch` so render bugs never trigger infinite offline retries. |
| **Article Drill** | `frontend/js/drill.js` | `idle -> play\|error`; `play -> error\|result\|idle`; `error -> play\|idle`; `result -> play\|idle` | `resumeAfterError()` transitions `error -> play` and restarts the 60 s timer; `skipTimer` + `fb` cleared together. |
| **PvP Transport (`PvpClient`)** | `frontend/js/pvp.js` | `connecting -> open\|reconnecting\|failed\|closed`; `open -> reconnecting\|failed\|closed`; `reconnecting -> open\|reconnecting\|failed\|closed`; `failed -> closed` | `markFinished()` clears `retryTimer` and bumps generation; overlapping `connect()` closes stale sockets. |
| **Room Progress Reporter** | `frontend/js/room-progress.js` | `idle -> scheduled\|sending\|closed`; `scheduled -> sending\|idle\|closed`; `sending -> idle\|scheduled\|backoff\|closed`; `backoff -> sending\|idle\|closed`; `closed -> sending\|backoff\|closed` | `reset()` bumps `generation` and resets to `idle` so a hung `send()` can never wedge future reports. |
| **Game Phase Contract** | `frontend/js/game.js` | `GAME_PHASES`: `play -> locked\|over`; `locked -> puzzle\|play\|over`; `puzzle -> play\|locked\|over`; `over -> ∅` | `place()` transitions `phase = 'locked'` directly; `canUndo()` requires `phase === 'locked'`. |
| **Transfer Mastery Rules** | `frontend/js/misaki-reinforcement.js` | `fragile -> practicing -> transfer_due -> mastered <-> regressed` | Declarative frozen `STAGE_RULES` evaluated by pure `evaluateSkill()`. |

### Backend

| Machine | Module | Constant | States & Edges |
| --- | --- | --- | --- |
| **Classroom Tournament** | `backend/app/tournament.py` | `TOURNAMENT_MACHINE` | `lobby -> round\|done`; `round -> results`; `results -> round\|done`; `done -> ∅`. `end_round()` refuses re-ending once `ends_at <= now` (monotonic deadline). |
| **PvP Match** | `backend/app/pvp.py` | `PVP_MATCH_MACHINE` | `lobby -> playing\|over`; `playing -> over`; `over -> playing` (private duel rematch). `queue_leave()` closes both sockets and transitions cleanly. |
| **PvP Bot Brain** | `backend/app/pvp_bot.py` | `BOT_BRAIN_MACHINE` | `idle -> solving_lock\|fixing_bug`; `solving_lock -> idle`; `fixing_bug -> idle`. `reset()` replaces direct external `think_until` mutation; missing bug lines abort `fixing_bug` immediately. |
| **Rescue Game Phase** | `backend/app/rescue_engine.py` | `RESCUE_PHASE_MACHINE` | `play -> locked\|over`; `locked -> play\|over`; `over -> ∅`. `place()` owns `play -> locked`; `can_undo()` enforces `locked`; `fail_last_commit()` calls `refresh_status()`. |
| **Ranked Run** | `backend/app/ranked.py` | `RUN_MACHINE` | `open -> verified\|rejected`; `verified -> ∅`; `rejected -> ∅`. `finish_run()` snapshots under `_db_lock`; `record_hint`/`record_answer` target the unanswered/latest serve for recycled puzzles. |
| **Misaki Live Session** | `backend/app/misaki_live.py` | `LIVE_SESSION_MACHINE` | `connecting -> live\|closing`; `live -> closing`; `closing -> ∅`. `audio`, `audio_end`, and `text` all require `phase == "live"`; `interrupted` clears `ai_buf`. |
| **Misaki Agent Loop** | `backend/app/misaki_agent.py` | `AGENT_LOOP_MACHINE` | `working -> working\|repairing\|done`; `repairing -> done`; `done -> ∅`. One repair step max; `initial_checks` SSE card emitted at most once across model failover. |

```mermaid
stateDiagram-v2
    direction LR
    [*] --> lobby : create
    lobby --> round : start_round
    lobby --> done : finish
    round --> results : lazy _refresh (now > ends_at + 30s)
    results --> round : start_round (round_no < rounds)
    results --> done : finish
    done --> [*]
```

---

## 2. Hardened Implicit Lifecycles (Key Invariants)

These larger UI/orchestration modules retain lightweight local state for ergonomics, with explicit guards closing every known race:

| Module | Effective Lifecycle | Hardened Invariants |
| --- | --- | --- |
| `frontend/js/main.js` | `home -> play -> locked -> puzzle -> resolving -> over` | `onPlace`, `onBomb`, and `runLock` wrap `busy` in `try/finally`; `runLock` restores `phase = 'locked'` if aborted before resolution; `tournamentTimeUp()` aborts `ui.abort` and settles `ui.timeUpSignal` for all modals & `confirmDialog`s. |
| `frontend/js/puzzle-modal.js` | `answer -> confirm -> sending -> result -> closing` | `submit()` rejects re-entry while `sending`/`result`/`swapping`/`revealing`/`closing`; `busy` includes `st.revealing`; `explainControl` & `predictionCheck` guard on `st.closing`. |
| `frontend/js/rows-screen.js` | `select -> editing -> checking\|hinting\|revealing -> passed` | `loadGen` prevents stale level loads; `revealBusy` blocks `edit()`, `run()`, and `showHint()`; `run()` uses `try/finally`; verified runs deduplicate `nextRunScene`/`finishRowsRun`, snapshot `run.moves`, and guard every edit and post-await continuation against `run.finished \|\| run.finishing`. |
| `frontend/js/stories-screen.js` | Catalog + Story Load (`loadGen`) + Audio (`playGen`) + Quiz (`quizGen`) | `stopAudio()` settles `playHtmlAudioUrl` cleanly; `quizGen` isolates `checkingQuiz` across story switches; quiz options lock while `checkingQuiz` is true; `openStories()` checks `!ui.root.hidden`. |
| `frontend/js/sync-ui.js` | `unlinked (idle\|creating\|joining) <-> linked (idle\|syncing\|deleting)` | `paintStatus()` disables `#sy-now` during any `linkAction`; 404 auto-unlink clears `timer` and `dirty`; focus updates check `!$('screen-sync')?.hidden`. |
| `frontend/js/misaki-stage.js` | `avatar -> loading -> model (active\|paused) -> portrait` + Arm `idle -> holding -> returning -> idle` | `api.pause/resume/refit` use optional chaining (`live?.`); `webglcontextlost` disconnects `ResizeObserver`, removes listeners, cancels timers/rAF, and destroys PIXI app; failed return motion calls `stopGesture()`. |
| `frontend/js/misaki-chat.js` | Composer (`misaki-composer.js`) + Turn + Voice + Stage | `send()` and `makePuzzle()` clear busy/typing indicators in `finally`; voice startup timeout clears on `onStart` (never aborts healthy streaming speech); `setMood(..., { expectSpeech })` runs before `playVoice()`. |
| `frontend/js/pvp-match.js` & `pvp-screen.js` | Menu/Queue → Match (`wait -> countdown -> play -> ended`) | `bugTap()` holds `busy` across `confirmDialog`; `onEnd()` bails if `tornDown`; `onConnection('open')` preserves lobby overlay before `started`; final cancel exits cleanly via `markFinished()` + `clearTicket()`; mid-final reloads persist `room` so exit returns to the tournament; `pvp-screen.js` cancels orphaned quick-match tickets and scopes `creating = false` to `mine === flow`. |
| `frontend/js/tournament.js`, `tournament-teach.js` & `tournament-watch.js` | Student `wait\|count\|starting\|play\|result\|final`; Teacher `none\|setup\|lobby\|round\|results\|done`; Watch `connecting\|open\|reconnecting\|gone\|closed` | Student `loop()` tears down active game/countdown/final on `403`/`410`, `sendFinish()` checks `roundNo` + `gone`; Teacher locks & re-syncs lobby team pickers, captures `code`/`key` across confirms, and closes watch on unmount; Watch traps `Tab` focus, sets `app.inert` + `body.tw-open`, guards stale sockets (`w.ws !== ws`), stops clock on terminal errors, and skips retries on fatal close codes. |
| `frontend/js/board.js` & `rows-board.js` | Drag/settle `idle -> pointerDown -> dragging -> settling \| flyBack` | `dragGen` + active-state check aborts stale 90 ms settle commits on level/game switch; `setLevel()` resets drag state; `board.js` fly-back preserves `.dragging` on a freshly started drag of the same slot. |
| `frontend/js/custom.js`, `rooms.js`, `ranked.js`, `race.js`, `identity.js` | Form submit, confirm dialogs, queue playback | `custom.js` locks `playRows`/`playAll` and bumps `st.token` on retry; `rooms.js` captures `code`/`key` across confirms, clears `teachView` on unmount, guards nav-away in `openRoomNew`, and restores `openJoin` label; `ranked.js` locks `submit()`; `race.js` guards nav-away in `openRaceNew`; `identity.js` makes `close()` idempotent and clears `app.inert` immediately. |

---

All primary and secondary state machines across `frontend/js/` and `backend/app/` are either code-enforced via `createMachine`/`StateMachine` or hardened with explicit generation/epoch invariants.
