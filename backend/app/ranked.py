"""Ranked Wort Rescue runs, the leaderboard and races. Contract: docs/ranked-and-race.md.

Trust model: the server never accepts a score. A run gets a server-chosen seed; the pieces are dealt from it
(``rescue_engine``), every puzzle is picked by the server (deterministically from the seed) and recorded, as
are the hints opened and the checked answers. At the end the browser sends only its list of moves and the
server replays the whole game, so the score is computed here. A move list that is not a legal game, or that
uses puzzles the server did not serve for that exact situation, is stored as ``rejected`` and never ranked.

Only a nickname and the SHA-256 of a random device id are stored, in ``ranked.sqlite`` next to the other
SQLite files on the Docker volume.
"""
from __future__ import annotations

from . import client_limits

import hmac
import os
import random
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from . import bank, dashboard_updates, play_links, player_identity, rescue_engine
from .difficulty import LEVELS
from .difficulty_upgrade import migrate_difficulties
from .i18n import tr
from .state_machine import StateMachine

RUN_MACHINE = StateMachine.define("run", {
    "open": ("verified", "rejected"),
    "verified": (),
    "rejected": (),
})

DB_PATH = Path(os.environ.get("SYNTAX_STACK_RANKED_DB", Path(os.environ.get("SYNTAX_STACK_CUSTOM_DB", Path(__file__).resolve().parents[1] / "data" / "custom.sqlite")).parent / "ranked.sqlite"))

PERIODS = ("day", "week", "all")
RUN_RATE_LIMIT = 30          # new runs per client IP per window
RACE_RATE_LIMIT = 10         # new races per client IP per window
PVP_RATE_LIMIT = 60          # quick-match / private duel / bot match requests per client IP per window
RATE_WINDOW_S = 3600
MAX_TRACKED_CLIENTS = 20_000
RUN_TTL_S = 3 * 3600         # a run must be finished within 3 hours of its start
KEEP_FINISHED_S = 90 * 24 * 3600
PVP_RATING_KEEP_S = 365 * 24 * 3600   # a device's PvP rating is forgotten after a year without a match
PVP_START_RATING = 1000
PVP_ELO_K = 32
MISAKI_LEVELS = 4                     # the Misaki ladder (docs/pvp.md section 5.2)
MISAKI_KEEP_S = 365 * 24 * 3600       # a device's ladder progress is forgotten after a year without a match
RACE_TTL_S = 7 * 24 * 3600
ROOM_RACE_TTL_S = 24 * 3600  # backstop: a room race (tournament round) goes with its room, or after 24 h at the latest
ROOM_GRACE_S = 5             # a room-race run may still serve / answer this long after the round's ends_at
ROOM_FINISH_S = 30           # ... and may still finish this long after it; later it is scored 0 as "late"
FAST_ANSWER_S = 1.5          # a correct answer faster than this (server clock) counts as "very fast" (docs/tournament.md 7)
MAX_RACE_RUNS = 30           # official runs = devices in one race
MAX_PRACTICE_RUNS = 5        # practice runs (every run after a device's first) per device per race
LEADERBOARD_SIZE = 50
MAX_SERVED_PER_RUN = 2000    # puzzles recorded per run (a legal game needs far fewer)
HISTORY_IDS = 500            # same window the browser sends as exclude_ids
HISTORY_TEMPLATES = 3        # same window as the browser's recentTemplates
VN_TZ = timezone(timedelta(hours=7))  # Asia/Ho_Chi_Minh, no daylight saving

_RUN_RE = re.compile(r"^[0-9a-f]{16}$")


class RankedError(bank.BankError):
    """An error with an explicit HTTP status; the message (Vietnamese or English, by the request) is shown to the user."""

    def __init__(self, message: str, status: int, code: Optional[str] = None):
        super().__init__(message)
        self.status = status
        self.code = code  # optional machine-readable code, sent next to ``detail`` (e.g. ``round_over``)


def _now() -> float:
    return time.time()


# --------------------------------------------------------------------------- rate limit


class _Limiter:
    def __init__(self, limit: int, message: tuple[str, str], window_s: int = RATE_WINDOW_S, *, scope="ranked"):
        """``message`` is the ``(Vietnamese, English)`` text of the 429."""
        self.limit, self.message, self.window_s = limit, message, window_s
        self.scope = scope
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def take(self, client: Optional[str]) -> None:
        key = client_limits.keys(client)
        now = _now()
        with self._lock:
            if not client_limits.take(self._hits, client_limits.buckets(key, self.limit), now, self.window_s, scope=self.scope):
                raise RankedError(tr(*self.message), 429)



_run_limiter = _Limiter(RUN_RATE_LIMIT, (
    f"Bạn đã bắt đầu {RUN_RATE_LIMIT} ván xếp hạng trong một giờ qua, đó là mức tối đa. Hãy thử lại sau.",
    f"You started {RUN_RATE_LIMIT} ranked games in the last hour, which is the maximum. Please try again later."))
_race_limiter = _Limiter(RACE_RATE_LIMIT, (
    f"Bạn đã tạo {RACE_RATE_LIMIT} cuộc đua trong một giờ qua, đó là mức tối đa. Hãy thử lại sau.",
    f"You created {RACE_RATE_LIMIT} races in the last hour, which is the maximum. Please try again later."), scope="race")


_nickname_limiter = _Limiter(60, ("Bạn đã xin quá nhiều tên trong một phút. Hãy thử lại sau.",
                                  "You asked for too many names in a minute. Please try again later."), 60, scope="nickname")
_pvp_limiter = _Limiter(PVP_RATE_LIMIT, (
    f"Bạn đã tìm trận đối kháng {PVP_RATE_LIMIT} lần trong một giờ qua, đó là mức tối đa. Hãy thử lại sau.",
    f"You searched for a duel {PVP_RATE_LIMIT} times in the last hour, which is the maximum. Please try again later."), scope="pvp")


def take_nickname_slot(client: Optional[str]) -> None:
    _nickname_limiter.take(client)


def take_pvp_slot(client: Optional[str]) -> None:
    _pvp_limiter.take(client)


def reset_rate_limits() -> None:
    _pvp_limiter.reset()
    _nickname_limiter.reset()
    _run_limiter.reset()
    _race_limiter.reset()


# --------------------------------------------------------------------------- storage

_db_lock = threading.Lock()          # also serialises writes (single process)
_db_path_cache: Optional[Path] = None
_ready: set[str] = set()


def _db_path() -> Path:
    """DB_PATH, or a file in the temp directory when its folder is not writable (read-only image)."""
    global _db_path_cache
    path = DB_PATH
    if path.exists():
        return path
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.access(path.parent, os.W_OK):
            return path
    except OSError:
        pass
    with _db_lock:
        if _db_path_cache is None:
            _db_path_cache = Path(tempfile.gettempdir()) / "syntax-stack-ranked.sqlite"
        return _db_path_cache


_SCHEMA = """
CREATE TABLE IF NOT EXISTS races (
    code TEXT PRIMARY KEY, seed INTEGER NOT NULL, level TEXT NOT NULL, created_by TEXT NOT NULL,
    created_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, kind TEXT NOT NULL, race TEXT, level TEXT NOT NULL,
    seed INTEGER NOT NULL, nickname TEXT NOT NULL, device_hash TEXT NOT NULL, created_at REAL NOT NULL,
    finished_at REAL, status TEXT NOT NULL DEFAULT 'open', reason TEXT,
    score INTEGER NOT NULL DEFAULT 0, locks INTEGER NOT NULL DEFAULT 0, mistakes INTEGER NOT NULL DEFAULT 0,
    bugs_fixed INTEGER NOT NULL DEFAULT 0, best_streak INTEGER NOT NULL DEFAULT 0,
    duration_s REAL, client_score INTEGER);
CREATE INDEX IF NOT EXISTS idx_runs_board ON runs (kind, level, status, finished_at);
CREATE INDEX IF NOT EXISTS idx_runs_race ON runs (race);
CREATE INDEX IF NOT EXISTS idx_runs_open ON runs (status, created_at);
CREATE TABLE IF NOT EXISTS served (
    run_id TEXT NOT NULL, seq INTEGER NOT NULL, puzzle_id TEXT NOT NULL, kind TEXT NOT NULL,
    req_topic TEXT, req_tier INTEGER, req_template TEXT, topic TEXT NOT NULL, template_id TEXT NOT NULL,
    hint INTEGER NOT NULL DEFAULT 0, correct INTEGER, PRIMARY KEY (run_id, seq));
CREATE INDEX IF NOT EXISTS idx_served_puzzle ON served (run_id, puzzle_id);
CREATE INDEX IF NOT EXISTS idx_served_by_puzzle ON served (puzzle_id);
CREATE TABLE IF NOT EXISTS pvp_ratings (
    device_hash TEXT PRIMARY KEY, rating INTEGER NOT NULL, games INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0, losses INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS misaki_progress (
    device_hash TEXT NOT NULL, level INTEGER NOT NULL, games INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL, PRIMARY KEY (device_hash, level));
"""


# Columns added after the first release, applied with ALTER TABLE at startup (additive, idempotent, nullable:
# old rows keep NULL and every reader accepts it; a previous build simply ignores them).
_NEW_COLUMNS = (
    ("races", "room", "TEXT"), ("races", "starts_at", "REAL"), ("races", "ends_at", "REAL"),
    ("runs", "left_count", "INTEGER"),
    ("served", "served_at", "REAL"), ("served", "answered_at", "REAL"),
)


def _add_columns(con: sqlite3.Connection) -> None:
    for table, column, kind in _NEW_COLUMNS:
        if column in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            continue
        try:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        except sqlite3.OperationalError as e:  # another process added it between the check and the ALTER
            if "duplicate column" not in str(e).lower():
                raise


def _connect() -> sqlite3.Connection:
    path = _db_path()
    con = sqlite3.connect(path, timeout=5)
    con.row_factory = sqlite3.Row
    key = str(path)
    if key not in _ready:
        with _db_lock:
            if key not in _ready:
                con.execute("PRAGMA journal_mode=WAL")
                con.executescript(_SCHEMA)
                _add_columns(con)
                with con:
                    migrate_difficulties(con, "races")
                    migrate_difficulties(con, "runs")
                _ready.add(key)
    return con


def _purge(con: sqlite3.Connection) -> None:
    """Lazy clean-up on writes: abandoned runs, old finished runs, expired races with their runs."""
    now = _now()
    # An abandoned race run is kept until its race expires: it is the device's "first run" (its official one), so
    # purging it would let the device start over with a fresh official run.
    con.execute("DELETE FROM served WHERE run_id IN (SELECT id FROM runs WHERE status = 'open' AND created_at < ?)",
                (now - RUN_TTL_S,))
    con.execute("DELETE FROM runs WHERE status = 'open' AND race IS NULL AND created_at < ?", (now - RUN_TTL_S,))
    con.execute("DELETE FROM runs WHERE status != 'open' AND finished_at < ?", (now - KEEP_FINISHED_S,))
    con.execute("DELETE FROM runs WHERE race IN (SELECT code FROM races WHERE expires_at < ?)", (now,))
    con.execute("DELETE FROM races WHERE expires_at < ?", (now,))
    con.execute("DELETE FROM served WHERE run_id NOT IN (SELECT id FROM runs)")
    con.execute("DELETE FROM pvp_ratings WHERE updated_at < ?", (now - PVP_RATING_KEEP_S,))
    con.execute("DELETE FROM misaki_progress WHERE updated_at < ?", (now - MISAKI_KEEP_S,))


# --------------------------------------------------------------------------- races (create / read)


def _load_race(con: sqlite3.Connection, code: str) -> sqlite3.Row:
    """A public race. A room race (tournament round) is not public: it answers 404 like an unknown code."""
    code = play_links.invite_code(code)
    row = (con.execute("SELECT * FROM races WHERE code = ?", (code,)).fetchone()
           if code else None)
    if row is None or row["room"] is not None:
        raise RankedError(tr("Không tìm thấy cuộc đua này.",
                      "This race was not found."), 404)
    if row["expires_at"] < _now():
        raise RankedError(tr("Cuộc đua này đã hết hạn (7 ngày sau khi tạo).",
                      "This race has expired (7 days after it was created)."), 410)
    return row


def create_race(level: str, nickname: str, device_id: str, client: Optional[str]) -> dict:
    nickname, _ = player_identity.generated_player(nickname, device_id)
    _race_limiter.take(client_limits.identity(client, device_id))
    now = _now()
    seed = secrets.randbits(32)  # kept on the server: the seed is only handed out when a run starts
    with closing(_connect()) as con, _db_lock:
        _purge(con)
        for _ in range(20):
            code = play_links.new_code()
            try:
                con.execute("INSERT INTO races (code, seed, level, created_by, created_at, expires_at) "
                            "VALUES (?,?,?,?,?,?)",
                            (code, seed, level, nickname, now, now + RACE_TTL_S))
                break
            except sqlite3.IntegrityError:
                continue
        else:  # pragma: no cover
            raise RankedError(tr("Không tạo được cuộc đua, hãy thử lại.",
                      "Could not create the race, please try again."), 503)
        con.commit()
    return {"code": code, "level": level}


def _race_results(con: sqlite3.Connection, code: str, device_hash: Optional[str] = None) -> list[dict]:
    """Official runs only: the first run each device started in the race, when it finished verified."""
    rows = con.execute(
        """WITH first AS (
               SELECT *, ROW_NUMBER() OVER (PARTITION BY device_hash ORDER BY created_at ASC, rowid ASC) AS rn
               FROM runs WHERE race = ? AND kind = 'race')
           SELECT nickname, device_hash, score, locks, mistakes, duration_s, finished_at FROM first
           WHERE rn = 1 AND status = 'verified'
           ORDER BY score DESC, duration_s ASC, id ASC""", (code,)).fetchall()
    out = []
    for i, r in enumerate(rows, 1):
        row = {"rank": i, "nickname": r["nickname"], "score": r["score"], "locks": r["locks"],
               "mistakes": r["mistakes"], "duration_s": r["duration_s"], "finished_at": int(r["finished_at"])}
        if device_hash is not None:
            row["you"] = r["device_hash"] == device_hash  # nicknames are not unique, so mark the caller's own row
        out.append(row)
    return out


def _is_practice(con: sqlite3.Connection, run: sqlite3.Row) -> bool:
    """True when this race run is not the first one its device started in the race."""
    first = con.execute("SELECT id FROM runs WHERE race = ? AND device_hash = ? ORDER BY created_at ASC, rowid ASC "
                        "LIMIT 1", (run["race"], run["device_hash"])).fetchone()
    return first is not None and first["id"] != run["id"]


def _race_view(con: sqlite3.Connection, race: sqlite3.Row, device_hash: Optional[str] = None) -> dict:
    playing = con.execute(
        "SELECT COUNT(*) FROM runs WHERE race = ? AND status = 'open' AND created_at >= ?",
        (race["code"], _now() - RUN_TTL_S)).fetchone()[0]
    total, devices = con.execute("SELECT COUNT(*), COUNT(DISTINCT device_hash) FROM runs WHERE race = ?",
                                 (race["code"],)).fetchone()
    return {"code": race["code"], "level": race["level"], "created_by": race["created_by"],
            "created_at": int(race["created_at"]), "expires_at": int(race["expires_at"]),
            "results": _race_results(con, race["code"], device_hash), "playing": playing,
            "practice_runs": total - devices}


def race_info(code: str, device_id: Optional[str] = None) -> dict:
    """The race with its results. With a valid ``device_id`` every result row gets ``you`` (true for the
    caller's own best run); without one the field is left out."""
    device_hash = player_identity.device_hash(device_id)
    with closing(_connect()) as con:
        return _race_view(con, _load_race(con, code), device_hash)


def check_race_access(code: str) -> str:
    with closing(_connect()) as con:
        return _load_race(con, code)["code"]


# --------------------------------------------------------------------------- runs


def create_run(kind: str, level: Optional[str], nickname: str, device_id: str, race: Optional[str],
               client: Optional[str]) -> dict:
    nickname, device_hash = player_identity.generated_player(nickname, device_id)
    if kind == "race" and not race:
        raise RankedError(tr("Thiếu mã cuộc đua.",
                      "The race code is missing."), 422)
    if kind == "ranked":
        if race:
            raise RankedError(tr("Ván xếp hạng không có mã cuộc đua.",
                      "A ranked game has no race code."), 422)
        if level not in LEVELS:
            raise RankedError(tr("Thiếu cấp độ.",
                      "The level is missing."), 422)
    _run_limiter.take(client_limits.identity(client, device_id))
    run_id, token = secrets.token_hex(8), secrets.token_hex(16)
    now = _now()
    with closing(_connect()) as con, _db_lock:
        race_code, practice = None, False
        if kind == "race":
            row = _load_race(con, race)  # before the purge, so an expired race answers 410, not 404
            _purge(con)
            race_code, level, seed = row["code"], row["level"], row["seed"]
            # Only a device's first run in a race counts (official); every later one is practice.
            mine = con.execute("SELECT COUNT(*) FROM runs WHERE race = ? AND device_hash = ?",
                               (race_code, device_hash)).fetchone()[0]
            practice = mine > 0
            if not practice:
                devices = con.execute("SELECT COUNT(DISTINCT device_hash) FROM runs WHERE race = ?",
                                      (race_code,)).fetchone()[0]
                if devices >= MAX_RACE_RUNS:
                    raise RankedError(tr(f"Cuộc đua đã đủ {MAX_RACE_RUNS} người chơi.",
                      f"The race is full ({MAX_RACE_RUNS} players)."), 410)
            elif mine - 1 >= MAX_PRACTICE_RUNS:
                raise RankedError(tr(f"Bạn đã chơi lại đủ {MAX_PRACTICE_RUNS} lượt trong cuộc đua này.",
                      f"You have used all {MAX_PRACTICE_RUNS} practice runs in this race."), 409)
        else:
            _purge(con)
            seed = secrets.randbits(32)
        con.execute("INSERT INTO runs (id, token_hash, kind, race, level, seed, nickname, device_hash, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (run_id, player_identity.secret_hash(token), kind, race_code, level, seed, nickname, device_hash, now))
        con.commit()
        if race_code:
            dashboard_updates.publish("race", race_code)
    out = {"run_id": run_id, "run_token": token, "seed": seed, "level": level, "kind": kind}
    if race_code:
        out["race"] = race_code
        out["practice"] = practice
    return out


def _open_run(con: sqlite3.Connection, run_id: Any, token: Any) -> Optional[sqlite3.Row]:
    """The run when the id/token pair is valid, still open and younger than 3 hours; else None."""
    if not isinstance(run_id, str) or not _RUN_RE.match(run_id) or not isinstance(token, str) \
            or not token or len(token) > 64:
        return None
    row = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None or row["status"] != "open" or row["created_at"] < _now() - RUN_TTL_S:
        return None
    if not hmac.compare_digest(player_identity.secret_hash(token), row["token_hash"]):
        return None
    return row


ALIAS_PREFIX = "r_"


def puzzle_alias(token_hash: str, seq: int) -> str:
    """The id a scored run's browser sees for its ``seq``-th served puzzle (docs/tournament.md section 16.1): it
    names the serve, not the bank puzzle, so it cannot be looked up on the open reveal and hint endpoints.
    Derived, not stored: the run's token hash keys it, so it only resolves together with the run's credentials."""
    return ALIAS_PREFIX + hmac.digest(token_hash.encode(), f"puzzle-alias:{seq}".encode(), "sha256").hex()[:20]


def is_alias(puzzle_id: Any) -> bool:
    return isinstance(puzzle_id, str) and puzzle_id.startswith(ALIAS_PREFIX)


def resolve_alias(run_id: Any, token: Any, alias: str, *, answered_only: bool = False) -> Optional[str]:
    """The bank id behind ``alias`` for a valid open run; None for anything else.
    When ``answered_only`` is True, returns None until that serve has been answered (prevents pre-answer oracles)."""
    try:
        with closing(_connect()) as con:
            run = _open_run(con, run_id, token)
            if run is None:
                return None
            for r in con.execute("SELECT seq, puzzle_id, correct FROM served WHERE run_id = ?", (run["id"],)):
                if hmac.compare_digest(puzzle_alias(run["token_hash"], r["seq"]), alias):
                    if answered_only and r["correct"] is None:
                        return None
                    return r["puzzle_id"]
    except sqlite3.Error:
        return None
    return None


def has_answered(run_id: Any, token: Any, puzzle_id: str) -> bool:
    """Whether ``puzzle_id`` was served and already answered in this open run."""
    try:
        with closing(_connect()) as con:
            run = _open_run(con, run_id, token)
            if run is None:
                return False
            return con.execute(
                "SELECT 1 FROM served WHERE run_id = ? AND puzzle_id = ? AND correct IS NOT NULL LIMIT 1",
                (run["id"], puzzle_id)).fetchone() is not None
    except sqlite3.Error:
        return False


def _unalias_moves(moves: Any, aliases: dict[str, str]) -> Any:
    """The move log with served-puzzle aliases turned back into bank ids for the replay (bank ids pass unchanged,
    so a browser that started its run before aliases existed still finishes it)."""
    if not isinstance(moves, list) or not aliases:
        return moves
    out = []
    for m in moves:
        if isinstance(m, dict):
            m = dict(m)
            if isinstance(m.get("puzzles"), list):
                m["puzzles"] = [aliases.get(p, p) if isinstance(p, str) else p for p in m["puzzles"]]
            if isinstance(m.get("puzzle"), str):
                m["puzzle"] = aliases.get(m["puzzle"], m["puzzle"])
        out.append(m)
    return out


def _room_race(con: sqlite3.Connection, run: sqlite3.Row) -> Optional[sqlite3.Row]:
    """The room race (tournament round) a run belongs to, or None for ranked runs and public races."""
    if not run["race"]:
        return None
    row = con.execute("SELECT code, room, starts_at, ends_at FROM races WHERE code = ?", (run["race"],)).fetchone()
    return row if row is not None and row["room"] is not None else None


def _check_round_open(room: sqlite3.Row, now: float) -> None:
    if room["ends_at"] is not None and now > room["ends_at"] + ROOM_GRACE_S:
        raise RankedError(tr("Vòng thi này đã kết thúc.", "This round is over."), 410, "round_over")


def _keep_left(con: sqlite3.Connection, run_id: str, left: Any) -> None:
    """Keep the highest left-game count the browser reported for the run (a marker, never trusted for scoring)."""
    if isinstance(left, int) and not isinstance(left, bool) and left >= 0:
        con.execute("UPDATE runs SET left_count = MAX(COALESCE(left_count, 0), ?) WHERE id = ?", (left, run_id))


def serve_puzzle(run_id: Any, token: Any, *, kind: str, topic: Optional[str], tier: Optional[int],
                 template_id: Optional[str]) -> Optional[tuple[dict, str, str]]:
    """The deterministic puzzle for a valid run, the run's level and the puzzle's alias, recorded as served.

    ``None`` when the run fields are missing/invalid or the run database is unusable (the caller then
    serves a normal random puzzle). Bank errors (no matching puzzle) propagate like on a normal request.
    The client's exclude lists are ignored: the server's own history is used, which is what an honest
    client sends anyway.
    """
    if not run_id or not token:
        return None
    try:
        with closing(_connect()) as con, _db_lock:
            run = _open_run(con, run_id, token)
            if run is None:
                return None
            room = _room_race(con, run)
            now = _now()
            if room is not None:
                _check_round_open(room, now)
            cnt = con.execute("SELECT COUNT(*) FROM served WHERE run_id = ?", (run["id"],)).fetchone()[0]
            if cnt >= MAX_SERVED_PER_RUN:
                return None
            n = con.execute(
                "SELECT COUNT(*) FROM served WHERE run_id = ? AND kind = ? AND req_topic IS ? "
                "AND req_tier IS ? AND req_template IS ?", (run["id"], kind, topic, tier, template_id)).fetchone()[0]
            hist = con.execute("SELECT puzzle_id, template_id FROM served WHERE run_id = ? "
                               "ORDER BY seq DESC LIMIT ?", (run["id"], HISTORY_IDS)).fetchall()
            # Ordinary runs and races keep the exact original key (golden tests). In a room race each player's
            # own key joins it, so neighbours at the same lock see different puzzles while a retry repeats them.
            player = f"{run['device_hash']}:" if room is not None else ""
            rng = random.Random(f"{run['seed']}:{player}{kind}:{topic}:{tier}:{template_id}:{n}")
            row = bank.select_puzzle(
                kind=kind, topic=topic, tier=tier, level=run["level"], template_id=template_id,
                exclude_ids=[h["puzzle_id"] for h in hist],
                exclude_templates=[h["template_id"] for h in hist[:HISTORY_TEMPLATES]], rng=rng, exclude_types=("listen",))
            con.execute("INSERT INTO served (run_id, seq, puzzle_id, kind, req_topic, req_tier, req_template, "
                        "topic, template_id, served_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (run["id"], cnt + 1, row["id"], kind, topic, tier, template_id,
                         row["topic"], row["template_id"], now))
            con.commit()
            return row, run["level"], puzzle_alias(run["token_hash"], cnt + 1)
    except bank.BankError:  # includes RankedError: ``round_over`` must reach the client
        raise
    except Exception:  # noqa: BLE001 - recording must never break serving puzzles
        return None


def record_hint(run_id: Any, token: Any, puzzle_id: str, level: int) -> None:
    """Remember the highest hint level opened for a puzzle served in this run. Never raises."""
    if not run_id or not token:
        return
    try:
        with closing(_connect()) as con, _db_lock:
            run = _open_run(con, run_id, token)
            if run is None:
                return
            con.execute(
                "UPDATE served SET hint = MAX(hint, ?) WHERE run_id = ? AND seq = COALESCE("
                "(SELECT MIN(seq) FROM served WHERE run_id = ? AND puzzle_id = ? AND correct IS NULL), "
                "(SELECT MAX(seq) FROM served WHERE run_id = ? AND puzzle_id = ?))",
                (level, run["id"], run["id"], puzzle_id, run["id"], puzzle_id))
            con.commit()
    except Exception:  # noqa: BLE001
        return


def record_answer(run_id: Any, token: Any, puzzle_id: str, correct: bool, left: Any = None) -> None:
    """Remember the server-checked result of the first answer to a puzzle served in this run, and when it came.
    In a room race the answer is refused (``round_over``, nothing recorded) after ``ends_at + 5 s`` and ``left`` (the
    browser's left-game count) keeps its maximum. Never raises otherwise."""
    if not run_id or not token:
        return
    try:
        with closing(_connect()) as con, _db_lock:
            run = _open_run(con, run_id, token)
            if run is None:
                return
            room = _room_race(con, run)
            now = _now()
            if room is not None:
                _check_round_open(room, now)
            con.execute(
                "UPDATE served SET correct = ?, answered_at = ? WHERE run_id = ? AND correct IS NULL AND seq = "
                "(SELECT MIN(seq) FROM served WHERE run_id = ? AND puzzle_id = ? AND correct IS NULL)",
                (1 if correct else 0, now, run["id"], run["id"], puzzle_id))
            if room is not None:
                _keep_left(con, run["id"], left)
            con.commit()
    except bank.BankError:
        raise
    except Exception:  # noqa: BLE001
        return


# --------------------------------------------------------------------------- finish


def _records(con: sqlite3.Connection, run_id: str) -> list[dict]:
    out = []
    for r in con.execute("SELECT * FROM served WHERE run_id = ? ORDER BY seq", (run_id,)):
        out.append({"id": r["puzzle_id"], "seq": r["seq"], "kind": r["kind"], "req_topic": r["req_topic"],
                    "req_tier": r["req_tier"], "req_template": r["req_template"], "topic": r["topic"],
                    "template_id": r["template_id"], "hint": r["hint"],
                    "correct": None if r["correct"] is None else bool(r["correct"])})
    return out


def finish_run(run_id: str, token: str, moves: list, client_score: Optional[int], left: Any = None) -> dict:
    with closing(_connect()) as con, _db_lock:
        run = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone() \
            if _RUN_RE.match(run_id or "") else None
        if run is None:
            raise RankedError(tr("Không tìm thấy ván chơi này.",
                      "This game was not found."), 404)
        if not token or len(token) > 64 or not hmac.compare_digest(player_identity.secret_hash(token), run["token_hash"]):
            raise RankedError(tr("Sai mã ván chơi.",
                      "Wrong game token."), 403)
        if run["status"] != "open":
            raise RankedError(tr("Ván chơi này đã được gửi kết quả.",
                      "The result of this game has already been sent."), 409)
        if run["created_at"] < _now() - RUN_TTL_S:
            raise RankedError(tr("Ván chơi này đã quá 3 giờ nên không thể gửi kết quả.",
                      "This game is more than 3 hours old, so its result can no longer be sent."), 410)
        records = _records(con, run_id)
        room = _room_race(con, run)
        moves = _unalias_moves(moves, {puzzle_alias(run["token_hash"], r["seq"]): r["id"] for r in records})

    reason: Optional[str] = None
    summary: Optional[dict] = None
    if room is not None and room["ends_at"] is not None and _now() > room["ends_at"] + ROOM_FINISH_S:
        reason = "late"  # too late to count: scored 0, stored as rejected
    else:
        try:
            summary = rescue_engine.replay(run["seed"], run["level"], moves, records)
        except rescue_engine.Rejected as e:
            reason = e.reason
    status = RUN_MACHINE.require_transition(run["status"], "verified" if summary else "rejected")

    finished = _now()
    duration = round(max(0.0, finished - run["created_at"]), 1)
    s = summary or {}
    with closing(_connect()) as con, _db_lock:
        cur = con.execute(
            "UPDATE runs SET status = ?, reason = ?, finished_at = ?, duration_s = ?, score = ?, locks = ?, "
            "mistakes = ?, bugs_fixed = ?, best_streak = ?, client_score = ? WHERE id = ? AND status = 'open'",
            (status, reason, finished, duration, s.get("score", 0), s.get("locks", 0), s.get("mistakes", 0),
             s.get("bugs_fixed", 0), s.get("best_streak", 0), client_score, run_id))
        if cur.rowcount == 0:
            raise RankedError(tr("Ván chơi này đã được gửi kết quả.",
                      "The result of this game has already been sent."), 409)
        if room is not None:
            _keep_left(con, run_id, left)
        con.commit()
        if run["race"] and room is None:  # a room race has no public page to refresh
            dashboard_updates.publish("race", run["race"])
        if summary is None:
            return {"status": "rejected", "reason": reason}
        out = {"status": "verified", "score": s["score"], "locks": s["locks"], "mistakes": s["mistakes"],
               "bugs_fixed": s["bugs_fixed"], "best_streak": s["best_streak"], "duration_s": duration,
               "rank": None}
        if run["kind"] == "ranked":
            if s["score"] > 0:
                ranks = {p: _rank_of(con, run["level"], p, run["device_hash"]) for p in PERIODS}
                out["rank"] = {p: (v["rank"] if v else None) for p, v in ranks.items()}
        elif room is not None:
            out["practice"] = False  # which attempt counts is decided by the tournament tables, not here
        else:
            race = con.execute("SELECT * FROM races WHERE code = ?", (run["race"],)).fetchone()
            practice = _is_practice(con, run)
            out["practice"] = practice
            if race is not None:
                out["race"] = {**_race_view(con, race, run["device_hash"]), "practice": practice}
        return out


# --------------------------------------------------------------------------- room races (docs/tournament.md)
#
# A room race is one tournament round. rooms.py creates it, starts a run per attempt and copies the result back. It
# is never listed (``GET /api/races``), never ranked, and not limited by MAX_RACE_RUNS or the first-run-is-official
# rule: which attempt counts is decided by the tournament tables.


def create_room_race(room: str, level: str, starts_at: float, ends_at: float) -> dict:
    """A new room race with its own seed, for one round. ``{"race_code", "seed"}``."""
    if not room or level not in LEVELS:
        raise ValueError("a room race needs a room code and a valid level")
    seed = secrets.randbits(32)
    now = _now()
    with closing(_connect()) as con, _db_lock:
        _purge(con)
        for _ in range(20):
            code = play_links.new_code()
            try:
                con.execute("INSERT INTO races (code, seed, level, created_by, created_at, expires_at, room, "
                            "starts_at, ends_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (code, seed, level, "tournament", now, now + ROOM_RACE_TTL_S, room, starts_at, ends_at))
                break
            except sqlite3.IntegrityError:
                continue
        else:  # pragma: no cover
            raise RankedError(tr("Không tạo được cuộc đua, hãy thử lại.",
                      "Could not create the race, please try again."), 503)
        con.commit()
    return {"race_code": code, "seed": seed}


def set_room_race_window(race_code: str, starts_at: float, ends_at: float) -> None:
    """Move a round's window (the teacher ends it early: ``ends_at`` becomes now). Deadlines follow at once."""
    with closing(_connect()) as con, _db_lock:
        con.execute("UPDATE races SET starts_at = ?, ends_at = ? WHERE code = ? AND room IS NOT NULL",
                    (starts_at, ends_at, race_code))
        con.commit()


def create_room_run(race_code: str, player_id: str, nickname: str) -> dict:
    """Start one attempt of a room player. The player is the SHA-256 of the room ``player_id`` (stored as the run's
    ``device_hash``, which also keys the puzzle draw); no device id, nickname check or ``/api/runs`` limit applies.
    ``{"run_id", "run_token", "seed", "level"}``."""
    run_id, token = secrets.token_hex(8), secrets.token_hex(16)
    now = _now()
    with closing(_connect()) as con, _db_lock:
        race = con.execute("SELECT * FROM races WHERE code = ? AND room IS NOT NULL", (race_code,)).fetchone()
        if race is None or race["expires_at"] < now:
            raise RankedError(tr("Không tìm thấy vòng thi này.", "This round was not found."), 404)
        _purge(con)
        con.execute("INSERT INTO runs (id, token_hash, kind, race, level, seed, nickname, device_hash, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (run_id, player_identity.secret_hash(token), "race", race["code"], race["level"], race["seed"],
                     nickname, player_identity.secret_hash(player_id), now))
        con.commit()
    return {"run_id": run_id, "run_token": token, "seed": race["seed"], "level": race["level"]}


def room_run_result(run_id: str) -> Optional[dict]:
    """The state of a room-race run for the tournament tables: ``{verdict, reason, score, locks, mistakes,
    bugs_fixed, left, fast, finished_at}``. ``verdict`` is ``open``, ``verified`` or ``rejected`` (``reason``
    ``late`` for a finish after the window); while open every field but ``left`` and ``fast`` (live counts) is None.
    None for an unknown run or one that is not in a room race."""
    with closing(_connect()) as con:
        run = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone() if _RUN_RE.match(run_id or "") else None
        if run is None or _room_race(con, run) is None:
            return None
        fast = con.execute(
            "SELECT COUNT(*) FROM served WHERE run_id = ? AND correct = 1 AND served_at IS NOT NULL "
            "AND answered_at IS NOT NULL AND answered_at - served_at < ?", (run_id, FAST_ANSWER_S)).fetchone()[0]
    done = run["status"] != "open"
    return {"verdict": run["status"], "reason": run["reason"],
            "score": run["score"] if done else None, "locks": run["locks"] if done else None,
            "mistakes": run["mistakes"] if done else None, "bugs_fixed": run["bugs_fixed"] if done else None,
            "left": run["left_count"] or 0, "fast": fast,
            "finished_at": run["finished_at"] if done else None}


def room_runs_status(run_ids) -> dict[str, dict]:
    """``room_run_result`` for many runs in two or three queries, plus ``served`` (puzzles served to the run). The ids
    come from the tournament tables, so they are not checked to be room runs; unknown ids are left out."""
    ids = [i for i in dict.fromkeys(run_ids or ()) if isinstance(i, str) and _RUN_RE.match(i)]
    out: dict[str, dict] = {}
    with closing(_connect()) as con:
        for at in range(0, len(ids), 400):
            chunk = ids[at:at + 400]
            marks = ",".join("?" * len(chunk))
            for run in con.execute(f"SELECT * FROM runs WHERE id IN ({marks})", chunk):
                done = run["status"] != "open"
                out[run["id"]] = {
                    "verdict": run["status"], "reason": run["reason"],
                    "score": run["score"] if done else None, "locks": run["locks"] if done else None,
                    "mistakes": run["mistakes"] if done else None, "bugs_fixed": run["bugs_fixed"] if done else None,
                    "left": run["left_count"] or 0, "fast": 0, "served": 0,
                    "finished_at": run["finished_at"] if done else None}
            for r in con.execute(
                    f"SELECT run_id, COUNT(*) AS n, SUM(correct = 1 AND served_at IS NOT NULL AND answered_at IS NOT NULL "
                    f"AND answered_at - served_at < ?) AS fast FROM served WHERE run_id IN ({marks}) GROUP BY run_id",
                    [FAST_ANSWER_S, *chunk]):
                out[r["run_id"]]["served"], out[r["run_id"]]["fast"] = r["n"], r["fast"] or 0
    return out


def purge_room_races(race_codes) -> int:
    """Delete room races with their runs and served rows (the room was purged). Returns the races deleted."""
    codes = [c for c in race_codes or () if isinstance(c, str)]
    if not codes:
        return 0
    marks = ",".join("?" * len(codes))
    with closing(_connect()) as con, _db_lock:
        con.execute(f"DELETE FROM served WHERE run_id IN (SELECT id FROM runs WHERE race IN "
                    f"(SELECT code FROM races WHERE room IS NOT NULL AND code IN ({marks})))", codes)
        con.execute(f"DELETE FROM runs WHERE race IN (SELECT code FROM races WHERE room IS NOT NULL "
                    f"AND code IN ({marks}))", codes)
        n = con.execute(f"DELETE FROM races WHERE room IS NOT NULL AND code IN ({marks})", codes).rowcount
        con.commit()
    return n


def _same_puzzle_as_run(con: sqlite3.Connection, run_id: Any, token: Any, puzzle_id: str) -> bool:
    run = _open_run(con, run_id, token)
    return run is not None and con.execute("SELECT 1 FROM served WHERE run_id = ? AND puzzle_id = ?",
                                           (run["id"], puzzle_id)).fetchone() is not None


def guard_live_round(puzzle_id: str, run_id: Any = None, token: Any = None) -> None:
    """409 when ``puzzle_id`` was served in a run of a room race whose window is live (``starts_at`` until
    ``ends_at + 30 s``): the open reveal and hint endpoints must not give its answer away. A caller holding a valid
    run that was served this very puzzle is the player in the round and is let through. Never raises otherwise."""
    try:
        now = _now()
        with closing(_connect()) as con:
            live = con.execute(
                "SELECT 1 FROM served s JOIN runs r ON r.id = s.run_id JOIN races a ON a.code = r.race "
                "WHERE s.puzzle_id = ? AND a.room IS NOT NULL AND a.starts_at <= ? AND ? <= a.ends_at + ? LIMIT 1",
                (puzzle_id, now, now, ROOM_FINISH_S)).fetchone()
            if live is None or (run_id and token and _same_puzzle_as_run(con, run_id, token, puzzle_id)):
                return
    except Exception:  # noqa: BLE001 - a lookup problem must never break the open endpoints
        return
    raise RankedError(tr("Câu đố này đang nằm trong một vòng giải đấu trực tiếp.",
                         "This puzzle is in a live tournament round."), 409)


# --------------------------------------------------------------------------- leaderboard


def period_start(period: str, now: Optional[float] = None) -> float:
    """Start of the current Vietnam-time day or week (Monday) as a Unix timestamp; 0 for ``all``."""
    if period == "all":
        return 0.0
    dt = datetime.fromtimestamp(_now() if now is None else now, VN_TZ).replace(hour=0, minute=0, second=0,
                                                                              microsecond=0)
    if period == "week":
        dt -= timedelta(days=dt.weekday())
    return dt.timestamp()


_BEST = """WITH best AS (
    SELECT id, nickname, device_hash, score, locks, finished_at,
           ROW_NUMBER() OVER (PARTITION BY device_hash ORDER BY score DESC, finished_at ASC, id ASC) AS rn
    FROM runs WHERE kind = 'ranked' AND status = 'verified' AND level = ? AND finished_at >= ? AND score > 0)
"""


def _rank_of(con: sqlite3.Connection, level: str, period: str, device_hash: str) -> Optional[dict]:
    since = period_start(period)
    mine = con.execute(_BEST + "SELECT * FROM best WHERE rn = 1 AND device_hash = ?",
                       (level, since, device_hash)).fetchone()
    if mine is None:
        return None
    ahead = con.execute(
        _BEST + "SELECT COUNT(*) FROM best WHERE rn = 1 AND (score > ? OR (score = ? AND "
        "(finished_at < ? OR (finished_at = ? AND id < ?))))",
        (level, since, mine["score"], mine["score"], mine["finished_at"], mine["finished_at"], mine["id"])
    ).fetchone()[0]
    return {"rank": ahead + 1, "score": mine["score"]}


def leaderboard(level: str, period: str, device_id: Optional[str] = None) -> dict:
    with closing(_connect()) as con:
        rows = con.execute(
            _BEST + "SELECT nickname, score, locks, finished_at FROM best WHERE rn = 1 "
            "ORDER BY score DESC, finished_at ASC, id ASC LIMIT ?",
            (level, period_start(period), LEADERBOARD_SIZE)).fetchall()
        you = None
        if device_hash := player_identity.device_hash(device_id):
            you = _rank_of(con, level, period, device_hash)
    entries = [{"rank": i, "nickname": r["nickname"], "score": r["score"], "locks": r["locks"],
                "at": int(r["finished_at"])} for i, r in enumerate(rows, 1)]
    return {"level": level, "period": period, "entries": entries, "you": you}


# --------------------------------------------------------------------------- PvP rating (Elo, docs/pvp.md section 6)


def pvp_rating(device_hash: Optional[str]) -> int:
    """The Elo rating of a device (1000 until its first rated match). Never raises."""
    if not device_hash:
        return PVP_START_RATING
    try:
        with closing(_connect()) as con:
            row = con.execute("SELECT rating FROM pvp_ratings WHERE device_hash = ?", (device_hash,)).fetchone()
        return row["rating"] if row else PVP_START_RATING
    except Exception:  # noqa: BLE001 - a rating must never break a lobby
        return PVP_START_RATING


def pvp_apply_result(hash_a: str, hash_b: str, score_a: float) -> Optional[tuple[tuple[int, int], tuple[int, int]]]:
    """Update both devices after a human-vs-human match (``score_a``: 1 win, 0.5 draw, 0 loss for A). Returns
    ``((before_a, after_a), (before_b, after_b))``, or None when the rating database is unusable."""
    try:
        with closing(_connect()) as con, _db_lock:
            ra = _rating_row(con, hash_a)
            rb = _rating_row(con, hash_b)
            exp_a = 1 / (1 + 10 ** ((rb - ra) / 400))
            new_a = ra + round(PVP_ELO_K * (score_a - exp_a))
            new_b = rb + round(PVP_ELO_K * ((1 - score_a) - (1 - exp_a)))
            now = _now()
            for h, before, after, won, lost in ((hash_a, ra, new_a, score_a == 1, score_a == 0),
                                                (hash_b, rb, new_b, score_a == 0, score_a == 1)):
                con.execute(
                    "INSERT INTO pvp_ratings (device_hash, rating, games, wins, losses, updated_at) "
                    "VALUES (?,?,1,?,?,?) ON CONFLICT(device_hash) DO UPDATE SET rating = excluded.rating, "
                    "games = games + 1, wins = wins + excluded.wins, losses = losses + excluded.losses, "
                    "updated_at = excluded.updated_at", (h, after, int(won), int(lost), now))
            con.commit()
        return (ra, new_a), (rb, new_b)
    except Exception:  # noqa: BLE001
        return None


def _rating_row(con: sqlite3.Connection, device_hash: str) -> int:
    row = con.execute("SELECT rating FROM pvp_ratings WHERE device_hash = ?", (device_hash,)).fetchone()
    return row["rating"] if row else PVP_START_RATING


# --------------------------------------------------------------------------- Misaki ladder (docs/pvp.md section 5.2)


def _unlocked(wins: dict[int, int]) -> int:
    """Level 1 is always open; beating level n opens n + 1 (up to the last one)."""
    beaten = [lv for lv, n in wins.items() if n > 0]
    return min(MISAKI_LEVELS, max(beaten, default=0) + 1)


def misaki_progress(device_hash: Optional[str]) -> dict:
    """``{"unlocked": n, "wins": {"1": k, ...}, "games": {"1": k, ...}}`` for a device (all four levels listed).
    Never raises: an unusable database reads as a fresh device (level 1 only)."""
    wins = {lv: 0 for lv in range(1, MISAKI_LEVELS + 1)}
    games = dict(wins)
    if device_hash:
        try:
            with closing(_connect()) as con:
                for row in con.execute("SELECT level, games, wins FROM misaki_progress WHERE device_hash = ?",
                                       (device_hash,)):
                    if row["level"] in wins:
                        wins[row["level"]], games[row["level"]] = row["wins"], row["games"]
        except Exception:  # noqa: BLE001 - progress must never break a lobby
            pass
    return {"unlocked": _unlocked(wins), "wins": {str(k): v for k, v in wins.items()},
            "games": {str(k): v for k, v in games.items()}}


def misaki_unlocked(device_hash: Optional[str]) -> int:
    return misaki_progress(device_hash)["unlocked"]


def misaki_record(device_hash: Optional[str], level: int, won: bool) -> Optional[int]:
    """Count a finished normal (non-training) match against Misaki ``level``. Returns the level this win newly
    unlocked (``level + 1``), or None. Never raises."""
    if not device_hash or not 1 <= level <= MISAKI_LEVELS:
        return None
    try:
        with closing(_connect()) as con, _db_lock:
            before = misaki_progress(device_hash)["unlocked"]
            con.execute(
                "INSERT INTO misaki_progress (device_hash, level, games, wins, updated_at) VALUES (?,?,1,?,?) "
                "ON CONFLICT(device_hash, level) DO UPDATE SET games = games + 1, wins = wins + excluded.wins, "
                "updated_at = excluded.updated_at", (device_hash, level, int(won), _now()))
            con.commit()
        after = misaki_progress(device_hash)["unlocked"]
        return after if after > before else None
    except Exception:  # noqa: BLE001
        return None
