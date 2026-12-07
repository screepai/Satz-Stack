# Classroom Tournament

A teacher turns a live classroom (`random` naming, Wort Rescue puzzles) into a multi-round tournament. The whole class plays timed Wort Rescue rounds simultaneously on the same board, with per-round standings, optional team scoring, teacher-only fair-play signals, a final podium with side awards, and an optional live 1v1 Final + exhibition match against Misaki streamed to the classroom projector.

**Backend:** `backend/app/tournament.py`, `backend/app/rooms.py`, `backend/app/ranked.py`, `backend/app/pvp.py`, routes in `backend/app/main.py`.
**Frontend:** `frontend/js/tournament.js` (student), `frontend/js/tournament-teach.js` (teacher/projector), `frontend/js/tournament-watch.js` (1v1 final spectator overlay), `frontend/js/tournament-logic.js` (pure helpers), `frontend/js/tournament-ui.js` (shared UI), `frontend/css/tournament.css`, `frontend/js/mock-tournament.js`.
**Tests:** `backend/tests/test_tournament.py`, `test_tournament_teams.py`, `test_tournament_final.py`, `test_tournament_ranked.py`, `frontend/tools/tournament.test.mjs`.

---

## 1. Classroom Flow

1. **Setup (Lobby).** The teacher opens a classroom with `random` naming (no custom puzzle set) and creates a tournament: **1–5 rounds** (default 3), **3 / 5 / 7 minutes** per round (default 5), and optional **team mode** (2–4 teams, `random` or `teacher` assignment). Students who join see a waiting card with their nickname, team badge (if enabled), and the fair-play notice.
2. **Timed Round.** The teacher picks the round difficulty (`Dễ` or `Chuẩn`, defaulting to the room level) and starts the round. Long-polling wakes every student for a synchronized 3-2-1-`LOS!` countdown and starts the round clock (corrected for device skew using `server_now`).
3. **Attempts & Reload Resume.** Standard Wort Rescue rules apply (two wrong answers end an attempt). Students get up to **5 attempts per round** until `ends_at - 30 s`; the best verified attempt counts. Reloading mid-attempt resumes seamlessly from `sessionStorage` (`runsave.js`), including any open puzzle and opened hints.
4. **Round Results.** After `ends_at + 30 s` (or 30 s after the teacher ends a round early), the round closes lazily into `results`. The projector displays team standings (in team mode), round Top 10 (with `"vào muộn"` badges for players whose first attempt started > 15 s after `starts_at`), overall standings with rank-movement arrows, and the round's top 3 mistakes.
5. **Podium & 1v1 Final.** Once all rounds finish (or the teacher ends the tournament), the projector displays the 3-step podium and side awards. After the last round (`results` on the final round, or `done`), the teacher may also run an unrated **1v1 Final** between the top two overall (deciding 1st and 2nd place) and an **Exhibition vs Misaki** for the champion, both viewable live on the projector.

---

## 2. Round Lifecycle, Attempts & Reload Resume

### State Machine

`TOURNAMENT_MACHINE` (`backend/app/tournament.py`) enforces:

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

Every transition and mutation bumps `tournaments.rev`, waking all waiting student and teacher long-polls.

### Timing & Attempts

- **Start:** `POST /api/rooms/{code}/tournament/round` creates a **room race** in `ranked.sqlite` (`races.room = code`) with `starts_at = now + 3 s` and `ends_at = starts_at + round_s`.
- **Per-player puzzle draw:** Board pieces come from `mulberry32(seed)` (identical board for everyone), while puzzle selection mixes the player's `device_hash` (`Random(f"{seed}:{player_key}:{kind}:{topic}:{tier}:{template_id}:{n}")`). Neighbours face different puzzles on the same lock, while retries repeat the student's own puzzles.
- **Lock auto-open:** When a lock forms in tournament (or PvP) play and the player has no Undo available, the puzzle opens immediately without waiting for a `"Giải đố"` click.
- **Attempt cap & cutoff:** Up to **5 attempts** per player per round; `POST /tournament/play` is accepted from `starts_at - 3 s` until `ends_at - 30 s` (`410` after cutoff). Starting a new attempt while one is open marks the previous attempt `abandoned` (unless it has zero served puzzles, in which case it is replaced without spending an attempt).
- **Grace & finish windows:** Puzzle serves and answers are accepted until `ends_at + 5 s` (`410 round_over` afterwards). At `ends_at`, the browser auto-submits `finish` with `{"t":"end","reason":"quit"}`. Finishes are accepted until `ends_at + 30 s`; any still-open attempt past that window is marked `late` (score 0). Ending a round early sets `ends_at = now` and applies the same 5 s / 30 s windows.
- **Reload resume (`frontend/js/runsave.js`):** Each tab keeps the active run credentials, move log, counted RNG position, and any in-progress puzzle (including opened hint payloads and already-checked answer) in `sessionStorage`. Rejoining the room while the round is still running resumes the exact attempt without calling `play`. Because the server counts only the first answer and rejects skipped answered puzzles (`puzzle_skipped`), reloading or duplicating a tab cannot swap a wrong answer for a fresh puzzle.

---

## 3. Scoring, Teams & Side Awards

### Individual Scoring

- Each player's **best attempt** per round is chosen by highest verified score, then fewest mistakes, then earliest finish.
- Players are ranked per round using standard competition ranking (ties share place and points):

| Place | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9+ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Round Points | 10 | 8 | 6 | 5 | 4 | 3 | 2 | 1 | 1 |

- Players with no valid verified attempt in a round receive `0` points and no place.
- **Overall standings** sum round points across closed rounds; ties share a place (including on the podium).

### Team Mode

- Configured at tournament creation (or changed in `lobby` via `POST /tournament/teams`): `teams` in `{0, 2, 3, 4}`, `team_pick` in `{"random", "teacher"}`.
- Teams are named and identified by shape rather than colour: **Đội Tròn** (`●`), **Đội Vuông** (`■`), **Đội Tam giác** (`▲`), **Đội Thanh** (`▬`).
- **Random mode:** Students already in the room are placed evenly immediately on tournament creation (`SystemRandom`, sizes differ by at most 1); late joiners go to the smallest team.
- **Teacher picks mode:** Students start unassigned; the teacher taps a student and then a team column (`POST /tournament/team`). Round 1 cannot start while anyone is unassigned.
- Between rounds, the teacher may move students across teams; each attempt records `tournament_runs.team` at start time so prior rounds stay with the old team. No round can start while any team has fewer than **2 players**.
- **Team round score:** Exact fractional average of round points across team members who placed in that round (displayed to one decimal place). Unequal team sizes and absent members do not distort the average.

### Side Awards

Computed from non-voided best attempts once the tournament enters `done` (ties share an award):

- **Thợ săn lỗi (Bug hunter):** Most bugs fixed summed across best attempts per round.
- **Chuỗi sạch (Clean run):** Most locks cleared in a single zero-mistake attempt (minimum 1 lock).
- **Tiến bộ nhất (Most improved):** Largest rise in round percentile `(n - place) / (n - 1)` from a player's first to last placed round (requires ≥ 2 placed rounds, `n ≥ 2`, rise > 0; emitted as `0..1` fraction, rendered as whole percentage points).

---

## 4. 1v1 Final, Misaki Exhibition & Projector Watch

Available after the last round (`round_no == rounds` and `state in ("results", "done")`):

- **Finalist pool (`final_pool`):** Top 2 overall. If players tie at the 1st/2nd boundary (`need_pick: true`), the teacher selects two finalists from `pool` (a lone 1st-place leader in `must` is locked in and cannot be deselected).
- **1v1 Final (`action: "start"`):** Creates an unrated PvP match (`kind: "final"`, `FINAL_LOBBY_S = 300 s`, no rating change, no rematch, no Misaki ladder progression) in `backend/app/pvp.py` and delivers private tickets to the two finalists via their long-polled `student_view.final.you`.
- **Standings effect (`apply_final`):** Decides **1st and 2nd place only**; all other players keep their place clamped to at least 3rd. If a final ends in a draw or is cancelled, standings stay unchanged and the teacher can start a rematch.
- **Exhibition vs Misaki (`action: "show"`):** Once the final has a winner, the teacher can launch a live match of the champion vs Misaki (at `DEFAULT_BOT_LEVEL[level]`). It never alters the podium.
- **Projector Spectator View (`GET /api/pvp/watch?token=...`):** Read-only WebSocket (max 8 watchers per match, `MAX_MESSAGE_BYTES` enforced, Origin-checked) pushing `watch` snapshots of both 8×8 boards, scores, pending rows, clock, and status at up to 4 Hz (`tournament-watch.js`). Traps focus, locks page scroll (`body.tw-open`), reparents cleanly across fullscreen changes, and stops retrying on terminal close codes.
- **Cancellation & Integrity Guards:**
  - `action: "cancel"` cancels a match still waiting in the lobby (and returns `409` once play has started).
  - Once a final is `live` or decided, `void_round` and `kick_player` on an active/winning finalist are rejected (`409`).
  - Deleting or expiring a room cancels any live final/exhibition match in `pvp` outside `rooms._db_lock`.
  - Reloading mid-final preserves the `room` code in `sessionStorage` so exiting returns the student to the tournament instead of dropping them out of the room.

---

## 5. Fair Play & Trust Model

Fair-play signals inform the teacher and **never auto-punish** or appear on the projector:

1. **Upfront notice:** Waiting and countdown screens inform students that leaving the page or answering impossibly fast is visible to the teacher.
2. **Left-game count:** Client tracks `visibilitychange` + `blur` (merging pairs within 1 s) and sends `left` on answers and finish; the server keeps the maximum per attempt.
3. **Fast answers:** Server compares `answered_at - served_at` against `FAST_ANSWER_S` (1.5 s) using server timestamps only.
4. **Run-scoped puzzle aliases (`r_<hmac>`):** Scored runs and PvP matches receive per-serve aliases instead of bank IDs; `/answer`, `/hint`, and `/explain` resolve an alias only with that run's/match's credentials (`404` otherwise). `/explain` also requires the puzzle to have been answered first (`answered_only=True` / `409` pre-answer), preventing pre-answer probing. Bank IDs are revealed only in the `/answer` response.
5. **Live-round block:** While a round is active (`starts_at` to `ends_at + 30 s`), open `/answer` (with `reveal: true`), `/hint`, and `/explain` refuse any bank ID served in that live round (`409`).
6. **Void & undo:** In the teacher-only fair-play drawer (hidden in fullscreen), the teacher can void or restore any student's score for a round until the tournament ends or a 1v1 final starts.
7. **One device, one player:** Joining a room sends `device_id` (stored hashed); re-joining from the same device re-attaches to the existing player with a rotated `player_token`.

**Known limits:** Second devices, manual JS suppression of `left`, copying board geometry from a neighbour, private browsing windows to bypass device re-attach, placement points during the 5 s deadline grace, and physical access to the teacher's keyboard.

---

## 6. Data Model

### `rooms.sqlite`

- `tournaments (room PK, state, rounds, round_s, round_no, rev, created_at, teams, team_pick, final)` — `final` stores JSON `{"final": {...}, "show": {...}}` with match IDs, tickets, watch tokens, and outcomes.
- `tournament_rounds (room, round_no, race_code, level, starts_at, ends_at)`
- `tournament_runs (room, round_no, player_id, attempt_no, run_id, status, score, locks, mistakes, bugs_fixed, left_count, fast_count, voided, created_at, finished_at, team)`
- `players` includes nullable `device_hash` (indexed on `(room, device_hash)`) and `team` (`1..4`).

### `ranked.sqlite`

- `races` includes nullable `room`, `starts_at`, `ends_at` (room races skip public listing, `MAX_RACE_RUNS`, the first-run-only rule, and `/api/runs` rate limits; purged when the room is deleted with a 24 h backstop).
- `served` records `served_at` and `answered_at` (indexed on `puzzle_id` for the live-round block).
- `runs` includes nullable `left_count`.

---

## 7. API Summary

Teacher endpoints require `X-Teacher-Key`; student endpoints require `player_token`. Errors localize via `X-Lang`.

| Method & Path | Role | Purpose & Key Responses |
| --- | --- | --- |
| `POST /api/rooms/{code}/tournament` | Teacher | `{rounds, round_s, teams?, team_pick?}` → teacher tournament block (`409` if already exists, non-`random` room, or custom set; `410` if closed). |
| `POST /api/rooms/{code}/tournament/teams` | Teacher | `{teams, team_pick?}` → update team config in `lobby` (`409` after round 1). |
| `POST /api/rooms/{code}/tournament/team` | Teacher | `{player_id, team}` → assign/move player (`team: 1..count` or `null` before round 1 in `teacher` pick; `409` during round or `done`). |
| `POST /api/rooms/{code}/tournament/round` | Teacher | `{level?}` → start next round (`409` if illegal state, rounds exhausted, unassigned players, or any team < 2). |
| `POST /api/rooms/{code}/tournament/end-round` | Teacher | End active round early (`409` if not in `round` or already past `ends_at`). |
| `POST /api/rooms/{code}/tournament/void` | Teacher | `{player_id, round_no, undo?}` → void/restore a round score (`409` once `done` or once a 1v1 final is live/decided). |
| `POST /api/rooms/{code}/tournament/done` | Teacher | Transition `lobby` / `results` → `done` (podium). |
| `POST /api/rooms/{code}/tournament/final` | Teacher | `{action: "start"\|"cancel"\|"show", player_ids?}` → manage 1v1 final & Misaki exhibition (`409` before last round, concurrent live match, tie without pick, or cancelling a started match; `422` invalid pick). |
| `GET /api/rooms/{code}/summary` | Teacher | Includes `tournament` block when active (standings, `round_results`, `teams`, `final`, `awards`, `flags`, `top_mistakes`). |
| `GET /api/rooms/{code}/tournament` | Student | Async long-poll (`?player_token=&since=`, up to 20 s; `204` on disconnect) → `{rev, state, round_no, rounds, level, starts_at, ends_at, server_now, you, teams, final}` (never exposes fair-play flags). |
| `POST /api/rooms/{code}/tournament/play` | Student | `{player_token, left?}` → `{attempt_no, attempts_left, run_id, run_token, seed, level, starts_at, ends_at}` (`409` cap/state; `410` past cutoff). |
| `WS /api/pvp/watch?token=` | Projector | Read-only live 1v1 final / exhibition spectator feed (4 Hz `watch` frames). |

---

## 8. Frontend Modules & Mock Mode

- **`tournament.js`**: Student long-poll loop, countdown, attempt flow, reload resume (`runsave.js`), final/exhibition invitation card (`finalCard`), and room-exit handling.
- **`tournament-teach.js`**: Teacher dashboard stage (setup sheet, lobby team board, live clock + mistake feed, round results, podium + side awards, 1v1 final / tie-boundary picker panel, teacher-only fair-play drawer hidden in `:fullscreen`).
- **`tournament-watch.js`**: Full-screen two-board projector spectator dialog reusing `.po-mini` cells.
- **`tournament-logic.js`**: Pure, DOM-free helpers (clock offset, attempt gate, left-counter merge, podium grouping, team validation, finalist picker `syncFinalPick`/`toggleFinalPick`), tested directly in Node (`frontend/tools/tournament.test.mjs`).
- **`mock-tournament.js`**: Full `?mock=1` simulation of lobby, teams, rounds, retries, flags, voids, and podium (omits `final`, which requires a live PvP server).
