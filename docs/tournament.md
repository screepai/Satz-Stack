# Classroom tournament (design spec)

Status: **proposal, not built.** Written 19 Nov 2026 from the code as it stands (`backend/app/rooms.py`,
`backend/app/ranked.py`, `frontend/js/rooms.js`). Open decisions are listed in section 12.

## 1. Goal

A teacher turns a live classroom into a short tournament: a few timed rounds of Code Rescue that the
whole class plays at the same moment on the same seed, with a projector leaderboard after each round and,
optionally, a 1v1 final on the projector. The teacher dashboard (weak topics, common mistakes) keeps
working the whole time, so the tournament is still a teaching tool and not just a quiz show.

### Non-goals

- No knockout bracket. With 20 to 60 students, half the class would sit out after round one, odd
  numbers need byes, and a dropped connection breaks the tree.
- No accounts and no real names. Same privacy rules as the classroom today.
- No new real-time transport for the class. Students poll over HTTP as the dashboard already does;
  only the optional final uses the existing 1v1 WebSocket.
- No Syntax Rows rounds in the first version (its scoring is not replayed on the server yet).

## 2. Why the scoring must change

The classroom leaderboard today is **client-reported**: `POST /api/rooms/{code}/progress` stores whatever
`score`, `status` and `bugs_fixed` the browser sends (architecture.md, section 8). That is fine for
practice but not once there is a winner. Tournament scores must come from the race path in
`ranked.py`: the server picks the seed, serves and records every puzzle, checks every answer and
replays the moves at the end (ranked-and-race.md, sections 2 and 3). A tournament round is, under the
hood, **one race per round, owned by the room**.

## 3. Format

1. **Lobby.** The teacher opens a room as today, then presses "Start tournament" and picks the number
   of rounds (1 to 5, default 3) and the round length (3, 5 or 7 minutes, default 5). Students who
   already joined see a waiting screen.
2. **Round N.** The teacher presses "Start round". Every student gets the same seed and level, a
   3-second countdown, and the round timer. Two wrong answers still end a run early (normal Code Rescue
   rules); that student waits for the round to finish and sees their result.
3. **Round results.** When the timer runs out (or the teacher ends the round early) the projector shows
   the round top 10, the overall standings and the three most common mistakes of the round. The
   teacher can talk through one of them before starting the next round.
4. **Final (optional).** After the last round the teacher can start a 1v1 final between the top two
   on the projector (section 9), or between the winner and Misaki.
5. **Podium.** Top three overall, plus the side awards from section 5.

Late joiners can enter between rounds and play the remaining rounds. They are never placed in a round
that has already started.

## 4. Round lifecycle (server)

A tournament has a `state`: `lobby` → `round` → `results` → (`round` → `results` ...) → `final`? → `done`.

- **Start round** (teacher): creates a race in `ranked.sqlite` (new seed, the room's level), stores
  `round_no`, `race_code`, `starts_at = now + 3 s` and `ends_at = starts_at + length` on the tournament,
  and switches the state to `round`.
- **Join a round** (student): the browser calls a tournament endpoint with its `player_token`. The
  server creates the race run for that player, using the room player's identity (section 7), and returns
  `run_id`, `run_token`, `seed`, `level`, `starts_at`, `ends_at`. One run per player per round:
  calling it again returns the same run (lost-response safe) and does not start a second attempt.
- **During the round**: the usual puzzle, hint and answer calls carry both the run fields and the room
  fields, so `ranked.py` records the run and `rooms.py` keeps logging answers for the dashboard.
- **Deadline.** For runs that belong to a tournament round, `serve_puzzle` and `record_answer` refuse
  any request after `ends_at + 5 s` grace (the request still returns, nothing is recorded). This stops a
  student from resolving more locks after time is up. At `ends_at` the browser sends `finish` with
  `{"t":"end","reason":"quit"}`, which is scored as it stands.
- **Finish window.** `finish` is accepted until `ends_at + 30 s`. After that the round closes: open runs
  of the round are scored as 0 and marked `late`. Network trouble therefore costs at most that student's
  round, never the round itself.
- **End round** (teacher or timer): the state moves to `results` at `ends_at + 30 s`, or at once if the
  teacher ends it early (then `ends_at` is set to now and the same windows apply).

Known gap: placing pieces after the deadline but inside the grace still adds placement points. The 5 s
puzzle grace keeps this small; it is listed with the other limits in section 10.

## 5. Scoring

- **Round score** = the verified race score of that player's run (0 if no run, rejected or late).
- **Overall** = sum of round scores. Ties: more locks cleared overall, then fewer mistakes, then
  earlier last finish.
- **Side awards** (shown on the podium, computed from verified data only):
  - *Bug hunter*: most bugs fixed across all rounds.
  - *Most improved*: biggest gain from the player's first to last round (needs 2+ rounds played).
  - *Clean run*: a round finished with zero mistakes and the most locks.

Raw score is also a speed and luck contest, which can put weaker students off. Two options are left
open in section 12: normalising round scores to points (e.g. rank-based 10/8/6/...), and team mode.

## 6. Data model

New tables in `rooms.sqlite` (same TTL and purge as rooms; a room's tournament goes when the room goes):

```sql
CREATE TABLE IF NOT EXISTS tournaments (
    room TEXT PRIMARY KEY,                -- one tournament per room
    state TEXT NOT NULL,                  -- lobby | round | results | final | done
    rounds INTEGER NOT NULL, round_s INTEGER NOT NULL,
    round_no INTEGER NOT NULL DEFAULT 0,
    race_code TEXT, starts_at REAL, ends_at REAL,
    created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS tournament_runs (
    room TEXT NOT NULL, round_no INTEGER NOT NULL, player_id TEXT NOT NULL,
    run_id TEXT NOT NULL, run_token_enc TEXT,   -- see note
    score INTEGER, locks INTEGER, mistakes INTEGER, bugs_fixed INTEGER,
    status TEXT NOT NULL DEFAULT 'open',        -- open | verified | rejected | late
    PRIMARY KEY (room, round_no, player_id));
```

Note: the "same run on retry" rule in section 4 needs the run token again on a repeated call. Either
keep the token in the browser only (and accept that a lost first response means a lost round), or
derive it as `HMAC(server_secret, run_id + player_id)` so nothing secret is stored. The HMAC route is
recommended.

Changes in `ranked.py`:

- `races` gets a nullable `room TEXT` column. Races with a room are not listed by `GET /api/races/{code}`
  to the public and are never ranked (already true for all races).
- `MAX_RACE_RUNS` (30) does not apply to room races; the room's own limit of 60 players does.
- Room races expire with the room, not after 7 days.

## 7. Identity and rate limits

Two existing rules would break a real classroom and need explicit exceptions:

- **IP rate limit.** `POST /api/runs` allows 30 runs per hour per client IP. A school puts the whole
  class behind one NAT address: 30 students × 3 rounds is 90 runs. Tournament runs are created through
  the tournament endpoint, authorised by the room `player_token`, and **skip the IP limiter**. Abuse
  is already bounded by 60 players × 5 rounds per room and 5 rooms per hour per teacher IP.
- **Nickname format.** Races accept only generated nicknames. Rooms in `free` naming mode allow typed
  names. Tournament runs take the room player's nickname as is (it already passed the room's own
  checks) and store the room `player_id`'s hash as `device_hash`, so no `device_id` is needed.

## 8. API

All teacher calls take `X-Teacher-Key`; all student calls take `player_token` in the body or query, like
the existing room endpoints. Errors follow `RoomError` (Vietnamese or English by `X-Lang`).

| Method and path | Who | Body / result |
| --- | --- | --- |
| `POST /api/rooms/{code}/tournament` | teacher | `{rounds, round_s}` → tournament view. 409 if one exists. |
| `POST /api/rooms/{code}/tournament/round` | teacher | start the next round → view. 409 unless state is `lobby` or `results`. |
| `POST /api/rooms/{code}/tournament/end-round` | teacher | end the current round early → view. |
| `POST /api/rooms/{code}/tournament/final` | teacher | `{a, b}` player ids, or `{a, misaki: level}` → `{ticket}` per side (section 9). |
| `POST /api/rooms/{code}/tournament/done` | teacher | close the tournament and show the podium. |
| `GET /api/rooms/{code}/tournament?player_token=` | student | `{state, round_no, rounds, starts_at, ends_at, server_now, you: {round_score, total, rank}}`. Polled every 3 s with jitter; 60 students is ~20 requests per second, light for the single worker. |
| `POST /api/rooms/{code}/tournament/play` | student | `{player_token}` → `{run_id, run_token, seed, level, starts_at, ends_at}`. 409 outside a round, 410 after `ends_at`. |

`GET /api/rooms/{code}/summary` (teacher) gains a `tournament` block: state, round, per-round top 10,
overall standings, side awards, and `top_mistakes` filtered to the current or last round. The existing
summary fields keep their meaning.

`server_now` lets the browser correct its clock: the countdown is drawn from `ends_at - server_now`
plus local elapsed time, not from the device clock.

## 9. The final (optional)

A 1v1 between the top two, played on two student devices and shown on the projector. It reuses
`pvp.py` unchanged: the tournament endpoint issues two private match tickets (the same kind as a
friend match) and the projector opens a spectator view. Spectating is the one new piece in `pvp.py`:
a read-only WebSocket that receives the same state broadcasts as the players.

If spectating is too much for the first version, ship without the final and add it later. The rounds
alone are a complete feature.

## 10. Limits of the trust model

Same as races (ranked-and-race.md, section 7) plus:

- A student can look up answers outside the run on another tab; this is a classroom fair-play
  deterrent, not anti-cheat.
- Placement points inside the 5 s deadline grace.
- The teacher key on the projector machine controls the tournament; anyone at that keyboard can end a
  round.

## 11. Frontend

All new UI lives in `frontend/js/rooms.js` (or a new `tournament.js` it imports) and `frontend/css/rooms.css`,
with every string added to `frontend/js/i18n-en.js` (checked by `tools/i18n-coverage.mjs`).

Teacher (projector):
- Setup sheet: rounds and round length.
- During a round: a large timer, "playing / finished" counts, and the live mistake feed that exists today.
- Results screen: round top 10, overall standings with movement arrows, the round's top three mistakes.
  It must read from the back of a classroom: large type, high contrast, no more than 10 rows.
- Podium screen with the side awards.

Student:
- Waiting screen with their nickname, the round number and "Waiting for the teacher".
- 3-2-1 countdown, then the normal Code Rescue game with the round timer in the header strip.
- After their run (or the deadline): round score and rank, then back to waiting.

Motion: the countdown and the results reveal are the only new animations. Respect
`prefers-reduced-motion` as the rest of the app does.

Mock mode: `frontend/js/mock-rooms.js` gets a fake tournament so the screens can be built without the
backend.

## 12. Open decisions

Tracked as T1–T4 in [the consolidated inventory](open-questions.md). The run-scoped puzzle-alias
follow-up is T5; the recommendations below remain proposals, not approved scope.

1. **Score or points?** Sum raw scores (simple, rewards big rounds) or rank-based points per round
   (less luck from one huge round, kinder to the middle of the class). Recommendation: raw scores in
   the first version, points as a teacher toggle later.
2. **Team mode.** Split the class into 2 to 4 teams with average team score. Good for motivation, adds
   a team-assignment screen. Recommendation: second version.
3. **Final in v1?** Needs pvp spectating (section 9). Recommendation: no; ship rounds first.
4. **Timing.** This is a medium-size feature touching scoring code. If the BTEC finals are close, do
   not ship it before the demo; present it as the next step instead.

## 13. Tests

- `backend/tests/test_tournament.py`: the state machine (illegal transitions are 409), one run per player
  per round, the deadline (serve and answer refused after `ends_at + 5 s`, finish after `ends_at + 30 s`
  is `late`), totals and tie-breaks, side awards, the IP limiter skipped for tournament runs but still
  applied to `/api/runs`, kick removing a player's tournament rows, purge with the room.
- Replay: a tournament run must verify exactly as a race run on the same seed (reuse the golden
  harness in `backend/tests/js_harness/`).
- Frontend: a mock-mode walk through lobby, two rounds, results and podium at desktop and phone width.

## 14. Build order

1. Backend: tables, state machine, `play` endpoint, deadline checks, summary block, tests.
2. Frontend: student waiting / countdown / timer, teacher setup and results screens, mock mode, i18n.
3. Visual QA on a projector-sized screen and a phone.
4. (Later) points toggle, team mode, the 1v1 final with spectating.
