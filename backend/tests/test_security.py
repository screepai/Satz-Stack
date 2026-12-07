"""Public-site hardening: request size, list caps, API docs, browser headers and the per-visitor
tutor quota."""
import base64
import hashlib
import json
import re

import pytest

from app import tutor
from app.main import FRONTEND_DIR, MAX_BODY_BYTES
from tests.test_rows import canon

needs_frontend = pytest.mark.skipif(not FRONTEND_DIR.is_dir(), reason="frontend/ not present")
NEXT = "/api/puzzle/next"


# ---------------------------------------------------------------- request size and list caps

def test_body_over_the_limit_is_rejected_before_parsing(client):
    body = json.dumps({"topic": "loops", "exclude_ids": ["x" * 60] * 2000})
    assert len(body) > MAX_BODY_BYTES
    r = client.post(NEXT, content=body, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_streamed_body_over_the_limit_is_cut_off(client):
    def chunks():
        for _ in range(MAX_BODY_BYTES // 1000 + 5):
            yield b" " * 1000                     # whitespace: would be valid JSON padding
        yield b'{"topic": "loops"}'

    r = client.post(NEXT, content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code in (400, 413)


def test_normal_requests_still_work(client):
    body = {"topic": "loops", "tier": 1, "level": "easy", "kind": "rescue",
            "exclude_ids": [f"verben_fill__{i:03d}" for i in range(500)], "exclude_templates": []}
    assert client.post(NEXT, json=body).status_code == 200


@pytest.mark.parametrize("field,value", [
    ("exclude_ids", ["a"] * 1001),
    ("exclude_templates", ["a"] * 51),
    ("template_id", "x" * 81),
])
def test_oversized_lists_and_ids_are_422(client, field, value):
    assert client.post(NEXT, json={"topic": "loops", field: value}).status_code == 422


def test_oversized_board_is_422(client):
    rows = [{"row": i, "tokens": []} for i in range(31)]
    assert client.post("/api/rows/levels/d1/run", json={"rows": rows}).status_code == 422


# ---------------------------------------------------------------- docs and headers

@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_off(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/api/health", "/css/base.css", "/og-image.png"])
def test_security_headers_on_every_response(client, path):
    if not path.startswith("/api") and not FRONTEND_DIR.is_dir():
        pytest.skip("frontend/ not present")
    h = client.get(path).headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "strict-origin-when-cross-origin"
    assert h["strict-transport-security"].startswith("max-age=")
    assert "camera=()" in h["permissions-policy"]


@needs_frontend
def test_page_csp_allows_only_own_scripts_and_the_exact_import_map(client):
    r = client.get("/")
    csp = r.headers["content-security-policy"]
    importmap = re.search(r'<script type="importmap">(.*?)</script>', r.text, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(importmap.encode()).digest()).decode()
    script_src = next(d for d in csp.split("; ") if d.startswith("script-src"))
    assert script_src == (f"script-src 'self' https://static.cloudflareinsights.com 'sha256-{digest}' "
                          "https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js")
    assert "connect-src 'self' https://cloudflareinsights.com" in csp
    assert "'unsafe-inline'" not in script_src and "'unsafe-eval'" not in script_src
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    # fonts are self-hosted: no third-party font or style hosts
    assert "font-src 'self';" in csp + ";" and "fonts.g" not in csp


# ---------------------------------------------------------------- per-visitor tutor quota

def _configure(monkeypatch, client_limit):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test/hook")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", str(client_limit))
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", raising=False)
    calls = []
    monkeypatch.setattr(tutor, "request_tutor",
                        lambda url, payload, *, timeout: calls.append(payload) or {"text": f"AI {len(calls)}"})
    return calls


def test_one_visitor_cannot_use_up_the_quota_for_everyone(monkeypatch):
    calls = _configure(monkeypatch, client_limit=2)
    a = [tutor.feedback("teach_back", {"n": i}, "canned", client="203.0.113.7")["source"] for i in range(4)]
    assert a == ["ai", "ai", "canned", "canned"]
    assert tutor.feedback("teach_back", {"n": 99}, "canned", client="198.51.100.2")["source"] == "ai"
    assert len(calls) == 3
    assert tutor.stats()["calls_today"] == 3


def test_cached_replies_do_not_count_against_the_visitor(monkeypatch):
    calls = _configure(monkeypatch, client_limit=1)
    first = tutor.feedback("coach", {"same": 1}, "canned", client="203.0.113.7")
    again = tutor.feedback("coach", {"same": 1}, "canned", client="203.0.113.7")
    assert first["source"] == again["source"] == "ai" and len(calls) == 1


def test_client_ip_is_never_kept_in_clear(monkeypatch):
    _configure(monkeypatch, client_limit=5)
    tutor.feedback("coach", {"x": 1}, "canned", client="203.0.113.7")
    assert "203.0.113.7" not in json.dumps(tutor._per_client)


def test_endpoint_uses_the_cloudflare_visitor_ip(client,monkeypatch):
    from app import rows
    _configure(monkeypatch,client_limit=1)
    url="/api/rows/levels/d1/hint?level=1"
    def ask(board,ip):
        return client.post(url,json={"rows":board,"review":True},headers={"CF-Connecting-IP":ip}).json()["source"]
    lv=rows.get_level("d1")
    assert ask(rows.practice_rows(lv),"203.0.113.7") == "ai"
    assert ask(rows.canonical_rows(lv),"203.0.113.7") == "canned"
    assert ask(rows.canonical_rows(lv),"198.51.100.2") == "ai"


def test_forwarded_headers_are_ignored_from_public_peers(monkeypatch):
    from types import SimpleNamespace
    from app import client_limits, play_links

    monkeypatch.delenv("SYNTAX_STACK_TRUST_PROXY", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_PUBLIC_URL", raising=False)
    assert client_limits.is_trusted_proxy("127.0.0.1") is True
    assert client_limits.is_trusted_proxy("10.0.0.5") is True
    assert client_limits.is_trusted_proxy("testclient") is True
    assert client_limits.is_trusted_proxy("203.0.113.9") is False

    public_req = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.9"),
        headers={"cf-connecting-ip": "198.51.100.1", "x-device-id": ""},
    )
    assert client_limits.request_client(public_req) == "203.0.113.9"

    base = play_links.public_base(
        headers={"x-forwarded-proto": "https", "x-forwarded-host": "evil.example", "host": "satz.example"},
        scheme="https",
        netloc="satz.example",
        peer_host="203.0.113.9",
    )
    assert base == "https://satz.example"


def test_pvp_websocket_rejects_cross_origin_browser(client):
    with pytest.raises(Exception):
        with client.websocket_connect("/api/pvp/ws?ticket=bad", headers={"Origin": "https://evil.example"}):
            pass


def test_chunked_oversized_body_returns_413_cleanly(client):
    def chunks():
        for _ in range(100):
            yield b"a" * 1024

    r = client.post(NEXT, content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_misaki_voice_derives_signing_key_and_caches_replays(monkeypatch):
    from app import misaki_voice

    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "raw-gemini-secret-key")
    monkeypatch.delenv("SATZ_VOICE_SECRET", raising=False)
    monkeypatch.setattr(tutor, "provider", lambda: "gemini")
    assert misaki_voice._key() != b"raw-gemini-secret-key"

    misaki_voice.clear_cache()
    calls = 0
    fake_wav = b"RIFF" + b"\x00\x00\x00\x00" + b"WAVE" + b"\x00" * 64

    def fake_ask_json(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return {"wav": fake_wav, "source": "ai"}

    monkeypatch.setattr(tutor, "ask_json", fake_ask_json)
    speech = {"text": "Guten Tag!", "lang": "de"}
    assert misaki_voice.synthesize(speech, "127.0.0.1") == fake_wav
    assert misaki_voice.synthesize(speech, "127.0.0.1") == fake_wav
    assert calls == 1


def test_room_join_flood_is_rate_limited(client, monkeypatch):
    from app import rooms

    rooms.reset_rate_limits()
    monkeypatch.setattr(rooms, "JOIN_RATE_LIMIT", 3)
    code = client.post("/api/rooms", json={"level": "easy"}).json()["code"]
    for i in range(3):
        r = client.post(f"/api/rooms/{code}/join", json={"device_id": f"dev-{i}"})
        assert r.status_code == 200
    r = client.post(f"/api/rooms/{code}/join", json={"device_id": "dev-flood"})
    assert r.status_code == 429
    rooms.reset_rate_limits()
