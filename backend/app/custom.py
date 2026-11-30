"""Sentence-based custom German puzzles, stored separately with a 30-day TTL."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Optional

from . import bank, custom_gen, i18n, rows
from .i18n import tr

DB_PATH = Path(os.environ.get("SYNTAX_STACK_CUSTOM_DB",
                              Path(__file__).resolve().parents[1] / "data" / "custom.sqlite"))
TTL_S = 30 * 24 * 3600
RATE_LIMIT = 10             # new sets per client per window
RATE_WINDOW_S = 3600
MAX_TRACKED_CLIENTS = 20_000

_PUZZLE_ID = re.compile(r"^c-([a-z2-7]{8})-(\d{1,2})$")
_SET_ID = re.compile(r"^[a-z2-7]{8}$")


class CustomError(bank.BankError):
    """An error with an explicit HTTP status; the message (Vietnamese or English, by the request) is shown to the
    learner."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def _now() -> float:
    return time.time()


def is_custom_id(puzzle_id: str) -> bool:
    return puzzle_id.startswith("c-")


# --------------------------------------------------------------------------- rate limit

_rate_lock = threading.Lock()
_hits: dict[str, list[float]] = {}


def client_key(client: Optional[str]) -> str:
    return hashlib.sha256(("syntax-stack-custom:" + (client or "unknown")).encode()).hexdigest()[:16]


def reset_rate_limits() -> None:
    with _rate_lock:
        _hits.clear()


def _take_slot(key: str) -> None:
    """Record one creation for ``key`` or raise 429 when it already made ``RATE_LIMIT`` in the window."""
    now = _now()
    with _rate_lock:
        if len(_hits) > MAX_TRACKED_CLIENTS:
            for k in [k for k, v in _hits.items() if not v or v[-1] < now - RATE_WINDOW_S]:
                del _hits[k]
        recent = [t for t in _hits.get(key, []) if t > now - RATE_WINDOW_S]
        if len(recent) >= RATE_LIMIT:
            _hits[key] = recent
            raise CustomError(
                tr(f"Bạn đã tạo {RATE_LIMIT} bộ câu đố trong một giờ qua, đó là mức tối đa. Hãy thử lại sau.",
                   f"You made {RATE_LIMIT} puzzle sets in the last hour, which is the maximum. Please try again later."),
                429)
        recent.append(now)
        _hits[key] = recent


# --------------------------------------------------------------------------- storage

_db_path_cache: Optional[Path] = None
_db_lock = threading.Lock()


def _db_path() -> Path:
    """DB_PATH, or a file in the temp directory when the data directory is not writable (read-only image)."""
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
            _db_path_cache = Path(tempfile.gettempdir()) / "syntax-stack-custom.sqlite"
        return _db_path_cache


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(_db_path(), timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS custom_sets (
        id TEXT PRIMARY KEY,
        created_at REAL NOT NULL,
        source_code TEXT NOT NULL,
        client_hash TEXT NOT NULL,
        meta TEXT NOT NULL,
        puzzles TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_custom_sets_created ON custom_sets (created_at)")
    return con


def purge_expired() -> int:
    """Delete sets older than 30 days; returns how many were removed."""
    with closing(_connect()) as con:
        cur = con.execute("DELETE FROM custom_sets WHERE created_at < ?", (_now() - TTL_S,))
        con.commit()
        return cur.rowcount


def _new_set_id() -> str:
    return base64.b32encode(secrets.token_bytes(5)).decode("ascii").lower()  # 5 bytes -> 8 chars, no padding


def _load_set(set_id: str) -> dict:
    if not _SET_ID.match(set_id):
        raise CustomError(tr("Không tìm thấy bộ câu đố này.", "This puzzle set was not found."), 404)
    with closing(_connect()) as con:
        r = con.execute("SELECT * FROM custom_sets WHERE id = ?", (set_id,)).fetchone()
    if r is None or r["created_at"] < _now() - TTL_S:
        raise CustomError(tr("Không tìm thấy bộ câu đố này, có thể nó đã hết hạn (30 ngày).",
                             "This puzzle set was not found, it may have expired (30 days)."), 404)
    meta, puzzles = json.loads(r["meta"]), json.loads(r["puzzles"])
    # The same database may still contain sets from the retired Python feature.
    if "text" not in meta or any(p["data"].get("lang") != "de" for p in puzzles):
        raise CustomError(tr("Không tìm thấy bộ câu đố này.", "This puzzle set was not found."), 404)
    return {"id": r["id"], "meta": meta, "puzzles": puzzles}


# --------------------------------------------------------------------------- public API


def _view(set_id: str, meta: dict, puzzles: list[dict], level: str, *, with_source: bool) -> dict:
    # Only the creator sees the source sentence, which answers every puzzle.
    return {
        "id": set_id, "topic": meta["topic"],
        "rows_level": f"c-{set_id}" if meta.get("rows") else None,
        "text": meta["text"] if with_source else None,
        "sentences": meta.get("sentences", [meta["text"]]) if with_source else None,
        "puzzles": [bank.public_puzzle(p, level) for p in puzzles],
        "skipped": [{"type": sk["type"], "sentence": sk.get("sentence", 1), "reason": i18n.pick(sk, "reason")} for sk in meta["skipped"]],
    }


def create_set(text: str, level: str, client: Optional[str], *, from_misaki: bool = False) -> dict:
    try:
        generated, skipped, topic, sentence = custom_gen.make_puzzles(text)
    except custom_gen.InvalidSource as exc:
        raise CustomError(tr(str(exc), exc.en), 422) from None
    if not generated:
        raise CustomError(tr("Chưa thể tạo câu đố từ câu này.",
                             "Can't make puzzles from this sentence yet."), 422)
    key = client_key(client)
    _take_slot(key)
    set_id = _new_set_id()
    puzzles = [{**p, "id": f"c-{set_id}-{n}"} for n, p in enumerate(generated, 1)]
    meta = {"topic": topic, "text": sentence, "sentences": sentence.splitlines(), "skipped": skipped,
            "from_misaki": from_misaki}
    try:
        scene = custom_gen.make_set_rows(meta["sentences"], topic)
        scene["id"] = f"c-{set_id}"
        scene.pop("_tokens", None)
        meta["rows"] = scene
    except Exception:
        skipped.append(dict(type="rows", sentence=1, reason="Chưa thể tạo màn ghép câu cho câu này.",
                            reason_en="Can't build a Rows scene for this sentence yet."))
    with closing(_connect()) as con:
        con.execute("DELETE FROM custom_sets WHERE created_at < ?", (_now() - TTL_S,))
        con.execute("INSERT INTO custom_sets VALUES (?,?,?,?,?,?)",
                    (set_id, _now(), sentence, key, json.dumps(meta, ensure_ascii=False),
                     json.dumps(puzzles, ensure_ascii=False)))
        con.commit()
    return _view(set_id, meta, puzzles, level, with_source=True)


def get_set(set_id: str, level: str) -> dict:
    s = _load_set(set_id)
    return _view(s["id"], s["meta"], s["puzzles"], level, with_source=False)


def misaki_puzzles(set_id: str) -> dict[str, dict]:
    s = _load_set(set_id)
    if not s["meta"].get("from_misaki"):
        raise CustomError(tr("Misaki không nhận xét bộ câu đố tự tạo.",
                             "Misaki doesn't review custom puzzle sets."), 422)
    return {p["id"]: p for p in s["puzzles"]}


def get_rows_level(level_id: str) -> dict:
    if re.fullmatch(r"c-[a-z2-7]{8}", level_id):
        try:
            scene = _load_set(level_id[2:])["meta"].get("rows")
            if scene:
                return rows._prepare(scene)
        except CustomError:
            pass
    raise rows.LevelNotFound(tr("Không tìm thấy màn này.", "This level was not found."))


def get_puzzle(puzzle_id: str) -> dict:
    """The stored puzzle row (with answers). Same shape as ``bank.get_puzzle``."""
    m = _PUZZLE_ID.match(puzzle_id)
    if not m:
        raise CustomError(tr(f"Không tìm thấy câu đố '{puzzle_id}'.", f"Puzzle '{puzzle_id}' was not found."), 404)
    for p in _load_set(m.group(1))["puzzles"]:
        if p["id"] == puzzle_id:
            return p
    raise CustomError(tr(f"Không tìm thấy câu đố '{puzzle_id}'.", f"Puzzle '{puzzle_id}' was not found."), 404)

