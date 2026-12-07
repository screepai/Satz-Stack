"""Verified Satz Rows runs (docs/rows-verified.md): the replay against the real rows-game.js, and the HTTP side.

The golden test runs tests/js_harness/rows_play.mjs, which plays random but legal runs with the REAL
frontend/js/rows-game.js and prints the move log, the records an honest client makes the server keep, and the
stars, score and boards the browser computes. ``rows_engine.replay`` must reproduce every result exactly, and a
subset is pushed through the real endpoints so the real checker produces the records. Without ``node`` on PATH the
golden tests are skipped.
"""
import json
import secrets
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from app import ranked, rows, rows_engine as E, rows_runs

HARNESS = Path(__file__).resolve().parent / "js_harness" / "rows_play.mjs"
RUNS = 240
HTTP_RUNS = 24


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ranked, "DB_PATH", tmp_path / "ranked.sqlite")
    monkeypatch.setattr(ranked, "_db_path_cache", None)
    rows_runs.reset_rate_limits()
    yield
    rows_runs.reset_rate_limits()


def device():
    return secrets.token_hex(16)


def public(scene_id):
    return rows.public_level(rows.get_level(scene_id))


def start(client, scenes=("d1",), dev=None, expect=200):
    r = client.post("/api/rows/runs", json={"device_id": dev or device(), "scenes": list(scenes)})
    assert r.status_code == expect, r.text
    return r.json()


def check(client, run, scene, board, **extra):
    r = client.post(f"/api/rows/levels/{scene}/run",
                    json={"rows": board, "run_id": run["run_id"], "run_token": run["run_token"], **extra})
    assert r.status_code == 200, r.text
    return r.json()


def finish(client, run, moves, expect=200, token=None):
    r = client.post(f"/api/rows/runs/{run['run_id']}/finish",
                    json={"run_token": token or run["run_token"], "moves": moves, "client_score": 1})
    assert r.status_code == expect, r.text
    return r.json()


def solve_moves(scene_id):
    """The moves of building the authored solution from the start board, and that board."""
    lv = rows.get_level(scene_id)
    solution = rows.canonical_rows(lv)
    pinned = {t["id"] for t in public(scene_id)["tokens"] if t.get("pinned")}
    moves = [{"t": "place", "id": t["id"], "r": r["row"], "c": t["col"]}
             for r in solution for t in r["tokens"] if t["id"] in pinned]
    moves += [{"t": "place", "id": t["id"], "r": r["row"], "c": t["col"]}
              for r in solution for t in r["tokens"] if t["id"] not in pinned]
    return moves, solution


def start_board(scene_id):
    """The board a scene starts with: only the pinned verbs."""
    return E.Board(public(scene_id)).payload()


def distractors(scene_id):
    return sum(t["is_distractor"] for t in rows.get_level(scene_id)["tokens"])


# --------------------------------------------------------------------------- unit: the ported formulas


def test_stars_and_score_follow_the_spec():
    assert E.stars_for(1, 0) == 3
    assert E.stars_for(2, 0) == 2 and E.stars_for(3, 1) == 2 and E.stars_for(1, 1) == 2
    assert E.stars_for(4, 0) == 1 and E.stars_for(1, 2) == 1 and E.stars_for(3, 3) == 1
    assert E.score_for(3, 2) == 400 and E.score_for(2, 0) == 200 and E.score_for(1, None) == 100


def test_board_key_ignores_empty_rows_and_order():
    a = [{"row": 1, "tokens": [{"id": "b", "col": 4}, {"id": "a", "col": 0}]}, {"row": 0, "tokens": []}]
    b = [{"row": 1, "tokens": [{"id": "a", "col": 0}, {"id": "b", "col": 4}]}]
    assert E.board_key(a) == E.board_key(b) == '[{"row":1,"tokens":[{"id":"a","col":0},{"id":"b","col":4}]}]'


# --------------------------------------------------------------------------- golden test against rows-game.js


@pytest.fixture(scope="module")
def traces(tmp_path_factory):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH: cannot run the real frontend/js/rows-game.js for the golden test")
    pool = [{"scene": rows.public_level(lv), "solution": rows.canonical_rows(lv),
             "distractors": [t["id"] for t in lv["tokens"] if t["is_distractor"]]}
            for lv in sorted(rows.load_levels().values(), key=lambda lv: lv["order"])]
    path = tmp_path_factory.mktemp("rows-golden") / "scenes.json"
    path.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
    out = subprocess.run([node, str(HARNESS), str(path), str(RUNS), "1"], capture_output=True, text=True,
                         timeout=180, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout)


def test_python_replay_reproduces_rows_game_js_results(traces):
    assert len(traces) == RUNS
    for i, t in enumerate(traces):
        got = E.replay([public(s) for s in t["scenes"]], t["moves"], t["served"], t["checks"])
        assert got == t["final"], f"run {i} (seed {t['seed']}) diverged"


def test_golden_runs_cover_the_rules(traces):
    """Guards the golden test itself: it must exercise every branch that is easy to get subtly wrong."""
    total: dict = {}
    for t in traces:
        for k, v in t["stats"].items():
            total[k] = [a + b for a, b in zip(total.get(k, [0] * len(v)), v)] if isinstance(v, list) else total.get(k, 0) + v
    print("golden coverage:", total)
    assert all(n >= 20 for n in total["stars"])                  # unfinished, 1, 2 and 3 stars
    assert total["fails"] >= 300 and total["hints"] >= 100
    assert total["removes"] >= 300 and total["slides"] >= 100     # tiles back to the tray, verbs slid on their row
    assert total["abandoned"] >= 10
    assert sum(len(t["scenes"]) > 1 for t in traces) >= 100       # multi-scene runs with "next"
    assert len({s for t in traces for s in t["scenes"]}) == len(rows.load_levels())


def test_golden_replay_detects_a_changed_rule(traces, monkeypatch):
    """If the Python rules drift (here: 2 stars allow 4 checks), the golden comparison must notice."""
    monkeypatch.setattr(E, "stars_for", lambda runs, h: 3 if runs <= 1 and h == 0 else 2 if runs <= 4 and h <= 1 else 1)
    assert any(E.replay([public(s) for s in t["scenes"]], t["moves"], t["served"], t["checks"]) != t["final"]
               for t in traces)


def test_golden_runs_through_the_real_endpoints(traces, client):
    """The same runs through HTTP: the real checker records the boards and the finish gives the browser's result."""
    for t in traces[:HTTP_RUNS]:
        run = start(client, t["scenes"])
        for idx, scene in enumerate(t["scenes"]):
            for level in range(1, t["served"][idx]["hint"] + 1):
                r = client.get(f"/api/rows/levels/{scene}/hint", params={
                    "level": level, "run_id": run["run_id"], "run_token": run["run_token"]})
                assert r.status_code == 200, r.text
            for rec in (c for c in t["checks"] if c["idx"] == idx):
                got = check(client, run, scene, json.loads(rec["board"]))
                assert got["passed"] == rec["passed"], (t["seed"], scene, rec["board"])
                if got["passed"]:
                    assert got["unused_distractors"] == rec["unused"]
            if idx + 1 < len(t["scenes"]):
                r = client.post(f"/api/rows/runs/{run['run_id']}/next", json={"run_token": run["run_token"]})
                assert r.status_code == 200 and r.json()["scene"]["id"] == t["scenes"][idx + 1], r.text
        got = finish(client, run, t["moves"])
        assert got["status"] == "verified", got
        want = {k: v for k, v in t["final"].items() if k != "boards"}
        assert {k: got[k] for k in want} == want


# --------------------------------------------------------------------------- HTTP: verified runs


def test_a_perfect_run_is_verified_with_three_stars(client):
    run = start(client, ["d1", "d2"])
    assert run["index"] == 0 and run["count"] == 2 and run["scene"]["id"] == "d1"
    assert "solution" not in run["scene"] and any(t.get("pinned") for t in run["scene"]["tokens"])
    moves, board = solve_moves("d1")
    assert check(client, run, "d1", board)["passed"]
    nxt = client.post(f"/api/rows/runs/{run['run_id']}/next", json={"run_token": run["run_token"]})
    assert nxt.status_code == 200 and nxt.json()["index"] == 1 and nxt.json()["scene"]["id"] == "d2"
    moves2, board2 = solve_moves("d2")
    check(client, run, "d2", start_board("d2"))                     # the start board: a failed check
    assert check(client, run, "d2", board2)["passed"]
    got = finish(client, run, moves + [{"t": "check"}, {"t": "next"}, {"t": "check"}] + moves2 + [{"t": "check"}])
    assert got["status"] == "verified" and got["passed"] == 2
    d1, d2 = got["scenes"]
    assert d1 == {"scene": "d1", "passed": True, "stars": 3, "score": 300 + 50 * distractors("d1"), "checks": 1,
                  "hints": 0, "unused": distractors("d1")}
    assert d2["stars"] == 2 and d2["checks"] == 2
    assert got["score"] == d1["score"] + d2["score"] and got["stars"] == 5
    finish(client, run, [], expect=409)                             # only once


def test_hints_cap_the_stars_and_only_count_before_the_pass(client):
    run = start(client, ["d1"])
    q = {"run_id": run["run_id"], "run_token": run["run_token"]}
    assert client.get("/api/rows/levels/d1/hint", params={"level": 2, **q}).status_code == 200
    assert client.get("/api/rows/levels/d1/hint", params={"level": 1, **q}).status_code == 200
    moves, board = solve_moves("d1")
    check(client, run, "d1", board)
    client.get("/api/rows/levels/d1/hint", params={"level": 3, **q})   # after the pass: not recorded
    got = finish(client, run, moves + [{"t": "check"}])
    assert got["scenes"][0]["hints"] == 2 and got["stars"] == 1


def test_checks_outside_the_run_are_not_recorded(client):
    run = start(client, ["d1"])
    moves, board = solve_moves("d1")
    r = client.post("/api/rows/levels/d1/run", json={"rows": board})               # no run fields: practice
    assert r.status_code == 200 and r.json()["passed"]
    check(client, run, "d2", start_board("d2"))                                     # not the run's scene
    client.post("/api/rows/levels/d1/run", json={"rows": board, "run_id": run["run_id"], "run_token": "x" * 32})
    assert finish(client, run, moves + [{"t": "check"}]) == {"status": "rejected", "reason": "check_not_recorded"}


def test_a_lost_response_still_counts_on_the_server(client):
    run = start(client, ["d1"])
    moves, board = solve_moves("d1")
    check(client, run, "d1", board[:1])       # recorded, but the browser never saw the answer
    check(client, run, "d1", board)
    got = finish(client, run, moves + [{"t": "check"}])
    assert got["status"] == "verified" and got["scenes"][0]["checks"] == 2 and got["stars"] == 2


def test_a_lost_passing_response_can_be_checked_again(client):
    run = start(client, ["d1"])
    moves, board = solve_moves("d1")
    check(client, run, "d1", board)                       # passed, but the response never arrived
    assert check(client, run, "d1", board)["passed"]      # the retry is answered and not recorded again
    got = finish(client, run, moves + [{"t": "check"}])
    assert got["status"] == "verified" and got["stars"] == 3


def test_an_unfinished_scene_scores_nothing(client):
    run = start(client, ["d1", "d2"])
    moves, board = solve_moves("d1")
    check(client, run, "d1", board[:2])
    got = finish(client, run, moves[:4] + [{"t": "check"}])
    assert got["status"] == "rejected"  # the logged board is not the one that was checked
    run = start(client, ["d1", "d2"])
    check(client, run, "d1", start_board("d1"))
    got = finish(client, run, [{"t": "check"}])
    assert got["status"] == "verified" and got["score"] == 0 and got["passed"] == 0
    assert got["scenes"] == [{"scene": "d1", "passed": False, "stars": 0, "score": 0, "checks": 1, "hints": 0,
                              "unused": None}]
    run = start(client, ["d1", "d2"])
    check(client, run, "d1", start_board("d1"))
    assert finish(client, run, [{"t": "check"}, {"t": "next"}]) == {"status": "rejected", "reason": "next_not_passed"}


def test_the_answer_step_is_refused_in_a_run(client):
    run = start(client, ["d1"])
    r = client.post("/api/rows/levels/d1/run", json={"rows": [], "reveal_row": 0, "run_id": run["run_id"],
                                                     "run_token": run["run_token"]})
    assert r.status_code == 422
    r = client.post("/api/rows/levels/d1/run", json={"rows": [], "reveal_row": 0})  # practice keeps it
    assert r.status_code == 200 and r.json()["revealed_answer"]["row"] == 0


def test_next_needs_a_passed_scene_and_a_scene_left(client):
    run = start(client, ["d1"])
    nxt = lambda: client.post(f"/api/rows/runs/{run['run_id']}/next", json={"run_token": run["run_token"]})  # noqa: E731
    assert nxt().status_code == 409
    check(client, run, "d1", solve_moves("d1")[1])
    assert nxt().status_code == 409          # no scene left
    bad = client.post(f"/api/rows/runs/{run['run_id']}/next", json={"run_token": "f" * 32})
    assert bad.status_code == 403
    assert client.post("/api/rows/runs/0123456789abcdef/next", json={"run_token": "x"}).status_code == 404


@pytest.mark.parametrize("tamper, reason", [
    (lambda m: [{"t": "check"}] + m, "check_not_recorded"),
    (lambda m: m + [{"t": "check"}], "scene_passed"),
    (lambda m: m + [{"t": "remove", "id": "t1"}], "scene_passed"),
    (lambda m: m + [{"t": "next"}], "next_not_served"),
    (lambda m: [{"t": "next"}] + m, "next_not_passed"),             # before the log reached the pass
    (lambda m: [{"t": "place", "id": "t2", "r": 1, "c": 0}] + m, "illegal_place"),       # a verb leaves its row
    (lambda m: [{"t": "place", "id": "t1", "r": 0, "c": 10}] + m, "illegal_place"),      # outside the board
    (lambda m: [{"t": "place", "id": "nope", "r": 0, "c": 0}] + m, "illegal_place"),
    (lambda m: m[:1] + [{"t": "place", "id": "t1", "r": 0, "c": m[0]["c"]}] + m[1:], "illegal_place"),  # overlap
    (lambda m: [{"t": "remove", "id": "t2"}] + m, "illegal_remove"),                     # the pinned verb
    (lambda m: [{"t": "remove", "id": "t1"}] + m, "illegal_remove"),                     # not on the board
    (lambda m: [{"t": "place", "id": "t1", "r": "0", "c": 0}] + m, "bad_move"),
    (lambda m: [{"t": "place", "id": "t1", "r": True, "c": 0}] + m, "bad_move"),
    (lambda m: [{"t": 5}] + m, "bad_move"),
    (lambda m: [{"t": "jump"}] + m, "bad_move"),
])
def test_tampered_move_logs_are_rejected(client, tamper, reason):
    run = start(client, ["d1"])
    moves, board = solve_moves("d1")
    check(client, run, "d1", board)
    got = finish(client, run, tamper(moves + [{"t": "check"}]))  # the honest log, tampered
    assert got == {"status": "rejected", "reason": reason}
    with closing(sqlite3.connect(ranked._db_path())) as con:
        assert con.execute("SELECT status, reason, score FROM rows_runs WHERE id = ?",
                           (run["run_id"],)).fetchone() == ("rejected", reason, 0)


def test_too_many_moves_are_rejected():
    with pytest.raises(E.Rejected) as e:
        E.replay([public("d1")], [{"t": "check"}] * (E.MAX_MOVES + 1), [{"hint": 0}], [])
    assert e.value.reason == "too_many_moves"


def test_empty_or_truncated_moves_cannot_claim_passed_scenes(client):
    # Single passed scene with empty moves -> rejected
    run = start(client, ["d1"])
    _, board1 = solve_moves("d1")
    assert check(client, run, "d1", board1)["passed"]
    assert finish(client, run, []) == {"status": "rejected", "reason": "incomplete_moves"}

    # Multi-scene run with empty moves -> rejected
    run2 = start(client, ["d1", "d2"])
    moves1, board1 = solve_moves("d1")
    assert check(client, run2, "d1", board1)["passed"]
    assert client.post(f"/api/rows/runs/{run2['run_id']}/next", json={"run_token": run2["run_token"]}).status_code == 200
    _, board2 = solve_moves("d2")
    assert check(client, run2, "d2", board2)["passed"]
    assert finish(client, run2, []) == {"status": "rejected", "reason": "incomplete_moves"}

    # Multi-scene run with only scene 1 replayed (missing scene 2 placements) -> rejected
    run3 = start(client, ["d1", "d2"])
    assert check(client, run3, "d1", board1)["passed"]
    assert client.post(f"/api/rows/runs/{run3['run_id']}/next", json={"run_token": run3["run_token"]}).status_code == 200
    assert check(client, run3, "d2", board2)["passed"]
    assert finish(client, run3, moves1 + [{"t": "check"}, {"t": "next"}]) == {
        "status": "rejected", "reason": "incomplete_moves"}

    # Lost response on the final passing check: all legal placements present, final {"t": "check"} missing -> verified
    run4 = start(client, ["d1"])
    assert check(client, run4, "d1", board1)["passed"]
    got = finish(client, run4, moves1)
    assert got["status"] == "verified" and got["passed"] == 1 and got["stars"] == 3

    # Lost response on POST /next for an unplayed final scene: scene 1 was fully replayed, scene 2 scores 0 -> verified
    run5 = start(client, ["d1", "d2"])
    assert check(client, run5, "d1", board1)["passed"]
    assert client.post(f"/api/rows/runs/{run5['run_id']}/next", json={"run_token": run5["run_token"]}).status_code == 200
    got5 = finish(client, run5, moves1 + [{"t": "check"}])
    assert got5["status"] == "verified" and got5["passed"] == 1 and got5["scenes"][1]["score"] == 0


def test_finish_errors_match_the_ranked_finish(client, monkeypatch):
    run = start(client, ["d1"])
    finish(client, run, [], expect=403, token="f" * 32)
    assert client.post("/api/rows/runs/0123456789abcdef/finish", json={"run_token": "x", "moves": []}).status_code == 404
    later = ranked._now() + rows_runs.RUN_TTL_S + 1
    monkeypatch.setattr(ranked, "_now", lambda: later)
    finish(client, run, [], expect=410)


def test_create_validates_and_is_rate_limited(client):
    start(client, ["d1", "d1"], expect=422)
    start(client, ["c-abcdefgh"], expect=422)
    start(client, [], expect=422)
    start(client, ["d1"], dev="not-a-device", expect=422)
    dev = device()
    for _ in range(rows_runs.RUN_RATE_LIMIT):
        start(client, ["d1"], dev=dev)
    start(client, ["d1"], dev=dev, expect=429)


def test_tables_are_added_next_to_the_ranked_tables_without_touching_them(client):
    """Additive migration: an existing ranked.sqlite gains the rows_* tables; the ranked tables and rows stay."""
    with closing(ranked._connect()) as con:   # the ranked schema first, as on a deployed volume
        con.execute("INSERT INTO races (code, seed, level, created_by, created_at, expires_at) "
                    "VALUES ('ABCDE', 1, 'easy', 'x', ?, ?)", (ranked._now(), ranked._now() + 3600))
        con.commit()
        before = {r[0]: r[1] for r in con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
    start(client, ["d1"])
    rows_runs._ready.clear()
    start(client, ["d1"])                      # re-running the schema is a no-op
    with closing(sqlite3.connect(ranked._db_path())) as con:
        after = {r[0]: r[1] for r in con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
        assert con.execute("SELECT COUNT(*) FROM races").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM rows_runs").fetchone()[0] == 2
    assert {k: after[k] for k in before} == before
    assert set(after) - set(before) == {"rows_runs", "rows_served", "rows_checks"}


def test_old_open_runs_are_purged(client, monkeypatch):
    old = start(client, ["d1"])
    later = ranked._now() + rows_runs.RUN_TTL_S + 1
    monkeypatch.setattr(ranked, "_now", lambda: later)
    start(client, ["d1"])
    with closing(sqlite3.connect(ranked._db_path())) as con:
        assert con.execute("SELECT COUNT(*) FROM rows_runs WHERE id = ?", (old["run_id"],)).fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM rows_served WHERE run_id = ?", (old["run_id"],)).fetchone()[0] == 0
