"""Room races (tournament rounds) in ranked.py: docs/tournament.md sections 4, 5, 7, 8. The ranked side only."""
import random
import secrets
import sqlite3
import time
from contextlib import closing

import pytest

from app import bank, player_identity, ranked

from .ranked_bot import ApiSource, Bot, answer_body
from .test_ranked import GEN, device, make_race, put_run, start
from .ranked_bot import real_id


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ranked, "DB_PATH", tmp_path / "ranked.sqlite")
    monkeypatch.setattr(ranked, "_db_path_cache", None)
    ranked.reset_rate_limits()
    yield
    ranked.reset_rate_limits()


@pytest.fixture
def clock(monkeypatch):
    """A controllable ``ranked._now``: ``clock.t`` is the current time."""
    class Clock:
        t = time.time()
    monkeypatch.setattr(ranked, "_now", lambda: Clock.t)
    return Clock


def room_race(room="ROOM1", level="easy", starts=-10, ends=600):
    """A live room race (window relative to now)."""
    now = ranked._now()
    return ranked.create_room_race(room, level, now + starts, now + ends)


def auth(run):
    return {"run_id": run["run_id"], "run_token": run["run_token"]}


def nxt(client, run, topic="loops", tier=1, kind="rescue", expect=200, **extra):
    r = client.post("/api/puzzle/next", json={"topic": topic, "tier": tier, "kind": kind, "level": "easy",
                                             **auth(run), **extra})
    assert r.status_code == expect, r.text
    return r.json()


def answer(client, run, pid, correct=True, expect=200, **extra):
    r = client.post(f"/api/puzzle/{pid}/answer", json={**answer_body(bank.get_puzzle(real_id(pid)), correct), **auth(run), **extra})
    assert r.status_code == expect, r.text
    return r


def rows(sql, *args):
    with closing(ranked._connect()) as con:
        return [dict(r) for r in con.execute(sql, args)]


# --------------------------------------------------------------------------- creating


def test_create_room_race_and_run(client):
    race = room_race("ROOMX", level="standard")
    assert set(race) == {"race_code", "seed"} and isinstance(race["seed"], int)
    row = rows("SELECT * FROM races WHERE code = ?", race["race_code"])[0]
    assert (row["room"], row["level"], row["seed"]) == ("ROOMX", "standard", race["seed"])
    assert row["ends_at"] - row["starts_at"] == 610 and row["expires_at"] - row["created_at"] == ranked.ROOM_RACE_TTL_S
    with pytest.raises(ValueError):
        ranked.create_room_race("ROOMX", "nope", 1, 2)

    run = ranked.create_room_run(race["race_code"], "player-1", "Mèo Xanh 42")
    assert set(run) == {"run_id", "run_token", "seed", "level"}
    assert (run["seed"], run["level"]) == (race["seed"], "standard")
    r = rows("SELECT * FROM runs WHERE id = ?", run["run_id"])[0]
    assert r["device_hash"] == player_identity.secret_hash("player-1") and r["nickname"] == "Mèo Xanh 42"
    assert (r["kind"], r["race"], r["status"], r["left_count"]) == ("race", race["race_code"], "open", None)
    assert r["token_hash"] == player_identity.secret_hash(run["run_token"])
    for bad in ("ZZZZZ", make_race(client)["code"]):       # unknown code, public race
        with pytest.raises(ranked.RankedError) as e:
            ranked.create_room_run(bad, "p", "n")
        assert e.value.status == 404


def test_room_race_is_hidden_and_refused_by_the_public_api(client):
    code = room_race()["race_code"]
    assert client.get(f"/api/races/{code}").status_code == 404
    assert client.get(f"/api/races/{code.lower()}/updates").status_code == 404
    assert client.get("/api/races/ZZZZZ").status_code == 404
    r = client.post("/api/runs", json={"kind": "race", "nickname": GEN, "device_id": device(), "race": code})
    assert r.status_code == 404
    assert rows("SELECT COUNT(*) AS n FROM runs")[0]["n"] == 0


def test_room_race_ignores_the_public_limits_and_the_first_run_rule(client):
    code = room_race()["race_code"]
    runs = [ranked.create_room_run(code, f"player-{i}", "N") for i in range(ranked.MAX_RACE_RUNS + 5)]
    assert len({r["run_id"] for r in runs}) == ranked.MAX_RACE_RUNS + 5
    again = [ranked.create_room_run(code, "player-0", "N") for _ in range(ranked.MAX_PRACTICE_RUNS + 3)]
    assert len(again) == ranked.MAX_PRACTICE_RUNS + 3
    # each of the same player's runs is its own full attempt: none is "practice", all verify
    for run in again[:2]:
        res = client.post(f"/api/runs/{run['run_id']}/finish", json={"run_token": run["run_token"],
                                                                      "moves": [{"t": "end", "reason": "quit"}]})
        assert res.status_code == 200 and res.json()["status"] == "verified" and res.json()["practice"] is False
        assert "race" not in res.json()
    # room runs never touched the /api/runs limiter: a normal client still gets its 30
    dev = device()
    for _ in range(ranked.RUN_RATE_LIMIT):
        start(client, dev=dev)
    start(client, dev=dev, expect=429)


# --------------------------------------------------------------------------- puzzle draw


REQUESTS = [("loops", 1), ("loops", 1), ("variables", 2), ("conditions", 1), ("loops", 1)]


def draw(client, run):
    return [real_id(nxt(client, run, topic, tier)["id"]) for topic, tier in REQUESTS]


def test_players_in_a_room_race_get_different_puzzles_and_a_retry_the_same(client):
    code = room_race()["race_code"]
    a1, a2, b = (ranked.create_room_run(code, p, "N") for p in ("alice", "alice", "bob"))
    ids_a1, ids_a2, ids_b = draw(client, a1), draw(client, a2), draw(client, b)
    assert ids_a1 == ids_a2
    assert ids_a1 != ids_b and ids_a1[0] != ids_b[0]
    assert len(set(ids_b)) == len(ids_b)


def test_ordinary_race_and_ranked_draw_keep_their_original_key(client):
    race = make_race(client)
    for run in (start(client, kind="race", level=None, race=race["code"]), start(client)):
        got = real_id(nxt(client, run, "loops", 1)["id"])
        rng = random.Random(f"{run['seed']}:rescue:loops:1:None:0")
        want = bank.select_puzzle(kind="rescue", topic="loops", tier=1, level=run["level"], template_id=None,
                                  exclude_ids=[], exclude_templates=[], rng=rng, exclude_types=("listen",))
        assert got == want["id"]
    # and the room key is what the spec says
    code = room_race()["race_code"]
    run = ranked.create_room_run(code, "carol", "N")
    got = real_id(nxt(client, run, "loops", 1)["id"])
    key = player_identity.secret_hash("carol")
    want = bank.select_puzzle(kind="rescue", topic="loops", tier=1, level="easy", template_id=None, exclude_ids=[],
                              exclude_templates=[], rng=random.Random(f"{run['seed']}:{key}:rescue:loops:1:None:0"),
                              exclude_types=("listen",))
    assert got == want["id"]


def test_a_room_run_is_replayed_and_scored_like_a_race_run(client, monkeypatch):
    # A fixed seed: with a random one about 1 game in 15 ends before the bot clears a lock (flaky ``locks >= 1``).
    monkeypatch.setattr(ranked.secrets, "randbits", lambda _bits: 12345)
    run = ranked.create_room_run(room_race()["race_code"], "dora", "Dora")
    bot = Bot(run["seed"], run["level"], ApiSource(client, run), wrong=(1,))
    moves = bot.play(60)
    res = client.post(f"/api/runs/{run['run_id']}/finish", json={"run_token": run["run_token"], "moves": moves,
                                                                  "client_score": 5, "left": 2})
    assert res.status_code == 200, res.text
    out, s = res.json(), bot.g.summary()
    assert out["status"] == "verified"
    assert (out["score"], out["locks"], out["mistakes"], out["bugs_fixed"]) \
        == (s["score"], s["locks"], s["mistakes"], s["bugs_fixed"])
    assert s["score"] > 0 and s["locks"] >= 1
    result = ranked.room_run_result(run["run_id"])
    assert (result["verdict"], result["reason"], result["score"], result["locks"], result["mistakes"],
            result["bugs_fixed"], result["left"]) == ("verified", None, s["score"], s["locks"], s["mistakes"],
                                                       s["bugs_fixed"], 2)
    assert result["finished_at"] > 0 and result["fast"] >= 1
    assert client.post(f"/api/runs/{run['run_id']}/finish",
                       json={"run_token": run["run_token"], "moves": moves}).status_code == 409
    # never on a leaderboard
    assert client.get("/api/leaderboard", params={"level": "easy", "period": "all"}).json()["entries"] == []


def test_room_run_result_shapes(client):
    run = ranked.create_room_run(room_race()["race_code"], "erin", "E")
    keys = {"verdict", "reason", "score", "locks", "mistakes", "bugs_fixed", "left", "fast", "finished_at"}
    open_ = ranked.room_run_result(run["run_id"])
    assert set(open_) == keys and open_["verdict"] == "open"
    assert all(open_[k] is None for k in ("reason", "score", "locks", "mistakes", "bugs_fixed", "finished_at"))
    assert (open_["left"], open_["fast"]) == (0, 0)
    assert ranked.room_run_result("0" * 16) is None and ranked.room_run_result("junk") is None
    assert ranked.room_run_result(start(client)["run_id"]) is None        # not a room run
    bad = client.post(f"/api/runs/{run['run_id']}/finish", json={"run_token": run["run_token"], "moves": []}).json()
    assert bad == {"status": "rejected", "reason": "incomplete"}
    res = ranked.room_run_result(run["run_id"])
    assert (res["verdict"], res["reason"], res["score"]) == ("rejected", "incomplete", 0)


# --------------------------------------------------------------------------- deadline


def test_serve_and_answer_are_refused_after_the_grace_and_nothing_is_recorded(client, clock):
    race = room_race(starts=-10, ends=100)
    end = clock.t + 100
    run = ranked.create_room_run(race["race_code"], "fay", "F")
    first = nxt(client, run)["id"]
    clock.t = end + ranked.ROOM_GRACE_S - 0.5
    second = nxt(client, run)["id"]                  # still inside the grace
    answer(client, run, first)
    clock.t = end + ranked.ROOM_GRACE_S + 0.5
    r = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                              **auth(run)}, headers={"X-Lang": "en"})
    assert r.status_code == 410 and r.json() == {"detail": "This round is over.", "code": "round_over"}
    answer(client, run, second, expect=410)
    served = rows("SELECT puzzle_id, correct, answered_at FROM served ORDER BY seq")
    assert [s["puzzle_id"] for s in served] == [real_id(first), real_id(second)]
    assert served[0]["correct"] == 1 and served[1]["correct"] is None and served[1]["answered_at"] is None
    # hints are not part of the deadline; finishing still works until the finish window closes
    assert client.get(f"/api/puzzle/{first}/hint", params={"level": 1, **auth(run)}).status_code == 200


def test_finish_after_the_finish_window_is_late_and_scores_zero(client, clock):
    race = room_race(starts=-10, ends=100)
    end = clock.t + 100
    quit_ = [{"t": "end", "reason": "quit"}]
    on_time, late = (ranked.create_room_run(race["race_code"], p, "N") for p in ("g1", "g2"))
    clock.t = end + ranked.ROOM_FINISH_S - 1
    ok = client.post(f"/api/runs/{on_time['run_id']}/finish", json={"run_token": on_time["run_token"], "moves": quit_})
    assert ok.json()["status"] == "verified"
    clock.t = end + ranked.ROOM_FINISH_S + 1
    res = client.post(f"/api/runs/{late['run_id']}/finish", json={"run_token": late["run_token"], "moves": quit_,
                                                                   "left": 3})
    assert res.status_code == 200 and res.json() == {"status": "rejected", "reason": "late"}
    row = ranked.room_run_result(late["run_id"])
    assert (row["verdict"], row["reason"], row["score"], row["left"]) == ("rejected", "late", 0, 3)


def test_set_room_race_window_moves_the_deadline(client, clock):
    race = room_race(starts=-10, ends=1000)
    run = ranked.create_room_run(race["race_code"], "hal", "H")
    nxt(client, run)
    ranked.set_room_race_window(race["race_code"], clock.t - 10, clock.t - ranked.ROOM_GRACE_S - 1)   # round ended early
    r = client.post("/api/puzzle/next", json={"topic": "loops", "tier": 1, "kind": "rescue", "level": "easy",
                                              **auth(run)})
    assert r.status_code == 410 and r.json()["code"] == "round_over"
    ranked.set_room_race_window(race["race_code"], clock.t - 10, clock.t + 50)
    nxt(client, run)
    # a public race cannot be turned into a room race window
    pub = make_race(client)["code"]
    ranked.set_room_race_window(pub, 1, 2)
    assert rows("SELECT starts_at FROM races WHERE code = ?", pub)[0]["starts_at"] is None


# --------------------------------------------------------------------------- timestamps and fair play


def test_served_and_answered_are_stamped_for_every_kind_of_run(client, clock):
    run = start(client)
    clock.t += 1
    pid = nxt(client, run)["id"]
    clock.t += 4
    answer(client, run, pid)
    clock.t += 9
    answer(client, run, pid, correct=False)             # a second answer changes nothing
    row = rows("SELECT * FROM served")[0]
    assert row["served_at"] and row["answered_at"] - row["served_at"] == pytest.approx(4)
    assert rows("SELECT left_count FROM runs")[0]["left_count"] is None


def test_fast_count_and_left_maximum(client, clock):
    run = ranked.create_room_run(room_race()["race_code"], "ivy", "I")
    p1, p2, p3, p4 = (nxt(client, run, t, tier)["id"] for t, tier in (("loops", 1), ("variables", 1),
                                                                      ("loops", 2), ("conditions", 1)))
    clock.t += ranked.FAST_ANSWER_S - 0.5
    answer(client, run, p1, True, left=2)               # fast and correct
    answer(client, run, p2, False)                      # fast but wrong
    clock.t += 2
    answer(client, run, p3, True, left=1)               # slow and correct; a lower left does not lower the maximum
    res = ranked.room_run_result(run["run_id"])
    assert (res["fast"], res["left"]) == (1, 2)
    answer(client, run, p4, True, left=7)               # 3 s after its serve: slow
    assert ranked.room_run_result(run["run_id"])["left"] == 7
    assert ranked.room_run_result(run["run_id"])["fast"] == 1
    client.post(f"/api/runs/{run['run_id']}/finish", json={"run_token": run["run_token"], "moves": [], "left": 4})
    assert ranked.room_run_result(run["run_id"])["left"] == 7
    # null and garbage left are ignored; old rows (NULL timestamps) count as not fast
    other = ranked.create_room_run(room_race()["race_code"], "jon", "J")
    p = nxt(client, other)["id"]
    answer(client, other, p, True, left=None)
    with closing(ranked._connect()) as con:
        con.execute("UPDATE served SET served_at = NULL, answered_at = NULL WHERE run_id = ?", (other["run_id"],))
        con.commit()
    assert ranked.room_run_result(other["run_id"])["fast"] == 0 and ranked.room_run_result(other["run_id"])["left"] == 0
    r = client.post(f"/api/puzzle/{p}/answer", json={**answer_body(bank.get_puzzle(real_id(p)), True), **auth(other), "left": -1})
    assert r.status_code == 422


# --------------------------------------------------------------------------- live-round block


def live_setup(client, clock, starts=-10, ends=100):
    race = room_race(starts=starts, ends=ends)
    run = ranked.create_room_run(race["race_code"], "kim", "K")
    pid = real_id(nxt(client, run)["id"])   # the bank id, as someone who looked it up would hold it (section 16.1)
    return race, run, pid, clock.t + ends


def reveal(client, pid, headers=None, **extra):
    return client.post(f"/api/puzzle/{pid}/answer", json={**answer_body(bank.get_puzzle(real_id(pid)), True), "reveal": True,
                                                          **extra}, headers=headers or {})


def other_puzzle(client, avoid):
    for tier in (1, 2, 3):
        for topic in ("loops", "variables", "conditions", "functions"):
            pid = client.post("/api/puzzle/next", json={"topic": topic, "tier": tier, "kind": "rescue",
                                                        "level": "easy"}).json()["id"]
            if pid not in avoid:
                return pid
    raise AssertionError("no other puzzle")


def test_reveal_and_open_hint_are_blocked_while_the_round_is_live(client, clock):
    race, run, pid, end = live_setup(client, clock)
    assert reveal(client, pid).status_code == 409
    en = reveal(client, pid, headers={"X-Lang": "en"})
    assert en.status_code == 409 and en.json() == {"detail": "This puzzle is in a live tournament round."}
    vi = client.get(f"/api/puzzle/{pid}/hint", params={"level": 1})
    assert vi.status_code == 409 and vi.json()["detail"] != en.json()["detail"]
    assert client.get(f"/api/puzzle/{pid}/hint", params={"level": 1}, headers={"X-Lang": "en"}).json()["detail"] \
        == "This puzzle is in a live tournament round."
    # the player's own run is unaffected: hint, checked answer, and a forged/other run does not unlock it
    assert client.get(f"/api/puzzle/{pid}/hint", params={"level": 2, **auth(run)}).status_code == 200
    assert client.get(f"/api/puzzle/{pid}/hint", params={"level": 1, "run_id": "0" * 16, "run_token": "x"}).status_code == 409
    stranger = start(client)
    assert client.get(f"/api/puzzle/{pid}/hint", params={"level": 1, **auth(stranger)}).status_code == 409
    answer(client, run, pid)
    # a normal (non-reveal) open answer is not part of the block
    assert client.post(f"/api/puzzle/{pid}/answer", json=answer_body(bank.get_puzzle(real_id(pid)), True)).status_code == 200
    # ... but only ids in a live room race are blocked
    free = other_puzzle(client, {pid})
    assert reveal(client, free).status_code == 200
    assert client.get(f"/api/puzzle/{free}/hint", params={"level": 1}).status_code == 200
    # still blocked during the finish window, open again right after it
    clock.t = end + ranked.ROOM_FINISH_S - 1
    assert reveal(client, pid).status_code == 409
    clock.t = end + ranked.ROOM_FINISH_S + 1
    assert reveal(client, pid).status_code == 200
    assert client.get(f"/api/puzzle/{pid}/hint", params={"level": 1}).status_code == 200


def test_reveal_is_open_before_the_round_starts_and_for_ordinary_runs(client, clock):
    race, run, pid, end = live_setup(client, clock, starts=60, ends=200)
    assert reveal(client, pid).status_code == 200
    ranked_run = start(client)
    rid = real_id(nxt(client, ranked_run)["id"])
    assert reveal(client, rid).status_code == 200
    assert client.get(f"/api/puzzle/{rid}/hint", params={"level": 1}).status_code == 200
    ranked.set_room_race_window(race["race_code"], clock.t - 1, clock.t + 60)      # the round starts
    assert reveal(client, pid).status_code == 409
    ranked.set_room_race_window(race["race_code"], clock.t - 100, clock.t - 31)    # ... and ends
    assert reveal(client, pid).status_code == 200


# --------------------------------------------------------------------------- migration

OLD_SCHEMA = """
CREATE TABLE races (
    code TEXT PRIMARY KEY, seed INTEGER NOT NULL, level TEXT NOT NULL, created_by TEXT NOT NULL,
    created_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE runs (
    id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, kind TEXT NOT NULL, race TEXT, level TEXT NOT NULL,
    seed INTEGER NOT NULL, nickname TEXT NOT NULL, device_hash TEXT NOT NULL, created_at REAL NOT NULL,
    finished_at REAL, status TEXT NOT NULL DEFAULT 'open', reason TEXT,
    score INTEGER NOT NULL DEFAULT 0, locks INTEGER NOT NULL DEFAULT 0, mistakes INTEGER NOT NULL DEFAULT 0,
    bugs_fixed INTEGER NOT NULL DEFAULT 0, best_streak INTEGER NOT NULL DEFAULT 0,
    duration_s REAL, client_score INTEGER);
CREATE INDEX idx_runs_board ON runs (kind, level, status, finished_at);
CREATE INDEX idx_runs_race ON runs (race);
CREATE INDEX idx_runs_open ON runs (status, created_at);
CREATE TABLE served (
    run_id TEXT NOT NULL, seq INTEGER NOT NULL, puzzle_id TEXT NOT NULL, kind TEXT NOT NULL,
    req_topic TEXT, req_tier INTEGER, req_template TEXT, topic TEXT NOT NULL, template_id TEXT NOT NULL,
    hint INTEGER NOT NULL DEFAULT 0, correct INTEGER, PRIMARY KEY (run_id, seq));
CREATE INDEX idx_served_puzzle ON served (run_id, puzzle_id);
CREATE TABLE pvp_ratings (
    device_hash TEXT PRIMARY KEY, rating INTEGER NOT NULL, games INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0, losses INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
CREATE TABLE misaki_progress (
    device_hash TEXT NOT NULL, level INTEGER NOT NULL, games INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL, PRIMARY KEY (device_hash, level));
"""
NEW_COLUMNS = {"races": {"room", "starts_at", "ends_at"}, "runs": {"left_count"}, "served": {"served_at", "answered_at"}}


def columns(path, table):
    with closing(sqlite3.connect(path)) as con:
        return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def test_migration_adds_the_columns_once_and_old_rows_still_read(client, tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    now = time.time()
    with closing(sqlite3.connect(path)) as con:
        con.executescript(OLD_SCHEMA)
        con.execute("INSERT INTO races VALUES ('ABCD2', 7, 'easy', 'Old Hand', ?, ?)", (now, now + 3600))
        con.execute("INSERT INTO runs (id, token_hash, kind, race, level, seed, nickname, device_hash, created_at) "
                    "VALUES ('0123456789abcdef', 'h', 'race', 'ABCD2', 'easy', 7, 'Old', 'dev', ?)", (now,))
        con.execute("INSERT INTO served (run_id, seq, puzzle_id, kind, topic, template_id) "
                    "VALUES ('0123456789abcdef', 1, 'p1', 'rescue', 'loops', 't')")
        con.commit()
    before = {t: columns(path, t) for t in NEW_COLUMNS}
    assert not any(c in before[t] for t, cs in NEW_COLUMNS.items() for c in cs)

    monkeypatch.setattr(ranked, "DB_PATH", path)
    monkeypatch.setattr(ranked, "_ready", set())
    ranked._connect().close()
    after = {t: columns(path, t) for t in NEW_COLUMNS}
    for table, new in NEW_COLUMNS.items():
        assert after[table][:len(before[table])] == before[table] and set(after[table]) - set(before[table]) == new
    with closing(sqlite3.connect(path)) as con:
        assert "idx_served_by_puzzle" in {r[1] for r in con.execute("PRAGMA index_list(served)")}
        assert con.execute("SELECT room, starts_at, ends_at FROM races").fetchone() == (None, None, None)
        assert con.execute("SELECT served_at, answered_at FROM served").fetchone() == (None, None)
        assert con.execute("SELECT left_count FROM runs").fetchone() == (None,)

    # old rows read fine through the public paths
    info = client.get("/api/races/ABCD2")
    assert info.status_code == 200 and info.json()["created_by"] == "Old Hand"
    assert ranked.room_run_result("0123456789abcdef") is None
    assert ranked.guard_live_round("p1") is None
    assert client.get("/api/puzzle/p1/hint", params={"level": 1}).status_code in (200, 404)

    # a second startup changes nothing and does not fail
    monkeypatch.setattr(ranked, "_ready", set())
    ranked._connect().close()
    assert {t: columns(path, t) for t in NEW_COLUMNS} == after
    ranked._connect().close()                      # same process again: the guard short-circuits
    assert {t: columns(path, t) for t in NEW_COLUMNS} == after
    # and the new paths work on the migrated database
    code = room_race()["race_code"]
    assert ranked.create_room_run(code, "p", "n")["run_id"]


def test_a_lost_alter_race_is_not_an_error(tmp_path, monkeypatch):
    path = tmp_path / "raced.sqlite"
    monkeypatch.setattr(ranked, "DB_PATH", path)
    monkeypatch.setattr(ranked, "_ready", set())
    ranked._connect().close()
    with closing(sqlite3.connect(path)) as con:           # pretend the column check misses the existing columns
        con.row_factory = sqlite3.Row
        real = con.execute
        class Spy:
            def execute(self, sql, *a):
                return real("SELECT 1 WHERE 0") if sql.startswith("PRAGMA table_info") else real(sql, *a)
        ranked._add_columns(Spy())                          # every ALTER now hits "duplicate column": ignored


# --------------------------------------------------------------------------- purge


def test_purge_room_races_removes_races_runs_and_served_rows(client):
    a, b = room_race("RA")["race_code"], room_race("RB")["race_code"]
    pub = make_race(client)["code"]
    for code, who in ((a, "p1"), (a, "p2"), (b, "p3")):
        nxt(client, ranked.create_room_run(code, who, "N"))
    public_run = start(client, kind="race", level=None, race=pub)
    nxt(client, public_run)
    assert ranked.purge_room_races([a, pub, "NOPE0", None]) == 1       # a public race is never purged here
    assert ranked.purge_room_races([]) == 0
    left = {r["code"] for r in rows("SELECT code FROM races")}
    assert left == {b, pub}
    assert {r["race"] for r in rows("SELECT race FROM runs")} == {b, pub}
    assert rows("SELECT COUNT(*) AS n FROM served")[0]["n"] == 2
    assert ranked.purge_room_races([b]) == 1
    assert rows("SELECT COUNT(*) AS n FROM races")[0]["n"] == 1 and rows("SELECT COUNT(*) AS n FROM runs")[0]["n"] == 1


def test_room_races_expire_after_24_hours_not_7_days(client, clock):
    code = room_race()["race_code"]
    run = ranked.create_room_run(code, "p", "N")
    nxt(client, run)
    pub = make_race(client)["code"]
    start(client, kind="race", level=None, race=pub)
    clock.t += ranked.ROOM_RACE_TTL_S - 60
    start(client)                                                   # any write purges
    assert rows("SELECT COUNT(*) AS n FROM races WHERE room IS NOT NULL")[0]["n"] == 1
    clock.t += 120
    put_run()
    start(client)
    assert rows("SELECT COUNT(*) AS n FROM races WHERE room IS NOT NULL")[0]["n"] == 0
    assert rows("SELECT COUNT(*) AS n FROM runs WHERE race = ?", code)[0]["n"] == 0
    assert rows("SELECT COUNT(*) AS n FROM served WHERE run_id = ?", run["run_id"])[0]["n"] == 0
    assert rows("SELECT COUNT(*) AS n FROM races WHERE code = ?", pub)[0]["n"] == 1      # public race lives 7 days
    with pytest.raises(ranked.RankedError):
        ranked.create_room_run(code, "p", "N")
