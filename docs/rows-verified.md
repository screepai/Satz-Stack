# Verified Satz Rows runs

Status: built, no UI entry point yet. It is the prerequisite for Satz Rows tournament rounds
([tournament.md](tournament.md) section 15); the tournament integration is not part of it.

Plain Satz Rows ([syntax-rows.md](syntax-rows.md)) computes stars and score in the browser
(`rows-game.js: starsFor`, `scoreFor`). A **verified run** lets the server compute them instead, with the
same trust shape as Wort Rescue ranked runs ([ranked-and-race.md](ranked-and-race.md) sections 2, 3, 7):

> The server never accepts a score. It serves the scenes, checks every board, records every check and every
> hint opened. At the end the browser sends its list of moves; the server replays them with a port of the
> `rows-game.js` rules and computes stars and score from its own records.

Code: `backend/app/rows_engine.py` (pure: rules port, scoring, replay), `backend/app/rows_runs.py` (runs,
storage, finish), routes in `main.py`. Client: `frontend/js/rows-game.js` (move log), `rows-screen.js`
(`openRowsRun`), `api.js`. Tests: `backend/tests/test_rows_runs.py`, golden harness
`backend/tests/js_harness/rows_play.mjs`.

## 1. Data model

Three tables in `ranked.sqlite` (the ranked runs file, so the tournament can join them later), created by
`rows_runs.py` with `CREATE TABLE IF NOT EXISTS` on first use. Purely additive: `ranked.py` and older builds
never read them; rolling back to a build without this code leaves them unused, and nothing is dropped.

| Table | Columns | Notes |
| --- | --- | --- |
| `rows_runs` | `id` (16 hex), `token_hash`, `device_hash`, `scenes` (JSON list of scene ids), `created_at`, `finished_at`, `status` (`open`/`verified`/`rejected`), `reason`, `score`, `stars`, `passed`, `duration_s`, `client_score` | one row per run |
| `rows_served` | `run_id`, `idx`, `scene_id`, `served_at`, `hint` (max hint level opened), `passed_at` | one row per scene served, in order |
| `rows_checks` | `run_id`, `seq`, `idx`, `board` (normalised JSON), `passed`, `unused`, `checked_at` | every board the server checked for the run's current scene |

Lifetimes as for ranked runs: a run must be finished within 3 hours (`RUN_TTL_S`); open runs older than that
and finished runs older than 90 days are purged lazily when a run is created.

## 2. API

- `POST /api/rows/runs` `{device_id, scenes: ["d1", ...]}` (1 to 19 distinct authored scene ids; custom `c-`
  scenes are refused) → `{run_id, run_token, index: 0, count, scene}`. `scene` is the public scene
  (`GET /api/rows/levels/{id}` shape) of the first scene, which is now served. 30 runs per hour per device
  (300 per IP), else 429. 422 for a bad device id or scene list.
- `POST /api/rows/runs/{run_id}/next` `{run_token}` → `{index, count, scene}`: serves the next scene. 409 while
  the current scene has no passing check, or when every scene was served. 403 bad token, 404 unknown run,
  409 finished, 410 older than 3 hours.
- Existing endpoints accept optional `run_id` + `run_token` (body for POST, query for GET). With a valid pair
  for an open run, and the request's scene equal to the run's current scene that is not passed yet:
  - `POST /api/rows/levels/{id}/run` records the check: the normalised board, `passed`, `unused_distractors`.
    `reveal_row` with a valid run is refused (422): there is no answer step in a scored run.
  - `GET` or `POST /api/rows/levels/{id}/hint?level=n` records `max(hint, n)` for the scene.

  Invalid or stale run fields are ignored and the request works as in practice (as in Wort Rescue).
- `POST /api/rows/runs/{run_id}/finish` `{run_token, moves, client_score?}` → `200 {status: "verified", score,
  stars, passed, scenes: [{scene, passed, stars, score, checks, hints, unused}], duration_s}` or
  `200 {status: "rejected", reason}`. Same 403/404/409/410 as `next`. Up to 3000 moves; the body may be
  192 KB like the ranked finish.

## 3. What is replayed

Moves, in the order they happened (the browser logs them in `rows-game.js` when the state really changes):

| Move | Meaning |
| --- | --- |
| `{"t":"place","id":"t3","r":0,"c":2}` | `place(s, id, row, col)`; must pass `canPlace` on the replayed board |
| `{"t":"remove","id":"t3"}` | `remove(s, id)` of a placed tile that is not the pinned verb |
| `{"t":"check"}` | a check whose response arrived (`recordRun`) |
| `{"t":"next"}` | the next served scene starts (a fresh board with its verbs pinned) |

The engine starts each scene from the served scene's pinned verbs and applies the moves with the same rules
as `rows-game.js` (`canPlace`, `place`, `remove`, `payload`). Each `check` must match a recorded check of
that scene with the identical board, taken in order; earlier unmatched records are tolerated (a response
that never reached the browser). After the scene's passing check only `next` is legal, and `next` needs that
passing check in the log and a served next scene.

Stars and score come **only from the server's records**, with the ported formulas:

- `checks` = recorded checks of the scene up to and including the passing one; `hints` = highest hint level
  recorded for it (hints are only recorded before the pass); `unused` = `unused_distractors` of the
  passing check.
- `stars = starsFor(checks, hints)` (3: one check and no hint; 2: at most 3 checks and at most hint 1; else 1),
  `score = round(300 × stars / 3) + 50 × unused`. A scene without a passing check scores 0.
- Run `score`, `stars` and `passed` are the sums over its scenes.

Rejection reasons (stable strings): `bad_move`, `too_many_moves`, `illegal_place`, `illegal_remove`,
`scene_passed` (a board move or check after the pass), `check_not_recorded`, `next_not_passed`,
`next_not_served`, `incomplete_moves` (moves stopped before reaching the last served scene or before reaching a
recorded passing board).

## 4. Trust limits

- Same as Wort Rescue: the open endpoints still work without run fields, so a player can try boards and read
  hints outside the run, then play the run with the answer known. A run proves the arithmetic, the order and
  the legality of the play, not that the player did not prepare. For a live classroom round the tournament
  will need a block like `guard_live_round` on the open Satz Rows endpoints while the round is live.
- The scene content (tiles, row goals) is public and fixed per scene, so scenes can be studied in practice
  mode beforehand. A round should use scenes chosen by the teacher at the start.
- A check whose response is lost still counts on the server (it was checked), so an unlucky network can cost
  a star compared with the browser's own count. The server's number is the one that counts.
- The stepped feedback on a failed check (hint step, rule step) is free in practice and stays free in a run;
  only the hint button counts as a hint. The answer step (`reveal_row`) is refused in a run.

## 5. Golden test

`backend/tests/js_harness/rows_play.mjs` plays random but legal Satz Rows runs with the **real**
`frontend/js/rows-game.js` (random places, slides and removals, checks, hints, then building the canonical
solution) and prints the moves, the server records an honest client would cause, and the browser's own
stars, score and final boards. `test_rows_runs.py` replays each trace with `rows_engine.replay` and requires
the same result, and pushes a subset through the real HTTP endpoints (create, check, hint, next, finish),
where the real checker produces the records. A rule changed in `rows-game.js` without the same change in
`rows_engine.py` fails the test.
