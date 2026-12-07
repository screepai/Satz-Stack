"""Classroom tournament team mode: docs/tournament.md section 16.3."""
from collections import Counter

from app import tournament

from .test_tournament import (_isolated, clock, db, join, make_room, play, sview, start_round,  # noqa: F401 - fixtures
                              summary, tpost)


def teams_of(client, room):
    """The teacher's team block, with ``members`` as {player_id: team} for the asserts."""
    t = summary(client, room)["tournament"]["teams"]
    return {**t, "members": {m["player_id"]: m["team"] for m in t["members"]}}


def team_room(client, n, teams=2, pick="random"):
    room = make_room(client)
    players = [join(client, room) for _ in range(n)]
    tpost(client, room, "", {"rounds": 3, "round_s": 300, "teams": teams, "team_pick": pick})
    return room, players


def move(client, room, who, team, expect=200):
    return tpost(client, room, "/team", {"player_id": who["player_id"], "team": team}, expect=expect)


# --------------------------------------------------------------------------- scoring (pure)


def run(player, round_no, team):
    return {"player_id": player, "round_no": round_no, "team": team}


def places(*rows):
    return [{"player_id": p, "points": pts} for p, pts in rows]


def test_a_team_scores_the_average_of_the_members_who_played():
    runs = [run("a", 1, 1), run("b", 1, 1), run("c", 1, 1), run("d", 1, 2), run("e", 1, 2), run("x", 1, 2)]
    rounds = {1: places(("a", 10), ("d", 8), ("b", 6), ("e", 5), ("c", 4))}   # x played, nothing verified: 0
    got = {s["team"]: s for s in tournament.team_standings(runs, rounds, 1, 2)}
    assert got[1]["points"] == round((10 + 6 + 4) / 3, 1) and got[1]["place"] == 1
    assert got[2]["points"] == round((8 + 5 + 0) / 3, 1) and got[2]["place"] == 2
    assert got[1]["rounds"] == {"1": 6.7}


def test_odd_and_unequal_teams_compare_fairly_and_sitting_out_does_not_pull_down():
    # 7 students: 4 and 3. Everyone scores 5 except one member of team 1 who sits round 2 out.
    runs = [run(p, r, 1) for p in "abcd" for r in (1, 2) if not (p == "d" and r == 2)]
    runs += [run(p, r, 2) for p in "efg" for r in (1, 2)]
    rounds = {r: places(*((p, 5) for p in "abcdefg" if not (p == "d" and r == 2))) for r in (1, 2)}
    got = tournament.team_standings(runs, rounds, 2, 2)
    assert [(s["team"], s["points"], s["place"]) for s in got] == [(1, 10.0, 1), (2, 10.0, 1)]   # a shared place


def test_a_moved_player_keeps_earlier_rounds_with_the_old_team_and_unplayed_teams_score_zero():
    runs = [run("a", 1, 1), run("a", 2, 2), run("b", 2, 1)]
    rounds = {1: places(("a", 10)), 2: places(("a", 8), ("b", 6))}
    got = {s["team"]: s for s in tournament.team_standings(runs, rounds, 2, 3)}
    assert got[1]["points"] == 16.0 and got[2]["points"] == 8.0 and got[3]["points"] == 0.0
    assert got[3]["rounds"] == {} and got[3]["place"] == 3
    assert tournament.team_standings(runs, rounds, 1, 3)[0] == {"team": 1, "points": 10.0, "place": 1,
                                                                 "rounds": {"1": 10.0}}


# --------------------------------------------------------------------------- forming teams


def test_random_teams_are_balanced_and_shown_to_teacher_and_students(client):
    room, players = team_room(client, 7, teams=3)
    t = teams_of(client, room)
    assert t["count"] == 3 and t["pick"] == "random"
    sizes = Counter(t["members"][p["player_id"]] for p in players)
    assert sorted(sizes.values()) == [2, 2, 3]
    for p in players:
        assert sview(client, room, p)["you"]["team"] == t["members"][p["player_id"]]
    assert [s["team"] for s in sview(client, room, players[0])["teams"]] == [1, 2, 3]


def test_a_late_joiner_goes_to_the_smallest_team(client):
    room, players = team_room(client, 5, teams=2)
    late = join(client, room)
    t = teams_of(client, room)
    assert Counter(t["members"].values()) == Counter({1: 3, 2: 3})
    assert t["members"][late["player_id"]] in (1, 2)


def test_teacher_picks_blocks_round_one_until_everyone_is_placed(client):
    room, (a, b, c, d) = team_room(client, 4, teams=2, pick="teacher")
    assert set(teams_of(client, room)["members"].values()) == {None}
    assert sview(client, room, a)["you"]["team"] is None
    err = start_round(client, room, expect=409)
    assert "chưa có đội" in err["detail"]
    for who, team in ((a, 1), (b, 1), (c, 2)):
        move(client, room, who, team)
    start_round(client, room, expect=409)                     # d still has no team
    move(client, room, d, 1)
    err = start_round(client, room, expect=409)               # team 2 has one player
    assert "ít đội hơn" in err["detail"]
    move(client, room, a, None)                               # back to "no team" is fine before round 1
    move(client, room, a, 2)
    start_round(client, room)
    late = join(client, room)                                 # after round 1 started: placed automatically
    assert teams_of(client, room)["members"][late["player_id"]] in (1, 2)


def test_fewer_teams_can_be_chosen_in_the_lobby_only(client):
    room, players = team_room(client, 3, teams=4, pick="teacher")
    tpost(client, room, "/teams", {"teams": 2, "team_pick": "random"})
    t = teams_of(client, room)
    assert t["count"] == 2 and sorted(Counter(t["members"].values()).values()) == [1, 2]
    tpost(client, room, "/teams", {"teams": 3, "team_pick": "teacher"}, expect=200)
    tpost(client, room, "/teams", {"teams": 1}, expect=422)
    tpost(client, room, "/teams", {"teams": 2, "team_pick": "random"})
    start_round(client, room, expect=409)                     # 2 + 1: one team is too small
    for p in players:
        move(client, room, p, 1)
    move(client, room, players[2], 2)
    start_round(client, room, expect=409)
    extra = join(client, room)
    move(client, room, extra, 2)
    start_round(client, room)
    tpost(client, room, "/teams", {"teams": 2}, expect=409)


def test_moves_happen_between_rounds_and_attempts_keep_their_team(client, clock):
    room, (a, b, c, d) = team_room(client, 4, teams=2, pick="teacher")
    for who, team in ((a, 1), (b, 1), (c, 2), (d, 2)):
        move(client, room, who, team)
    start_round(client, room)
    clock.t += 4
    play(client, room, a)
    assert db("SELECT team FROM tournament_runs WHERE player_id = ?", a["player_id"]) == [{"team": 1}]
    move(client, room, b, 2, expect=409)                      # not during a round
    tpost(client, room, "/end-round")
    clock.t += tournament.CLOSE_S + 1
    assert summary(client, room)["tournament"]["state"] == "results"
    move(client, room, a, 2)
    move(client, room, a, None, expect=422)                   # after round 1 everyone stays in a team
    move(client, room, a, 5, expect=422)
    move(client, room, {"player_id": "nobody"}, 1, expect=404)
    err = start_round(client, room, expect=409)               # team 1 now has only b
    assert "đội đang thiếu" in err["detail"]


def test_a_tournament_without_teams_is_unchanged(client):
    room = make_room(client)
    who = join(client, room)
    tpost(client, room, "", {"rounds": 1, "round_s": 180})
    assert summary(client, room)["tournament"]["teams"] is None
    view = sview(client, room, who)
    assert view["teams"] is None and view["you"]["team"] is None
    move(client, room, who, 1, expect=409)
    tpost(client, room, "", {"rounds": 1, "round_s": 180, "teams": 5}, expect=422)


def test_random_teams_place_existing_students_in_create_response(client):
    room = make_room(client)
    players = [join(client, room) for _ in range(4)]
    created = tpost(client, room, "", {"rounds": 1, "round_s": 180, "teams": 2, "team_pick": "random"})
    members = created["teams"]["members"]
    assert len(members) == len(players)
    assert all(m["team"] in (1, 2) for m in members)
