"""The same public seams with memory and an isolated, Lua-capable fake Redis."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
import logging

import fakeredis
import pytest
import redis

from app import client_limits, custom, listen_tts, ranked, rooms, store, sync, tutor


@pytest.fixture(params=["memory", "redis"])
def state(request, monkeypatch):
    fake = fakeredis.FakeRedis()
    monkeypatch.setattr(store, "_client", None)
    monkeypatch.setattr(store, "_url", None)
    monkeypatch.setattr(store, "_last_warning", float("-inf"))
    monkeypatch.setattr(redis.Redis, "from_url", lambda *a, **kw: fake)
    if request.param == "redis":
        monkeypatch.setenv("SYNTAX_STACK_REDIS_URL", "redis://:PRIVATE_PASSWORD@redis.test/0")
    else:
        monkeypatch.delenv("SYNTAX_STACK_REDIS_URL", raising=False)
    tutor.reset()
    rooms.reset_rate_limits()
    custom.reset_rate_limits()
    ranked.reset_rate_limits()
    sync.reset_rate_limits()
    listen_tts._hits.clear()
    yield request.param, fake
    tutor.reset()
    rooms.reset_rate_limits()
    custom.reset_rate_limits()
    ranked.reset_rate_limits()
    sync.reset_rate_limits()
    listen_tts._hits.clear()


def test_window_sequence_and_read_only_checks(state):
    hits = {}
    buckets = client_limits.buckets(client_limits.keys(("private-ip", "private-device")), 2, 3)
    decisions = [client_limits.take(hits, buckets, now, 10, record, scope="parity")
                 for now, record in [(100, False), (100, True), (100, True),
                                     (101, True), (109, False), (110, False),
                                     (110, True), (110, True), (110, True)]]
    assert decisions == [True, True, True, False, False, True, True, True, False]


def test_device_ip_all_or_none(state):
    hits = {}
    a, ip = client_limits.keys(("school", "a"))
    b, _ = client_limits.keys(("school", "b"))
    c, _ = client_limits.keys(("school", "c"))
    take = lambda buckets: client_limits.take(hits, buckets, 100, 3600, scope="atomic")
    assert take([(a, 1), (ip, 2)])
    assert not take([(a, 1), (ip, 2)])  # must not use the second IP slot
    assert take([(b, 1), (ip, 2)])
    assert not take([(c, 1), (ip, 2)])  # must not consume c's device slot
    assert take([(c, 1)])


@pytest.mark.parametrize("kind,limit", [("rooms", 5), ("custom", 10), ("ranked", 30),
                                         ("race", 10), ("pvp", 60), ("nickname", 60),
                                         ("listen", 60), ("sync", 5)])
def test_existing_hourly_seams(state, kind, limit):
    from tests.test_client_limits import test_existing_limiter_seams
    test_existing_limiter_seams(kind, limit)


@pytest.mark.parametrize("case", ["test_daily_cap_returns_canned_without_calling_out",
                                  "test_cache_hits_do_not_count_against_the_cap",
                                  "test_errors_count_as_calls_and_fallbacks"])
def test_existing_tutor_paths(state, monkeypatch, case):
    from tests import test_tutor_cost
    getattr(test_tutor_cost, case)(monkeypatch)


def test_daily_quotas_and_reset_boundary(state, monkeypatch):
    clock = [datetime.combine(date.today(), time(23, 59, 59, 500000))]

    class LocalDate(date):
        @classmethod
        def today(cls):
            return clock[0].date()

    monkeypatch.setattr(tutor, "date", LocalDate)
    monkeypatch.setattr(store.time, "time", lambda: clock[0].timestamp())
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "3")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", "1")

    def take(device):
        with tutor._call_slot(("school", device)) as outcome:
            return outcome

    assert take("a") == ""
    assert take("a") == "canned:client_limit"
    assert take("b") == ""
    assert take("c") == ""
    assert take("d") == "canned:limit"
    assert tutor.stats()["calls_today"] == 3
    old_keys = state[1].keys()
    if state[0] == "redis":
        assert all(0 < state[1].pttl(key) <= 500 for key in old_keys)
        assert all(state[1].expiretime(key) == int((clock[0] + timedelta(microseconds=500000)).timestamp())
                   for key in old_keys)
    clock[0] += timedelta(microseconds=500000)
    assert tutor.stats()["calls_today"] == 0
    assert take("a") == ""
    assert tutor.stats()["calls_today"] == 1
    # fakeredis expires keys strictly after their deadline.
    clock[0] += timedelta(microseconds=1)
    assert not any(state[1].exists(key) for key in old_keys)


def test_tutor_ip_ceiling_and_atomic_daily_reservation(state, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", "1")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "500")
    for n in range(250):
        with tutor._call_slot(("school", str(n))) as outcome:
            assert outcome == ""
    with tutor._call_slot(("school", "new")) as outcome:
        assert outcome == "canned:client_limit"
    assert tutor.stats()["calls_today"] == 250
    with tutor._call_slot(("elsewhere", "new")) as outcome:
        assert outcome == ""  # IP denial did not increment the device quota
    assert tutor.stats()["calls_today"] == 251


@pytest.mark.parametrize("value", [("Try the case.", "ai"),
                                    ({"text": "Authored hint", "parts": [1, "ß"]}, "canned:leak")])
def test_cache_tuple_round_trip(state, value):
    memory = OrderedDict()
    key = ("https://provider.test/private", "de", '{"private":"context"}')
    store.cache_set(key, value, memory, 128)
    assert store.cache_get(key, memory) == value
    if state[0] == "redis":
        assert not memory
        assert 0 < state[1].ttl(state[1].keys()[0]) <= store.CACHE_TTL


def test_leak_cache_and_recheck_keep_safety(state, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "https://provider.test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    calls = []
    monkeypatch.setattr(tutor, "_ask", lambda *args: calls.append(args) or "private answer")
    monkeypatch.setattr(tutor, "_leaks_answer", lambda reply, guards: True)
    context = {"_tutor_guard": {"phrases": ["private answer"]}, "hint": "case"}
    for _ in range(2):
        assert tutor.feedback("coach", context, "Authored hint") == {
            "text": "Authored hint", "source": "canned"}
    assert len(calls) == 1
    assert tutor.stats()["leak_today"] == 2
    # A safe cached response must be checked again against a different private goal.
    assert tutor.feedback("coach", {"hint": "different"}, "c")["source"] == "ai"
    assert tutor.feedback("coach", {"hint": "different", "_tutor_guard": {"phrases": ["new"]}},
                          "c")["source"] == "canned"
    assert len(calls) == 2


def test_namespaces_and_ttl_on_every_written_key(state):
    private = ("PRIVATE_IP", "PRIVATE_DEVICE")
    hashed = client_limits.keys(private)
    for scope in ("rooms", "custom", "ranked", "race", "pvp", "nickname", "listen", "sync"):
        hits = {}
        assert client_limits.take(hits, client_limits.buckets(hashed, 1), 100, 3600, scope=scope)
        assert not client_limits.take(hits, client_limits.buckets(hashed, 1), 100, 3600, scope=scope)
    store.cache_set(("PRIVATE_PROVIDER", "de", "PRIVATE_PAYLOAD"), ("PRIVATE_REPLY", "ai"), OrderedDict(), 128)
    with tutor._call_slot(private) as outcome:
        assert outcome == ""
    for outcome in ("ai", "canned:blocked", "canned:leak"):
        tutor._finish("coach", store.time.monotonic(), outcome, "PRIVATE_REPLY", "Authored hint")
    assert tutor.stats()["blocked_today"] == 1
    if state[0] == "memory":
        assert not state[1].keys()
        return
    keys = state[1].keys()
    assert len(keys) == 24  # 16 limiter + 1 cache + 3 quota + 4 outcome counters
    for key in keys:
        assert key.startswith(b"satz:")
        assert len(key.split(b":")[-1]) == 64
        assert b"PRIVATE" not in key
        assert state[1].ttl(key) > 0


def test_health_and_stats_store(state, client):
    assert tutor.stats(include_store=True)["store"] == state[0]
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["store"] == state[0]


@pytest.mark.parametrize("state", ["redis"], indirect=True)
def test_redis_failure_serves_request_warns_once_and_recovers(state, client, monkeypatch, caplog):
    fake = state[1]
    original_connection = fake.connection_pool.get_connection
    attempts = []

    def disconnected(*args, **kwargs):
        attempts.append(args)
        raise redis.ConnectionError("PRIVATE_PASSWORD PRIVATE_REPLY")

    monkeypatch.setattr(fake.connection_pool, "get_connection", disconnected)
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "https://provider.test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    calls = []
    monkeypatch.setattr(tutor, "_ask", lambda *args: calls.append(args) or "Reply")
    with caplog.at_level(logging.WARNING, logger="app.store"):
        for _ in range(3):
            assert client.get("/api/health").json()["store"] == "memory"
        assert tutor.feedback("coach", {}, "c")["source"] == "ai"
        assert tutor.feedback("coach", {}, "c")["source"] == "ai"
        assert len(calls) == 1  # memory cache served the second request
        assert tutor.stats()["calls_today"] == 1
        assert tutor.stats()["ai_today"] == 1
        hits = {}
        assert client_limits.take(hits, [("hashed", 1)], 100, 10)
        assert not client_limits.take(hits, [("hashed", 1)], 100, 10)
    warnings = [record for record in caplog.records if record.name == "app.store"]
    assert len(warnings) == 1
    assert "PRIVATE" not in caplog.text
    assert attempts
    monkeypatch.setattr(fake.connection_pool, "get_connection", original_connection)
    assert client.get("/api/health").json()["store"] == "redis"
    assert tutor.feedback("coach", {"new": True}, "c")["source"] == "ai"
    assert fake.keys()


@pytest.mark.parametrize("state", ["redis"], indirect=True)
def test_startup_failure_reconnect_and_warning_interval(state, monkeypatch, caplog):
    fake = state[1]

    def fail(*args, **kwargs):
        raise redis.ConnectionError("PRIVATE_PASSWORD")

    now = [1000]
    monkeypatch.setattr(store.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(redis.Redis, "from_url", fail)
    with caplog.at_level(logging.WARNING, logger="app.store"):
        assert store.kind() == "memory"
        now[0] += 299
        assert store.kind() == "memory"
        assert len(caplog.records) == 1
        now[0] += 1
        assert store.kind() == "memory"
        assert len(caplog.records) == 2
    assert "PRIVATE" not in caplog.text
    monkeypatch.setattr(redis.Redis, "from_url", lambda *args, **kwargs: fake)
    assert store.kind() == "redis"


@pytest.mark.parametrize("state", ["redis"], indirect=True)
def test_concurrent_redis_admissions(state):
    def attempt(n):
        return store.take("concurrent", {}, [("device", 10), ("ip", 10)], 100, 60)

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(50))) == 10
    assert all(state[1].zcard(key) == 10 for key in state[1].keys())
