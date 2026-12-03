import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import sync, player_identity


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "DB_PATH", tmp_path / "sync.sqlite")
    monkeypatch.setattr(sync, "_db_path_cache", None)
    sync.reset_rate_limits()
    yield
    sync.reset_rate_limits()


def create(client, data=None):
    response = client.post("/api/sync", json={"data": data if data is not None else {"score": 42, "nested": {"vi": "Đúng"}}})
    assert response.status_code == 200, response.text
    return response.json()


def test_create_get_put_conflict_delete(client):
    made = create(client)
    assert set(made) == {"code", "version", "updated_at"}
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{4}(?:-[0-9A-HJKMNP-TV-Z]{4}){2}", made["code"])
    assert made["version"] == 1 and type(made["updated_at"]) is int
    url = "/api/sync/" + made["code"]
    original = client.get(url)
    assert original.status_code == 200 and original.headers["cache-control"] == "no-store"
    assert original.json() == {"data": {"score": 42, "nested": {"vi": "Đúng"}}, "version": 1, "updated_at": made["updated_at"]}
    saved = client.put(url, json={"data": {"any": [1, None, True]}, "base_version": 1})
    assert saved.status_code == 200
    assert saved.json() == {"version": 2, "updated_at": saved.json()["updated_at"]}
    stale = client.put(url, json={"data": {}, "base_version": 1})
    assert stale.status_code == 409
    assert stale.json() == client.get(url).json() == {"data": {"any": [1, None, True]}, **saved.json()}
    deleted = client.delete(url)
    assert deleted.status_code == 204 and deleted.content == b""
    for method in (client.get, client.delete):
        assert method(url).status_code == 404
    assert client.put(url, json={"data": {}, "base_version": 2}).status_code == 404


def test_normalization_and_no_plaintext_code(client, monkeypatch):
    symbols = iter("01ABCDEFGHJK")
    monkeypatch.setattr(sync.secrets, "choice", lambda alphabet: next(symbols))
    made = create(client, {})
    assert made["code"] == "01AB-CDEF-GHJK"
    for variant in ("olabcdef ghjk", " OIAB - cdef-ghjk ", "01abcdefghjk"):
        assert client.get("/api/sync/" + variant).status_code == 200
    with sqlite3.connect(sync.DB_PATH) as con:
        row = con.execute("SELECT * FROM sync_progress").fetchone()
        assert row[0] == player_identity.secret_hash("01ABCDEFGHJK")
        assert "01ABCDEFGHJK" not in repr(row) and made["code"] not in repr(row)
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    for path in sync.DB_PATH.parent.glob("sync.sqlite*"):
        assert b"01ABCDEFGHJK" not in path.read_bytes()


@pytest.mark.parametrize("data", [[], "text", 1, True, None])
@pytest.mark.parametrize("lang", ["vi", "en"])
def test_object_validation(client, data, lang):
    response = client.post("/api/sync", json={"data": data}, headers={"X-Lang": lang})
    assert response.status_code == 422
    assert response.json()["detail"] == ("Sync data must be a JSON object." if lang == "en" else
                                         "Dữ liệu đồng bộ phải là một đối tượng JSON.")


def test_invalid_envelope_and_json(client):
    for body in (b'{}', b'[]', b'{', b'{"data":{"bad":NaN}}', b'{"data":{"bad":"\\ud800"}}'):
        assert client.post("/api/sync", content=body).status_code == 422
    made = create(client)
    for version in (None, True, "1", 0, -1, 1.5):
        assert client.put("/api/sync/" + made["code"], json={"data": {}, "base_version": version}).status_code == 422


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_size_limit_in_utf8_bytes_and_put(client, lang):
    # Compact JSON is exactly 256 KiB, well beyond the ordinary API's 64 KiB body cap.
    exact = {"x": "a" * (sync.MAX_DATA_BYTES - len('{"x":""}'))}
    made = create(client, exact)
    assert client.get("/api/sync/" + made["code"]).json()["data"] == exact
    too_big = {"x": exact["x"] + "a"}
    for response in (client.post("/api/sync", json={"data": too_big}, headers={"X-Lang": lang}),
                     client.put("/api/sync/" + made["code"], json={"data": too_big, "base_version": 1}, headers={"X-Lang": lang}),
                     client.post("/api/sync", json={"data": {"x": "ế" * (sync.MAX_DATA_BYTES // 3)}})):
        assert response.status_code == 413
    assert client.get("/api/sync/" + made["code"]).json()["version"] == 1
    escaped = json.dumps({"data": {"x": "ế" * 30_000}}, ensure_ascii=True)
    assert client.post("/api/sync", content=escaped).status_code == 200


def test_streamed_body_is_bounded(client):
    def chunks():
        yield b'{"data":{"x":"'
        yield b"a" * sync.MAX_BODY_BYTES
        yield b'"}}'
    response = client.post("/api/sync", content=chunks(), headers={"X-Lang": "en"})
    assert response.status_code == 413 and response.json() == {"detail": "The request is too large."}
    assert client.post("/api/sync", content=b"{}", headers={"Content-Length": str(sync.MAX_BODY_BYTES + 1)}).status_code == 413


def test_create_rate_limit_is_per_client_and_window(client, monkeypatch):
    now = [1_000_000]
    monkeypatch.setattr(sync, "_now", lambda: now[0])
    for _ in range(5):
        create(client)
    assert client.post("/api/sync", json={"data": {}}).status_code == 429
    assert client.post("/api/sync", json={"data": {}}, headers={"CF-Connecting-IP": "other"}).status_code == 200
    now[0] += 3600
    create(client)


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_brute_force_lockout_includes_correct_codes(client, monkeypatch, method):
    now = [1_000_000]
    monkeypatch.setattr(sync, "_now", lambda: now[0])
    made = create(client)
    for _ in range(20):
        assert client.get("/api/sync/unknown").status_code == 404
    url = "/api/sync/" + made["code"]
    kwargs = {"json": {"data": {}, "base_version": 1}} if method == "put" else {}
    assert getattr(client, method)(url, **kwargs).status_code == 429
    assert client.get(url, headers={"CF-Connecting-IP": "other"}).status_code == 200
    now[0] += 3600
    assert client.get(url).status_code == 200


@pytest.mark.slow
def test_write_limit(client):
    made = create(client)
    url = "/api/sync/" + made["code"]
    # Creation uses one write; conflicts also consume a write attempt.
    for _ in range(119):
        assert client.put(url, json={"data": {}, "base_version": 999}).status_code == 409
    assert client.put(url, json={"data": {}, "base_version": 1}).status_code == 429
    assert client.delete(url).status_code == 429
    assert client.get(url).status_code == 200


def test_expiry_purge_and_read_write_refresh(client, monkeypatch):
    now = [1_000_000]
    monkeypatch.setattr(sync, "_now", lambda: now[0])
    untouched = create(client)
    read = create(client)
    written = create(client)
    conflicted = create(client)
    now[0] += sync.TTL_S - 1
    assert client.get("/api/sync/" + read["code"]).json()["updated_at"] == 1_000_000
    assert client.put("/api/sync/" + written["code"], json={"data": {}, "base_version": 1}).status_code == 200
    assert client.put("/api/sync/" + conflicted["code"], json={"data": {}, "base_version": 99}).status_code == 409
    now[0] += 2
    assert client.get("/api/sync/" + untouched["code"]).status_code == 404
    assert client.get("/api/sync/" + read["code"]).status_code == 200
    assert client.get("/api/sync/" + written["code"]).status_code == 200
    assert client.get("/api/sync/" + conflicted["code"]).status_code == 200
    with sqlite3.connect(sync.DB_PATH) as con:
        assert con.execute("SELECT COUNT(*) FROM sync_progress").fetchone()[0] == 3


def test_concurrent_updates_only_one_wins(client):
    made = create(client)
    def save(n):
        return sync.access(made["code"], "writer", method="PUT", data={"n": n}, base_version=1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, range(2)))
    assert sorted(status for _, status in results) == [200, 409]
    assert client.get("/api/sync/" + made["code"]).json()["version"] == 2
