# Hardening & Bug-Fix Audit Report (Tournament + Verified Satz Rows Runs)

This document summarizes all bugs identified and patched across two active feature tracks, plus a self-audit of edge cases and residual risks, formatted for an independent second-pass audit.

- **Track A — Classroom Tournament** (`docs/tournament.md`): Main worktree `f:\projects\sextax-deutsch` (uncommitted working-tree changes on top of `82ee5e8`).
- **Track B — Server-Verified Satz Rows Runs** (`docs/rows-verified.md`): Separate worktree `f:\projects\sextax-deutsch\.claude\worktrees\rows-verified-runs-d831d3` (working-tree hardening on top of `0771e3d`).

---

## Executive Summary

| Track | Issues Found & Patched | Critical | High | Medium / Low | Verification Status |
| --- | :---: | :---: | :---: | :---: | --- |
| A. Classroom Tournament | 10 | 3 | 2 | 5 | `46/46` `test_tournament.py`, `87/87` frontend tests, `i18n-coverage` 2474/2474 |
| B. Verified Satz Rows Runs | 6 | 1 | 1 | 4 | `137/137` (`test_rows.py` + `test_rows_runs.py`), `67/67` frontend tests, `i18n-coverage` 2333/2333 |

---

## Track A: Classroom Tournament (`f:\projects\sextax-deutsch`)

### A1. [CRITICAL] `most_improved` award unit mismatch (`0..1` fraction vs `0..100` percentage)
- **Root cause:** `backend/app/tournament.py:116` emits `most_improved.value` as a `0.0..1.0` percentile rise (`round(float(improved["value"]), 3)`, e.g. `1.0` for 100%, `0.5` for 50%), asserted by `backend/tests/test_tournament.py:254,763`. Meanwhile `frontend/js/mock-tournament.js:180` emitted `0..100` integers, and `frontend/js/tournament-ui.js:45` formatted `` `+${v}% so với vòng đầu` `` directly — rendering `+0.5%` / `+1%` against the real server and also failing the integer regex `/^\+(\d+)% so với vòng đầu$/` in `frontend/js/i18n-en.js:1883`.
- **Fix:**
  - Added `improvedPercent(fraction)` in `frontend/js/tournament-logic.js:142-143` (`Math.round((Number(fraction) || 0) * 100)`).
  - Updated `AWARDS.most_improved.unit` in `frontend/js/tournament-ui.js:45` to call `improvedPercent(v)`.
  - Aligned `frontend/js/mock-tournament.js:180` to emit the same `0..1` 3-decimal fraction (`Math.round((ps.at(-1) - ps[0]) * 1000) / 1000`) as the backend.
- **Regression test:** `frontend/tools/tournament.test.mjs` — `most_improved percentile fraction converts to whole percentage points`.
- **Audit questions for reviewer:**
  - Are there any other places displaying `most_improved.value`? (`tournament-teach.js:295` uses `AWARDS[k].unit(a.value)`; `tournament.js:305` only shows `AWARDS[k].label`.)

### A2. [CRITICAL] Student `doneCard()` never displayed student awards against the real backend
- **Root cause:** `frontend/js/tournament.js:294` reads `S.view.you.awards` (which `mock-tournament.js:212` returned), but `backend/app/tournament.py:392-421` (`student_view`) omitted `awards` from `you`.
- **Fix:**
  - Updated `backend/app/tournament.py:398-427` (`student_view`) to return `"awards": []` in `none`/non-`done` states and `[name for name, won in awards(best, places, closed).items() if won is not None and player["id"] in won["player_ids"]]` when `t["state"] == "done"`.
- **Regression test:** `backend/tests/test_tournament.py:756-768` asserts `you.awards == []` before `done`, `set(you.awards) == {"bug_hunter", "clean_run", "most_improved"}` for winner `b` once `done`, and `[]` for non-winners `a`, `c`.
- **Audit questions for reviewer:**
  - Verify `student_view` still leaks zero fair-play flag fields (`left`, `fast`, `voided`, `flags`) — still asserted by lines 769-771.
  - Verify `_closed(t)` is used consistently with teacher `_block()` when computing `awards(best, places, closed)`.

### A3. [CRITICAL] `tournamentTimeUp()` left Bug-Fix / Last-Commit modals stuck and allowed post-finish mutation
- **Root cause:**
  1. `runLock()` in `frontend/js/main.js:663-688` passed `closeOn: ui.timeUpSignal` to `openPuzzle` and checked `game.phase === 'over'`, whereas `onBugTap()` (`main.js:824-841`) and `afterResolution()` Last Commit (`main.js:910-925`) did neither.
  2. `confirmDialog()` in `frontend/js/ui.js:107-142` had no `closeOn` support; `tournamentTimeUp()` (`main.js:975`) manually deleted `.dialog-backdrop` nodes from the DOM, leaving pending `confirmDialog()` promises (exit confirm, retry dialog, bug-fix confirm, Last-Commit confirm) permanently unresolved.
  3. `tournamentTimeUp()` did not abort `ui.abort`, so an in-flight `fetchPuzzle()` could still resolve/reject after time-up and pop up a retry `confirmDialog`.
- **Fix:**
  - `frontend/js/ui.js:107-152`: added `closeOn = null` to `confirmDialog()`, idempotent `closed` guard, `wrap.dataset.closing` + immediate `app.inert` release when closing, and synchronous teardown (`immediate = true`) on `closeOn` so `screen-tournament` focus is never blocked by a 120 ms fade.
  - `frontend/js/main.js`:
    - Passed `closeOn: ui.timeUpSignal` to `confirmDialog` in `exitGame()` (`L316`), `fetchPuzzle()` retry (`L610`), `onBugTap()` (`L805`), and `afterResolution()` (`L902`), and to `openPuzzle()` in `onBugTap()` (`L835`) and `afterResolution()` (`L924`).
    - Added `|| game.phase === 'over'` guards after every `await` in `fetchPuzzle()`, `onBugTap()`, and `afterResolution()`.
    - Updated `tournamentTimeUp()` (`L974-985`) to call `ui.abort?.abort()` and `ui.timeUp()`, removing the raw `.dialog-backdrop` DOM removal.
- **Audit questions for reviewer:**
  - Check whether `fetchComebackPuzzle` (practice-only) can ever run in tournament mode (`G.mode` is `'rescue'` in tournaments, so `comeback` is `false`, guarded anyway).

### A4. [HIGH] Custom-set rooms & reopened `free`-name rooms kept "Bắt đầu giải đấu" enabled
- **Root cause:** `rooms.js:293` mounts `mountTeach` without `setId` (and before the first summary arrives). `mountTeach()` built `noneView()` with `T.stageKey = 'none'`. When `renderTeach(summary)` received `summary.set_id` or `summary.names === 'free'`, `stage` remained `'none' === T.stageKey`, skipping `build()` while `update()` returned early (`if (!tn) return`).
- **Fix:** `frontend/js/tournament-teach.js:51-56,111`: extracted `stageOf(tn)` returning `` `none:${T.names}:${!!T.setId}` `` when `!tn && !T.setup`, so `build()` rebuilds `noneView()` with disabled state + reason text as soon as `names` or `set_id` changes.
- **Audit questions for reviewer:**
  - Verify `T.setup` cancels/resets cleanly if `summary` suddenly reports `set_id` or `names === 'free'`? (A room's `names` and `set_id` are immutable after creation, so this only changes on the initial snapshot before the user clicks Start.)

### A5. [HIGH] Teacher `endTournament()` passed `null` as `btn`, bypassing double-click lock
- **Root cause:** `frontend/js/tournament-teach.js:143-156,189` called `endTournament(null, primary)`, so `act(btn, ...)` never disabled the button during `POST /tournament/done`.
- **Fix:** Refactored `endTournament(primary = false)` (`tournament-teach.js:145-154`) to capture the created `btn` in the closure and pass it to `act(btn, ...)`.

### A6. [MEDIUM] Early round end during 3-second countdown still launched the game board
- **Root cause:** `runCountdown()` in `frontend/js/tournament.js:319-347` sets `mine.scene = 'count'`, which causes `route()` to return early. If the teacher ended the round early during the countdown, `runCountdown()` still finished the 3 s loop and called `startFromRun()`, launching the board after `ends_at`.
- **Fix:** `frontend/js/tournament.js:337-360`: added `roundStillOpen = () => mine.view?.state === 'round' && nowS() < mine.view.ends_at` check inside the countdown loop and right before `startFromRun()`; if closed, resets `mine.scene` and calls `route()`.
- **Audit questions for reviewer:**
  - If `asked = requestAttempt(mine)` already created an open attempt on the server at `starts_at - 3 s` before the teacher ended the round early, the run stays with 0 served puzzles and is never finished, so it does not count as a placed attempt. Confirm whether `attempt_no` matters if the round is already over (it doesn't; the round is closed).

### A7. [MINOR] Reload-lost toast skipped on final attempt, past 30 s cutoff, or after round end
- **Root cause:** `L.takeLostMarker()` was only called inside `startFromRun()` (`tournament.js:381`), which is never reached when reloading on attempt 5/5, within the last 30 s, or after the round ended — or even on attempt 1/5 until the user clicks "Chơi lại".
- **Fix:**
  - `frontend/js/tournament.js:161-170`: consume `L.takeLostMarker()` in `route()` when landing on `result` or `wait` (with `v.round_no > 0`) and show `'Lượt chơi trước đã mất khi tải lại trang.'`.
  - Added matching English translation in `frontend/js/i18n-en.js:1887`.

### A8. [MEDIUM] Student kicked (`403`) or room closed (`410`) mid-game / mid-countdown stayed stuck on the board
- **Root cause:** `frontend/js/tournament.js:119-123` (`loop()`) set `mine.gone`, called `render(true)` (which returns early whenever `S.scene` is `'play'`, `'count'`, or `'starting'`), and then exited the long-poll loop permanently — leaving the student on an active game board or 3 s countdown with no notice.
- **Fix:**
  - `frontend/js/tournament.js:119-131`: increment `mine.countTok++`; if `mine.scene === 'play'`, trigger `hooks.timeUp()` once so `main.js` tears down the board and routes through `attemptEnded()` directly to `goneCard()` (skipping `sendFinish` when `mine.gone` is set); otherwise switch `mine.scene = 'wait'` and `render(true)`.
  - Guarded `startFromRun()` (`L383`) with `if (S !== mine || mine.gone) return;` in case a `beginAttempt()` request was in flight.

### A9. [MEDIUM] Slow or retried `sendFinish()` from Round N could overwrite `mine.result` after Round N+1 started
- **Root cause:** `frontend/js/tournament.js:456-468` only checked `if (S !== mine) return;`. A slow or retried finish response from Round 1 resolving after Round 2 began on the same session `mine` clobbered `mine.result` and re-rendered.
- **Fix:** `frontend/js/tournament.js:450-482`: capture `roundNo = mine.view?.round_no` when launching `sendFinish()`, and bail whenever `stale()` (`S !== mine || mine.gone || mine.view?.round_no !== roundNo`) is true (including inside the retry callback).

### A10. [LOW] `confirmDialog({ closeOn })` 120 ms fade held `app.inert = true` across screen transition
- **Root cause:** `frontend/js/ui.js:130-137` waited for the 120 ms fade-out animation before clearing `app.inert = false`, causing focus calls on `screen-tournament` right after `tournamentTimeUp()` to be ignored while `#app` was still inert.
- **Fix:** Merged into `ui.js:130-147` (see A3): `close()` immediately marks `wrap.dataset.closing = '1'` and clears `app.inert` when no non-closing dialog remains, and `closeOn` invokes `close(null, true)` to remove synchronously without the fade.

---

## Track B: Verified Satz Rows Runs (`f:\projects\sextax-deutsch\.claude\worktrees\rows-verified-runs-d831d3`)

### B1. [CRITICAL] Empty or truncated `moves` bypassed replay verification and awarded full verified score
- **Root cause:** `backend/app/rows_engine.py:140-189` (`replay()`) validated moves present in `moves` and then unconditionally returned `score_records(scenes, served, checks)`, which scored **all** scenes solely from `rows_checks`. A client could call `POST /api/rows/levels/d1/run` (pass), `POST /next`, `POST /api/rows/levels/d2/run` (pass), and `POST /finish` with `{"moves": []}` and receive `status: "verified"` with full score & stars without replaying a single move.
- **Fix:**
  - `backend/app/rows_engine.py:189-198`: after the move loop:
    1. Require `idx == len(scenes) - 1`, with one narrow network-loss exception (`lost_last_next`): `idx == len(scenes) - 2 and done and not by_scene[idx + 1] and served[idx + 1]["hint"] == 0` (covers a dropped HTTP response to `POST /next` right before finish; scene `idx` was fully replayed and scene `idx + 1` has 0 checks/hints so scores 0).
    2. On scene `idx`, if `by_scene[idx]` contains a passing check `passing`, require `done` OR `board_key(board.payload()) == passing["board"]` (blocks empty/truncated/divergent moves while tolerating a dropped HTTP response on the final passing check when all legal tile placements were replayed).
    3. Otherwise raise `Rejected("incomplete_moves")`.
  - Documented `incomplete_moves` in `docs/rows-verified.md:83-84`.
- **Regression tests:** `backend/tests/test_rows_runs.py:306-343` (`test_empty_or_truncated_moves_cannot_claim_passed_scenes`) covers:
  - 1 passed scene + `moves: []` → rejected (`incomplete_moves`)
  - 2 passed scenes + `moves: []` → rejected (`incomplete_moves`)
  - 2 passed scenes + only scene 1 replayed (`moves1 + [check, next]`) → rejected (`incomplete_moves`)
  - 1 passed scene + all legal placements present, final `check` dropped → verified (3 stars)
  - 2 served scenes + scene 1 replayed (`moves1 + [check]`), dropped `POST /next` response, scene 2 untouched → verified (`passed: 1`, scene 2 score `0`)
- **Audit questions for reviewer:**
  - Verify whether `lost_last_next` can ever leak points: `by_scene[idx + 1]` is empty so `score_records` gives `passed: False, stars: 0, score: 0` for scene `idx + 1`, while scenes `0..idx` all passed through `t == "next"` / `done == True`.
  - Verify whether a client can replay all legal moves on scene `idx` to reach `passing["board"]` without logging `{"t": "check"}` and then *keep* placing/removing tiles: if they modify the board after `passing["board"]`, `board_key(board.payload()) != passing["board"]` and `done` is `False` → rejected.
  - Note: if a scene was *failed* (never passed) and abandoned, `passing is None`, so `moves: []` still verifies with `score: 0, stars: 0, passed: 0`. Confirm this matches the desired trust model (no score/stars gained, and avoids rejecting legitimate abandoned runs whose failed check response dropped).

### B2. [HIGH] Double-click & concurrent submission races in `nextRunScene()` and `finishRowsRun()`
- **Root cause:** `frontend/js/rows-screen.js:684-725`:
  - `nextRunScene(game)` lacked an in-flight guard and did not disable `#rows-next`; double-clicking sent two `POST /next` calls (second failed with 409).
  - `finishRowsRun(game)` only set `run.finished` after `await api.rowsRunFinish(...)`; double-clicking or concurrent timer + click fired duplicate `POST /finish` calls.
- **Fix:** `frontend/js/rows-screen.js:679-740`:
  - Added `advancing: false, finishing: null` to `run`.
  - `nextRunScene(game)` guards `if (!run || run.advancing || run.finished) return`, disables `#rows-next` during `rowsRunNext`, re-enables on error, and guards `if (G !== game || run.finished) return` after `await` so a concurrent finish or Back navigation cannot reopen the next scene.
  - `finishRowsRun(game)` deduplicates concurrent calls via `run.finishing` (clearing it in `finally` so transient failures remain retryable), and `showRunResult`'s `send` disables `#rows-next` while in flight (only re-enabling if `!run.finished`).

### B3. [MEDIUM] Unsynchronized read snapshot in `finish_run()`
- **Root cause:** `backend/app/rows_runs.py:214-220` read `rows_runs`, `rows_served`, and `rows_checks` outside `ranked._db_lock`, allowing a concurrent `record_hint` or `record_check` to interleave between reading `rows_served` and `rows_checks` or before the `UPDATE`.
- **Fix:** `backend/app/rows_runs.py:214-243`: moved the snapshot reads, pure in-memory `rows_engine.replay()`, and atomic `UPDATE rows_runs ... WHERE status = 'open'` into a single `with closing(_connect()) as con, ranked._db_lock:` block.
- **Audit questions for reviewer:**
  - Confirm `_scene()` (`rows.public_level(rows.get_level(scene_id))`) and `rows_engine.replay()` (bounded by `MAX_MOVES = 2000`) perform zero DB/network I/O so lock hold time is sub-millisecond.

### B4. [MEDIUM] Redundant `GET /api/rows/levels` in `openLevel()` could orphan a live verified run
- **Root cause:** `frontend/js/rows-screen.js:193-200` fetched `GET /api/rows/levels` when `levels` was null even when `openRowsRun()` already provided `run.scene`; a transient failure navigated to `openSelect()` and orphaned the run.
- **Fix:** `frontend/js/rows-screen.js:193,209-210,224,556`: skip `loadLevels()` when `run` is present (`if (!levels && !run)`), guard `levels ? levels.findIndex(...) : -1`, and display `run.localScore` on the score LED during verified runs instead of `R.totals(levels, progress).score`.

### B5. [LOW] Verified runs without `returnTo` mutated solo star progress
- **Root cause:** `frontend/js/rows-screen.js:536` checked `if (!game.returnTo && !game.custom)` before calling `store.recordRowsResult(...)`, so calling `openRowsRun(scenes)` without `returnTo` wrote to solo campaign progress.
- **Fix:** Added `&& !game.run` guard (`frontend/js/rows-screen.js:536`).

### B6. [LOW] Board edits and checks stayed unlocked after external `finishRowsRun()`
- **Root cause:** `frontend/js/rows-screen.js:170` (`edit`) and `L625` (`run`) only checked `G.busy || G.hintBusy || G.state.passed`, so if an external caller (such as a tournament clock) finished the run while a scene was open, the player could still drag tiles or submit a check before navigation.
- **Fix:** Guarded `edit()`, `run()`, and post-`await api.rowsRun` (`rows-screen.js:170,625,640-653`) with `G.run?.finished || G.run?.finishing`.

---

## Verification Commands & Observed Results

### Track A (Main worktree — `f:\projects\sextax-deutsch`)
1. `node --test frontend/tools/*.test.mjs` → **87 passed, 0 failed**
2. `node frontend/tools/i18n-coverage.mjs` → **Vietnamese strings: 2474, All covered.**
3. `backend\.venv\Scripts\python.exe -m pytest tests/test_tournament.py -q` (run from `backend/`) → **46 passed**

### Track B (`rows-verified-runs-d831d3` worktree)
1. `node --test frontend/tools/*.test.mjs` → **67 passed, 0 failed**
2. `node frontend/tools/i18n-coverage.mjs` → **Vietnamese strings: 2333, All covered.**
3. `f:\projects\sextax-deutsch\backend\.venv\Scripts\python.exe -m pytest tests/test_rows.py tests/test_rows_runs.py -q` (run from worktree `backend/`) → **137 passed** (including all 400 golden traces + HTTP golden runs + 35 `test_rows_runs.py` cases).

---

## Files Modified by This Hardening Pass

### Track A (`f:\projects\sextax-deutsch`)
- `backend/app/tournament.py`
- `backend/tests/test_tournament.py`
- `frontend/js/ui.js`
- `frontend/js/main.js`
- `frontend/js/tournament-logic.js`
- `frontend/js/tournament-ui.js`
- `frontend/js/tournament-teach.js`
- `frontend/js/tournament.js`
- `frontend/js/mock-tournament.js`
- `frontend/js/i18n-en.js`
- `frontend/tools/tournament.test.mjs`

### Track B (`f:\projects\sextax-deutsch\.claude\worktrees\rows-verified-runs-d831d3`)
- `backend/app/rows_engine.py`
- `backend/app/rows_runs.py`
- `backend/tests/test_rows_runs.py`
- `frontend/js/rows-screen.js`
- `docs/rows-verified.md`

---

## Suggested Checklist for Second-Pass Audit (Claude)
1. **Contract parity:** Compare `backend/app/tournament.py` (`student_view`, `_block`) field-by-field against `frontend/js/mock-tournament.js`, `tournament.js`, `tournament-teach.js`, and `tournament-ui.js`.
2. **Modal/timer teardown:** Trace `tournamentTimeUp()` in `main.js` + `confirmDialog({ closeOn })` in `ui.js` (with immediate `app.inert` release and synchronous `closeOn` teardown) + `loop()` 403/410 teardown in `tournament.js` under simultaneous `finish()`, `openPuzzle()`, and `confirmDialog()`.
3. **Rows replay soundness:** Attempt to construct any forged `moves` array against `rows_engine.replay()` that gets `status: "verified"` with unearned score/stars, including edge cases around `lost_last_next`, repeated `check`, and `remove` after pass.
4. **Cross-worktree integration readiness:** Note that `rows-verified-runs-d831d3` is branched from an earlier commit than main's uncommitted tournament frontend; verify merge surface (`frontend/js/api.js`, `frontend/js/rows-screen.js`, `backend/app/main.py`) when combining the two branches.
