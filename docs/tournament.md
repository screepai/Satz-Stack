# Classroom tournament (design spec)

Status: **approved spec, not built.** First written 19 Nov 2026 as a proposal; rewritten 7 Dec 2026
after a design review that settled every open branch (section 13). Checked against the code at
`17984e7` (`backend/app/rooms.py`, `ranked.py`, `rescue_engine.py`, `bank.py`, `frontend/js/rooms.js`).

## 1. Goal

A teacher turns a live classroom into a short tournament: a few timed rounds of Wort Rescue that the
whole class plays at the same moment on the same board, with a projector leaderboard after each round
and a podium at the end. The teacher dashboard (weak topics, common mistakes) keeps working the whole
time, so the tournament is still a teaching tool and not just a quiz show.

There is no deadline. The feature is part of polishing Satz Stack for a future competition.

### Non-goals (v1)

- No knockout bracket. With 20 to 60 students, half the class would sit out after round one, odd
  numbers need byes, and a dropped connection breaks the tree.
- No 1v1 final, no Misaki opponent, no team mode (section 15, later versions).
- No accounts and no real names. Tournaments run only in rooms with `random` naming (section 9).
- No new real-time transport. Students use the existing HTTP long-poll, as the dashboard does.
- No Satz Rows rounds. Satz Rows stars and score are computed in the browser (`rows-game.js`
  `starsFor`, `scoreFor`); `backend/app/rows.py` only checks sentences. Server-side Satz Rows scoring
  is the prerequisite.
- v1 had no resume after a reload: a reload started a new attempt. v2 resumes from the tab's save (section 16.2).

## 2. Why the scoring must change

The classroom leaderboard today takes the score from the browser: `POST /api/rooms/{code}/progress`
stores the reported `score`, `status` and `bugs_fixed`, capped by a ceiling (`rooms.py`, about line
540: at most 64 plus the tier rewards of the player's verified correct answers). A cap limits the damage
but does not prove the score. Once there is a winner, scores must come from the race path in
`ranked.py`: the server picks the seed, serves and records every puzzle, checks every answer and
replays the moves at the end (ranked-and-race.md, sections 2 and 3). A tournament round is, under the
hood, **one race per round, owned by the room**, and each attempt is one run in that race.

## 3. Format

1. **Lobby.** The teacher opens a room with `random` naming, presses "Start tournament" and picks the
   number of rounds (1 to 5, default 3) and the round length (3, 5 or 7 minutes, default 5). Students
   who already joined see a waiting screen with the fair-play notice (section 7).
2. **Round N.** The teacher picks the level for this round (default: the room's level) and presses
   "Start round". Every student is woken by the long-poll, gets a 3-second countdown and the round
   timer. Everyone plays the same board; each student gets their own puzzles from the same pool
   (section 4, puzzle draw).
3. **Attempts.** Two wrong answers still end an attempt (normal Wort Rescue rules). The student can
   start a new attempt at once, up to 5 per round, until 30 s before the end. The best verified
   attempt counts.
4. **Round results.** When the round closes (or the teacher ends it early) the projector shows the
   round top 10, the overall standings and the three most common mistakes of the round. The teacher
   can talk through one of them before starting the next round.
5. **Podium.** Top three overall, plus the side awards (section 6).

Students can join the room at any time. A student who joins during a round can play it with the time
that is left, until the attempt cut-off at `ends_at − 30 s`. A student whose first attempt in a round
starts more than 15 s after `starts_at` is shown as "joined late" next to their name in that round's
results.

## 4. Round lifecycle (server)

A tournament has a `state`: `lobby` → `round` → `results` → (`round` → `results` ...) → `done`.
Every state change bumps the tournament's `rev`, which wakes the long-polls.

- **Start round** (teacher, from `lobby` or `results`, while `round_no < rounds`): creates a race in
  `ranked.sqlite` with a new seed, the chosen level and `room` set. Stores a `tournament_rounds` row
  with `round_no`, `race_code`, `level`, `starts_at = now + 3 s` and `ends_at = starts_at + round_s`,
  and switches the state to `round`.
- **Play** (student): `POST …/tournament/play` with the `player_token` starts an attempt (section 5)
  and returns `run_id`, `run_token`, `seed`, `level`, `starts_at`, `ends_at`. Allowed from
  `starts_at − 3 s` until the cut-off at `ends_at − 30 s`.
- **During the round**: the usual race puzzle, hint and answer calls carry both the run fields and the
  room fields, so `ranked.py` records the run and `rooms.py` keeps logging answers for the dashboard.
- **Puzzle draw.** Runs in a room race add the run's player key (the hash of the room `player_id`,
  stored as the run's `device_hash`) to the selection seed:
  `Random(f"{seed}:{player_key}:{kind}:{topic}:{tier}:{template_id}:{n}")`. The board pieces still come
  from `mulberry32(seed)`, so everyone gets the same board and the same lock types and tiers, but
  neighbours at the same lock see different puzzles. Replay is unaffected: `rescue_engine.replay()`
  never draws puzzles again; it consumes the recorded `served` rows. Retries keep the same player key,
  so a student's retry repeats their own puzzles.
- **Deadline.** For runs in a room race, `serve_puzzle` and `record_answer` refuse any request after
  `ends_at + 5 s` grace (the request still returns, nothing is recorded). At `ends_at` the browser sends
  `finish` with `{"t":"end","reason":"quit"}`, which is scored as it stands.
- **Finish window.** `finish` is accepted until `ends_at + 30 s`. After that, runs of the round that
  are still open are scored 0 and marked `late`. Network trouble costs at most that student's attempt,
  never the round.
- **Close.** The state moves to `results` on the first tournament read after `ends_at + 30 s`. This is
  lazy, like the room purge; the teacher dashboard's long-poll guarantees a read within 20 s. When the
  teacher ends a round early, `ends_at` is set to now, so the cut-off has already passed and the same
  grace and finish windows apply.
- **Done** (teacher, from `lobby` or `results`): the state moves to `done` and the projector shows the
  podium.

Known gap: placing pieces after the deadline but inside the 5 s grace still adds placement points. The
grace keeps this small; it is listed in section 11.

## 5. Attempts

- At most **5 attempts per player per round**. No attempt starts after `ends_at − 30 s`.
- A player has at most **one open attempt** at a time. Calling `play` while an attempt is open closes
  it as `abandoned` (score 0) and starts the next one. After a reload the tab's save carries the open
  attempt on without calling `play` (section 16.2), so this covers only a reload with no save (another
  device, cleared storage). The student then sees "Run lost on reload: new attempt started (3 of 5 left)".
- **Lost response.** If the open attempt has no served puzzles yet, `play` replaces it and the
  replaced attempt does not count toward the cap. This makes a repeated `play` after a lost response
  safe without storing or deriving the run token.
- Retries start straight away, without the 3-second countdown.
- The **best attempt** of a player in a round is their highest verified score; between their own
  attempts, ties go to fewer mistakes, then the earlier finish.
- Bound: 60 players × 5 rounds × 5 attempts = at most 1,500 runs per room. This bound replaces the
  `/api/runs` rate limit for tournament runs (section 9).

## 6. Scoring

### Rank points per round

Players are ranked in each round by their best attempt: higher score, then fewer mistakes, then the
earlier finish. Players still tied on all three share the place and its points (standard competition
ranking: 1, 2, 2, 4).

| Place | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 and below |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Points | 10 | 8 | 6 | 5 | 4 | 3 | 2 | 1 | 1 |

A player with no verified attempt in the round (no attempt, or only rejected, abandoned, late or voided
ones) gets 0 points and no place. Raw scores are not summed across rounds: the teacher can change the
level each round, so raw scores of different rounds are not comparable.

### Overall

Overall = sum of round points. Tied players **share the place**, on the podium too. There is no further
tie-break.

### Side awards

Shown on the podium, computed from verified, not voided, best attempts only. Tied players share an
award.

- **Bug hunter**: most bugs fixed, summed over each player's best attempt per round (not over every
  attempt, so grinding retries does not win it).
- **Clean run**: the most locks in a single attempt with zero mistakes (at least one lock).
- **Most improved**: the biggest rise in round percentile from the first to the last round in which
  the player has a verified attempt. Percentile in a round is `(n − place) / (n − 1)`, where `n` is the
  number of placed players (needs `n ≥ 2`). Needs 2 or more such rounds and a rise above 0.

## 7. Fair play

The rule: **make cheating visible to the teacher, never punish automatically, tell students up front.**
The teacher is the referee. False positives must never shame a student in front of the class. All
signals below apply to tournament runs only (v1).

1. **Notice.** The waiting screen and the countdown show one line: "Fair play: your teacher sees if you
   leave the game or answer impossibly fast." This line is most of the deterrent.
2. **Left-game count.** During an attempt the browser counts the times the page becomes hidden
   (`visibilitychange`) or the window loses focus (`blur`); a `blur` followed by `hidden` within 1 s
   counts once. The count is sent as `left` with every answer call and with `finish`; the server keeps
   the highest value it has seen for the attempt. The dashboard shows "left game ×N" for the round. It
   is reported by the browser and can be faked by editing the JS; it is a marker, not proof (a phone
   notification can also count).
3. **Very fast answers.** The server records `served_at` when it serves a puzzle and `answered_at` when
   it records the first answer. A correct answer with `answered_at − served_at < FAST_ANSWER_S` counts
   as very fast; the dashboard shows "⚡×N" for the round. `FAST_ANSWER_S` starts at 1.5 s and is a
   constant to tune against real play logs. This signal comes from server timestamps and cannot be
   faked by the client.
4. **Void round score.** On the results screen the teacher can void one player's score for one round.
   Their attempts in that round stop counting, the round's places and points are recalculated, and the
   player stays in the tournament; an attempt they start later in that round is voided too. Voiding can be
   undone until the tournament is `done`. Kick still
   exists and still removes the player and all their tournament rows.
5. **Nothing on the projector.** Flags and voids never appear on the projector. A voided player simply
   drops out of that round's list, with no label.
6. **Reveal and hint block.** While a round is live (from `starts_at` until `ends_at + 30 s`), the open
   endpoints `POST /api/puzzle/{id}/answer` with `reveal: true` and `GET /api/puzzle/{id}/hint` refuse
   any puzzle id served in any run of that round's race (a lookup in `served`). They return 409 with
   "This puzzle is in a live tournament round." Practice players elsewhere lose reveal on those ids for
   at most about 8 minutes. Hints inside the run work as normal. Since v2 the browser no longer sees the bank
   id of an unanswered run puzzle at all (section 16.1); this block stays as the second line of defence.
7. **Different puzzles per student.** See the puzzle draw in section 4.
8. **One device, one player.** Room join re-attaches a device to its existing player (section 9).

## 8. Data model

### `rooms.sqlite`

New tables. They have the same TTL and purge as rooms: a room's tournament goes when the room goes.

```sql
CREATE TABLE IF NOT EXISTS tournaments (
    room TEXT PRIMARY KEY,                -- one tournament per room
    state TEXT NOT NULL,                  -- lobby | round | results | done
    rounds INTEGER NOT NULL, round_s INTEGER NOT NULL,
    round_no INTEGER NOT NULL DEFAULT 0,  -- current or last round, 0 in the lobby
    rev INTEGER NOT NULL DEFAULT 0,       -- bumped on every state change, for the long-poll
    created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tournament_rounds (
    room TEXT NOT NULL, round_no INTEGER NOT NULL,
    race_code TEXT NOT NULL, level TEXT NOT NULL,
    starts_at REAL NOT NULL, ends_at REAL NOT NULL,
    PRIMARY KEY (room, round_no));
CREATE TABLE IF NOT EXISTS tournament_runs (
    room TEXT NOT NULL, round_no INTEGER NOT NULL, player_id TEXT NOT NULL,
    attempt_no INTEGER NOT NULL, run_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',  -- open | verified | rejected | abandoned | late
    score INTEGER, locks INTEGER, mistakes INTEGER, bugs_fixed INTEGER,
    left_count INTEGER NOT NULL DEFAULT 0, fast_count INTEGER NOT NULL DEFAULT 0,
    voided INTEGER NOT NULL DEFAULT 0,    -- set by the teacher per (player, round); reversible
    created_at REAL NOT NULL, finished_at REAL,
    PRIMARY KEY (room, round_no, player_id, attempt_no));
```

`voided` is a flag rather than a status so that undo restores the original status. No run token is
stored.

`players` gets a nullable `device_hash TEXT` column with an index on `(room, device_hash)`
(section 9).

### `ranked.sqlite`

- `races` gets nullable `room TEXT`, `starts_at REAL` and `ends_at REAL` columns (the round window is kept on
  the race too, so `ranked.py` enforces its deadlines without reading `rooms.sqlite`). A race with a room is a
  **room race**:
  - it is not listed to the public by `GET /api/races/{code}`, and it is never ranked (already true
    for all races);
  - `MAX_RACE_RUNS` (30) does not apply; the attempt cap and the room's 60 players do;
  - the first-run-is-official rule (`ranked.py`, about line 201) does not apply; which attempt counts
    is decided by the tournament tables;
  - it is deleted when its room is purged, with a 24 h backstop, instead of the 7-day expiry.
- `served` gets `served_at REAL` and `answered_at REAL`, nullable and set by the server. They are
  filled for **all** runs, not only room races. An index on `served (puzzle_id)` serves the live-round block.
- `runs` gets a nullable `left_count INTEGER` (room-race runs only). `tournament_runs.left_count` and
  `fast_count` are copies, synced from `ranked` on tournament reads.
- A late finish is stored as `rejected` with reason `late`; the tournament maps it to `late`. Abandoned and
  replaced attempts leave their ranked run open until its TTL; the tournament row decides the outcome.

### Migration

Every change is additive: new tables, and new nullable columns via `ALTER TABLE … ADD COLUMN`, run at
startup next to the existing `CREATE TABLE IF NOT EXISTS`. Old rows keep NULL timestamps and NULL
`device_hash`. Code that reads these columns must accept NULL. Rollback is to deploy the previous build,
which ignores the extra tables and columns.

## 9. Identity, joining and rate limits

- **Naming.** Starting a tournament requires the room's naming mode to be `random`. In a `free` room
  the server answers 409, the "Start tournament" button is disabled with the reason "Tournaments need
  random names: create a new room", and the room-creation screen says "Pick random names if you want
  to run a tournament". A live room cannot switch naming mode. Rooms that play a custom puzzle set are
  refused too (409): their puzzles do not go through the race path, so nothing could be verified.
- **Run identity.** Tournament runs take the room player's nickname as is and store the hash of the
  room `player_id` as `device_hash`. No `device_id` is needed and no generated-nickname check runs.
- **Rate limit.** Tournament runs are created only through `…/tournament/play`, authorised by the room
  `player_token`, and skip the `/api/runs` limiter (30 per hour per (IP, `device_id`)). That limiter
  has no `device_id` to key on for these runs; the attempt cap (section 5) is the bound instead.
- **One device, one player (all rooms).** Join sends the app's existing `device_id`; the server stores
  only its SHA-256 hash, as `ranked.py` does. If a player with the same `device_hash` is already in the
  room, join returns that player with a fresh `player_token` (the old token stops working) and keeps
  the existing nickname, instead of creating a second player. This also brings back a student who
  lost their token. A private window or a second browser profile gets around it; like the rest of
  section 7, it deters and does not prevent.

## 10. API

All teacher calls take `X-Teacher-Key`; all student calls take `player_token` in the body or query, like
the existing room endpoints. Errors follow `RoomError` (Vietnamese or English by `X-Lang`).

| Method and path | Who | Body / result |
| --- | --- | --- |
| `POST /api/rooms/{code}/tournament` | teacher | `{rounds, round_s, teams?, team_pick?}` → tournament view. `teams` is 0 (default), 2, 3 or 4; `team_pick` is `random` (default) or `teacher`. 409 if one exists, the room is not in `random` naming, or it plays a custom set; 410 if the room is closed. |
| `POST /api/rooms/{code}/tournament/round` | teacher | `{level?}` → start the next round → view. 409 unless state is `lobby` or `results` and rounds remain. |
| `POST /api/rooms/{code}/tournament/end-round` | teacher | end the current round early → view. 409 unless state is `round`. |
| `POST /api/rooms/{code}/tournament/void` | teacher | `{player_id, round_no, undo?}` → view. 409 once the tournament is `done`. |
| `POST /api/rooms/{code}/tournament/teams` | teacher | `{teams, team_pick?}` → view. Lobby only (409 otherwise); clears every assignment, then places everyone again in random mode. |
| `POST /api/rooms/{code}/tournament/team` | teacher | `{player_id, team}` → view. `team` 1..count, or null in Teacher picks mode before round 1 (422 otherwise). 409 during a round, when the tournament is done or has no teams; 404 for an unknown player. |
| `POST /api/rooms/{code}/tournament/done` | teacher | close the tournament and show the podium → view. 409 unless state is `lobby` or `results`. |
| `GET /api/rooms/{code}/tournament?player_token=&since=` | student | Long-poll: returns at once without `since` or if `rev > since`, otherwise holds up to 20 s like `/updates` and then returns the current view; 204 if the client went away. → `{rev, state, round_no, rounds, level, starts_at, ends_at, server_now, you: {attempts_used, attempts_left, best_score, round_points, total_points, rank, overall_rank, team}, teams}`; `rank` is the place in the current or last round. In team mode `you.team` is the student's team (null while unplaced) and `teams` is `[{team, points, place}]`; both are null without teams. A room without a tournament answers `state: "none"`, `rev: 0`. 403 for a bad token, 410 for a closed room. |
| `POST /api/rooms/{code}/tournament/play` | student | `{player_token, left?}` → `{attempt_no, attempts_left, run_id, run_token, seed, level, starts_at, ends_at}`. 409 outside a round or when the cap is used; 410 after the cut-off (`ends_at − 30 s`). |

Changes to existing endpoints:

- Race puzzle, answer and `finish` calls for room-race runs accept `left` (integer, section 7) and
  apply the deadline (section 4). `finish` returns the attempt's verdict and score, so the student sees
  their result without waiting for the poll.
- `POST /api/puzzle/{id}/answer` (`reveal: true`) and `GET /api/puzzle/{id}/hint` apply the live-round
  block (section 7).
- Room join accepts `device_id` (section 9); a re-attached player's response adds `rejoined: true`.
- A puzzle request that carries the room fields **and** the run fields of an attempt this player started in
  this room (`tournament.owns_run`) is served and recorded by `ranked` and still logged for the dashboard.
- `GET /api/rooms/{code}/summary` (teacher) gains a `tournament` block, left out when the room has no
  tournament. Every teacher tournament POST returns the same block:
  `{state, rev, rounds, round_s, round_no, level, starts_at, ends_at, server_now, playing, finished,
  round_results: [{round_no, level, placed, top: [{place, player_id, nickname, score, locks, mistakes, points,
  joined_late}]}], standings: [{place, player_id, nickname, points, movement}], awards, flags, top_mistakes, teams}`. `teams` is null without team mode, otherwise `{count, pick, members: [{player_id,
  nickname, team}], standings: [{team, points, place, rounds: {"<round_no>": points}}]}`.
  `standings` and `movement` count finished rounds only; the live round shows in `round_results`. `awards`
  (only once `done`) is `{bug_hunter, clean_run, most_improved}`, each `{value, players: [{player_id,
  nickname}]}` or null. `flags` is `{player_id: {"<round_no>": {left, fast, voided}}}`. `top_mistakes` is
  filtered to the current or last round. The existing summary fields keep their meaning.
- The long-poll handler must be async and must not hold a thread per waiting request: up to 60
  students and the teacher wait at once on the single worker.

`server_now` lets the browser correct its clock: the countdown is drawn from `ends_at − server_now`
plus local elapsed time, not from the device clock.

## 11. Limits of the trust model

Same as races (ranked-and-race.md, section 7) plus:

- **Looking things up.** A student can use a dictionary or translator in another tab or on a second
  device. Another tab shows up as "left game"; a second device does not.
- **Faked signals.** The left-game count comes from the browser and can be suppressed by editing the
  JS. The fast-answer flag cannot be faked, but a fast answer is not proof.
- **Duplicate players.** A private window or second profile bypasses the device re-attach.
- **Board strategy.** Neighbours have the same board, so a student can copy where a neighbour places
  pieces, though not their answers.
- **Memorising on retry.** Retries repeat a student's own puzzles. This is accepted as practice.
- **Reveal block coverage.** The block covers only ids served in the live round; ids a student sees
  later in practice are open as before (T5).
- **Placement points** inside the 5 s deadline grace.
- **Teacher key.** The teacher key on the projector machine controls the tournament; anyone at that
  keyboard can end a round or void a score.

## 12. Frontend

All new UI lives in `frontend/js/rooms.js` (or a new `tournament.js` it imports) and
`frontend/css/rooms.css`, with every string added to `frontend/js/i18n-en.js` (checked by
`frontend/tools/i18n-coverage.mjs`). Visual direction follows the "Bauhaus blocks" spec
(`docs/satz-redesign-spec.md`).

Teacher (projector):
- Room creation: the hint about `random` names.
- Setup sheet: rounds and round length. "Start tournament" disabled with its reason in `free` rooms.
- Before each round: a level picker, defaulting to the room level.
- During a round: a large timer, "playing / finished" counts, and the live mistake feed that exists
  today.
- Results screen: round top 10 with "joined late" markers, overall standings with movement arrows, and
  the round's top three mistakes. It must read from the back of a classroom: large type, high contrast,
  no more than 10 rows. No fair-play flags.
- Teacher-only view (dashboard, not the projector layout): the "left game ×N" and "⚡×N" markers and the
  "Void round score" / "Undo" control.
- Podium screen with the side awards.

Student:
- Waiting screen with their nickname, the round number, "Waiting for the teacher" and the fair-play
  line.
- 3-2-1 countdown with the fair-play line, then the normal Wort Rescue game with the round timer and
  "attempt N of 5" in the header strip.
- After an attempt: its score and the student's best and rank so far, with "Try again (N left)" until
  the cut-off. After the round: round points and rank, then back to waiting.
- After a reload during an attempt: the game comes back where it was, with "Your game was restored."
  Without a save in that tab: "Run lost on reload: new attempt started (N of 5 left)".

Lock auto-open (tournament and PvP, decided 7 Dec 2026): when a lock forms and the player has no Undo
available (no Undo item or no snapshot), the puzzle opens at once, with no lock banner and no "Giải đố" click.
When Undo is available the banner stays, so Undo remains a deliberate choice, with "Giải đố" as the Enter
default. The banner exists for that choice; without it the click only costs time against the round clock (and,
in PvP, against the 40 s lock limit, which runs from the lock's creation). Plain practice keeps the banner
in every case. This only changes when the browser calls `runLock()`; the move log, the server replay and the
PvP golden tests see the same events. PvP gets the same change in `pvp-match.js`; `frontend.md` and
`pvp.md` are updated when it ships.

Motion: the countdown and the results reveal are the only new animations. Respect
`prefers-reduced-motion` as the rest of the app does.

Mock mode: `frontend/js/mock-rooms.js` gets a fake tournament (lobby, two rounds with retries, a
voided player, flags, results and podium) so the screens can be built without the backend.

## 13. Decisions

Settled in the design review of 7 Dec 2026. T1–T5 are the IDs in
[the consolidated inventory](open-questions.md).

| ID | Decision |
| --- | --- |
| T1 | Rank points per round (section 6), not summed raw scores. |
| T2 | Team mode is v2 (section 16, item 3). |
| T3 | No 1v1 final and no Misaki opponent in v1; the final is v2 (section 16, item 4). |
| T4 | Build now; there is no deadline. |
| T5 | v1 ships the live-round reveal and hint block (section 7.6). Run-scoped puzzle aliases are v2 (section 16, item 1). |
| — | Up to 5 attempts per round, best verified attempt counts; a reload resumes from the tab's save, and without one abandons the open attempt (sections 5, 16.2). |
| — | Joining and new attempts allowed until `ends_at − 30 s`, with a "joined late" marker (section 3). |
| — | Tournaments require `random` naming (section 9). |
| — | Level chosen per round by the teacher (section 3). |
| — | Students use the long-poll, not 3 s polling (section 10). |
| — | Room races skip the first-run rule, `MAX_RACE_RUNS` and the `/api/runs` limiter (sections 8, 9). |
| — | Per-player puzzle draw on a shared board (section 4). |
| — | Fair-play signals are flags for the teacher only, tournament runs only; void per round; nothing on the projector (section 7). |
| — | `served_at` / `answered_at` added for all runs; device re-attach on join for all rooms (sections 8, 9). |
| — | Satz Rows stays out until its scoring is verified on the server. |
| — | Locks open their puzzle automatically in tournament and PvP play when no Undo is available (section 12). |

## 14. Tests

- `backend/tests/test_tournament.py`:
  - the state machine (illegal transitions are 409), `random` naming required, the lazy close at
    `ends_at + 30 s` and the `rev` bump;
  - attempts: cap of 5, cut-off at `ends_at − 30 s`, a second `play` abandons the open attempt, an
    attempt with no served puzzles is replaced without using the cap, best-attempt selection;
  - the deadline (serve and answer refused after `ends_at + 5 s`, finish after `ends_at + 30 s` is
    `late`), and end-round early;
  - rank points with shared places, overall shared places, each side award including ties and the
    2-round rule for Most improved;
  - fair play: `left` keeps the maximum, the fast count from `served_at` / `answered_at`, void and undo
    recalculating points, the reveal and hint block during the live window and not after it;
  - room races skip `MAX_RACE_RUNS`, the first-run rule and the `/api/runs` limiter, which still applies
    to `/api/runs`;
  - device re-attach on join (same device gets the same player and a fresh token, the old token fails);
  - kick removing a player's tournament rows; purge with the room, including the room's races.
- Migration: startup on a copy of an existing `ranked.sqlite` and `rooms.sqlite` adds the columns and
  keeps old rows readable with NULLs.
- Replay: a tournament run with the per-player puzzle draw verifies exactly as a race run (reuse the
  harness in `backend/tests/js_harness/`), and two players in the same room race get different puzzles
  on the same board.
- Frontend: a mock-mode walk through lobby, two rounds with a retry and a reload, results with a voided
  player, and the podium, at projector, desktop and phone width.

## 15. Build order

1. **Backend, ranked side:** room races (`races.room`, skipped rules, purge), the per-player puzzle
   draw, `served_at` / `answered_at`, the deadline checks, the reveal and hint block, and their tests,
   including the replay test.
2. **Backend, rooms side:** the tournament tables, device re-attach on join, the state machine and
   long-poll, `play` and attempts, scoring and awards, fair-play counts, void, the summary block, and
   their tests.
3. **Frontend:** student waiting, countdown, timer, attempts and reload message; teacher setup, level
   picker, results, flags and void, podium; mock mode; i18n.
4. **Visual QA** on a projector-sized screen and a phone.

After v1: the approved v2 scope is in section 16.

## 16. v2 (approved 7 Dec 2026)

Built after v1 has passed its visual QA, in this order, each with its own build, review, tests and commit:

1. **Run-scoped puzzle aliases (T5). Built 7 Dec 2026.** Scored runs of every kind (ranked, race, room race,
   PvP) receive an alias per served puzzle instead of the bank id: for runs `r_<hmac(token hash, seq)>`, derived
   and never stored; for PvP a random alias kept with the player (asking `next` again returns the same one).
   Answer, hint and explain resolve the alias only with that run's or match's credentials; anything else is a
   404, so the open reveal and hint endpoints have nothing to look up. The answer response then names the bank
   id (`puzzle_id`), because the student has seen the solution by then and a retry repeats their own puzzles
   anyway; the browser's review, rematch, debrief and mistake stores keep working with it. At finish the server
   maps aliases in the move log back to bank ids before the replay; bank ids still pass, so a run started before
   the deploy still finishes. The v1 live-round block (section 7.6) stays as a second line of defence.
   Limit: `template_id` stays in the payload because debug lines, reviews and template variety need it, so a
   script could still match the content against the ~100 bank ids of one template on the open endpoints.
   That takes many requests and a content comparison, and in a live round the block above refuses them.
2. **Resume after reload.** Built 7 Dec 2026. While a tournament, ranked or race run is open, the browser
   keeps the run token, the move log and the last settled game in `sessionStorage` (per tab, `runsave.js`).
   "Settled" means no puzzle, animation or dialog is in progress; the game is saved with the number of
   seed draws so far, so the pieces dealt after a reload are the ones the server replays. A puzzle served
   after that point, and the answer given to it (saved when the server checks it, not when the panel
   closes), is kept with the step it belongs to: after a reload in the middle of a lock, Sửa lỗi or Last
   Chance the same puzzle opens again, or the answer already given is applied, with no new request.
   A ranked or race run resumes when the page loads; a tournament attempt resumes when the student
   rejoins the room and the round is still running, without calling `play`. The abandon rule of section 5
   applies only when that tab has no save (another device, cleared storage).
   The server counts only the first answer to a served puzzle, and the replay rejects a log that skips an
   answered puzzle for a later one (`puzzle_skipped`, [ranked-and-race.md](ranked-and-race.md) section 3).
   So a reload cannot be used to swap a wrong answer for a fresh puzzle, and playing one run in two tabs
   (a duplicated tab copies the save) loses that run with the message "This run was played in two tabs,
   or an answered puzzle was asked again after a reload, so it could not be verified."
   Limit: hints opened before a reload are on the server's record; if the player opens fewer after it, the
   verified score (from the record) is lower than the one the browser showed.
3. **Team mode (T2). Built 7 Dec 2026.** The teacher picks 2–4 teams at setup and how they are formed:
   - **Random:** students are spread at random with balanced counts (team sizes differ by at most one).
   - **Teacher picks:** everyone starts unassigned; the teacher taps a student, then a team. Round 1 cannot
     start until every student is in a team.

   In both modes the teacher can move a player between rounds, and late joiners go to the smallest team, so
   a round never waits on them. Team score per round is the average of the members' round points, over
   members who played that round. Because it is an average, odd numbers and unequal teams (7 students: 4
   and 3) are fair, and a member who sits a round out does not pull the team down. A round cannot start
   while any team has fewer than 2 players; the teacher is told to move a player or use fewer teams. Teams
   are named and marked by shape, not colour: Đội Tròn ●, Đội Vuông ■, Đội Tam giác ▲, Đội Thanh ▬. The
   projector shows team standings above the individual top 10.

   As built: `tournaments.teams` (0, 2, 3 or 4) and `team_pick` (`random` | `teacher`), `players.team`, and
   `tournament_runs.team`, the team an attempt was played for, so a player moved between rounds keeps their
   earlier rounds with the old team. Round scores are kept as exact fractions and shown to one decimal; equal
   team scores share a place. Random placement uses `SystemRandom` and breaks size ties at random. The team
   setup can change only in the lobby, and a change starts everyone over (random mode places them again at
   once). "No team" is allowed only in Teacher picks mode before round 1. Students see their team on every
   card and, after a round, their team's place and points.
4. **The 1v1 final (T3). Built 7 Dec 2026.** After the last round (`results` on the final round, or `done`
   on the podium screen), the teacher can start a 1v1 final between the top two overall (on a tie at the
   boundary, the teacher picks two from the tied pool, with a lone leader locked in). It uses the normal PvP
   rules on the two students' devices (`kind: "final"`, unrated, no rematch, no ladder); `POST /api/rooms/{code}/tournament/final`
   (`action: "start" | "cancel" | "show"`) issues private tickets for the players and a read-only spectator
   token (`GET /api/pvp/watch?token=...`), which opens a full-screen two-board projector overlay (`tournament-watch.js`,
   throttled at 4 Hz). The final decides 1st and 2nd only; 3rd comes from the standings. Once the final has a
   winner, the teacher can start "Winner vs Misaki" (`action: "show"`), an exhibition that does not change the
   podium. A match still waiting in the lobby can be cancelled and restarted; an already-started match cannot be
   cancelled (`409`). Mock mode omits `final` because finals require a live PvP server. PvP rules and their
   golden tests do not change.
5. **Satz Rows rounds.** Prerequisite: server-verified Satz Rows runs (served scenes, a move log, the
   scoring and stars of `rows-game.js` replayed on the server), built as its own piece (`docs/rows-verified.md`,
   branch `rows-verified-runs`). Then the teacher picks the game per round (Wort Rescue or Satz Rows), like
   the level; rank points keep mixed rounds comparable.

Dropped: fair-play signals for public races. A public race has no referee; public markers would shame false
positives and private ones would go unread, and section 7 rules out automatic penalties. Server replay
already protects races.
