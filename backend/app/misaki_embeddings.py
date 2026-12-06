"""Shared teaching vectors in SQLite; query vectors are bounded, ephemeral and share tutor quotas."""
from array import array
from collections import OrderedDict
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time

import httpx

logger = logging.getLogger(__name__)
MODEL = "gemini-embedding-2"
DIMENSIONS = 768
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}"
_queries = OrderedDict()
_lock = threading.Lock()
_unavailable_until = 0


def reset():
    global _unavailable_until
    with _lock:
        _queries.clear()
        _unavailable_until = 0
    _read_index.cache_clear()


def index_path():
    default = Path(os.getenv("SYNTAX_STACK_CUSTOM_DB", Path(__file__).resolve().parents[1] / "data/custom.sqlite")).parent / "misaki_embeddings.sqlite"
    return Path(os.getenv("SYNTAX_STACK_MISAKI_EMBEDDINGS") or default)


def document_key(doc):
    return hashlib.sha256(json.dumps([doc.get(key) for key in ("kind", "source", "page", "title", "text")],
                                     ensure_ascii=False).encode()).hexdigest()


def normalized(values):
    if not isinstance(values, (list, array)) or len(values) != DIMENSIONS:
        raise ValueError("invalid embedding dimensions")
    if any(type(value) not in (int, float) or not abs(value) <= 1_000_000 or not math.isfinite(value) for value in values):
        raise ValueError("invalid embedding vector")
    length = math.sqrt(sum(value * value for value in values))
    if not math.isfinite(length) or length < 1e-12:
        raise ValueError("empty embedding vector")
    return array("f", (value / length for value in values))


def encode(vector):
    value = array("f", vector)
    if sys.byteorder != "little":
        value.byteswap()
    return value.tobytes()


@lru_cache(maxsize=1)
def _read_index(path, modified, size):
    if size > 64_000_000:
        logger.warning("Misaki embeddings index %s exceeds 64MB (%d bytes); ignoring", path, size)
        return {}
    result = {}
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as con:
            meta = dict(con.execute("SELECT key, value FROM metadata"))
            if meta != {"version": "1", "model": MODEL, "dimensions": str(DIMENSIONS)}:
                logger.warning("Misaki embeddings index %s metadata mismatch: %s", path, meta)
                return {}
            for key, blob in con.execute("SELECT id, vector FROM embeddings LIMIT 10001"):
                if len(result) >= 10000 or not isinstance(blob, bytes) or len(blob) != DIMENSIONS * 4:
                    return {}
                vector = array("f")
                vector.frombytes(blob)
                if sys.byteorder != "little":
                    vector.byteswap()
                result[key] = normalized(vector)
    except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
        logger.warning("Misaki embeddings index %s unreadable (%s)", path, type(exc).__name__)
        return {}
    return result


def vectors():
    path = index_path()
    try:
        stat = path.stat()
        return _read_index(str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}


def query_vector(query, client):
    global _unavailable_until
    from . import tutor
    now = time.monotonic()
    if not os.getenv("SYNTAX_STACK_GEMINI_API_KEY"):
        return None
    digest = hashlib.sha256(query.encode()).hexdigest()
    with _lock:
        if now < _unavailable_until:
            return None
        saved = _queries.get(digest)
        if saved and saved[0] > now:
            _queries.move_to_end(digest)
            return saved[1]

    def ask(_url, _payload):
        global _unavailable_until
        try:
            response = tutor.http_post(
                ENDPOINT + ":embedContent",
                httpx_module=httpx,
                headers={"x-goog-api-key": os.environ["SYNTAX_STACK_GEMINI_API_KEY"]},
                json={"model": "models/" + MODEL, "outputDimensionality": DIMENSIONS,
                      "content": {"parts": [{"text": "task: search result | query: " + query[:1200]}]}},
                timeout=4,
            )
            response.raise_for_status()
            return {"vector": normalized(response.json()["embedding"]["values"])}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            with _lock:
                _unavailable_until = time.monotonic() + 60
            raise

    value, _ = tutor._run("misaki_embedding", {"query_digest": digest}, {}, client, None, ask, cache=False)
    vector = value.get("vector")
    with _lock:
        _queries[digest] = (now + (900 if vector is not None else 30), vector)
        _queries.move_to_end(digest)
        while len(_queries) > 256:
            _queries.popitem(last=False)
    return vector


def search(query, documents, client=None, *, limit=8):
    indexed = vectors()
    candidates = [(doc, indexed.get(document_key(doc))) for doc in documents]
    candidates = [(doc, vector) for doc, vector in candidates if vector is not None]
    if not candidates:
        return []
    wanted = query_vector(query, client)
    if wanted is None:
        return []
    ranked = sorted(((sum(a * b for a, b in zip(wanted, vector)), index, doc)
                     for index, (doc, vector) in enumerate(candidates)), key=lambda item: (-item[0], item[1]))
    return [doc for score, _, doc in ranked[:limit] if score >= 0.55]
