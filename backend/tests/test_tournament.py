"""Classroom tournament, rooms side: docs/tournament.md sections 3-10 and 14 (the ranked side is test_tournament_ranked)."""
import asyncio
import json
import secrets
import sqlite3
import time
from contextlib import closing

import pytest
from httpx import ASGITransport, AsyncClient

from app import bank, dashboard_updates, player_identity, ranked, rooms, tournament
from app.main import app

from .ranked_bot import ApiSource, Bot, answer_body
from .ranked_bot import real_id


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(rooms, "DB_PATH", tmp_path / "rooms.sqlite")
    monkeypatch.setattr(rooms, "_db_path_cache", None)
    monkeypatch.setattr(ranked, "DB_PATH", tmp_path / "ranked.sqlite")
    monkeypatch.setattr(ranked, "_db_path_cache", None)
    monkeypatch.delenv("SYNTAX_STACK_PUBLIC_URL", raising=False)
    rooms.reset_rate_limits()
    ranked.reset_rate_limits()
    yield
    rooms.reset_rate_limits()
    ranked.reset_rate_limits()


@pytest.fixture
def clock(monkeypatch):
    """One controllable clock for rooms and ranked: ``clock.t`` is now."""
    class Clock:
        t = time.time()
    monkeypatch.setattr(rooms, "_now", lambda: Clock.t)
    monkeypatch.setattr(ranked, "_now", lambda: Clock.t)
    return Clock


# --------------------------------------------------------------------------- helpers


def make_room(client, **extra):
    r = client.post("/api/rooms", json={"level": "easy", "title": "Lớp 10A", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def join(client, room, device=None):
    body = {"device_id": device} if device else {}
    r = client.post(f"/api/rooms/{room['code']}/join", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def tpost(client, room, path="", body=None, expect=200, lang=None, key=None):
    headers = {"X-Teacher-Key": key or room["teacher_key"], **({"X-Lang": lang} if lang else {})}
    r = client.post(f"/api/rooms/{room['code']}/tournament{path}", json=body or {}, headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def new_tournament(client, room, rounds=2, round_s=300):
    return tpost(client, room, "", {"rounds": rounds, "round_s": round_s})


def start_round(client, room, level=None, expect=200):
    return tpost(client, room, "/round", {"level": level} if level else {}, expect=expect)


def sview(client, room, who, since=None, expect=200):
    r = client.get(f"/api/rooms/{room['code']}/tournament",
                   params={"player_token": who["player_token"], **({"since": since} if since is not None else {})})
    assert r.status_code == expect, r.text
    return r.json()


def play(client, room, who, expect=200):
    r = client.post(f"/api/rooms/{room['code']}/tournament/play", json={"player_token": who["player_token"]})
    assert r.status_code == expect, r.text
    return r.json()


def summary(client, room):
    r = client.get(f"/api/rooms/{room['code']}/summary", headers={"X-Teacher-Key": room["teacher_key"]})
    assert r.status_code == 200, r.text
    return r.json()


def block(client, room):
    return summary(client, room)["tournament"]


def fields(room, who, run):
    return {"room": room["code"], "player_token": who["player_token"], "run_id": run["run_id"],
            "run_token": run["run_token"]}


def touch(client, room, who, run, expect=200):
    """Serve one puzzle in the attempt, so it is no longer empty."""
    r = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                             **fields(room, who, run)})
    assert r.status_code == expect, r.text
    return r.json()


def finish(client, run, moves=None, left=None, expect=200):
    body = {"run_token": run["run_token"], "moves": moves if moves is not None else [{"t": "end", "reason": "quit"}]}
    if left is not None:
        body["left"] = left
    r = client.post(f"/api/runs/{run['run_id']}/finish", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def attempt(client, room, who, steps=60, wrong=(), left=None):
    """A whole attempt through the real endpoints: play, a bot plays it with the room and run fields, finish."""
    run = play(client, room, who)
    source = ApiSource(client, run)
    source.auth = fields(room, who, run)
    bot = Bot(run["seed"], run["level"], source, wrong=wrong)
    result = finish(client, run, bot.play(steps), left=left)
    return run, result, source


def db(sql, *args):
    with closing(rooms._connect()) as con:
        return [dict(r) for r in con.execute(sql, args)]


def rdb(sql, *args):
    with closing(ranked._connect()) as con:
        return [dict(r) for r in con.execute(sql, args)]


def inject(room, who, round_no=1, attempt_no=1, score=100, mistakes=0, locks=1, bugs=0, left=0, fast=0,
           status="verified", created_at=None, voided=0):
    """A finished attempt written straight into the tournament table: exact scores for the scoring tests."""
    now = rooms._now()
    with closing(rooms._connect()) as con:
        con.execute("INSERT INTO tournament_runs (room, round_no, player_id, attempt_no, run_id, status, score, locks, "
                    "mistakes, bugs_fixed, left_count, fast_count, voided, created_at, finished_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (room["code"], round_no, who["player_id"], attempt_no, secrets.token_hex(8), status, score, locks,
                     mistakes, bugs, left, fast, voided, now if created_at is None else created_at, now))
        con.commit()


def setup(client, n=2, rounds=2, round_s=300, start=True):
    room = make_room(client)
    players = [join(client, room) for _ in range(n)]
    new_tournament(client, room, rounds, round_s)
    if start:
        start_round(client, room)
    return room, players


def round_window(room_code, round_no=1):
    row = db("SELECT * FROM tournament_rounds WHERE room = ? AND round_no = ?", room_code, round_no)[0]
    return row["starts_at"], row["ends_at"]


# --------------------------------------------------------------------------- scoring (pure)


def att(player, round_no=1, score=100, mistakes=0, finished=1.0, locks=1, bugs=0, status="verified", voided=0):
    return {"player_id": player, "round_no": round_no, "status": status, "voided": voided, "score": score,
            "locks": locks, "mistakes": mistakes, "bugs_fixed": bugs, "finished_at": finished}


def place_map(places):
    return {p["player_id"]: (p["place"], p["points"]) for p in places}


def test_points_table():
    assert [tournament.points_for(i) for i in range(1, 12)] == [10, 8, 6, 5, 4, 3, 2, 1, 1, 1, 1]


def test_best_attempt_and_round_places_with_shared_places():
    attempts = [
        att("a", score=100, mistakes=1, finished=5), att("a", score=100, mistakes=0, finished=9),   # a: fewer mistakes wins
        att("b", score=100, mistakes=0, finished=4),                                              # b beats a on finish time
        att("c", score=90), att("d", score=90),                                                   # c and d tie exactly
        att("e", score=50),
        att("f", score=999, status="rejected"), att("g", score=999, status="late"),
        att("h", score=999, status="abandoned"), att("i", score=999, status="open"),
        att("j", score=999, voided=1),
    ]
    best = tournament.best_attempts(attempts)
    assert best[(1, "a")]["mistakes"] == 0 and best[(1, "a")]["finished_at"] == 9
    assert {p for (_, p) in best} == {"a", "b", "c", "d", "e"}     # nothing unverified or voided counts
    places = tournament.round_places(best, 1)
    assert place_map(places) == {"b": (1, 10), "a": (2, 8), "c": (3, 6), "d": (3, 6), "e": (5, 4)}
    assert tournament.round_places(best, 2) == []


def test_a_lower_later_attempt_never_replaces_the_best():
    best = tournament.best_attempts([att("a", score=500, finished=1), att("a", score=200, finished=2)])
    assert best[(1, "a")]["score"] == 500


def test_overall_sums_points_and_shares_places():
    attempts = [att("a", 1, 100), att("b", 1, 90), att("c", 1, 80),
                att("a", 2, 70), att("b", 2, 90), att("c", 2, 95), att("d", 2, 10)]
    best = tournament.best_attempts(attempts)
    places = {r: tournament.round_places(best, r) for r in (1, 2)}
    assert place_map(places[2]) == {"c": (1, 10), "b": (2, 8), "a": (3, 6), "d": (4, 5)}
    ranks = tournament.overall_standings(places, 2)          # a 10+6, b 8+8, c 6+10: three share first place
    assert {s["player_id"]: (s["place"], s["points"]) for s in ranks} == {"a": (1, 16), "b": (1, 16), "c": (1, 16), "d": (4, 5)}
    assert [s["place"] for s in ranks] == [1, 1, 1, 4]
    assert {s["player_id"]: s["points"] for s in tournament.overall_standings(places, 1)} == {"a": 10, "b": 8, "c": 6}
    assert tournament.overall_standings(places, 0) == []


def test_a_round_without_a_verified_attempt_gives_no_place_or_points():
    best = tournament.best_attempts([att("a", 1, 100), att("a", 2, 100, voided=1), att("b", 2, 10, status="late")])
    places = {r: tournament.round_places(best, r) for r in (1, 2)}
    assert places[2] == []
    assert [(s["player_id"], s["points"]) for s in tournament.overall_standings(places, 2)] == [("a", 10)]


def test_bug_hunter_sums_best_attempts_only_and_ties_share():
    attempts = [att("a", 1, 100, bugs=2), att("a", 1, 50, bugs=9),          # the 9 is not a's best attempt
                att("a", 2, 100, bugs=1), att("b", 1, 90, bugs=3), att("c", 1, 80, bugs=0)]
    best = tournament.best_attempts(attempts)
    places = {r: tournament.round_places(best, r) for r in (1, 2)}
    assert tournament.awards(best, places, 2)["bug_hunter"] == {"value": 3, "player_ids": ["a", "b"]}
    assert tournament.awards(best, places, 1)["bug_hunter"] == {"value": 3, "player_ids": ["b"]}
    none = tournament.best_attempts([att("a", 1, 100, bugs=0)])
    assert tournament.awards(none, {1: tournament.round_places(none, 1)}, 1)["bug_hunter"] is None


def test_clean_run_needs_zero_mistakes_and_a_lock():
    attempts = [att("a", locks=5, mistakes=1, score=900), att("b", locks=3, score=500), att("c", locks=3, score=400),
                att("d", locks=0, score=300), att("e", locks=9, mistakes=2, score=200)]
    best = tournament.best_attempts(attempts)
    places = {1: tournament.round_places(best, 1)}
    assert tournament.awards(best, places, 1)["clean_run"] == {"value": 3, "player_ids": ["b", "c"]}
    only_dirty = tournament.best_attempts([att("a", locks=0)])
    assert tournament.awards(only_dirty, {1: tournament.round_places(only_dirty, 1)}, 1)["clean_run"] is None


def improved_of(attempts, rounds):
    best = tournament.best_attempts(attempts)
    places = {r: tournament.round_places(best, r) for r in range(1, rounds + 1)}
    return tournament.awards(best, places, rounds)["most_improved"]


def test_most_improved_rules():
    # x: 3rd of 3 -> 1st (percentile 0 -> 1); y stays 2nd; z falls
    risers = [att("z", 1, 90), att("y", 1, 80), att("x", 1, 70), att("x", 2, 90), att("y", 2, 80), att("z", 2, 70)]
    assert improved_of(risers, 2) == {"value": 1.0, "player_ids": ["x"]}
    assert improved_of(risers, 1) is None                                  # needs two rounds
    assert improved_of([att("a", 1, 90), att("b", 1, 80), att("a", 2, 90), att("b", 2, 80)], 2) is None   # rise of 0
    # a round with one placed player has no percentile, so x has a single usable round
    assert improved_of([att("x", 1, 10), att("y", 1, 20), att("x", 2, 10)], 2) is None
    # the first and the last placed round are compared, even with a gap (round 2 empty)
    gap = [att("p", 1, 1), att("q", 1, 2), att("r", 1, 3), att("s", 1, 99),
           att("p", 3, 9), att("q", 3, 8), att("r", 3, 7), att("s", 3, 99)]
    won = improved_of(gap, 3)
    assert won["player_ids"] == ["p"] and won["value"] == pytest.approx(2 / 3, abs=1e-3)


def test_most_improved_ties_share_the_award():
    # a and b tie at the bottom of round 1 and tie at the top of round 2; c and d only swap the middle
    attempts = [att("c", 1, 30), att("d", 1, 40), att("a", 1, 10), att("b", 1, 10),
                att("a", 2, 40), att("b", 2, 40), att("c", 2, 20), att("d", 2, 10)]
    won = improved_of(attempts, 2)
    assert won["player_ids"] == ["a", "b"] and won["value"] == pytest.approx(2 / 3, abs=1e-3)


# --------------------------------------------------------------------------- state machine


def test_create_validation_and_naming(client):
    room = make_room(client)
    for body in ({"rounds": 0, "round_s": 300}, {"rounds": 6, "round_s": 300}, {"rounds": 3, "round_s": 200}):
        assert client.post(f"/api/rooms/{room['code']}/tournament", json=body,
                           headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 422
    assert client.post(f"/api/rooms/{room['code']}/tournament", json={"rounds": 3, "round_s": 300}).status_code == 403
    tpost(client, room, "", {"rounds": 3}, key="wrong", expect=403)
    first = tpost(client, room, "", {})                                    # defaults: 3 rounds of 300 s
    assert (first["rounds"], first["round_s"], first["state"], first["rev"], first["round_no"]) == (3, 300, "lobby", 1, 0)
    assert tpost(client, room, "", {"rounds": 2, "round_s": 180}, expect=409)
    assert "already" in tpost(client, room, "", {}, expect=409, lang="en")["detail"]
    free = make_room(client, names="free")
    r = tpost(client, free, "", {"rounds": 2, "round_s": 180}, expect=409, lang="en")
    assert "random names" in r["detail"]
    assert tpost(client, free, "", {"rounds": 2, "round_s": 180}, expect=409)["detail"] != r["detail"]    # Vietnamese
    assert db("SELECT * FROM tournaments WHERE room = ?", free["code"]) == []


def test_state_machine_and_illegal_transitions(client, clock):
    room = make_room(client)
    tpost(client, room, "/round", {}, expect=404)
    tpost(client, room, "/end-round", expect=404)
    tpost(client, room, "/done", expect=404)
    new_tournament(client, room, rounds=2)
    tpost(client, room, "/end-round", expect=409)                           # nothing to end in the lobby
    tpost(client, room, "/round", {"level": "nope"}, expect=422)
    r1 = start_round(client, room)
    assert (r1["state"], r1["round_no"], r1["level"], r1["rev"]) == ("round", 1, "easy", 2)   # default: the room level
    assert r1["ends_at"] - r1["starts_at"] == 300 and r1["starts_at"] - r1["server_now"] == pytest.approx(3)
    start_round(client, room, expect=409)                                    # a round is running
    tpost(client, room, "/done", expect=409)                                 # ... and cannot be skipped over
    clock.t += 10
    ended = tpost(client, room, "/end-round")
    assert ended["state"] == "round" and ended["rev"] == 3 and ended["ends_at"] == clock.t
    clock.t += 31                                                            # the finish window passed: results
    r2 = start_round(client, room, level="standard")
    assert (r2["state"], r2["round_no"], r2["level"], r2["rev"]) == ("round", 2, "standard", 5)   # 4 was the close
    assert [x["level"] for x in db("SELECT * FROM tournament_rounds WHERE room = ? ORDER BY round_no", room["code"])]         == ["easy", "standard"]
    assert len({x["race_code"] for x in db("SELECT * FROM tournament_rounds WHERE room = ?", room["code"])}) == 2
    clock.t += 400
    start_round(client, room, expect=409)                                    # no rounds left
    assert tpost(client, room, "/done")["state"] == "done"
    for path in ("/round", "/end-round", "/done"):
        tpost(client, room, path, {}, expect=409)
    tpost(client, room, "/void", {"player_id": "pxxxx", "round_no": 1}, expect=409)


def test_done_is_allowed_from_the_lobby_and_ends_with_no_standings(client):
    room = make_room(client)
    new_tournament(client, room)
    done = tpost(client, room, "/done")
    assert done["state"] == "done" and done["standings"] == [] and done["awards"] is not None


def test_a_closed_room_cannot_start_a_tournament(client):
    room = make_room(client)
    client.post(f"/api/rooms/{room['code']}/close", headers={"X-Teacher-Key": room["teacher_key"]})
    tpost(client, room, "", {}, expect=410)


def test_lazy_close_scores_unfinished_attempts_late_and_bumps_rev(client, clock):
    room, (a, b) = setup(client)
    start, end = round_window(room["code"])
    run_a, res, _ = attempt(client, room, a, steps=40)
    assert res["status"] == "verified"
    run_b = play(client, room, b)
    touch(client, room, b, run_b)                                            # b never finishes
    assert sview(client, room, a)["state"] == "round"
    rev = sview(client, room, a)["rev"]
    clock.t = end + 29
    assert sview(client, room, a)["state"] == "round"                        # still inside the finish window
    clock.t = end + 31
    v = sview(client, room, a)
    assert v["state"] == "results" and v["rev"] == rev + 1
    assert sview(client, room, a)["rev"] == rev + 1                          # closed once
    rows = {r["player_id"]: r for r in db("SELECT * FROM tournament_runs WHERE room = ?", room["code"])}
    assert rows[a["player_id"]]["status"] == "verified"
    assert (rows[b["player_id"]]["status"], rows[b["player_id"]]["score"]) == ("late", 0)
    play(client, room, a, expect=409)                                        # outside a round now


def test_the_teacher_summary_read_closes_a_round_too(client, clock):
    room, (a,) = setup(client, n=1)
    start, end = round_window(room["code"])
    clock.t = end + 31
    assert block(client, room)["state"] == "results"
    assert sview(client, room, a)["state"] == "results"


# --------------------------------------------------------------------------- long-poll


def run_async(coro):
    asyncio.run(coro)


def async_room(c, level="easy"):
    async def go():
        room = (await c.post("/api/rooms", json={"level": level})).json()
        who = (await c.post(f"/api/rooms/{room['code']}/join", json={})).json()
        return room, who
    return go()


def test_poll_returns_at_once_on_a_newer_rev_and_wakes_on_a_change(monkeypatch):
    monkeypatch.setattr(dashboard_updates, "WAIT_S", 60)

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            room, who = await async_room(c)
            path = f"/api/rooms/{room['code']}/tournament"
            teacher = {"X-Teacher-Key": room["teacher_key"]}
            params = {"player_token": who["player_token"]}
            none = (await asyncio.wait_for(c.get(path, params=params), 5)).json()
            assert (none["state"], none["rev"]) == ("none", 0) and "server_now" in none
            waiting = asyncio.create_task(c.get(path, params={**params, "since": 0}))
            await asyncio.sleep(0.1)
            assert not waiting.done()                                        # held: rev 0 is not newer than 0
            await c.post(path, json={"rounds": 2, "round_s": 300}, headers=teacher)
            woke = (await asyncio.wait_for(waiting, 5)).json()
            assert (woke["state"], woke["rev"]) == ("lobby", 1)
            # a client that is behind gets the state at once
            behind = (await asyncio.wait_for(c.get(path, params={**params, "since": 0}), 1)).json()
            assert behind["rev"] == 1
            waiting = asyncio.create_task(c.get(path, params={**params, "since": 1}))
            await asyncio.sleep(0.1)
            assert not waiting.done()
            await c.post(f"{path}/round", json={}, headers=teacher)
            woke = (await asyncio.wait_for(waiting, 5)).json()
            assert (woke["state"], woke["rev"], woke["round_no"]) == ("round", 2, 1)
            assert woke["ends_at"] - woke["starts_at"] == 300
            # the teacher's own watcher wakes too
            since = (await c.get(f"/api/rooms/{room['code']}/updates", headers=teacher)).json()["revision"]
            watching = asyncio.create_task(c.get(f"/api/rooms/{room['code']}/updates", headers=teacher, params={"since": since}))
            await asyncio.sleep(0.1)
            await c.post(f"{path}/end-round", json={}, headers=teacher)
            snap = (await asyncio.wait_for(watching, 5)).json()
            assert snap["snapshot"]["tournament"]["rev"] == 3

    run_async(scenario())


def test_poll_waits_then_answers_with_the_unchanged_state(monkeypatch):
    monkeypatch.setattr(dashboard_updates, "WAIT_S", 0.3)

    async def scenario():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            room, who = await async_room(c)
            path = f"/api/rooms/{room['code']}/tournament"
            await c.post(path, json={"rounds": 1, "round_s": 180}, headers={"X-Teacher-Key": room["teacher_key"]})
            t0 = time.monotonic()
            held = await c.get(path, params={"player_token": who["player_token"], "since": 1})
            assert time.monotonic() - t0 >= 0.25 and held.json()["rev"] == 1
            # many waiters at once do not need a thread each: they all finish together
            t0 = time.monotonic()
            many = await asyncio.gather(*(c.get(path, params={"player_token": who["player_token"], "since": 1})
                                          for _ in range(40)))
            assert time.monotonic() - t0 < 3 and all(r.status_code == 200 for r in many)
            assert (await c.get(path, params={"player_token": "nope", "since": 1})).status_code == 403
            assert (await c.get(path, params={"since": 1})).status_code == 422

    run_async(scenario())


# --------------------------------------------------------------------------- attempts


def test_play_returns_the_run_and_the_window(client):
    room, (a, b) = setup(client)
    start, end = round_window(room["code"])
    first = play(client, room, a)
    assert set(first) == {"attempt_no", "attempts_left", "run_id", "run_token", "seed", "level", "starts_at", "ends_at"}
    assert (first["attempt_no"], first["attempts_left"], first["level"]) == (1, 4, "easy")
    assert (first["starts_at"], first["ends_at"]) == (start, end)
    res = rdb("SELECT * FROM runs WHERE id = ?", first["run_id"])[0]
    assert res["nickname"] == a["nickname"] and res["device_hash"] == player_identity.secret_hash(a["player_id"])
    assert rdb("SELECT room FROM races WHERE code = ?", res["race"])[0]["room"] == room["code"]
    other = play(client, room, b)
    assert other["seed"] == first["seed"] and other["run_id"] != first["run_id"]    # same board, own run
    play(client, room, {"player_token": "nope"}, expect=403)


def test_play_outside_a_round_is_409_and_after_the_cutoff_410(client, clock):
    room = make_room(client)
    a = join(client, room)
    play(client, room, a, expect=409)                                        # no tournament
    new_tournament(client, room)
    play(client, room, a, expect=409)                                        # lobby
    start_round(client, room)
    start, end = round_window(room["code"])
    clock.t = end - 30.5
    play(client, room, a)                                                    # last moment
    clock.t = end - 29.5
    r = client.post(f"/api/rooms/{room['code']}/tournament/play", json={"player_token": a["player_token"]},
                    headers={"X-Lang": "en"})
    assert r.status_code == 410 and "too late" in r.json()["detail"]
    clock.t = end + 31
    play(client, room, a, expect=409)                                        # closed: results


def test_a_second_play_abandons_the_open_attempt_and_the_cap_is_five(client):
    room, (a,) = setup(client, n=1)
    runs = []
    for i in range(1, 6):
        run = play(client, room, a)
        assert (run["attempt_no"], run["attempts_left"]) == (i, 5 - i)
        touch(client, room, a, run)                                          # a puzzle was served: not empty
        runs.append(run)
    rows = db("SELECT attempt_no, status, score FROM tournament_runs WHERE room = ? ORDER BY attempt_no", room["code"])
    assert [r["status"] for r in rows] == ["abandoned"] * 4 + ["open"]
    assert all(r["score"] == 0 for r in rows[:4])
    r = client.post(f"/api/rooms/{room['code']}/tournament/play", json={"player_token": a["player_token"]},
                    headers={"X-Lang": "en"})
    assert r.status_code == 409 and "5 attempts" in r.json()["detail"]
    assert db("SELECT status FROM tournament_runs WHERE room = ? AND attempt_no = 5", room["code"])[0]["status"] == "open"
    assert sview(client, room, a)["you"]["attempts_used"] == 5
    assert sview(client, room, a)["you"]["attempts_left"] == 0


def test_an_attempt_without_served_puzzles_is_replaced_and_does_not_count(client):
    room, (a,) = setup(client, n=1)
    first = play(client, room, a)
    for _ in range(7):                                                       # lost responses, repeated play
        again = play(client, room, a)
        assert (again["attempt_no"], again["attempts_left"]) == (1, 4)
    assert again["run_id"] != first["run_id"]
    rows = db("SELECT * FROM tournament_runs WHERE room = ?", room["code"])
    assert len(rows) == 1 and rows[0]["status"] == "open" and rows[0]["run_id"] == again["run_id"]
    touch(client, room, a, again)
    nxt = play(client, room, a)                                              # now the open attempt had puzzles
    assert (nxt["attempt_no"], nxt["attempts_left"]) == (2, 3)
    assert [r["status"] for r in db("SELECT status FROM tournament_runs WHERE room = ? ORDER BY attempt_no",
                                    room["code"])] == ["abandoned", "open"]


def test_a_finished_attempt_is_not_abandoned_by_the_next_play(client):
    room, (a,) = setup(client, n=1)
    _, result, _ = attempt(client, room, a, steps=40)
    assert result["status"] == "verified"
    nxt = play(client, room, a)
    assert nxt["attempt_no"] == 2
    statuses = [r["status"] for r in db("SELECT status FROM tournament_runs WHERE room = ? ORDER BY attempt_no", room["code"])]
    assert statuses == ["verified", "open"]


def test_best_attempt_counts_not_the_last(client):
    room, (a,) = setup(client, n=1)
    _, first, _ = attempt(client, room, a, steps=40)
    _, second, _ = attempt(client, room, a, steps=6)
    assert first["score"] > second["score"]
    v = sview(client, room, a)
    assert v["you"]["best_score"] == first["score"] and v["you"]["attempts_used"] == 2
    top = block(client, room)["round_results"][0]["top"]
    assert [(t["nickname"], t["score"]) for t in top] == [(a["nickname"], first["score"])]


# --------------------------------------------------------------------------- routing: one attempt through the real endpoints


def test_a_full_attempt_is_recorded_by_ranked_and_logged_for_the_dashboard(client):
    room, (a, b) = setup(client)
    run, result, source = attempt(client, room, a, steps=60, wrong=(1,), left=2)
    assert result["status"] == "verified" and result["score"] > 0 and result["mistakes"] >= 0
    served = rdb("SELECT * FROM served WHERE run_id = ?", run["run_id"])
    assert len(served) == len(source.served) >= 2 and all(s["correct"] is not None for s in served)
    assert any(s["correct"] == 0 for s in served)
    # the dashboard saw every answer, and the room counts them as the player's
    s = summary(client, room)
    assert s["totals"]["answers"] == len(source.served)
    assert s["totals"]["correct"] == sum(1 for x in served if x["correct"])
    assert s["top_mistakes"] or all(x["correct"] for x in served)
    # the verdict was copied into the tournament tables when read
    sview(client, room, a)
    row = db("SELECT * FROM tournament_runs WHERE room = ? AND player_id = ?", room["code"], a["player_id"])[0]
    assert (row["status"], row["score"], row["locks"], row["mistakes"], row["bugs_fixed"], row["left_count"]) \
        == ("verified", result["score"], result["locks"], result["mistakes"], result["bugs_fixed"], 2)
    assert row["fast_count"] >= 1 and row["finished_at"] > 0
    you = sview(client, room, a)["you"]
    assert you["best_score"] == result["score"] and you["rank"] == 1 and you["round_points"] == 10
    assert sview(client, room, b)["you"]["best_score"] is None and sview(client, room, b)["you"]["rank"] is None
    # never on the public ranked leaderboard, and the room race is not public
    assert client.get("/api/leaderboard", params={"level": "easy", "period": "all"}).json()["entries"] == []
    code = rdb("SELECT race FROM runs WHERE id = ?", run["run_id"])[0]["race"]
    assert client.get(f"/api/races/{code}").status_code == 404


def test_hints_inside_a_tournament_attempt_are_recorded(client):
    room, (a,) = setup(client, n=1)
    run = play(client, room, a)
    pid = touch(client, room, a, run)["id"]
    r = client.get(f"/api/puzzle/{pid}/hint", params={"level": 2, **fields(room, a, run)})
    assert r.status_code == 200
    assert rdb("SELECT hint FROM served WHERE run_id = ?", run["run_id"])[0]["hint"] == 2


def test_a_run_of_another_room_or_player_is_not_routed(client):
    room, (a, b) = setup(client)
    other, (c,) = setup(client, n=1)
    run_a = play(client, room, a)
    # a's run with b's token, and with another room's credentials: ordinary room play, nothing recorded for the run
    for who, rm in ((b, room), (c, other)):
        r = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                                 "room": rm["code"], "player_token": who["player_token"],
                                                 "run_id": run_a["run_id"], "run_token": run_a["run_token"]})
        assert r.status_code == 200
        assert rdb("SELECT COUNT(*) AS n FROM served WHERE run_id = ?", run_a["run_id"])[0]["n"] == 0
    # the right credentials are routed
    touch(client, room, a, run_a)
    assert rdb("SELECT COUNT(*) AS n FROM served WHERE run_id = ?", run_a["run_id"])[0]["n"] == 1
    # a run without room fields is plain ranked play and is not logged for the room
    before = summary(client, room)["totals"]["answers"]
    pid = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                               "run_id": run_a["run_id"], "run_token": run_a["run_token"]}).json()["id"]
    r = client.post(f"/api/puzzle/{pid}/answer", json={**answer_body(bank.get_puzzle(real_id(pid)), True),
                                                       "run_id": run_a["run_id"], "run_token": run_a["run_token"]})
    assert r.status_code == 200 and summary(client, room)["totals"]["answers"] == before


def test_ordinary_room_play_and_ordinary_ranked_play_are_unchanged(client):
    room, (a,) = setup(client, n=1)
    pid = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy"}).json()["id"]
    r = client.post(f"/api/puzzle/{pid}/answer", json={**answer_body(bank.get_puzzle(real_id(pid)), True),
                                                       "room": room["code"], "player_token": a["player_token"]})
    assert r.status_code == 200 and summary(client, room)["totals"]["answers"] == 1
    assert rdb("SELECT COUNT(*) AS n FROM served")[0]["n"] == 0
    device = secrets.token_hex(16)
    run = client.post("/api/runs", json={"kind": "ranked", "level": "easy", "nickname": "Mèo Xanh 42",
                                         "device_id": device}).json()
    served = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                                  "run_id": run["run_id"], "run_token": run["run_token"]})
    assert served.status_code == 200
    assert rdb("SELECT COUNT(*) AS n FROM served WHERE run_id = ?", run["run_id"])[0]["n"] == 1
    assert summary(client, room)["totals"]["answers"] == 1


# --------------------------------------------------------------------------- deadline and end-round


def test_requests_after_the_grace_are_refused_and_a_late_finish_is_late(client, clock):
    room, (a, b) = setup(client)
    start, end = round_window(room["code"])
    run_a, run_b = play(client, room, a), play(client, room, b)
    pid = touch(client, room, a, run_a)["id"]
    touch(client, room, b, run_b)
    clock.t = end + ranked.ROOM_GRACE_S + 1
    r = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                             **fields(room, a, run_a)})
    assert r.status_code == 410 and r.json()["code"] == "round_over"
    r = client.post(f"/api/puzzle/{pid}/answer", json={**answer_body(bank.get_puzzle(real_id(pid)), True), **fields(room, a, run_a)})
    assert r.status_code == 410
    assert summary(client, room)["totals"]["answers"] == 0                     # nothing was logged for the room either
    assert finish(client, run_a)["status"] == "verified"                       # inside the finish window
    clock.t = end + ranked.ROOM_FINISH_S + 1
    assert finish(client, run_b) == {"status": "rejected", "reason": "late"}
    assert sview(client, room, b)["state"] == "results"
    rows = {r["player_id"]: r for r in db("SELECT * FROM tournament_runs WHERE room = ?", room["code"])}
    assert rows[a["player_id"]]["status"] == "verified"
    assert (rows[b["player_id"]]["status"], rows[b["player_id"]]["score"]) == ("late", 0)


def test_end_round_early_moves_the_deadline_now(client, clock):
    room, (a, b) = setup(client)
    start, end = round_window(room["code"])
    run_a = play(client, room, a)
    touch(client, room, a, run_a)
    clock.t += 40
    now = clock.t
    v = tpost(client, room, "/end-round")
    assert v["ends_at"] == now and v["state"] == "round"
    assert round_window(room["code"])[1] == now
    assert rdb("SELECT ends_at FROM races WHERE room = ?", room["code"])[0]["ends_at"] == now
    play(client, room, b, expect=410)                                          # the cut-off has passed
    touch(client, room, a, run_a)                                              # grace: still served
    # Pressing end-round again during the 30 s closing window must NOT push ends_at forward
    clock.t += 10
    tpost(client, room, "/end-round", expect=409)
    assert round_window(room["code"])[1] == now
    clock.t = now + ranked.ROOM_GRACE_S + 1
    touch(client, room, a, run_a, expect=410)
    assert finish(client, run_a)["status"] == "verified"
    assert sview(client, room, a)["state"] == "round"
    clock.t = now + ranked.ROOM_FINISH_S + 1
    assert sview(client, room, a)["state"] == "results"


# --------------------------------------------------------------------------- void


def test_void_and_undo_recalculate_the_round(client):
    room, (a, b, c) = setup(client, n=3)
    for who, score in ((a, 300), (b, 200), (c, 100)):
        inject(room, who, score=score)
    top = lambda: [(t["nickname"], t["place"], t["points"]) for t in block(client, room)["round_results"][0]["top"]]
    assert top() == [(a["nickname"], 1, 10), (b["nickname"], 2, 8), (c["nickname"], 3, 6)]
    rev = block(client, room)["rev"]
    v = tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1})
    assert v["rev"] == rev + 1
    assert top() == [(b["nickname"], 1, 10), (c["nickname"], 2, 8)]            # a drops out, no label
    assert v["flags"][a["player_id"]]["1"]["voided"] is True
    you = sview(client, room, a)["you"]
    assert (you["rank"], you["round_points"], you["best_score"]) == (None, 0, None)
    assert sview(client, room, b)["you"]["round_points"] == 10
    # a new attempt in a voided round stays voided
    play(client, room, a)
    assert [r["voided"] for r in db("SELECT voided FROM tournament_runs WHERE player_id = ? ORDER BY attempt_no",
                                    a["player_id"])] == [1, 1]
    undone = tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1, "undo": True})
    assert undone["rev"] == rev + 2 and undone["flags"][a["player_id"]]["1"]["voided"] is False
    assert top() == [(a["nickname"], 1, 10), (b["nickname"], 2, 8), (c["nickname"], 3, 6)]
    assert sview(client, room, a)["you"]["rank"] == 1
    # validation
    tpost(client, room, "/void", {"player_id": "pnope", "round_no": 1}, expect=404)
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 2}, expect=404)
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 0}, expect=422)
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1}, key="wrong", expect=403)
    fresh = join(client, room)
    tpost(client, room, "/void", {"player_id": fresh["player_id"], "round_no": 1}, expect=404)   # no attempts


def test_void_changes_overall_and_stops_once_done(client, clock):
    room, (a, b) = setup(client, n=2)
    inject(room, a, score=300)
    inject(room, b, score=200)
    start, end = round_window(room["code"])
    clock.t = end + 31
    before = {s["nickname"]: s["points"] for s in block(client, room)["standings"]}
    assert before == {a["nickname"]: 10, b["nickname"]: 8}
    after = tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1})["standings"]
    assert [(s["nickname"], s["points"], s["place"]) for s in after] == [(b["nickname"], 10, 1)]
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1, "undo": True})
    tpost(client, room, "/done")
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1}, expect=409)
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1, "undo": True}, expect=409)


# --------------------------------------------------------------------------- summary block, flags, late


def test_summary_has_no_tournament_block_without_a_tournament(client):
    room = make_room(client)
    assert "tournament" not in summary(client, room)
    new_tournament(client, room)
    b = block(client, room)
    assert (b["state"], b["round_no"], b["level"], b["starts_at"], b["ends_at"]) == ("lobby", 0, None, None, None)
    assert (b["round_results"], b["standings"], b["awards"], b["flags"], b["top_mistakes"]) == ([], [], None, {}, [])
    assert (b["playing"], b["finished"], b["rounds"], b["round_s"]) == (0, 0, 2, 300)


def test_summary_block_shape_standings_movement_awards_and_flags(client, clock):
    room, (a, b, c) = setup(client, n=3, rounds=2)
    start1, end1 = round_window(room["code"])
    inject(room, a, 1, score=300, left=3, fast=2, bugs=2, locks=4)
    inject(room, b, 1, score=200)
    run_c = play(client, room, c)
    touch(client, room, c, run_c)                                            # c is still playing
    live = block(client, room)
    assert (live["state"], live["playing"], live["finished"], live["round_no"]) == ("round", 1, 2, 1)
    assert live["standings"] == []                                           # overall counts finished rounds only
    assert [t["nickname"] for t in live["round_results"][0]["top"]] == [a["nickname"], b["nickname"]]
    clock.t = end1 + 31
    r1 = block(client, room)
    assert r1["state"] == "results" and (r1["playing"], r1["finished"]) == (0, 0)
    assert [(e["place"], e["points"]) for e in r1["standings"]] == [(1, 10), (2, 8)]
    assert all(e["movement"] is None for e in r1["standings"])               # no previous round yet
    top = r1["round_results"][0]
    assert top["round_no"] == 1 and top["level"] == "easy" and top["placed"] == 2
    assert set(top["top"][0]) == {"place", "player_id", "nickname", "score", "locks", "mistakes", "points", "joined_late"}
    assert r1["flags"][a["player_id"]]["1"] == {"left": 3, "fast": 2, "voided": False}
    assert r1["flags"][c["player_id"]]["1"] == {"left": 0, "fast": 0, "voided": False}   # c: late, no result
    assert db("SELECT status, score FROM tournament_runs WHERE player_id = ?", c["player_id"]) == [{"status": "late", "score": 0}]
    # round 2: b beats a; both end on 18 points and share first place
    clock.t += 1
    start_round(client, room)
    inject(room, b, 2, score=400, bugs=3, locks=6)
    inject(room, a, 2, score=350)
    start2, end2 = round_window(room["code"], 2)
    clock.t = end2 + 31
    r2 = block(client, room)
    assert (r2["state"], r2["round_no"], [r["round_no"] for r in r2["round_results"]]) == ("results", 2, [1, 2])
    by = {e["nickname"]: e for e in r2["standings"]}
    assert (by[a["nickname"]]["points"], by[b["nickname"]]["points"]) == (18, 18)
    assert by[a["nickname"]]["place"] == by[b["nickname"]]["place"] == 1
    assert by[a["nickname"]]["movement"] == 0 and by[b["nickname"]]["movement"] == 1
    assert r2["awards"] is None                                                # only when done
    assert sview(client, room, b)["you"]["awards"] == []                       # student awards only once done
    tpost(client, room, "/done")
    done = block(client, room)
    assert done["state"] == "done" and set(done["awards"]) == {"bug_hunter", "clean_run", "most_improved"}
    who = lambda won: [p["player_id"] for p in won["players"]]
    assert (done["awards"]["bug_hunter"]["value"], who(done["awards"]["bug_hunter"])) == (3, [b["player_id"]])
    assert (done["awards"]["clean_run"]["value"], who(done["awards"]["clean_run"])) == (6, [b["player_id"]])
    assert (done["awards"]["most_improved"]["value"], who(done["awards"]["most_improved"])) == (1.0, [b["player_id"]])
    assert set(sview(client, room, b)["you"]["awards"]) == {"bug_hunter", "clean_run", "most_improved"}
    assert sview(client, room, a)["you"]["awards"] == []
    assert sview(client, room, c)["you"]["awards"] == []
    # nothing of the flags reaches students, in any state
    for person in (a, b, c):
        text = json.dumps(sview(client, room, person))
        assert '"left"' not in text and '"fast"' not in text and '"voided"' not in text and "flags" not in text


def test_joined_late_marker(client, clock):
    room, (a, b, c) = setup(client, n=3)
    start, end = round_window(room["code"])
    inject(room, a, score=300, created_at=start + 1)
    inject(room, b, score=200, created_at=start + tournament.LATE_JOIN_S + 1)
    inject(room, c, score=100, created_at=start + tournament.LATE_JOIN_S)      # exactly 15 s is not late
    top = {t["nickname"]: t["joined_late"] for t in block(client, room)["round_results"][0]["top"]}
    assert top == {a["nickname"]: False, b["nickname"]: True, c["nickname"]: False}
    # a first attempt that was replaced (it had no puzzles) keeps the time of the first press
    room2, (d,) = setup(client, n=1)
    s2, _ = round_window(room2["code"])
    clock.t = s2 + 10
    play(client, room2, d)
    clock.t = s2 + 40
    again = play(client, room2, d)
    assert again["attempt_no"] == 1 and db("SELECT created_at FROM tournament_runs")[-1]["created_at"] is not None
    finish(client, again)
    assert block(client, room2)["round_results"][0]["top"][0]["joined_late"] is False


def test_top_mistakes_are_filtered_to_the_current_or_last_round(client, clock):
    room, (a,) = setup(client, n=1, start=False)
    # a wrong answer in ordinary room play before the round does not count towards the round
    pid = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy"}).json()["id"]
    wrong = {**answer_body(bank.get_puzzle(real_id(pid)), False), "room": room["code"], "player_token": a["player_token"]}
    assert client.post(f"/api/puzzle/{pid}/answer", json=wrong).status_code == 200
    assert sum(m["count"] for m in summary(client, room)["top_mistakes"]) == 1
    assert block(client, room)["top_mistakes"] == []                           # lobby: no round yet
    clock.t += 60
    start_round(client, room)
    start, end = round_window(room["code"])
    attempt(client, room, a, steps=60, wrong=(0,))
    in_round = sum(m["count"] for m in block(client, room)["top_mistakes"])
    assert in_round >= 1
    assert sum(m["count"] for m in summary(client, room)["top_mistakes"]) == in_round + 1
    clock.t = end + 31
    assert sum(m["count"] for m in block(client, room)["top_mistakes"]) == in_round    # still the last round


def test_flags_and_live_counts_follow_open_attempts(client):
    room, (a,) = setup(client, n=1)
    run = play(client, room, a)
    pid = touch(client, room, a, run)["id"]
    r = client.post(f"/api/puzzle/{pid}/answer", json={**answer_body(bank.get_puzzle(real_id(pid)), True),
                                                       **fields(room, a, run), "left": 4})
    assert r.status_code == 200
    f = block(client, room)["flags"][a["player_id"]]["1"]
    assert f["left"] == 4 and f["fast"] == 1 and f["voided"] is False          # open attempt: live counts
    assert db("SELECT status, left_count, fast_count FROM tournament_runs WHERE room = ?", room["code"])[0] \
        == {"status": "open", "left_count": 4, "fast_count": 1}


# --------------------------------------------------------------------------- device re-attach


def test_same_device_gets_the_same_player_with_a_fresh_token(client):
    room = make_room(client)
    device = secrets.token_hex(16)
    first = join(client, room, device)
    second = join(client, room, device)
    assert second["player_id"] == first["player_id"] and second["nickname"] == first["nickname"]
    assert second["player_token"] != first["player_token"] and second["rejoined"] is True and "rejoined" not in first
    assert summary(client, room)["totals"]["players"] == 1
    progress = lambda tok: client.post(f"/api/rooms/{room['code']}/progress", json={
        "player_token": tok, "score": 0, "status": "playing", "bugs_fixed": 0}).status_code
    assert progress(first["player_token"]) == 403                              # the old token stops working
    assert progress(second["player_token"]) == 204
    stored = db("SELECT device_hash FROM players WHERE id = ?", first["player_id"])[0]["device_hash"]
    assert stored == player_identity.device_hash(device) and device not in json.dumps(db("SELECT * FROM players"))
    # other devices, no device and a malformed id each make their own player; another room starts fresh too
    assert join(client, room, secrets.token_hex(16))["player_id"] != first["player_id"]
    assert join(client, room)["player_id"] != first["player_id"]
    junk = client.post(f"/api/rooms/{room['code']}/join", json={"device_id": "not-a-device"})
    assert junk.status_code == 200 and junk.json()["player_id"] != first["player_id"]
    assert join(client, make_room(client), device)["player_id"] != first["player_id"]
    assert summary(client, room)["totals"]["players"] == 4


def test_reattach_in_a_free_room_keeps_the_nickname_and_ignores_a_new_one(client):
    room = make_room(client, names="free")
    device = secrets.token_hex(16)
    a = client.post(f"/api/rooms/{room['code']}/join", json={"nickname": "An", "device_id": device}).json()
    b = client.post(f"/api/rooms/{room['code']}/join", json={"nickname": "Other", "device_id": device}).json()
    assert (b["player_id"], b["nickname"]) == (a["player_id"], "An")
    assert client.post(f"/api/rooms/{room['code']}/join", json={"device_id": device}).json()["nickname"] == "An"


def test_a_kicked_player_is_not_reattached_and_a_closed_room_stays_closed(client):
    room = make_room(client)
    device = secrets.token_hex(16)
    first = join(client, room, device)
    kick = client.post(f"/api/rooms/{room['code']}/players/{first['player_id']}/kick",
                       headers={"X-Teacher-Key": room["teacher_key"]})
    assert kick.status_code == 204
    again = join(client, room, device)
    assert again["player_id"] != first["player_id"] and "rejoined" not in again
    assert client.post(f"/api/rooms/{room['code']}/progress", json={
        "player_token": first["player_token"], "score": 0, "status": "playing", "bugs_fixed": 0}).status_code == 403
    client.post(f"/api/rooms/{room['code']}/close", headers={"X-Teacher-Key": room["teacher_key"]})
    r = client.post(f"/api/rooms/{room['code']}/join", json={"device_id": device})
    assert r.status_code == 410


def test_a_full_room_still_takes_a_returning_device(client, monkeypatch):
    monkeypatch.setattr(rooms, "MAX_PLAYERS", 2)
    room = make_room(client)
    device = secrets.token_hex(16)
    first = join(client, room, device)
    join(client, room)
    assert client.post(f"/api/rooms/{room['code']}/join", json={}).status_code == 409
    assert join(client, room, device)["player_id"] == first["player_id"]


def test_reattached_player_keeps_their_tournament_attempts(client):
    room = make_room(client)
    device = secrets.token_hex(16)
    a = join(client, room, device)
    new_tournament(client, room)
    start_round(client, room)
    attempt(client, room, a, steps=40)
    back = join(client, room, device)
    v = sview(client, room, back)
    assert v["you"]["attempts_used"] == 1 and v["you"]["best_score"] is not None
    sview(client, room, a, expect=403)


# --------------------------------------------------------------------------- kick and purge


def test_kick_removes_the_players_tournament_rows(client, clock):
    room, (a, b) = setup(client)
    attempt(client, room, a, steps=40)
    attempt(client, room, b, steps=30)
    assert len(db("SELECT * FROM tournament_runs WHERE room = ?", room["code"])) == 2
    assert client.post(f"/api/rooms/{room['code']}/players/{a['player_id']}/kick",
                       headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 204
    rows = db("SELECT player_id FROM tournament_runs WHERE room = ?", room["code"])
    assert [r["player_id"] for r in rows] == [b["player_id"]]
    top = block(client, room)["round_results"][0]["top"]
    assert [t["player_id"] for t in top] == [b["player_id"]] and top[0]["place"] == 1


def race_codes(room_code):
    return [r["code"] for r in rdb("SELECT code FROM races WHERE room = ?", room_code)]


def tournament_rows(room_code):
    return sum(len(db(f"SELECT * FROM {t} WHERE room = ?", room_code))
               for t in ("tournaments", "tournament_rounds", "tournament_runs"))


def test_deleting_a_room_removes_its_tournament_and_races(client):
    room, (a,) = setup(client, n=1)
    other, (b,) = setup(client, n=1)
    attempt(client, room, a, steps=20)
    attempt(client, other, b, steps=20)
    assert race_codes(room["code"]) and tournament_rows(room["code"]) >= 3
    assert client.delete(f"/api/rooms/{room['code']}", headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 204
    assert race_codes(room["code"]) == [] and tournament_rows(room["code"]) == 0
    assert rdb("SELECT COUNT(*) AS n FROM runs WHERE race IN (SELECT code FROM races WHERE room = ?)", room["code"])[0]["n"] == 0
    assert race_codes(other["code"]) and tournament_rows(other["code"]) >= 3     # the other room is untouched


def test_an_expired_room_is_purged_with_its_tournament_and_races(client, clock):
    room, (a,) = setup(client, n=1)
    attempt(client, room, a, steps=20)
    survivor, _ = setup(client, n=1)
    codes = race_codes(room["code"])
    assert codes
    clock.t += rooms.TTL_S - 100
    join(client, survivor)                                                        # keeps this room alive
    clock.t += 200
    client.post("/api/rooms", json={"level": "easy"})                              # any write purges
    assert tournament_rows(room["code"]) == 0 and race_codes(room["code"]) == []
    assert rdb("SELECT COUNT(*) AS n FROM served WHERE run_id IN (SELECT id FROM runs WHERE race = ?)", codes[0])[0]["n"] == 0
    assert tournament_rows(survivor["code"]) >= 2 and race_codes(survivor["code"])
    assert client.get(f"/api/rooms/{room['code']}").status_code == 404


# --------------------------------------------------------------------------- migration

OLD_ROOMS_SCHEMA = """
CREATE TABLE rooms (
    code TEXT PRIMARY KEY, teacher_hash TEXT NOT NULL, level TEXT NOT NULL, title TEXT NOT NULL,
    created_at REAL NOT NULL, last_activity REAL NOT NULL, open INTEGER NOT NULL DEFAULT 1,
    names TEXT NOT NULL DEFAULT 'random');
CREATE TABLE players (
    id TEXT PRIMARY KEY, room TEXT NOT NULL, nickname TEXT NOT NULL, token_hash TEXT NOT NULL,
    joined_at REAL NOT NULL, last_seen REAL NOT NULL,
    score INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'playing',
    bugs_fixed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX idx_players_room ON players (room);
CREATE TABLE answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL, player_id TEXT NOT NULL,
    puzzle_id TEXT NOT NULL, template_id TEXT NOT NULL, topic TEXT NOT NULL, type TEXT NOT NULL,
    correct INTEGER NOT NULL, mistake_key TEXT, ts REAL NOT NULL, tier INTEGER);
CREATE INDEX idx_answers_room ON answers (room);
"""
NEW_TABLES = {"tournaments", "tournament_rounds", "tournament_runs"}


def test_an_old_rooms_database_migrates_additively_and_idempotently(client, tmp_path, monkeypatch):
    path = tmp_path / "old-rooms.sqlite"
    now = time.time()
    with closing(sqlite3.connect(path)) as con:
        con.executescript(OLD_ROOMS_SCHEMA)
        con.execute("INSERT INTO rooms (code, teacher_hash, level, title, created_at, last_activity, open, names) "
                    "VALUES ('ABCD2', ?, 'easy', 'Old', ?, ?, 1, 'random')", (player_identity.secret_hash("teacher"), now, now))
        con.execute("INSERT INTO players (id, room, nickname, token_hash, joined_at, last_seen) "
                    "VALUES ('pold1', 'ABCD2', 'Mèo Xanh 42', ?, ?, ?)", (player_identity.secret_hash("tok"), now, now))
        con.execute("INSERT INTO answers (room, player_id, puzzle_id, template_id, topic, type, correct, mistake_key, ts, tier) "
                    "VALUES ('ABCD2', 'pold1', 'x', 't', 'loops', 'fill_blank', 0, 'k', ?, 1)", (now,))
        con.commit()

    def tables():
        with closing(sqlite3.connect(path)) as con:
            return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def player_columns():
        with closing(sqlite3.connect(path)) as con:
            return [r[1] for r in con.execute("PRAGMA table_info(players)")]

    before_cols = player_columns()
    assert "device_hash" not in before_cols and not NEW_TABLES & tables()
    monkeypatch.setattr(rooms, "DB_PATH", path)
    monkeypatch.setattr(rooms, "_ready", set())
    rooms._connect().close()
    assert NEW_TABLES <= tables()
    assert player_columns()[:len(before_cols)] == before_cols and player_columns()[len(before_cols):] == ["device_hash", "team"]
    with closing(sqlite3.connect(path)) as con:
        assert "idx_players_device" in {r[1] for r in con.execute("PRAGMA index_list(players)")}
        assert con.execute("SELECT nickname, device_hash FROM players").fetchall() == [("Mèo Xanh 42", None)]
        assert con.execute("SELECT COUNT(*) FROM answers").fetchone()[0] == 1
    # a second startup (new process) and a repeat in this process change nothing
    cols = player_columns()
    monkeypatch.setattr(rooms, "_ready", set())
    rooms._connect().close()
    rooms._connect().close()
    assert player_columns() == cols and NEW_TABLES <= tables()
    # old rows read fine and the new features work on the migrated file
    old = {"code": "ABCD2", "teacher_key": "teacher"}
    s = summary(client, old)
    assert s["totals"] == {"players": 1, "answers": 1, "correct": 0} and "tournament" not in s
    device = secrets.token_hex(16)
    me = join(client, old, device)
    back = join(client, old, device)
    assert back["player_id"] == me["player_id"]
    assert new_tournament(client, old)["state"] == "lobby"
    assert start_round(client, old)["round_no"] == 1
    assert play(client, old, back)["attempt_no"] == 1


def test_a_lost_alter_race_on_the_players_column_is_not_an_error(tmp_path, monkeypatch):
    path = tmp_path / "raced.sqlite"
    monkeypatch.setattr(rooms, "DB_PATH", path)
    monkeypatch.setattr(rooms, "_ready", set())
    real = sqlite3.connect

    class Spy:
        def __init__(self, con):
            self.con = con

        def execute(self, sql, *args):
            if sql.startswith("PRAGMA table_info(players)"):
                return self.con.execute("SELECT 1 AS cid, 'x' AS name WHERE 0")   # misses the existing column
            return self.con.execute(sql, *args)

        def __enter__(self):
            return self.con.__enter__()

        def __exit__(self, *exc):
            return self.con.__exit__(*exc)

        def __setattr__(self, name, value):
            if name == "con":
                object.__setattr__(self, name, value)
            else:
                setattr(self.con, name, value)

        def __getattr__(self, name):
            return getattr(self.con, name)

    rooms._connect().close()                                                  # creates everything
    monkeypatch.setattr(rooms, "_ready", set())
    monkeypatch.setattr(rooms.sqlite3, "connect", lambda *a, **k: Spy(real(*a, **k)))
    rooms._connect().close()                                                  # ALTER hits "duplicate column": ignored
