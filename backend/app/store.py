"""Optional Redis state at the existing limiter, tutor counter and cache seams.

Memory objects remain owned by their callers, including their locks and test resets.
An outage uses those objects for that operation; Redis retries on the next call.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
import uuid
from datetime import datetime, time as midnight, timedelta
from threading import Lock

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

logger = logging.getLogger(__name__)
_client = None
_url = None
_warning_lock = Lock()
_last_warning = float("-inf")
CACHE_TTL = 24 * 3600

# All buckets are inspected before any admission is recorded, including device + IP.
_WINDOW = """
local allowed = true
for i, key in ipairs(KEYS) do
    redis.call('ZREMRANGEBYSCORE', key, '-inf', ARGV[1])
    if redis.call('ZCARD', key) >= tonumber(ARGV[5 + i]) then
        allowed = false
    end
end
if not allowed then return 0 end
if ARGV[5] == '1' then
    for _, key in ipairs(KEYS) do
        redis.call('ZADD', key, ARGV[2], ARGV[3])
        redis.call('EXPIRE', key, ARGV[4])
    end
end
return 1
"""

_DAILY = """
for i, key in ipairs(KEYS) do
    if tonumber(redis.call('GET', key) or '0') >= tonumber(ARGV[1 + i]) then
        return i
    end
end
for _, key in ipairs(KEYS) do
    redis.call('INCR', key)
    redis.call('EXPIREAT', key, ARGV[1])
end
return 0
"""


def _warn():
    global _last_warning
    with _warning_lock:
        now = time.monotonic()
        if now - _last_warning >= 300:
            _last_warning = now
            # Never include exception details: a connection URL may contain a password.
            logger.warning("Redis unavailable; using in-memory store")


def _run(operation, fallback):
    global _client, _url
    url = os.getenv("SYNTAX_STACK_REDIS_URL")
    if not url:
        return fallback()
    try:
        if _client is None or url != _url:
            if _client is not None:
                _client.close()
            _client = redis.Redis.from_url(
                url, socket_connect_timeout=0.2, socket_timeout=0.2,
                retry=Retry(NoBackoff(), 0),
            )
            _url = url
        return operation(_client)
    except (redis.RedisError, ValueError):
        _warn()
        return fallback()


def kind():
    """Probe connectivity for startup/health, without exposing connection details."""
    return _run(lambda client: "redis" if client.ping() else "memory", lambda: "memory")


def _key(scope, value):
    digest = hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()
    return f"satz:{scope}:{digest}"


def take(scope, hits, buckets, now, window, record=True):
    def memory():
        for old in [k for k, v in hits.items() if not v or v[-1] <= now - window]:
            del hits[old]
        recent = [(key, cap, [t for t in hits.get(key, []) if t > now - window])
                  for key, cap in buckets]
        if any(len(values) >= cap for _, cap, values in recent):
            return False
        if record:
            for key, _, values in recent:
                hits[key] = values + [now]
        return True

    if not buckets:
        return True
    keys = [_key("limit:" + scope, key) for key, _ in buckets]
    return _run(lambda client: bool(client.eval(
        _WINDOW, len(keys), *keys, now - window, now, uuid.uuid4().hex,
        max(1, math.ceil(window)), int(record), *(cap for _, cap in buckets))), memory)


def _day_end(day):
    # Naive datetime.timestamp uses the same server-local timezone as date.today().
    return int(datetime.combine(day + timedelta(days=1), midnight()).timestamp())


def _daily_key(day, name):
    return _key("tutor:daily:" + day.isoformat(), name)


def daily_take(day, limit, buckets, fallback):
    """Reserve global + client quotas together, returning the existing tutor outcome."""
    keys = [_daily_key(day, "calls_today")]
    keys.extend(_daily_key(day, key) for key, _ in buckets)

    def reserve(client):
        denied = client.eval(_DAILY, len(keys), *keys, _day_end(day),
                             limit, *(cap for _, cap in buckets))
        return "canned:limit" if denied == 1 else "canned:client_limit" if denied else ""

    return _run(reserve, fallback)


def daily_increment(day, names):
    def increment(client):
        with client.pipeline(transaction=True) as pipe:
            for name in names:
                key = _daily_key(day, name)
                pipe.incr(key)
                pipe.expireat(key, _day_end(day))
            pipe.execute()
    _run(increment, lambda: None)


def daily_stats(day, memory):
    return _run(lambda client: dict(zip(memory, map(
        lambda value: int(value or 0),
        client.mget([_daily_key(day, name) for name in memory])))), lambda: memory)


def cache_get(key, memory):
    def get_memory():
        hit = memory.get(key)
        if hit is not None:
            memory.move_to_end(key)
        return hit

    def get(client):
        value = client.get(_key("tutor:cache", key))
        return tuple(json.loads(value)) if value is not None else None

    return _run(get, get_memory)


def cache_set(key, value, memory, size):
    def set_memory():
        memory[key] = value
        memory.move_to_end(key)
        while len(memory) > size:
            memory.popitem(last=False)

    _run(lambda client: client.set(_key("tutor:cache", key), json.dumps(value), ex=CACHE_TTL),
         set_memory)
