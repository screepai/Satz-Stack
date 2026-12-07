"""Classroom tournament 1v1 final and the exhibition against Misaki: docs/tournament.md section 16.4."""
import pytest

from app import pvp, tournament

from .test_tournament import (_isolated, clock, inject, join, make_room, sview, start_round,  # noqa: F401 - fixtures
                              summary, tpost)


@pytest.fixture(autouse=True)
def _fresh_pvp():
    pvp.reset()
    yield
    pvp.reset()


def st(*rows):
    return [{"player_id": p, "points": pts, "place": place} for p, pts, place in rows]


# --------------------------------------------------------------------------- who plays, what it decides (pure)


def test_the_pool_is_the_top_two_and_ties_at_the_boundary_need_a_pick():
    assert tournament.final_pool(st(("a", 20, 1), ("b", 18, 2), ("c", 10, 3))) == {
        "pool": ["a", "b"], "must": ["a"], "need_pick": False, "possible": True}
    two_first = tournament.final_pool(st(("a", 20, 1), ("b", 20, 1), ("c", 10, 3)))
    assert two_first["pool"] == ["a", "b"] and not two_first["need_pick"]
    tied_second = tournament.final_pool(st(("a", 20, 1), ("b", 18, 2), ("c", 18, 2)))
    assert tied_second == {"pool": ["a", "b", "c"], "must": ["a"], "need_pick": True, "possible": True}
    three_first = tournament.final_pool(st(("a", 9, 1), ("b", 9, 1), ("c", 9, 1)))
    assert three_first["must"] == [] and three_first["need_pick"]
    assert not tournament.final_pool(st(("a", 9, 1)))["possible"]


def test_the_final_decides_first_and_second_only():
    rows = st(("a", 20, 1), ("b", 18, 2), ("c", 18, 2), ("d", 5, 4))
    got = tournament.apply_final(rows, "c", "a")
    assert [(s["player_id"], s["place"]) for s in got] == [("c", 1), ("a", 2), ("b", 3), ("d", 4)]
    assert tournament.apply_final(rows, None, None) is rows


# --------------------------------------------------------------------------- through the API


def finished_room(client, clock, scores, rounds=1):
    """A tournament whose last round is over, with one verified attempt per player and the given scores."""
    room = make_room(client)
    players = [join(client, room) for _ in scores]
    tpost(client, room, "", {"rounds": rounds, "round_s": 180})
    for r in range(1, rounds + 1):
        start_round(client, room)
        for who, score in zip(players, scores):
            inject(room, who, round_no=r, score=score)
        tpost(client, room, "/end-round")
        clock.t += tournament.CLOSE_S + 1
        assert summary(client, room)["tournament"]["state"] == "results"
    return room, players


def final(client, room):
    return summary(client, room)["tournament"]["final"]


def match_of(f):
    return pvp._matches[next(m.id for m in pvp._matches.values() if m.watch_token == f["match"]["watch"])]


def test_no_final_before_the_last_round(client, clock):
    room, _ = finished_room(client, clock, [100, 80], rounds=1)
    other = make_room(client)
    join(client, other)
    tpost(client, other, "", {"rounds": 2, "round_s": 180})
    assert summary(client, other)["tournament"]["final"] is None
    tpost(client, other, "/final", {"action": "start"}, expect=409)
    assert final(client, room)["possible"]


def test_the_final_hands_tickets_to_the_two_and_its_winner_takes_first(client, clock):
    room, (a, b, c) = finished_room(client, clock, [100, 80, 50])
    f = final(client, room)
    assert [p["player_id"] for p in f["pool"]] == [a["player_id"], b["player_id"]] and not f["need_pick"]
    f = tpost(client, room, "/final", {"action": "start"})["final"]
    assert f["match"]["state"] == "live" and f["match"]["watch"]
    va, vc = sview(client, room, a)["final"], sview(client, room, c)["final"]
    assert va["you"]["kind"] == "final" and va["you"]["opponent"] == b["nickname"] and va["you"]["ticket"]
    assert vc["you"] is None and vc["players"] == [a["nickname"], b["nickname"]]
    tpost(client, room, "/final", {"action": "start"}, expect=409)          # one at a time
    m = match_of(f)
    assert m.kind == "final" and [p.nickname for p in m.sides] == [a["nickname"], b["nickname"]]
    m.start()
    m.finish(1, "nofit")                                                    # b wins
    t = summary(client, room)["tournament"]
    assert t["final"]["match"]["state"] == "over" and t["final"]["match"]["winner"] == b["player_id"]
    assert [(s["player_id"], s["place"]) for s in t["standings"]] == [
        (b["player_id"], 1), (a["player_id"], 2), (c["player_id"], 3)]
    assert sview(client, room, b)["you"]["overall_rank"] == 1
    assert sview(client, room, a)["final"]["winner"] == b["nickname"]
    tpost(client, room, "/final", {"action": "start"}, expect=409)          # decided


def test_the_exhibition_against_misaki_does_not_change_the_podium(client, clock):
    room, (a, b) = finished_room(client, clock, [100, 80])
    tpost(client, room, "/final", {"action": "show"}, expect=409)          # needs a winner first
    f = tpost(client, room, "/final", {"action": "start"})["final"]
    m = match_of(f)
    m.start()
    m.finish(0, "nofit")
    f = tpost(client, room, "/final", {"action": "show"})["final"]
    assert f["show"]["state"] == "live" and f["show"]["player"]["player_id"] == a["player_id"]
    assert sview(client, room, a)["final"]["you"] == {"kind": "show", "ticket": sview(client, room, a)["final"]["you"]["ticket"],
                                                       "level": "easy", "opponent": "Misaki"}
    show = pvp._matches[next(x.id for x in pvp._matches.values() if x.watch_token == f["show"]["watch"])]
    assert show.sides[1].bot and show.sides[1].misaki
    show.start()
    show.finish(1, "nofit")                                                 # Misaki wins the show
    t = summary(client, room)["tournament"]
    assert t["final"]["show"]["winner"] == "misaki"
    assert t["standings"][0]["player_id"] == a["player_id"] and t["standings"][0]["place"] == 1


def test_a_tie_at_the_boundary_is_picked_by_the_teacher(client, clock):
    room, (a, b, c) = finished_room(client, clock, [100, 80, 80])
    f = final(client, room)
    assert f["need_pick"] and f["must"] == [a["player_id"]]
    err = tpost(client, room, "/final", {"action": "start"}, expect=409)
    assert "chọn hai người" in err["detail"]
    tpost(client, room, "/final", {"action": "start", "player_ids": [b["player_id"], c["player_id"]]}, expect=422)
    tpost(client, room, "/final", {"action": "start", "player_ids": [a["player_id"]]}, expect=422)
    f = tpost(client, room, "/final", {"action": "start", "player_ids": [a["player_id"], c["player_id"]]})["final"]
    assert [p["player_id"] for p in f["match"]["players"]] == [a["player_id"], c["player_id"]]


def test_a_cancelled_or_lost_final_can_start_again(client, clock):
    room, (a, b) = finished_room(client, clock, [100, 80])
    tpost(client, room, "/final", {"action": "cancel"}, expect=409)        # nothing waiting
    tpost(client, room, "/final", {"action": "start"})
    f = tpost(client, room, "/final", {"action": "cancel"})["final"]
    assert f["match"]["state"] == "cancelled" and f["match"]["watch"] is None
    assert sview(client, room, a)["final"]["you"] is None
    tpost(client, room, "/final", {"action": "start"})
    m = match_of(final(client, room))
    m.start()
    tpost(client, room, "/final", {"action": "cancel"}, expect=409)        # already playing
    pvp.reset()                                                            # a server restart loses the match
    assert final(client, room)["match"]["state"] == "cancelled"
    tpost(client, room, "/final", {"action": "start"})
    tpost(client, room, "/final", {"action": "nope"}, expect=422)


def test_a_draw_or_a_lobby_timeout_leaves_no_winner(client, clock):
    room, _ = finished_room(client, clock, [100, 80])
    m = match_of(tpost(client, room, "/final", {"action": "start"})["final"])
    m.start()
    m.finish(None, "both_disconnected")
    f = final(client, room)
    assert f["match"]["state"] == "over" and f["match"]["winner"] is None
    assert summary(client, room)["tournament"]["standings"][0]["place"] == 1
    m = match_of(tpost(client, room, "/final", {"action": "start"})["final"])
    m.cancel("lobby_timeout", "x")
    assert final(client, room)["match"]["state"] == "cancelled"


def test_the_final_works_after_the_podium_too_and_is_not_rated(client, clock, monkeypatch):
    room, _ = finished_room(client, clock, [100, 80])
    tpost(client, room, "/done")
    rated = []
    monkeypatch.setattr(pvp.ranked, "pvp_apply_result", lambda *a: rated.append(a))
    m = match_of(tpost(client, room, "/final", {"action": "start"})["final"])
    m.start()
    m.finish(0, "nofit")
    assert rated == [] and final(client, room)["match"]["state"] == "over"


def test_the_spectator_socket_sees_both_boards(client, clock):
    room, (a, b) = finished_room(client, clock, [100, 80])
    f = tpost(client, room, "/final", {"action": "start"})["final"]
    with client.websocket_connect(f"/api/pvp/watch?token={f['match']['watch']}") as ws:
        msg = ws.receive_json()
        assert msg["t"] == "watch" and msg["phase"] == "lobby"
        assert [s["nickname"] for s in msg["sides"]] == [a["nickname"], b["nickname"]]
        assert all(s["grid"] is None and not s["connected"] for s in msg["sides"])
    with client.websocket_connect("/api/pvp/watch?token=nope") as ws:
        assert ws.receive_json()["code"] == "bad_token"


def test_watchers_get_throttled_pushes_and_the_result():
    class W:
        dead = False

        def __init__(self):
            self.msgs = []

        def send(self, m):
            self.msgs.append(m)

        def close(self, code=1000):
            pass

    made = pvp.final_create("easy", ["A", "B"])
    m = pvp._matches[made["match_id"]]
    w = W()
    m.watchers.add(w)
    m.push_watchers()
    m.push_watchers()                                                      # within the 0.25 s: dropped
    assert len(w.msgs) == 1
    m.start()
    m.push_watchers(force=True)
    assert w.msgs[-1]["phase"] == "playing" and len(w.msgs[-1]["sides"][0]["grid"]) == 8
    m.finish(0, "nofit")
    assert w.msgs[-1]["phase"] == "over" and w.msgs[-1]["winner"] == 0
    with pytest.raises(pvp.PvpError):
        pvp.final_create("easy", ["A"])


def test_final_guards_kick_void_delete_and_sweep_timeout(client, clock):
    room, (a, b, c) = finished_room(client, clock, [100, 80, 50])
    f = tpost(client, room, "/final", {"action": "start"})["final"]
    m = match_of(f)
    # cannot void a round or kick an active finalist once the final is live
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1}, expect=409)
    assert client.post(f"/api/rooms/{room['code']}/players/{a['player_id']}/kick",
                       headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 409
    # sweeping after FINAL_LOBBY_S cancels the lobby and invokes ended_hook (updating DB)
    pvp._sweep(m.created + pvp.FINAL_LOBBY_S + 1)
    assert final(client, room)["match"]["state"] == "cancelled"
    assert not pvp.match_known(m.id)
    # start again, finish with a winning, verify kick & void remain blocked, and apply_final handles missing finalist
    f2 = tpost(client, room, "/final", {"action": "start"})["final"]
    m2 = match_of(f2)
    m2.start()
    m2.finish(0, "nofit")
    tpost(client, room, "/void", {"player_id": a["player_id"], "round_no": 1}, expect=409)
    assert client.post(f"/api/rooms/{room['code']}/players/{a['player_id']}/kick",
                       headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 409
    # apply_final safely falls back if a finalist is absent from standings
    rows = st(("b", 80, 1), ("c", 50, 2))
    assert tournament.apply_final(rows, "a", "b") is rows
    # deleting a room cancels any live exhibition/final match in pvp
    f3 = tpost(client, room, "/final", {"action": "show"})["final"]
    show_m = pvp._matches[next(x.id for x in pvp._matches.values() if x.watch_token == f3["show"]["watch"])]
    assert client.delete(f"/api/rooms/{room['code']}", headers={"X-Teacher-Key": room["teacher_key"]}).status_code == 204
    assert not pvp.match_known(show_m.id)
