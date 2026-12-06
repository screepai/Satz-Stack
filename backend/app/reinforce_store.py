"""Privacy-first anonymized reinforcement telemetry & verified drill store (Levels 3 & 4).

Strict invariant: ZERO PII. Only whitelisted structural enums (grammar keys, checker error groups,
strategy names, surface modes, booleans, latency/step counts, and playbook version tags) are ever
persisted. Raw learner messages, names, IPs, emails, and device IDs are never accepted or stored.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Optional

import yaml

from . import client_limits, store
from .diagnostics import FEEDBACK_GROUPS
from .grammar import KEYS
from .misaki_reinforcement import MODES, STRATEGY_SET

logger = logging.getLogger(__name__)

def _default_db_path() -> Path:
    if explicit := os.environ.get("SYNTAX_STACK_REINFORCE_DB"):
        return Path(explicit)
    if custom_db := os.environ.get("SYNTAX_STACK_CUSTOM_DB"):
        return Path(custom_db).with_name("reinforce.sqlite")
    return Path(__file__).resolve().parents[1] / "data" / "reinforce.sqlite"


_DEFAULT_DB_PATH = _default_db_path()
DB_PATH = _DEFAULT_DB_PATH
_DEFAULT_DRILLS_YAML = Path(__file__).resolve().parents[1] / "content" / "verified_drills.yaml"
VERIFIED_DRILLS_YAML = Path(os.environ.get("SYNTAX_STACK_VERIFIED_DRILLS", _DEFAULT_DRILLS_YAML))

RETENTION_S = 90 * 24 * 3600
MAX_EVENTS = 50_000
EVENT_KINDS = frozenset(("chat_turn", "outcome", "drill_promoted"))
ALL_MODES = frozenset((*MODES, "chat", "teach_back", "lesson", "speaking"))
FEEDBACK_GROUP_SET = frozenset(FEEDBACK_GROUPS)
TOPICS = frozenset(("variables", "conditions", "loops", "functions"))

_db_lock = threading.Lock()
_db_path_cache: Optional[Path] = None
_drills_cache: tuple[Optional[tuple[int, int]], list[dict]] = (None, [])
_writes_since_prune = 0
_outcome_hits: dict[str, list[float]] = {}
OUTCOME_LIMIT_PER_MIN = 60
OUTCOME_IP_LIMIT_PER_MIN = 150

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    kind TEXT NOT NULL,
    mode TEXT,
    grammar TEXT,
    error_group TEXT,
    strategy TEXT,
    passed INTEGER,
    source TEXT,
    steps INTEGER,
    tools INTEGER,
    latency_ms INTEGER,
    fallback_reason TEXT,
    playbook_version TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_kind_grammar ON events(kind, grammar);

CREATE TABLE IF NOT EXISTS verified_drills (
    id TEXT PRIMARY KEY,
    created_ts REAL NOT NULL,
    grammar TEXT NOT NULL,
    error_group TEXT,
    topic TEXT NOT NULL,
    sentence TEXT NOT NULL,
    contrast_wrong TEXT,
    tip_vi TEXT NOT NULL,
    tip_en TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate',
    passes INTEGER NOT NULL DEFAULT 0,
    tries INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_drills_status_grammar ON verified_drills(status, grammar);
"""


def _active_db_path() -> Path:
    if DB_PATH != _DEFAULT_DB_PATH:
        return DB_PATH
    return _default_db_path()


def _resolve_db_path() -> Path:
    global _db_path_cache
    path = _active_db_path()
    if _db_path_cache is not None and _db_path_cache == path:
        return _db_path_cache
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=2.0)) as conn:
            conn.executescript(_SCHEMA)
        _db_path_cache = path
        return path
    except OSError:
        # Never latch _db_path_cache to /tmp so a transient filesystem error recovers automatically.
        fallback = Path(tempfile.gettempdir()) / "syntax_stack_reinforce.sqlite"
        with closing(sqlite3.connect(fallback, timeout=2.0)) as conn:
            conn.executescript(_SCHEMA)
        return fallback


def take_outcome_slot(client: Optional[str]) -> bool:
    """Rate-limit POST /api/misaki/reinforce/outcome per device/IP (60/min client, 150/min IP)."""
    if not client:
        return True
    keys = client_limits.keys(client)
    who = keys if len(keys) > 1 else keys[0]
    buckets = client_limits.buckets(who, OUTCOME_LIMIT_PER_MIN, OUTCOME_IP_LIMIT_PER_MIN)
    with _db_lock:
        return store.take("reinforce_outcome", _outcome_hits, buckets, time.time(), 60.0)


def reset_cache() -> None:
    """Reset cached DB path, rate-limiter, and YAML cache (for tests)."""
    global _db_path_cache, _drills_cache, _writes_since_prune
    with _db_lock:
        _db_path_cache = None
        _drills_cache = (None, [])
        _writes_since_prune = 0
        _outcome_hits.clear()


def _connect() -> sqlite3.Connection:
    path = _resolve_db_path()
    conn = sqlite3.connect(path, timeout=2.0)
    conn.row_factory = sqlite3.Row
    return conn


def _clean_enum(value: Any, allowed: frozenset[str]) -> Optional[str]:
    if isinstance(value, str):
        v = value.strip()
        if v in allowed:
            return v
    return None


def _clean_tag(value: Any, limit: int = 32) -> Optional[str]:
    if isinstance(value, str):
        v = "".join(ch for ch in value.strip() if ch.isalnum() or ch in "._-")[:limit]
        return v or None
    return None


def record_event(
    *,
    kind: str,
    mode: Optional[str] = None,
    grammar: Optional[str] = None,
    error_group: Optional[str] = None,
    strategy: Optional[str] = None,
    passed: Optional[bool] = None,
    source: Optional[str] = None,
    steps: Optional[int] = None,
    tools: Optional[int] = None,
    latency_ms: Optional[int] = None,
    fallback_reason: Optional[str] = None,
    playbook_version: Optional[str] = None,
    ts: Optional[float] = None,
) -> bool:
    """Append one strictly anonymized reinforcement event. Never raises to callers."""
    if kind not in EVENT_KINDS:
        return False
    now = float(ts if ts is not None else time.time())
    row = (
        now,
        kind,
        _clean_enum(mode, ALL_MODES),
        _clean_enum(grammar, KEYS),
        _clean_enum(error_group, FEEDBACK_GROUP_SET),
        _clean_enum(strategy, STRATEGY_SET),
        None if passed is None else (1 if passed else 0),
        _clean_tag(source, 16),
        None if steps is None else max(0, min(10, int(steps))),
        None if tools is None else max(0, min(20, int(tools))),
        None if latency_ms is None else max(0, min(120_000, int(latency_ms))),
        _clean_tag(fallback_reason, 24),
        _clean_tag(playbook_version, 24),
    )
    global _writes_since_prune
    try:
        with _db_lock, closing(_connect()) as conn:
            conn.execute(
                """INSERT INTO events
                   (ts, kind, mode, grammar, error_group, strategy, passed, source,
                    steps, tools, latency_ms, fallback_reason, playbook_version)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                row,
            )
            # Prune expired rows deterministically every 100 writes to stay bounded without wall-clock bursts.
            _writes_since_prune += 1
            if _writes_since_prune >= 100:
                _writes_since_prune = 0
                conn.execute("DELETE FROM events WHERE ts < ?", (now - RETENTION_S,))
                conn.execute(
                    "DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT ?)",
                    (MAX_EVENTS,),
                )
            conn.commit()
        return True
    except Exception as exc:
        logger.debug("reinforce_store.record_event skipped (%s)", type(exc).__name__)
        return False


def top_struggle_clusters(*, days: int = 30, min_tries: int = 3, limit: int = 10) -> list[dict]:
    """Return top recurring learner struggle clusters from anonymized verified outcomes."""
    cutoff = time.time() - max(1, days) * 86400
    with _db_lock, closing(_connect()) as conn:
        rows = conn.execute(
            """SELECT grammar, error_group,
                      COUNT(*) AS tries,
                      SUM(CASE WHEN passed = 0 THEN 1 ELSE 0 END) AS fails,
                      SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) AS passes
               FROM events
               WHERE kind = 'outcome' AND ts >= ? AND (grammar IS NOT NULL OR error_group IS NOT NULL)
               GROUP BY grammar, error_group
               HAVING tries >= ? AND fails > 0
               ORDER BY fails DESC, (CAST(passes AS REAL) / tries) ASC
               LIMIT ?""",
            (cutoff, min_tries, limit),
        ).fetchall()
    return [
        {
            "grammar": r["grammar"],
            "error_group": r["error_group"],
            "tries": int(r["tries"]),
            "fails": int(r["fails"]),
            "passes": int(r["passes"]),
            "pass_rate": round(r["passes"] / r["tries"], 3),
        }
        for r in rows
    ]


def strategy_effectiveness(*, days: int = 30, min_tries: int = 2) -> list[dict]:
    """Aggregate pass rates per teaching strategy (overall and by grammar)."""
    cutoff = time.time() - max(1, days) * 86400
    with _db_lock, closing(_connect()) as conn:
        rows = conn.execute(
            """SELECT strategy, grammar,
                      COUNT(*) AS tries,
                      SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) AS passes
               FROM events
               WHERE kind = 'outcome' AND ts >= ? AND strategy IS NOT NULL AND passed IS NOT NULL
               GROUP BY strategy, grammar
               HAVING tries >= ?
               ORDER BY tries DESC, strategy ASC""",
            (cutoff, min_tries),
        ).fetchall()
    return [
        {
            "strategy": r["strategy"],
            "grammar": r["grammar"],
            "tries": int(r["tries"]),
            "passes": int(r["passes"]),
            "pass_rate": round(r["passes"] / r["tries"], 3),
        }
        for r in rows
    ]


def agent_health_summary(*, days: int = 30) -> dict:
    """Summarize anonymized agent efficiency & low-reward signals for Level 4 Reflector."""
    cutoff = time.time() - max(1, days) * 86400
    with _db_lock, closing(_connect()) as conn:
        turn_row = conn.execute(
            """SELECT COUNT(*) AS turns,
                      AVG(steps) AS avg_steps,
                      AVG(tools) AS avg_tools,
                      AVG(latency_ms) AS avg_latency_ms,
                      SUM(CASE WHEN source = 'canned' THEN 1 ELSE 0 END) AS canned_fallbacks
               FROM events
               WHERE kind = 'chat_turn' AND ts >= ?""",
            (cutoff,),
        ).fetchone()
        by_version = conn.execute(
            """SELECT COALESCE(playbook_version, 'none') AS version,
                      COUNT(*) AS outcomes,
                      SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) AS passes
               FROM events
               WHERE kind = 'outcome' AND ts >= ? AND passed IS NOT NULL
               GROUP BY version""",
            (cutoff,),
        ).fetchall()
    turns = int(turn_row["turns"] or 0)
    return {
        "days": days,
        "chat_turns": turns,
        "avg_steps": round(float(turn_row["avg_steps"] or 0.0), 2),
        "avg_tools": round(float(turn_row["avg_tools"] or 0.0), 2),
        "avg_latency_ms": int(turn_row["avg_latency_ms"] or 0),
        "fallback_rate": round((turn_row["canned_fallbacks"] or 0) / turns, 3) if turns else 0.0,
        "outcomes_by_playbook": [
            {
                "playbook_version": r["version"],
                "outcomes": int(r["outcomes"]),
                "pass_rate": round(r["passes"] / r["outcomes"], 3) if r["outcomes"] else 0.0,
            }
            for r in by_version
        ],
    }


def drill_id(grammar: str, sentence: str) -> str:
    digest = hashlib.sha256(f"{grammar}|{sentence.strip().casefold()}".encode("utf-8")).hexdigest()
    return f"vd-{digest[:12]}"


def upsert_verified_drill(
    *,
    grammar: str,
    topic: str,
    sentence: str,
    tip_vi: str,
    tip_en: str,
    error_group: Optional[str] = None,
    contrast_wrong: Optional[str] = None,
    status: str = "candidate",
) -> str:
    """Insert or update a checker-verified drill candidate in reinforce.sqlite."""
    if grammar not in KEYS or topic not in TOPICS or status not in ("candidate", "promoted", "retired"):
        raise ValueError("invalid drill metadata")
    did = drill_id(grammar, sentence)
    now = time.time()
    with _db_lock, closing(_connect()) as conn:
        conn.execute(
            """INSERT INTO verified_drills
               (id, created_ts, grammar, error_group, topic, sentence, contrast_wrong, tip_vi, tip_en, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 error_group = excluded.error_group,
                 contrast_wrong = excluded.contrast_wrong,
                 tip_vi = excluded.tip_vi,
                 tip_en = excluded.tip_en,
                 status = excluded.status""",
            (did, now, grammar, _clean_enum(error_group, FEEDBACK_GROUP_SET), topic,
             sentence.strip(), contrast_wrong.strip() if contrast_wrong else None,
             tip_vi.strip(), tip_en.strip(), status),
        )
        conn.commit()
    return did


def list_verified_drills(*, status: str = "promoted", grammar: Optional[str] = None) -> list[dict]:
    with _db_lock, closing(_connect()) as conn:
        if grammar:
            rows = conn.execute(
                "SELECT * FROM verified_drills WHERE status = ? AND grammar = ? ORDER BY created_ts DESC",
                (status, grammar),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM verified_drills WHERE status = ? ORDER BY created_ts DESC",
                (status,),
            ).fetchall()
    return [dict(r) for r in rows]


def load_promoted_drills_yaml(path: Optional[Path] = None) -> list[dict]:
    """Load git-versioned promoted contrast drills from content/verified_drills.yaml (mtime-cached)."""
    global _drills_cache
    target = path or VERIFIED_DRILLS_YAML
    try:
        stat = target.stat()
        sig = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        return []
    if path is None and _drills_cache[0] == sig:
        return _drills_cache[1]
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    items = data.get("drills") if isinstance(data, dict) else []
    cleaned = []
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("grammar") not in KEYS or item.get("topic") not in TOPICS:
                continue
            sentence = str(item.get("sentence") or "").strip()
            tip_vi = str(item.get("tip_vi") or "").strip()
            tip_en = str(item.get("tip_en") or "").strip()
            if not sentence or not tip_vi or not tip_en:
                continue
            cleaned.append({
                "id": str(item.get("id") or drill_id(item["grammar"], sentence)),
                "grammar": item["grammar"],
                "topic": item["topic"],
                "error_group": _clean_enum(item.get("error_group"), FEEDBACK_GROUP_SET),
                "sentence": sentence,
                "contrast_wrong": str(item.get("contrast_wrong") or "").strip() or None,
                "tip_vi": tip_vi,
                "tip_en": tip_en,
            })
    if path is None:
        _drills_cache = (sig, cleaned)
    return cleaned
