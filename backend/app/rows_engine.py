"""Server-side replay and scoring of a verified Satz Rows run. Contract: docs/syntax-rows.md#8-verified-satz-rows-runs.

A pure Python port of the board rules and the scoring in ``frontend/js/rows-game.js`` (``canPlace``, ``place``,
``remove``, ``payload``, ``starsFor``, ``scoreFor``). The browser logs its moves; the server replays them on the
scenes it served and checks that every logged check is a board it really checked for that scene. Stars and score
are computed only from the server's own records (checks, hints), never taken from the browser.

``backend/tests/test_rows_runs.py`` runs ``tests/js_harness/rows_play.mjs`` (the real rows-game.js) and requires
this module to reach the same boards, stars and score. Change a rule in rows-game.js and here together.
"""
from __future__ import annotations

import json
from typing import Any, Iterable, Optional

from .rescue_engine import js_round

STAR_BASE = 300
DISTRACTOR_BONUS = 50
MAX_MOVES = 3000


class Rejected(Exception):
    """The move log is not a legal run on the served scenes. ``reason`` is a short machine-readable code."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# --------------------------------------------------------------------------- scoring (rows-game.js)


def stars_for(runs: int, hints_max: int) -> int:
    """``starsFor``: ``runs`` includes the passing check."""
    if runs <= 1 and hints_max == 0:
        return 3
    if runs <= 3 and hints_max <= 1:
        return 2
    return 1


def score_for(stars: int, unused_distractors: Optional[int]) -> int:
    return js_round(STAR_BASE * stars / 3) + DISTRACTOR_BONUS * (unused_distractors or 0)


# --------------------------------------------------------------------------- board (rows-game.js)


def board_key(rows: Iterable[dict]) -> str:
    """Canonical text of a board payload: non-empty rows by row number, tiles by column. The run endpoint stores
    the checked board in this form and the replay compares against it."""
    out = []
    for r in sorted(rows, key=lambda r: r["row"]):
        tiles = sorted(r["tokens"], key=lambda t: t["col"])
        if tiles:
            out.append({"row": r["row"], "tokens": [{"id": t["id"], "col": t["col"]} for t in tiles]})
    return json.dumps(out, separators=(",", ":"), ensure_ascii=False)


class Board:
    """``newState`` + the placement rules, for one public scene (``rows.public_level`` shape)."""

    def __init__(self, scene: dict):
        self.rows, self.cols = scene["rows"], scene["cols"]
        self.tokens = {t["id"]: t for t in scene["tokens"]}
        # tokenId -> (row, col); the verb of each row starts placed and only slides within its row.
        self.placed: dict[str, tuple[int, int]] = {
            t["id"]: (t["pinned"]["row"], t["pinned"]["col"]) for t in scene["tokens"] if t.get("pinned")}

    def can_place(self, tid: str, row: int, col: int) -> bool:
        t = self.tokens.get(tid)
        if t is None or row < 0 or row >= self.rows or col < 0 or col + t["w"] > self.cols:
            return False
        if t.get("pinned") and row != t["pinned"]["row"]:
            return False
        for other, (r, c) in self.placed.items():
            if other != tid and r == row and col < c + self.tokens[other]["w"] and c < col + t["w"]:
                return False
        return True

    def place(self, tid: str, row: int, col: int) -> bool:
        if not self.can_place(tid, row, col):
            return False
        self.placed[tid] = (row, col)
        return True

    def removable(self, tid: str) -> bool:
        return tid in self.placed and not self.tokens[tid].get("pinned")

    def payload(self) -> list[dict]:
        rows = []
        for r in range(self.rows):
            tiles = sorted(((c, tid) for tid, (row, c) in self.placed.items() if row == r))
            if tiles:
                rows.append({"row": r, "tokens": [{"id": tid, "col": c} for c, tid in tiles]})
        return rows


# --------------------------------------------------------------------------- replay


def _int(m: dict, key: str) -> int:
    v = m.get(key)
    if not isinstance(v, int) or isinstance(v, bool):
        raise Rejected("bad_move")
    return v


def _tile(m: dict) -> str:
    v = m.get("id")
    if not isinstance(v, str) or not v or len(v) > 40:
        raise Rejected("bad_move")
    return v


def score_records(scenes: list[dict], served: list[dict], checks: list[dict]) -> dict:
    """Stars and score of every served scene, from the server's records only.

    ``served[i]``: ``{"hint"}`` (highest hint level recorded for scene i); ``checks``: ``{"idx", "passed",
    "unused"}`` in the order they were checked."""
    out, total, stars_sum, passed = [], 0, 0, 0
    for i, scene in enumerate(scenes):
        recs = [c for c in checks if c["idx"] == i]
        at = next((k for k, c in enumerate(recs) if c["passed"]), None)
        hints = served[i]["hint"] if i < len(served) else 0
        if at is None:
            out.append({"scene": scene["id"], "passed": False, "stars": 0, "score": 0, "checks": len(recs),
                        "hints": hints, "unused": None})
            continue
        unused = recs[at]["unused"] or 0
        stars = stars_for(at + 1, hints)
        score = score_for(stars, unused)
        out.append({"scene": scene["id"], "passed": True, "stars": stars, "score": score, "checks": at + 1,
                    "hints": hints, "unused": unused})
        total, stars_sum, passed = total + score, stars_sum + stars, passed + 1
    return {"score": total, "stars": stars_sum, "passed": passed, "scenes": out}


def replay(scenes: list[dict], moves: Any, served: list[dict], checks: list[dict]) -> dict:
    """Replay ``moves`` on the served ``scenes`` (public scene dicts, in serving order) and score the run.

    ``checks``: ``{"idx", "board" (``board_key``), "passed", "unused"}`` in the order the server checked them.
    Returns ``score_records(...)`` plus ``boards`` (the replayed final board payload of every scene reached).
    Raises ``Rejected`` when the log is not a legal run."""
    if not scenes:
        raise Rejected("bad_move")
    if not isinstance(moves, list):
        raise Rejected("bad_move")
    if len(moves) > MAX_MOVES:
        raise Rejected("too_many_moves")
    by_scene: list[list[dict]] = [[c for c in checks if c["idx"] == i] for i in range(len(scenes))]
    idx, board, cursor, done = 0, Board(scenes[0]), 0, False
    boards = [board]
    for m in moves:
        if not isinstance(m, dict) or not isinstance(m.get("t"), str):
            raise Rejected("bad_move")
        t = m["t"]
        if t == "next":
            if not done:  # the browser moves on only after it saw the passing check
                raise Rejected("next_not_passed")
            if idx + 1 >= len(scenes):
                raise Rejected("next_not_served")
            idx, cursor, done = idx + 1, 0, False
            board = Board(scenes[idx])
            boards.append(board)
            continue
        if t not in ("place", "remove", "check"):
            raise Rejected("bad_move")
        if done:
            raise Rejected("scene_passed")
        if t == "place":
            tid, row, col = _tile(m), _int(m, "r"), _int(m, "c")
            if not board.place(tid, row, col):
                raise Rejected("illegal_place")
        elif t == "remove":
            tid = _tile(m)
            if not board.removable(tid):
                raise Rejected("illegal_remove")
            del board.placed[tid]
        else:
            key = board_key(board.payload())
            recs = by_scene[idx]
            # Records the browser never logged (a lost response) are skipped; they still count in the score.
            at = next((k for k in range(cursor, len(recs)) if recs[k]["board"] == key), None)
            if at is None:
                raise Rejected("check_not_recorded")
            cursor, done = at + 1, recs[at]["passed"]
    # Every served scene before the last must have been solved and stepped past via {"t": "next"}.
    # Exception: if the response to POST /next for the very last served scene was lost before finish, the log stops
    # right after the passing check on scene len-2 while the unreached final scene has no checks and no hints.
    lost_last_next = (idx == len(scenes) - 2 and done and not by_scene[idx + 1] and served[idx + 1]["hint"] == 0)
    if idx != len(scenes) - 1 and not lost_last_next:
        raise Rejected("incomplete_moves")
    # If the final served scene passed on the server, the move log must have replayed that pass (or reached its exact
    # passing board in case the final check's response was lost before finish).
    passing = next((c for c in by_scene[idx] if c["passed"]), None)
    if passing is not None and not done and board_key(board.payload()) != passing["board"]:
        raise Rejected("incomplete_moves")
    return {**score_records(scenes, served, checks), "boards": [b.payload() for b in boards]}
