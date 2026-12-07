"""Verified Satz Rows runs: the server serves the scenes, records every check and hint, and scores the run by
replaying the browser's move log (``rows_engine``). Contract: docs/syntax-rows.md#8-verified-satz-rows-runs.

Tables live in ``ranked.sqlite`` next to the Wort Rescue runs (same file, same lock, same lifetimes). They are
created here with ``CREATE TABLE IF NOT EXISTS`` on first use: purely additive, ``ranked.py`` never reads them.
"""
from __future__ import annotations

import hmac
import json
import secrets
import sqlite3
from contextlib import closing
from typing import Any, Optional

from . import client_limits, player_identity, ranked, rows, rows_engine
from .i18n import tr
from .ranked import RankedError

RUN_RATE_LIMIT = 30                   # new runs per device per hour (x10 per IP), as ranked runs
RUN_TTL_S = ranked.RUN_TTL_S          # a run must be finished within 3 hours of its start
KEEP_FINISHED_S = ranked.KEEP_FINISHED_S
MAX_CHECKS_PER_RUN = 2000             # recorded checks per run (a real run needs far fewer)

_RUN_RE = ranked._RUN_RE

_SCHEMA = """
CREATE TABLE IF NOT EXISTS rows_runs (
    id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, device_hash TEXT NOT NULL, scenes TEXT NOT NULL,
    created_at REAL NOT NULL, finished_at REAL, status TEXT NOT NULL DEFAULT 'open', reason TEXT,
    score INTEGER NOT NULL DEFAULT 0, stars INTEGER NOT NULL DEFAULT 0, passed INTEGER NOT NULL DEFAULT 0,
    duration_s REAL, client_score INTEGER);
CREATE INDEX IF NOT EXISTS idx_rows_runs_open ON rows_runs (status, created_at);
CREATE TABLE IF NOT EXISTS rows_served (
    run_id TEXT NOT NULL, idx INTEGER NOT NULL, scene_id TEXT NOT NULL, served_at REAL NOT NULL,
    hint INTEGER NOT NULL DEFAULT 0, passed_at REAL, PRIMARY KEY (run_id, idx));
CREATE TABLE IF NOT EXISTS rows_checks (
    run_id TEXT NOT NULL, seq INTEGER NOT NULL, idx INTEGER NOT NULL, board TEXT NOT NULL,
    passed INTEGER NOT NULL, unused INTEGER, checked_at REAL NOT NULL, PRIMARY KEY (run_id, seq));
"""

_ready: set[str] = set()

_limiter = ranked._Limiter(RUN_RATE_LIMIT, (
    f"Bạn đã bắt đầu {RUN_RATE_LIMIT} ván Satz Rows tính điểm trong một giờ qua, đó là mức tối đa. Hãy thử lại sau.",
    f"You started {RUN_RATE_LIMIT} scored Satz Rows games in the last hour, which is the maximum. "
    "Please try again later."), scope="rows_run")


def reset_rate_limits() -> None:
    _limiter.reset()


def _connect() -> sqlite3.Connection:
    path = ranked._db_path()
    con = sqlite3.connect(path, timeout=5)
    con.row_factory = sqlite3.Row
    key = str(path)
    if key not in _ready:
        with ranked._db_lock:
            if key not in _ready:
                con.execute("PRAGMA journal_mode=WAL")
                con.executescript(_SCHEMA)
                _ready.add(key)
    return con


def _purge(con: sqlite3.Connection) -> None:
    now = ranked._now()
    con.execute("DELETE FROM rows_runs WHERE status = 'open' AND created_at < ?", (now - RUN_TTL_S,))
    con.execute("DELETE FROM rows_runs WHERE status != 'open' AND finished_at < ?", (now - KEEP_FINISHED_S,))
    con.execute("DELETE FROM rows_served WHERE run_id NOT IN (SELECT id FROM rows_runs)")
    con.execute("DELETE FROM rows_checks WHERE run_id NOT IN (SELECT id FROM rows_runs)")


def _scene(scene_id: str, lang: Optional[str] = None) -> dict:
    return rows.public_level(rows.get_level(scene_id), lang)


# --------------------------------------------------------------------------- create / next


def create_run(device_id: Any, scenes: Any, client: Optional[str]) -> dict:
    device_hash = player_identity.device_hash(device_id)
    if device_hash is None:
        raise RankedError(tr("Mã thiết bị không hợp lệ.", "That device id is not valid."), 422)
    authored = rows.load_levels()
    if (not isinstance(scenes, list) or not 1 <= len(scenes) <= len(authored) or len(set(scenes)) != len(scenes)
            or any(not isinstance(s, str) or s not in authored for s in scenes)):
        raise RankedError(tr("Danh sách cảnh không hợp lệ.", "The scene list is not valid."), 422)
    _limiter.take(client_limits.identity(client, device_id))
    run_id, token = secrets.token_hex(8), secrets.token_hex(16)
    now = ranked._now()
    with closing(_connect()) as con, ranked._db_lock:
        _purge(con)
        con.execute("INSERT INTO rows_runs (id, token_hash, device_hash, scenes, created_at) VALUES (?,?,?,?,?)",
                    (run_id, player_identity.secret_hash(token), device_hash, json.dumps(scenes), now))
        con.execute("INSERT INTO rows_served (run_id, idx, scene_id, served_at) VALUES (?,?,?,?)",
                    (run_id, 0, scenes[0], now))
        con.commit()
    return {"run_id": run_id, "run_token": token, "index": 0, "count": len(scenes), "scene": _scene(scenes[0])}


def _owned_open_run(con: sqlite3.Connection, run_id: str, token: Any) -> sqlite3.Row:
    """The run for ``next`` and ``finish``, or the HTTP error the ranked finish gives (404, 403, 409, 410)."""
    run = con.execute("SELECT * FROM rows_runs WHERE id = ?", (run_id,)).fetchone() \
        if _RUN_RE.match(run_id or "") else None
    if run is None:
        raise RankedError(tr("Không tìm thấy ván chơi này.", "This game was not found."), 404)
    if not isinstance(token, str) or not token or len(token) > 64 \
            or not hmac.compare_digest(player_identity.secret_hash(token), run["token_hash"]):
        raise RankedError(tr("Sai mã ván chơi.", "Wrong game token."), 403)
    if run["status"] != "open":
        raise RankedError(tr("Ván chơi này đã được gửi kết quả.",
                             "The result of this game has already been sent."), 409)
    if run["created_at"] < ranked._now() - RUN_TTL_S:
        raise RankedError(tr("Ván chơi này đã quá 3 giờ nên không thể gửi kết quả.",
                             "This game is more than 3 hours old, so its result can no longer be sent."), 410)
    return run


def next_scene(run_id: str, token: Any) -> dict:
    with closing(_connect()) as con, ranked._db_lock:
        run = _owned_open_run(con, run_id, token)
        scenes = json.loads(run["scenes"])
        current = con.execute("SELECT * FROM rows_served WHERE run_id = ? ORDER BY idx DESC LIMIT 1",
                              (run_id,)).fetchone()
        if current["passed_at"] is None:
            raise RankedError(tr("Hãy hoàn thành cảnh này trước.", "Finish this scene first."), 409)
        idx = current["idx"] + 1
        if idx >= len(scenes):
            raise RankedError(tr("Ván này không còn cảnh nào.", "This game has no more scenes."), 409)
        con.execute("INSERT INTO rows_served (run_id, idx, scene_id, served_at) VALUES (?,?,?,?)",
                    (run_id, idx, scenes[idx], ranked._now()))
        con.commit()
    return {"index": idx, "count": len(scenes), "scene": _scene(scenes[idx])}


# --------------------------------------------------------------------------- recording (never breaks the endpoint)


def _current(con: sqlite3.Connection, run_id: Any, token: Any, scene_id: str) -> Optional[sqlite3.Row]:
    """The run's current served scene when the id/token pair is valid, the run is open and younger than 3 hours,
    ``scene_id`` is that scene and it is not passed yet; else None."""
    if not isinstance(run_id, str) or not _RUN_RE.match(run_id) or not isinstance(token, str) \
            or not token or len(token) > 64:
        return None
    run = con.execute("SELECT * FROM rows_runs WHERE id = ?", (run_id,)).fetchone()
    if run is None or run["status"] != "open" or run["created_at"] < ranked._now() - RUN_TTL_S:
        return None
    if not hmac.compare_digest(player_identity.secret_hash(token), run["token_hash"]):
        return None
    cur = con.execute("SELECT * FROM rows_served WHERE run_id = ? ORDER BY idx DESC LIMIT 1", (run_id,)).fetchone()
    if cur is None or cur["scene_id"] != scene_id or cur["passed_at"] is not None:
        return None
    return cur


def in_run(run_id: Any, token: Any, scene_id: str) -> bool:
    """True when the request belongs to a live run on this scene (the answer step is refused then)."""
    if not run_id or not token:
        return False
    try:
        with closing(_connect()) as con:
            return _current(con, run_id, token, scene_id) is not None
    except Exception:  # noqa: BLE001
        return False


def record_check(run_id: Any, token: Any, scene_id: str, board: list[dict], result: dict) -> None:
    """Remember a checked board of the run's current scene (and the pass). Never raises."""
    if not run_id or not token:
        return
    try:
        with closing(_connect()) as con, ranked._db_lock:
            cur = _current(con, run_id, token, scene_id)
            if cur is None:
                return
            seq = con.execute("SELECT COUNT(*) FROM rows_checks WHERE run_id = ?", (run_id,)).fetchone()[0]
            if seq >= MAX_CHECKS_PER_RUN:
                return
            now = ranked._now()
            con.execute("INSERT INTO rows_checks (run_id, seq, idx, board, passed, unused, checked_at) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (run_id, seq + 1, cur["idx"], rows_engine.board_key(board), int(bool(result["passed"])),
                         result.get("unused_distractors"), now))
            if result["passed"]:
                con.execute("UPDATE rows_served SET passed_at = ? WHERE run_id = ? AND idx = ?",
                            (now, run_id, cur["idx"]))
            con.commit()
    except Exception:  # noqa: BLE001 - recording must never break checking a board
        return


def record_hint(run_id: Any, token: Any, scene_id: str, level: int) -> None:
    """Remember the highest hint level opened for the run's current scene before it is passed. Never raises."""
    if not run_id or not token:
        return
    try:
        with closing(_connect()) as con, ranked._db_lock:
            cur = _current(con, run_id, token, scene_id)
            if cur is None:
                return
            con.execute("UPDATE rows_served SET hint = MAX(hint, ?) WHERE run_id = ? AND idx = ?",
                        (level, run_id, cur["idx"]))
            con.commit()
    except Exception:  # noqa: BLE001
        return


# --------------------------------------------------------------------------- finish


def finish_run(run_id: str, token: Any, moves: Any, client_score: Optional[int]) -> dict:
    with closing(_connect()) as con, ranked._db_lock:
        run = _owned_open_run(con, run_id, token)
        created_at = run["created_at"]
        served = [{"scene_id": r["scene_id"], "hint": r["hint"]} for r in
                  con.execute("SELECT * FROM rows_served WHERE run_id = ? ORDER BY idx", (run_id,))]
        checks = [{"idx": r["idx"], "board": r["board"], "passed": bool(r["passed"]), "unused": r["unused"]}
                  for r in con.execute("SELECT * FROM rows_checks WHERE run_id = ? ORDER BY seq", (run_id,))]
    scenes = [_scene(s["scene_id"]) for s in served]
    reason: Optional[str] = None
    summary: Optional[dict] = None
    try:
        summary = rows_engine.replay(scenes, moves, served, checks)
    except rows_engine.Rejected as e:
        reason = e.reason
    status = "verified" if summary else "rejected"
    finished = ranked._now()
    duration = round(max(0.0, finished - created_at), 1)
    s = summary or {}
    with closing(_connect()) as con, ranked._db_lock:
        cur = con.execute(
            "UPDATE rows_runs SET status = ?, reason = ?, finished_at = ?, duration_s = ?, score = ?, stars = ?, "
            "passed = ?, client_score = ? WHERE id = ? AND status = 'open'",
            (status, reason, finished, duration, s.get("score", 0), s.get("stars", 0), s.get("passed", 0),
             client_score, run_id))
        if cur.rowcount == 0:
            raise RankedError(tr("Ván chơi này đã được gửi kết quả.",
                                 "The result of this game has already been sent."), 409)
        con.commit()
    if summary is None:
        return {"status": "rejected", "reason": reason}
    return {"status": "verified", "score": s["score"], "stars": s["stars"], "passed": s["passed"],
            "scenes": s["scenes"], "duration_s": duration}
