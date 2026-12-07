"""Classroom tournament: timed rounds of Wort Rescue that a whole room plays at once (docs/tournament.md).

One tournament per room, kept in ``rooms.sqlite`` next to the room (it goes when the room goes). Each round is a room
race in ``ranked.sqlite`` (``ranked.create_room_race``) and each attempt a run in it (``ranked.create_room_run``), so
every score is replayed by the server. This module owns the state machine, the attempts, the copy of the ranked
verdicts into ``tournament_runs``, the scoring (pure functions, top of the file) and the teacher and student views.

State: ``lobby`` -> ``round`` -> ``results`` -> (``round`` -> ``results`` ...) -> ``done``. ``rev`` is bumped on every
state change and on a void; students long-poll on it (``dashboard_updates`` scope ``tournament``) and the teacher's
``/updates`` wakes through scope ``room``. A round closes lazily: the first read after ``ends_at + 30 s`` moves it to
``results`` and scores its attempts that never finished as ``late``.
"""
from __future__ import annotations

import json
import random
import threading
from contextlib import closing
from fractions import Fraction
from typing import Optional

from . import dashboard_updates, play_links, player_identity, pvp, pvp_bot, ranked, rooms
from .i18n import tr
from .rooms import RoomError
from .state_machine import StateMachine

TOURNAMENT_MACHINE = StateMachine.define("tournament", {
    "lobby": ("round", "done"),
    "round": ("results",),
    "results": ("round", "done"),
    "done": (),
})

MAX_ROUNDS = 5
ROUND_LENGTHS = (180, 300, 420)
MAX_ATTEMPTS = 5            # per player per round
START_DELAY_S = 3           # a round starts this long after the teacher presses the button
CUTOFF_S = 30               # no attempt starts in the last 30 s of a round
LATE_JOIN_S = 15            # a first attempt this long after ``starts_at`` is marked "joined late"
CLOSE_S = ranked.ROOM_FINISH_S   # a round closes this long after ``ends_at`` (the finish window)
POINTS = (10, 8, 6, 5, 4, 3, 2, 1)   # places 1..8; every later place gets 1
TEAM_COUNTS = (2, 3, 4)     # team mode (section 16.3); 0 = no teams
TEAM_PICKS = ("random", "teacher")
MIN_TEAM = 2                # a round cannot start while a team has fewer players
FINAL_ACTIONS = ("start", "cancel", "show")   # the 1v1 final (section 16.4)

_rng = random.SystemRandom()


# --------------------------------------------------------------------------- scoring (pure)
#
# An attempt is a dict with ``round_no, player_id, status, voided, score, locks, mistakes, bugs_fixed, finished_at``.


def _rank_key(attempt: dict) -> tuple:
    return (-attempt["score"], attempt["mistakes"], attempt["finished_at"])


def best_attempts(attempts) -> dict[tuple[int, str], dict]:
    """``{(round_no, player_id): attempt}``: the best verified attempt that is not voided (score desc, mistakes asc,
    earlier finish). Attempts that were rejected, abandoned, late, open or voided never count."""
    best: dict[tuple[int, str], dict] = {}
    for a in attempts:
        if a["status"] != "verified" or a["voided"]:
            continue
        key = a["round_no"], a["player_id"]
        if key not in best or _rank_key(a) < _rank_key(best[key]):
            best[key] = a
    return best


def points_for(place: int) -> int:
    return POINTS[place - 1] if place <= len(POINTS) else 1


def shared_places(items, key) -> list[tuple[int, object]]:
    """``(place, item)`` for ``items`` sorted by ``key``; equal keys share a place (1, 2, 2, 4)."""
    out, previous, place = [], None, 0
    for i, item in enumerate(sorted(items, key=key), 1):
        if i == 1 or key(item) != previous:
            place, previous = i, key(item)
        out.append((place, item))
    return out


def round_places(best: dict, round_no: int) -> list[dict]:
    """The placed players of one round, best first: ``{player_id, place, points, attempt}``."""
    items = [a for (r, _), a in best.items() if r == round_no]
    return [{"player_id": a["player_id"], "place": place, "points": points_for(place), "attempt": a}
            for place, a in shared_places(items, _rank_key)]


def overall_standings(places: dict[int, list[dict]], upto: int) -> list[dict]:
    """Overall after rounds ``1..upto``: the sum of round points, tied totals sharing a place."""
    totals: dict[str, int] = {}
    for r in range(1, upto + 1):
        for row in places.get(r, ()):
            totals[row["player_id"]] = totals.get(row["player_id"], 0) + row["points"]
    return [{"player_id": pid, "points": pts, "place": place}
            for place, (pid, pts) in shared_places(totals.items(), lambda kv: -kv[1])]


def _winners(values: dict[str, object]) -> Optional[dict]:
    top = max(values.values(), default=None)
    if top is None:
        return None
    return {"value": top, "player_ids": sorted(p for p, v in values.items() if v == top)}


def awards(best: dict, places: dict[int, list[dict]], upto: int) -> dict:
    """Side awards over rounds ``1..upto``, from best attempts only; tied players share an award. Each is
    ``{"value", "player_ids"}`` or None. Bug hunter: bugs fixed summed over a player's best attempts. Clean run: most
    locks in a zero-mistake best attempt (at least one lock). Most improved: biggest rise in round percentile
    ``(n - place) / (n - 1)`` from the first to the last round with a placed result (rounds with fewer than two placed
    players have no percentile); needs two such rounds and a rise above 0."""
    bugs: dict[str, int] = {}
    clean: dict[str, int] = {}
    for (r, pid), a in best.items():
        if r > upto:
            continue
        bugs[pid] = bugs.get(pid, 0) + a["bugs_fixed"]
        if a["mistakes"] == 0 and a["locks"] >= 1:
            clean[pid] = max(clean.get(pid, 0), a["locks"])
    percentile: dict[str, list[Fraction]] = {}
    for r in range(1, upto + 1):
        n = len(places.get(r, ()))
        if n >= 2:
            for row in places[r]:
                percentile.setdefault(row["player_id"], []).append(Fraction(n - row["place"], n - 1))
    rise = {pid: v[-1] - v[0] for pid, v in percentile.items() if len(v) >= 2 and v[-1] > v[0]}
    improved = _winners(rise)
    if improved:
        improved["value"] = round(float(improved["value"]), 3)
    return {"bug_hunter": _winners({p: v for p, v in bugs.items() if v > 0}), "clean_run": _winners(clean),
            "most_improved": improved}


def team_standings(runs, places: dict[int, list[dict]], upto: int, teams: int) -> list[dict]:
    """Team results after rounds ``1..upto`` (section 16.3), best first: ``{team, points, place, rounds}``.

    A team's score in a round is the average round points of its members who played that round (any attempt, in the
    team the attempt was started for), so odd numbers and unequal teams compare fairly and a member who sits a round
    out does not pull the team down. A member who played without a counted attempt adds 0. Totals are exact sums,
    shown to one decimal; equal totals share a place."""
    played: dict[tuple[int, str], int] = {}
    for r in runs:
        if r["round_no"] <= upto and r.get("team"):
            played.setdefault((r["round_no"], r["player_id"]), r["team"])   # runs come in attempt order: the first
    points = {(n, row["player_id"]): row["points"] for n in range(1, upto + 1) for row in places.get(n, ())}
    scores: dict[tuple[int, int], list[int]] = {}
    for (n, pid), team in played.items():
        if 1 <= team <= teams:
            scores.setdefault((team, n), []).append(points.get((n, pid), 0))
    per = {team: {} for team in range(1, teams + 1)}
    for (team, n), vals in scores.items():
        per[team][n] = Fraction(sum(vals), len(vals))
    totals = {team: sum(rounds.values(), Fraction(0)) for team, rounds in per.items()}
    return [{"team": team, "points": round(float(total), 1), "place": place,
             "rounds": {str(n): round(float(v), 1) for n, v in sorted(per[team].items())}}
            for place, (team, total) in shared_places(totals.items(), lambda kv: -kv[1])]


# --------------------------------------------------------------------------- storage helpers


def final_pool(standings: list[dict]) -> dict:
    """Who may play the final (section 16.4): the top two overall. On a tie at the boundary the teacher picks two from
    ``pool``; ``must`` (a lone leader) is in whatever the pick."""
    first = [s["player_id"] for s in standings if s["place"] == 1]
    if len(first) >= 2:
        pool, must = first, []
    else:
        pool, must = first + [s["player_id"] for s in standings if s["place"] == 2], first
    return {"pool": pool, "must": must, "need_pick": len(pool) > 2, "possible": len(pool) >= 2}


def apply_final(standings: list[dict], first: Optional[str], second: Optional[str]) -> list[dict]:
    """The final decides 1st and 2nd only: everyone else keeps their place, but no higher than 3rd.
    If either finalist is no longer in standings, falls back unchanged so 1st/2nd are never missing."""
    if not first or not second:
        return standings
    present = {s["player_id"] for s in standings}
    if first not in present or second not in present:
        return standings
    out = [{**s, "place": 1 if s["player_id"] == first else 2 if s["player_id"] == second else max(s["place"], 3)}
           for s in standings]
    return sorted(out, key=lambda s: s["place"])


def _now() -> float:
    return rooms._now()


def _publish(code: str) -> None:
    dashboard_updates.publish("room", code)         # the teacher's /updates
    dashboard_updates.publish("tournament", code)   # the students' long-poll


def _load(con, code: str):
    return con.execute("SELECT * FROM tournaments WHERE room = ?", (code,)).fetchone()


def _round_row(con, code: str, round_no: int):
    return con.execute("SELECT * FROM tournament_rounds WHERE room = ? AND round_no = ?", (code, round_no)).fetchone()


def _runs(con, code: str) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT * FROM tournament_runs WHERE room = ? ORDER BY round_no, player_id, attempt_no", (code,))]


def _sync(con, code: str, round_no: int) -> None:
    """Copy the ranked verdicts of the round's open attempts into ``tournament_runs``; keep the live counts current."""
    rows = con.execute("SELECT run_id, left_count, fast_count FROM tournament_runs "
                       "WHERE room = ? AND round_no = ? AND status = 'open'", (code, round_no)).fetchall()
    if not rows:
        return
    live = ranked.room_runs_status([r["run_id"] for r in rows])
    changed = False
    for r in rows:
        v = live.get(r["run_id"])
        if v is None:
            continue
        if v["verdict"] == "open":
            if (v["left"], v["fast"]) != (r["left_count"], r["fast_count"]):
                con.execute("UPDATE tournament_runs SET left_count = ?, fast_count = ? WHERE run_id = ?",
                            (v["left"], v["fast"], r["run_id"]))
                changed = True
            continue
        status = "verified" if v["verdict"] == "verified" else ("late" if v["reason"] == "late" else "rejected")
        con.execute("UPDATE tournament_runs SET status = ?, score = ?, locks = ?, mistakes = ?, bugs_fixed = ?, "
                    "left_count = ?, fast_count = ?, finished_at = ? WHERE run_id = ?",
                    (status, v["score"], v["locks"], v["mistakes"], v["bugs_fixed"], v["left"], v["fast"],
                     v["finished_at"], r["run_id"]))
        changed = True
    if changed:
        con.commit()


def _refresh(con, code: str, now: float):
    """The tournament row, after the lazy close and with the live round's attempts synced; None without a tournament."""
    t = _load(con, code)
    if t is not None and _place_newcomers(con, code, t):
        con.commit()
        dashboard_updates.publish("room", code)
    if t is None or t["state"] != "round":
        return t
    rd = _round_row(con, code, t["round_no"])
    _sync(con, code, rd["round_no"])
    if now > rd["ends_at"] + CLOSE_S:
        con.execute("UPDATE tournament_runs SET status = 'late', score = 0, locks = 0, mistakes = 0, bugs_fixed = 0 "
                    "WHERE room = ? AND round_no = ? AND status = 'open'", (code, rd["round_no"]))
        _transition(con, code, t["state"], "results", now)
        con.commit()
        _publish(code)
        t = _load(con, code)
    return t


def _team_sizes(con, code: str, teams: int) -> dict[int, int]:
    sizes = {n: 0 for n in range(1, teams + 1)}
    for r in con.execute("SELECT team, COUNT(*) AS n FROM players WHERE room = ? AND team IS NOT NULL GROUP BY team",
                         (code,)):
        if r["team"] in sizes:
            sizes[r["team"]] = r["n"]
    return sizes


def _place_newcomers(con, code: str, t) -> bool:
    """Put every player without a team into the smallest team (ties at random): all of them in Random mode, and in
    Teacher-picks mode the late joiners once round 1 has started. Players are shuffled first, so a first batch is spread
    at random with team sizes differing by at most one. True when something changed (the caller commits)."""
    teams = t["teams"] or 0
    if not teams or (t["team_pick"] == "teacher" and t["round_no"] == 0):
        return False
    new = [r["id"] for r in con.execute("SELECT id FROM players WHERE room = ? AND (team IS NULL OR team > ?)",
                                        (code, teams))]
    if not new:
        return False
    _rng.shuffle(new)
    sizes = _team_sizes(con, code, teams)
    for pid in new:
        low = min(sizes.values())
        team = _rng.choice([n for n, k in sizes.items() if k == low])
        con.execute("UPDATE players SET team = ? WHERE id = ?", (team, pid))
        sizes[team] += 1
    return True


def _closed(t) -> int:
    """How many rounds count towards the overall standings: the finished ones."""
    return t["round_no"] if t["state"] in ("results", "done") else max(0, t["round_no"] - 1)


def _transition(con, code: str, current: str, state: str, now: float, *, round_no: Optional[int] = None) -> None:
    TOURNAMENT_MACHINE.require_transition(current, state)
    con.execute("UPDATE tournaments SET state = ?, round_no = COALESCE(?, round_no), rev = rev + 1 WHERE room = ?",
                (state, round_no, code))
    con.execute("UPDATE rooms SET last_activity = ? WHERE code = ?", (now, code))


def _no_tournament() -> RoomError:
    return RoomError(tr("Phòng học này chưa có giải đấu.", "This classroom has no tournament."), 404)


def _illegal(vi: str, en: str) -> RoomError:
    return RoomError(tr(vi, en), 409)


# --------------------------------------------------------------------------- teacher actions


def _teacher(con, code: str, key: Optional[str]):
    room = rooms._load_room(con, code)
    rooms._check_teacher(room, key)
    return room


def _teacher_state(con, code: str, key: Optional[str], now: float):
    room = _teacher(con, code, key)
    t = _refresh(con, room["code"], now)
    if t is None:
        raise _no_tournament()
    return room, t


def _check_teams(teams: int, team_pick: str) -> None:
    if (teams and teams not in TEAM_COUNTS) or team_pick not in TEAM_PICKS:
        raise RoomError(tr("Số đội hoặc cách chia đội không hợp lệ.", "That number of teams or way of picking them is not valid."), 422)


def create(code: str, key: Optional[str], rounds: int, round_s: int, teams: int = 0,
           team_pick: str = "random") -> dict:
    if not 1 <= rounds <= MAX_ROUNDS or round_s not in ROUND_LENGTHS:
        raise RoomError(tr("Số vòng hoặc thời lượng vòng không hợp lệ.", "That number of rounds or round length is not valid."), 422)
    _check_teams(teams, team_pick)
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room = _teacher(con, code, key)
        if room["names"] != "random":
            raise _illegal("Giải đấu cần tên ngẫu nhiên: hãy tạo phòng mới.",
                           "Tournaments need random names: create a new room.")
        if room["set_id"]:
            raise _illegal("Giải đấu không dùng được với bộ câu đố riêng của phòng.",
                           "Tournaments cannot use a room's own puzzle set.")
        if not room["open"]:
            raise RoomError(tr("Phòng học này đã đóng.", "This classroom is closed."), 410)
        if _load(con, room["code"]) is not None:
            raise _illegal("Phòng học này đã có giải đấu.", "This classroom already has a tournament.")
        con.execute("INSERT INTO tournaments (room, state, rounds, round_s, round_no, rev, created_at, teams, team_pick) "
                    "VALUES (?, 'lobby', ?, ?, 0, 1, ?, ?, ?)", (room["code"], rounds, round_s, now, teams, team_pick))
        con.execute("UPDATE players SET team = NULL WHERE room = ?", (room["code"],))
        t = _load(con, room["code"])
        _place_newcomers(con, room["code"], t)
        con.execute("UPDATE rooms SET last_activity = ? WHERE code = ?", (now, room["code"]))
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], _load(con, room["code"]), now)


def start_round(code: str, key: Optional[str], level: Optional[str]) -> dict:
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        if not TOURNAMENT_MACHINE.can(t["state"], "round") or t["round_no"] >= t["rounds"]:
            raise _illegal("Không thể bắt đầu vòng mới lúc này.", "A new round cannot start now.")
        _check_team_sizes(con, room["code"], t)
        level = level or room["level"]
        if level not in ranked.LEVELS:
            raise RoomError(tr("Cấp độ không hợp lệ.", "That level is not valid."), 422)
        if not room["open"]:
            raise RoomError(tr("Phòng học này đã đóng.", "This classroom is closed."), 410)
        starts = now + START_DELAY_S
        ends = starts + t["round_s"]
        race = ranked.create_room_race(room["code"], level, starts, ends)
        round_no = t["round_no"] + 1
        con.execute("INSERT INTO tournament_rounds (room, round_no, race_code, level, starts_at, ends_at) "
                    "VALUES (?,?,?,?,?,?)", (room["code"], round_no, race["race_code"], level, starts, ends))
        _transition(con, room["code"], t["state"], "round", now, round_no=round_no)
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], _load(con, room["code"]), now)


def _check_team_sizes(con, code: str, t) -> None:
    """Team mode: round 1 waits until everyone is in a team, and no round starts while a team has fewer than 2."""
    teams = t["teams"] or 0
    if not teams:
        return
    first = t["round_no"] == 0
    if first and con.execute("SELECT 1 FROM players WHERE room = ? AND team IS NULL", (code,)).fetchone():
        raise _illegal("Còn học sinh chưa có đội: hãy xếp đội cho mọi người trước vòng 1.",
                       "Some students have no team yet: put everyone in a team before round 1.")
    if min(_team_sizes(con, code, teams).values()) < MIN_TEAM:
        if first:
            raise _illegal("Mỗi đội cần ít nhất 2 người: hãy chuyển người chơi hoặc dùng ít đội hơn.",
                           "Every team needs at least 2 players: move a player or use fewer teams.")
        raise _illegal("Mỗi đội cần ít nhất 2 người: hãy chuyển người chơi sang đội đang thiếu.",
                       "Every team needs at least 2 players: move a player into the short team.")


def set_teams(code: str, key: Optional[str], teams: int, team_pick: str) -> dict:
    """Change the number of teams or how they are picked; only in the lobby. Everyone starts over without a team."""
    _check_teams(teams, team_pick)
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        if t["state"] != "lobby":
            raise _illegal("Chỉ đổi cách chia đội được trước vòng 1.", "Teams can only be changed before round 1.")
        con.execute("UPDATE tournaments SET teams = ?, team_pick = ?, rev = rev + 1 WHERE room = ?",
                    (teams, team_pick, room["code"]))
        con.execute("UPDATE players SET team = NULL WHERE room = ?", (room["code"],))
        t = _load(con, room["code"])
        _place_newcomers(con, room["code"], t)
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], t, now)


def move_player(code: str, key: Optional[str], player_id: str, team: Optional[int]) -> dict:
    """Put a player in a team (or, in Teacher-picks mode before round 1, back to no team); never during a round."""
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        teams = t["teams"] or 0
        if not teams:
            raise _illegal("Giải đấu này không chia đội.", "This tournament has no teams.")
        if t["state"] not in ("lobby", "results"):
            raise _illegal("Chỉ chuyển đội được giữa các vòng.", "Players can only change teams between rounds.")
        if team is None and not (t["team_pick"] == "teacher" and t["round_no"] == 0):
            raise RoomError(tr("Người chơi phải ở trong một đội.", "The player has to be in a team."), 422)
        if team is not None and not 1 <= team <= teams:
            raise RoomError(tr("Không có đội này.", "There is no such team."), 422)
        n = con.execute("UPDATE players SET team = ? WHERE room = ? AND id = ?",
                        (team, room["code"], player_id)).rowcount
        if n == 0:
            raise RoomError(tr("Không tìm thấy người chơi này.", "This player was not found."), 404)
        con.execute("UPDATE tournaments SET rev = rev + 1 WHERE room = ?", (room["code"],))
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], _load(con, room["code"]), now)


def end_round(code: str, key: Optional[str]) -> dict:
    """End the live round now: ``ends_at`` becomes now, so the cut-off has passed and the grace and finish windows run."""
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        if t["state"] != "round":
            raise _illegal("Hiện không có vòng nào đang chơi.", "No round is being played.")
        rd = _round_row(con, room["code"], t["round_no"])
        if rd["ends_at"] <= now:
            raise _illegal("Vòng này đã kết thúc và đang chốt kết quả.",
                           "This round has already ended and is closing.")
        starts = min(rd["starts_at"], now)
        con.execute("UPDATE tournament_rounds SET starts_at = ?, ends_at = ? WHERE room = ? AND round_no = ?",
                    (starts, now, room["code"], rd["round_no"]))
        ranked.set_room_race_window(rd["race_code"], starts, now)
        con.execute("UPDATE tournaments SET rev = rev + 1 WHERE room = ?", (room["code"],))
        con.execute("UPDATE rooms SET last_activity = ? WHERE code = ?", (now, room["code"]))
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], _load(con, room["code"]), now)


def void_round(code: str, key: Optional[str], player_id: str, round_no: int, undo: bool = False) -> dict:
    """Stop (or, with ``undo``, resume) counting one player's attempts in one round. Reversible until ``done``."""
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        if t["state"] == "done":
            raise _illegal("Giải đấu đã kết thúc.", "The tournament is over.")
        fm = _final_data(t).get("final")
        if fm and (fm["state"] == "live" or (fm["state"] == "over" and fm.get("winner"))):
            raise _illegal("Không thể huỷ điểm sau khi đã bắt đầu chung kết.",
                           "Scores cannot be voided once the final has started.")
        if con.execute("SELECT 1 FROM players WHERE room = ? AND id = ?", (room["code"], player_id)).fetchone() is None:
            raise RoomError(tr("Không tìm thấy người chơi này.", "This player was not found."), 404)
        if _round_row(con, room["code"], round_no) is None:
            raise RoomError(tr("Không tìm thấy vòng này.", "This round was not found."), 404)
        n = con.execute("UPDATE tournament_runs SET voided = ? WHERE room = ? AND round_no = ? AND player_id = ?",
                        (0 if undo else 1, room["code"], round_no, player_id)).rowcount
        if n == 0:
            raise RoomError(tr("Người chơi này chưa chơi lượt nào trong vòng đó.",
                               "This player has no attempts in that round."), 404)
        con.execute("UPDATE tournaments SET rev = rev + 1 WHERE room = ?", (room["code"],))
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], _load(con, room["code"]), now)


def finish(code: str, key: Optional[str]) -> dict:
    """Close the tournament (route ``/tournament/done``): the podium."""
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        if not TOURNAMENT_MACHINE.can(t["state"], "done"):
            raise _illegal("Không thể kết thúc giải đấu lúc này.", "The tournament cannot end now.")
        _transition(con, room["code"], t["state"], "done", now)
        con.commit()
        _publish(room["code"])
        return _block(con, room["code"], _load(con, room["code"]), now)


def teacher_view(code: str, key: Optional[str]) -> dict:
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room, t = _teacher_state(con, code, key, now)
        return _block(con, room["code"], t, now)


# --------------------------------------------------------------------------- the 1v1 final (section 16.4)
#
# The matches live in ``pvp`` (in memory); ``tournaments.final`` keeps {"final": {...}, "show": {...}} with the tickets,
# the spectator token and the result. ``pvp`` reports the end through a hook that takes the rooms database lock while
# holding its own, so nothing here may wait for the pvp lock while holding the database lock: matches are created and
# cancelled between two database transactions, under ``_final_lock`` so that two presses never make two finals.

_final_lock = threading.Lock()


def _final_data(t) -> dict:
    try:
        data = json.loads(t["final"]) if t["final"] else {}
    except (TypeError, ValueError):
        data = {}
    for part in ("final", "show"):          # a match this process no longer holds (a restart) has no result
        m = data.get(part)
        if m and m["state"] == "live" and not pvp.match_known(m["match_id"]):
            m.update(state="cancelled", reason="lost")
    return data


def _finalists(data: dict) -> tuple[Optional[str], Optional[str]]:
    m = data.get("final")
    if not m or m["state"] != "over" or not m.get("winner"):
        return None, None
    ids = [p["player_id"] for p in m["players"]]
    return m["winner"], next(i for i in ids if i != m["winner"])


def _final_open(t) -> bool:
    return t["round_no"] == t["rounds"] and t["state"] in ("results", "done")


def _final_block(t, raw_standings: list[dict], data: dict, nicks: dict) -> Optional[dict]:
    if not _final_open(t):
        return None
    pool = final_pool(raw_standings)
    place = {s["player_id"]: s["place"] for s in raw_standings}
    m, sh = data.get("final"), data.get("show")
    return {"pool": [{"player_id": p, "nickname": nicks.get(p, "?"), "place": place[p]} for p in pool["pool"]],
            "must": pool["must"], "need_pick": pool["need_pick"], "possible": pool["possible"],
            "match": None if not m else {
                "state": m["state"], "reason": m.get("reason"), "winner": m.get("winner"),
                "players": [{"player_id": p["player_id"], "nickname": p["nickname"]} for p in m["players"]],
                "watch": m["watch"] if m["state"] == "live" else None},
            "show": None if not sh else {
                "state": sh["state"], "reason": sh.get("reason"), "winner": sh.get("winner"),
                "player": {"player_id": sh["player_id"], "nickname": sh["nickname"]}, "misaki": sh["misaki"],
                "watch": sh["watch"] if sh["state"] == "live" else None}}


def _final_student(data: dict, player_id: str) -> Optional[dict]:
    m, sh = data.get("final"), data.get("show")
    if not m:
        return None
    names = {p["player_id"]: p["nickname"] for p in m["players"]}
    you = None
    if m["state"] == "live" and player_id in names:
        mine = next(p for p in m["players"] if p["player_id"] == player_id)
        you = {"kind": "final", "ticket": mine["ticket"], "level": m["level"],
               "opponent": next(n for i, n in names.items() if i != player_id)}
    elif sh and sh["state"] == "live" and sh["player_id"] == player_id:
        you = {"kind": "show", "ticket": sh["ticket"], "level": sh["level"], "opponent": pvp_bot.NAME}
    return {"state": m["state"], "players": list(names.values()),
            "winner": names.get(m.get("winner")) if m["state"] == "over" else None,
            "show": None if not sh else {"state": sh["state"], "winner": sh.get("winner")}, "you": you}


def _save_final(con, code: str, data: dict) -> None:
    con.execute("UPDATE tournaments SET final = ?, rev = rev + 1 WHERE room = ?",
                (json.dumps(data, separators=(",", ":")), code))


def _final_ended(code: str, part: str, match_id: str, winner: Optional[int], reason: str) -> None:
    """pvp's hook: the final (``part`` "final") or the exhibition ("show") ended or was cancelled."""
    with closing(rooms._connect()) as con, rooms._db_lock:
        t = _load(con, code)
        if t is None:
            return
        data = json.loads(t["final"]) if t["final"] else {}
        m = data.get(part)
        if not m or m["match_id"] != match_id or m["state"] != "live":
            return
        if reason in ("lobby_timeout", "expired", "cancelled", "server_restart"):
            m.update(state="cancelled", reason=reason)
        elif part == "final":
            m.update(state="over", reason=reason,
                     winner=None if winner is None else m["players"][winner]["player_id"])
        else:
            m.update(state="over", reason=reason, winner=None if winner is None else ("player" if winner == 0 else "misaki"))
        _save_final(con, code, data)
        con.commit()
    _publish(code)


def final_action(code: str, key: Optional[str], action: str, player_ids: Optional[list[str]] = None) -> dict:
    """Route ``/tournament/final``: ``start`` the final (``player_ids`` when the top two are tied), ``cancel`` a final
    or exhibition that has not been played, ``show`` the exhibition: the winner against Misaki."""
    if action not in FINAL_ACTIONS:
        raise RoomError(tr("Thao tác không hợp lệ.", "That action is not valid."), 422)
    with _final_lock:
        now = _now()
        with closing(rooms._connect()) as con, rooms._db_lock:
            room, t = _teacher_state(con, code, key, now)
            code = room["code"]
            if not _final_open(t):
                raise _illegal("Chung kết chỉ bắt đầu được sau vòng cuối.", "The final can only start after the last round.")
            data = _final_data(t)
            m, sh = data.get("final"), data.get("show")
            live = [x for x in (m, sh) if x and x["state"] == "live"]
            nicks = {r["id"]: r["nickname"] for r in con.execute("SELECT id, nickname FROM players WHERE room = ?", (code,))}
            last = _round_row(con, code, t["round_no"])
            level = last["level"] if last else rooms._load_room(con, code)["level"]
            if action == "cancel":
                if not live:
                    raise _illegal("Không có trận nào đang chờ.", "No match is waiting.")
            elif live:
                raise _illegal("Một trận khác đang diễn ra.", "Another match is under way.")
            elif action == "start":
                if m and m["state"] == "over" and m.get("winner"):
                    raise _illegal("Chung kết đã có người thắng.", "The final already has a winner.")
                runs = [r for r in _runs(con, code) if r["player_id"] in nicks]
                best = best_attempts(runs)
                places = {r: round_places(best, r) for r in range(1, t["round_no"] + 1)}
                pool = final_pool(overall_standings(places, _closed(t)))
                if not pool["possible"]:
                    raise _illegal("Cần ít nhất hai người có điểm để đấu chung kết.",
                                   "The final needs at least two players with points.")
                pick = list(dict.fromkeys(player_ids or ())) if player_ids else pool["pool"]
                if pool["need_pick"] and not player_ids:
                    raise _illegal("Có người bằng điểm: hãy chọn hai người chơi cho trận chung kết.",
                                   "Players are tied: pick the two finalists.")
                if len(pick) != 2 or not set(pick) <= set(pool["pool"]) or not set(pool["must"]) <= set(pick):
                    raise RoomError(tr("Hai người này không thể đấu chung kết.", "These two cannot play the final."), 422)
            else:  # show
                if not (m and m["state"] == "over" and m.get("winner")):
                    raise _illegal("Trận với Misaki chỉ có sau khi chung kết có người thắng.",
                                   "The match against Misaki comes after the final has a winner.")
                if m["winner"] not in nicks:
                    raise _illegal("Người thắng chung kết không còn trong phòng.",
                                   "The final winner is no longer in this room.")
                pick = [m["winner"]]
        # between the two transactions: the pvp lock is free of the database lock (see above)
        if action == "cancel":
            cancelled = False
            for x in live:
                if pvp.final_cancel(x["match_id"]):
                    cancelled = True
            if not cancelled and any(pvp.match_known(x["match_id"]) for x in live):
                raise _illegal("Trận đã bắt đầu, không thể huỷ.", "The match has already started and cannot be cancelled.")
        else:
            part = "final" if action == "start" else "show"
            misaki = pvp_bot.DEFAULT_BOT_LEVEL[level] if part == "show" else None
            made = pvp.final_create(level, [nicks[p] for p in pick], misaki=misaki)
            entry = {"match_id": made["match_id"], "watch": made["watch"], "level": level, "state": "live",
                     "winner": None, "reason": None}
            gone = False
            with closing(rooms._connect()) as con, rooms._db_lock:
                cur_t = _load(con, code)
                if cur_t is None:
                    gone = True
                else:
                    data = _final_data(cur_t)
                    if part == "final":
                        data["final"] = {**entry, "players": [{"player_id": p, "nickname": nicks[p], "ticket": tk}
                                                              for p, tk in zip(pick, made["tickets"])]}
                        data.pop("show", None)
                    else:
                        data["show"] = {**entry, "player_id": pick[0], "nickname": nicks[pick[0]],
                                        "ticket": made["tickets"][0], "misaki": misaki}
                    _save_final(con, code, data)
                    con.commit()
            if gone:
                pvp.final_cancel(made["match_id"])
                raise RoomError(tr("Phòng hoặc giải đấu này không còn nữa.", "This room or tournament no longer exists."), 404)
            pvp.final_attach_hook(made["match_id"], lambda mid, w, r, c=code, part=part: _final_ended(c, part, mid, w, r))
            _publish(code)
        with closing(rooms._connect()) as con, rooms._db_lock:
            cur_t = _refresh(con, code, _now())
            if cur_t is None:
                raise RoomError(tr("Phòng hoặc giải đấu này không còn nữa.", "This room or tournament no longer exists."), 404)
            return _block(con, code, cur_t, _now())


# --------------------------------------------------------------------------- student side


def check_player(code: str, token: Optional[str]) -> str:
    """The canonical room code when ``token`` is a player of an open room (403 / 404 / 410 otherwise)."""
    with closing(rooms._connect()) as con:
        return rooms._player_room(con, code, token)["code"]


def play(code: str, token: Optional[str]) -> dict:
    """Start the next attempt of the player in the live round (docs/tournament.md section 5)."""
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room = rooms._player_room(con, code, token)
        player = rooms._find_player(con, room["code"], token)
        t = _refresh(con, room["code"], now)
        if t is None or t["state"] != "round":
            raise _illegal("Hiện không có vòng nào đang chơi.", "No round is being played.")
        rd = _round_row(con, room["code"], t["round_no"])
        if now < rd["starts_at"] - START_DELAY_S:
            raise _illegal("Vòng này chưa bắt đầu.", "This round has not started yet.")
        if now > rd["ends_at"] - CUTOFF_S:
            raise RoomError(tr("Đã quá muộn để bắt đầu lượt mới trong vòng này.",
                               "It is too late to start a new attempt in this round."), 410)
        rows = con.execute("SELECT * FROM tournament_runs WHERE room = ? AND round_no = ? AND player_id = ? "
                           "ORDER BY attempt_no", (room["code"], rd["round_no"], player["id"])).fetchall()
        open_ = next((r for r in rows if r["status"] == "open"), None)
        # An open attempt with no served puzzle is a lost response: replace it, and it does not use the cap.
        replace = open_ if open_ is not None and not ranked.room_runs_status([open_["run_id"]]).get(
            open_["run_id"], {}).get("served") else None
        if len([r for r in rows if r is not replace]) >= MAX_ATTEMPTS:
            raise _illegal(f"Bạn đã dùng hết {MAX_ATTEMPTS} lượt trong vòng này.",
                           f"You have used all {MAX_ATTEMPTS} attempts in this round.")
        run = ranked.create_room_run(rd["race_code"], player["id"], player["nickname"])
        team = (con.execute("SELECT team FROM players WHERE id = ?", (player["id"],)).fetchone()["team"]
                if t["teams"] else None)  # read after _refresh: a late joiner has just been placed
        key = (room["code"], rd["round_no"], player["id"])
        if replace is not None:
            con.execute("DELETE FROM tournament_runs WHERE room = ? AND round_no = ? AND player_id = ? "
                        "AND attempt_no = ?", (*key, replace["attempt_no"]))
        elif open_ is not None:  # a reload: the move log is gone, so the old attempt is abandoned
            con.execute("UPDATE tournament_runs SET status = 'abandoned', score = 0, locks = 0, mistakes = 0, "
                        "bugs_fixed = 0 WHERE room = ? AND round_no = ? AND player_id = ? AND attempt_no = ?",
                        (*key, open_["attempt_no"]))
        attempt_no = replace["attempt_no"] if replace is not None else max((r["attempt_no"] for r in rows), default=0) + 1
        # The replacement keeps the first press time ("joined late" is about it); a void of the round carries over.
        created = replace["created_at"] if replace is not None else now
        con.execute("INSERT INTO tournament_runs (room, round_no, player_id, attempt_no, run_id, created_at, voided, "
                    "team) VALUES (?,?,?,?,?,?,?,?)",
                    (*key, attempt_no, run["run_id"], created, int(any(r["voided"] for r in rows)), team))
        con.execute("UPDATE rooms SET last_activity = ? WHERE code = ?", (now, room["code"]))
        con.commit()
        dashboard_updates.publish("room", room["code"])
        used = len([r for r in rows if r is not replace]) + 1
        return {"attempt_no": attempt_no, "attempts_left": MAX_ATTEMPTS - used, "run_id": run["run_id"],
                "run_token": run["run_token"], "seed": run["seed"], "level": run["level"],
                "starts_at": rd["starts_at"], "ends_at": rd["ends_at"]}


def student_view(code: str, token: Optional[str]) -> dict:
    now = _now()
    with closing(rooms._connect()) as con, rooms._db_lock:
        room = rooms._player_room(con, code, token)
        player = rooms._find_player(con, room["code"], token)
        t = _refresh(con, room["code"], now)
        if t is None:
            return {"rev": 0, "state": "none", "round_no": 0, "rounds": 0, "level": None, "starts_at": None, "final": None,
                    "ends_at": None, "server_now": now,
                    "you": {"attempts_used": 0, "attempts_left": MAX_ATTEMPTS, "best_score": None, "round_points": 0,
                            "total_points": 0, "rank": None, "overall_rank": None, "awards": [], "team": None},
                    "teams": None}
        rd = _round_row(con, room["code"], t["round_no"]) if t["round_no"] else None
        runs = _runs(con, room["code"])
        best = best_attempts(runs)
        places = {r: round_places(best, r) for r in range(1, t["round_no"] + 1)}
        mine = [r for r in runs if r["player_id"] == player["id"] and r["round_no"] == t["round_no"]]
        mine_best = best.get((t["round_no"], player["id"]))
        in_round = next((p for p in places.get(t["round_no"], ()) if p["player_id"] == player["id"]), None)
        closed = _closed(t)
        final = _final_data(t)
        total = next((s for s in apply_final(overall_standings(places, closed), *_finalists(final))
                      if s["player_id"] == player["id"]), None)
        mine_awards = [
            name for name, won in awards(best, places, closed).items()
            if won is not None and player["id"] in won["player_ids"]
        ] if t["state"] == "done" else []
        teams = t["teams"] or 0
        my_team = con.execute("SELECT team FROM players WHERE id = ?", (player["id"],)).fetchone()["team"] if teams else None
        return {"rev": t["rev"], "state": t["state"], "round_no": t["round_no"], "rounds": t["rounds"],
                "level": rd["level"] if rd else None, "starts_at": rd["starts_at"] if rd else None,
                "ends_at": rd["ends_at"] if rd else None, "server_now": now,
                "you": {"attempts_used": len(mine),
                        "attempts_left": max(0, MAX_ATTEMPTS - len(mine)) if t["state"] == "round" else 0,
                        "best_score": mine_best["score"] if mine_best else None,
                        "round_points": in_round["points"] if in_round else 0,
                        "total_points": total["points"] if total else 0,
                        "rank": in_round["place"] if in_round else None,
                        "overall_rank": total["place"] if total else None,
                        "awards": mine_awards, "team": my_team},
                "teams": [{"team": s["team"], "points": s["points"], "place": s["place"]}
                          for s in team_standings(runs, places, closed, teams)] if teams else None,
                "final": _final_student(final, player["id"])}


def owns_run(room_code: Optional[str], player_token: Optional[str], run_id: Optional[str]) -> bool:
    """True when ``run_id`` is an attempt that this player (by token) started in this room's tournament. The run's own
    token is checked later by ``ranked``. Never raises."""
    code = play_links.invite_code(room_code)
    if not code or not player_token or len(player_token) > 64 or not run_id:
        return False
    try:
        with closing(rooms._connect()) as con:
            return con.execute(
                "SELECT 1 FROM tournament_runs r JOIN players p ON p.id = r.player_id AND p.room = r.room "
                "WHERE r.room = ? AND r.run_id = ? AND p.token_hash = ?",
                (code, run_id, player_identity.secret_hash(player_token))).fetchone() is not None
    except Exception:  # noqa: BLE001 - a lookup problem falls back to ordinary room play
        return False


# --------------------------------------------------------------------------- teacher block (summary)


def teacher_block(code: str, now: Optional[float] = None) -> Optional[dict]:
    """The ``tournament`` block of the teacher summary; None when the room has no tournament."""
    now = _now() if now is None else now
    with closing(rooms._connect()) as con, rooms._db_lock:
        t = _refresh(con, code, now)
        return None if t is None else _block(con, code, t, now)


def _block(con, code: str, t, now: float) -> dict:
    players = con.execute("SELECT id, nickname, team FROM players WHERE room = ?", (code,)).fetchall()
    nicks = {r["id"]: r["nickname"] for r in players}
    rounds = {r["round_no"]: r for r in con.execute("SELECT * FROM tournament_rounds WHERE room = ?", (code,))}
    runs = [r for r in _runs(con, code) if r["player_id"] in nicks]
    best = best_attempts(runs)
    round_no, closed = t["round_no"], _closed(t)
    places = {r: round_places(best, r) for r in range(1, round_no + 1)}
    cur = rounds.get(round_no)

    first = {}                                            # (round, player) -> time of the first attempt press
    for r in runs:
        first[r["round_no"], r["player_id"]] = min(first.get((r["round_no"], r["player_id"]), r["created_at"]), r["created_at"])
    round_results = [
        {"round_no": r, "level": rounds[r]["level"], "placed": len(places[r]),
         "top": [{"place": p["place"], "player_id": p["player_id"], "nickname": nicks[p["player_id"]],
                  "score": p["attempt"]["score"], "locks": p["attempt"]["locks"], "mistakes": p["attempt"]["mistakes"],
                  "points": p["points"],
                  "joined_late": first[r, p["player_id"]] > rounds[r]["starts_at"] + LATE_JOIN_S}
                 for p in places[r][:10]]}
        for r in range(1, round_no + 1) if r in rounds]

    raw_standings = overall_standings(places, closed)
    final = _final_data(t)
    now_standings = apply_final(raw_standings, *_finalists(final))
    before = {s["player_id"]: s["place"] for s in overall_standings(places, closed - 1)} if closed >= 2 else {}
    standings = [{"place": s["place"], "player_id": s["player_id"], "nickname": nicks[s["player_id"]],
                  "points": s["points"],
                  "movement": before[s["player_id"]] - s["place"] if s["player_id"] in before else None}
                 for s in now_standings]
    award_block = None
    if t["state"] == "done":
        award_block = {}
        for name, won in awards(best, places, closed).items():
            award_block[name] = None if won is None else {
                "value": won["value"], "players": [{"player_id": p, "nickname": nicks[p]} for p in won["player_ids"]]}

    flags: dict[str, dict[str, dict]] = {}
    for r in runs:
        f = flags.setdefault(r["player_id"], {}).setdefault(
            str(r["round_no"]), {"left": 0, "fast": 0, "voided": False})
        f["left"] += r["left_count"]
        f["fast"] += r["fast_count"]
        f["voided"] = f["voided"] or bool(r["voided"])

    playing = finished = 0
    if t["state"] == "round":
        live = [r for r in runs if r["round_no"] == round_no]
        open_by = {r["player_id"] for r in live if r["status"] == "open"}
        playing = len(open_by)
        finished = len({r["player_id"] for r in live} - open_by)

    mistakes = []
    if cur is not None:
        window = (cur["starts_at"] - START_DELAY_S, cur["ends_at"] + CLOSE_S)
        mistakes = rooms.top_mistakes(con.execute("SELECT * FROM answers WHERE room = ? AND ts >= ? AND ts <= ?",
                                                  (code, *window)).fetchall())
    teams = t["teams"] or 0
    team_block = {"count": teams, "pick": t["team_pick"] or "random",
                  "members": [{"player_id": r["id"], "nickname": r["nickname"], "team": r["team"]}
                              for r in sorted(players, key=lambda r: r["nickname"])],
                  "standings": team_standings(runs, places, closed, teams)} if teams else None
    return {"state": t["state"], "rev": t["rev"], "rounds": t["rounds"], "round_s": t["round_s"], "teams": team_block,
            "final": _final_block(t, raw_standings, final, nicks),
            "round_no": round_no, "level": cur["level"] if cur else None,
            "starts_at": cur["starts_at"] if cur else None, "ends_at": cur["ends_at"] if cur else None,
            "server_now": now, "playing": playing, "finished": finished, "round_results": round_results,
            "standings": standings, "awards": award_block, "flags": flags, "top_mistakes": mistakes}
