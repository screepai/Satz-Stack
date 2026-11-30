"""Opaque browser progress, addressed only by a hashed bearer code."""
from __future__ import annotations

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

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from . import bank, custom, rooms
from .i18n import tr

DB_PATH = Path(os.environ.get("SATZ_SYNC_DB", custom.DB_PATH.with_name("sync.sqlite")))
TTL_S = 180 * 24 * 3600
MAX_DATA_BYTES = 256 * 1024
# Allow JSON unicode escapes and the request envelope, while bounding streamed input too.
MAX_BODY_BYTES = 6 * MAX_DATA_BYTES + 1024
CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
RATE_WINDOW_S = 3600
MAX_TRACKED_CLIENTS = 20_000
LIMITS = {"create": 5, "failed": 20, "write": 120}
_rate_lock = threading.Lock()
_hits: dict[tuple[str, str], list[float]] = {}
_db_lock = threading.Lock()
_db_path_cache = None


class SyncError(bank.BankError):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def _now() -> float:
    return time.time()


def reset_rate_limits() -> None:
    with _rate_lock:
        _hits.clear()


def _take_slot(action: str, client: str, *, record: bool = True) -> None:
    now = _now()
    key = (action, rooms.client_key(client))
    with _rate_lock:
        if len(_hits) > MAX_TRACKED_CLIENTS:
            for old in [k for k, v in _hits.items() if not v or v[-1] <= now - RATE_WINDOW_S]:
                del _hits[old]
        recent = [t for t in _hits.get(key, []) if t > now - RATE_WINDOW_S]
        if len(recent) >= LIMITS[action]:
            raise SyncError(tr("Bạn đã đạt giới hạn đồng bộ trong một giờ. Hãy thử lại sau.",
                               "You reached the hourly sync limit. Please try again later."), 429)
        if record:
            recent.append(now)
        if recent:
            _hits[key] = recent


def _db_path() -> Path:
    global _db_path_cache
    if DB_PATH.exists():
        return DB_PATH
    try:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        if os.access(DB_PATH.parent, os.W_OK):
            return DB_PATH
    except OSError:
        pass
    with _db_lock:
        if _db_path_cache is None:
            _db_path_cache = Path(tempfile.gettempdir()) / "syntax-stack-sync.sqlite"
        return _db_path_cache


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(_db_path(), timeout=5)
    con.row_factory = sqlite3.Row
    with _db_lock:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("""CREATE TABLE IF NOT EXISTS sync_progress (
            code_hash TEXT PRIMARY KEY, data TEXT NOT NULL, version INTEGER NOT NULL,
            updated_at INTEGER NOT NULL, last_access REAL NOT NULL)""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_sync_last_access ON sync_progress (last_access)")
    return con


def _normalize_code(code: str) -> str:
    return re.sub(r"[-\s]", "", code).upper().translate(str.maketrans({"O": "0", "I": "1", "L": "1"}))


def _serialize(data) -> str:
    if not isinstance(data, dict):
        raise SyncError(tr("Dữ liệu đồng bộ phải là một đối tượng JSON.",
                           "Sync data must be a JSON object."), 422)
    try:
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        size = len(encoded.encode("utf-8"))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise SyncError(tr("Dữ liệu JSON không hợp lệ.", "Invalid JSON data."), 422)
    if size > MAX_DATA_BYTES:
        raise SyncError(tr("Dữ liệu đồng bộ vượt quá 256 KB.", "Sync data exceeds 256 KB."), 413)
    return encoded


def _copy(row) -> dict:
    return {"data": json.loads(row["data"]), "version": row["version"], "updated_at": row["updated_at"]}


def _purge(con) -> None:
    con.execute("DELETE FROM sync_progress WHERE last_access < ?", (_now() - TTL_S,))


def create(data, client: str) -> dict:
    encoded = _serialize(data)
    _take_slot("create", client)
    _take_slot("write", client)
    now = _now()
    with closing(_connect()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        _purge(con)
        for _ in range(20):
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
            try:
                con.execute("INSERT INTO sync_progress VALUES (?,?,1,?,?)",
                            (rooms._hash(code), encoded, int(now), now))
                break
            except sqlite3.IntegrityError:
                continue
        else:  # pragma: no cover - random 60-bit collisions
            raise SyncError(tr("Không tạo được mã đồng bộ. Hãy thử lại.",
                               "Could not create a sync code. Please try again."), 503)
    return {"code": "-".join(code[i:i + 4] for i in range(0, 12, 4)), "version": 1, "updated_at": int(now)}


def access(code: str, client: str, *, method: str = "GET", data=None, base_version=None) -> tuple[dict, int]:
    encoded = _serialize(data) if method == "PUT" else None
    _take_slot("failed", client, record=False)
    if method != "GET":
        _take_slot("write", client)
    normalized = _normalize_code(code)
    with closing(_connect()) as con, con:
        # Reads refresh expiry; serialize the compare-and-save across processes as well as threads.
        con.execute("BEGIN IMMEDIATE")
        _take_slot("failed", client, record=False)
        _purge(con)
        row = con.execute("SELECT * FROM sync_progress WHERE code_hash = ?", (rooms._hash(normalized),)).fetchone() \
            if re.fullmatch(rf"[{CODE_ALPHABET}]{{12}}", normalized) else None
        if row is None:
            _take_slot("failed", client)
            con.commit()  # persist expiry cleanup even on a failed lookup
            raise SyncError(tr("Không tìm thấy mã đồng bộ này.", "This sync code was not found."), 404)
        if method == "DELETE":
            con.execute("DELETE FROM sync_progress WHERE code_hash = ?", (row["code_hash"],))
            return {}, 204
        if method == "PUT" and base_version != row["version"]:
            con.execute("UPDATE sync_progress SET last_access = ? WHERE code_hash = ?", (_now(), row["code_hash"]))
            return _copy(row), 409
        now = _now()
        if method == "PUT":
            con.execute("UPDATE sync_progress SET data = ?, version = version + 1, updated_at = ?, last_access = ? "
                        "WHERE code_hash = ?", (encoded, int(now), now, row["code_hash"]))
            return {"version": row["version"] + 1, "updated_at": int(now)}, 200
        con.execute("UPDATE sync_progress SET last_access = ? WHERE code_hash = ?", (now, row["code_hash"]))
        return _copy(row), 200


def _client(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")


async def _payload(request: Request, *, update: bool = False) -> dict:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise SyncError(tr("Yêu cầu quá lớn.", "The request is too large."), 413)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise SyncError(tr("Yêu cầu quá lớn.", "The request is too large."), 413)
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError, RecursionError):
        raise SyncError(tr("Dữ liệu JSON không hợp lệ.", "Invalid JSON data."), 422)
    if not isinstance(payload, dict) or "data" not in payload:
        raise SyncError(tr("Yêu cầu phải chứa dữ liệu đồng bộ trong trường data.",
                           "The request must contain sync data in the data field."), 422)
    if update and (type(payload.get("base_version")) is not int or payload["base_version"] < 1):
        raise SyncError(tr("base_version phải là số nguyên dương.", "base_version must be a positive integer."), 422)
    return payload


async def sync_create(request: Request):
    payload = await _payload(request)
    return await run_in_threadpool(create, payload["data"], _client(request))


def sync_get(code: str, request: Request):
    result, status = access(code, _client(request))
    return JSONResponse(result, status_code=status)


async def sync_put(code: str, request: Request):
    payload = await _payload(request, update=True)
    result, status = await run_in_threadpool(access, code, _client(request), method="PUT",
                                           data=payload["data"], base_version=payload["base_version"])
    return JSONResponse(result, status_code=status)


def sync_delete(code: str, request: Request):
    access(code, _client(request), method="DELETE")
    return Response(status_code=204)


def register_routes(app: FastAPI) -> None:
    app.add_api_route("/api/sync", sync_create, methods=["POST"])
    app.add_api_route("/api/sync/{code}", sync_get, methods=["GET"])
    app.add_api_route("/api/sync/{code}", sync_put, methods=["PUT"])
    app.add_api_route("/api/sync/{code}", sync_delete, methods=["DELETE"], status_code=204)
