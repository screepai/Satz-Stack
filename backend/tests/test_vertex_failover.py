"""Tests for zero-dependency Vertex AI RS256 OAuth2 auth and free-first -> paid Vertex failover."""
from __future__ import annotations

import base64
import json
import math

import httpx

from app import tutor, vertex_auth


def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _der_int(val: int) -> bytes:
    raw = val.to_bytes((val.bit_length() + 7) // 8 or 1, "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return b"\x02" + _der_len(len(raw)) + raw


def _der_seq(parts: list[bytes]) -> bytes:
    body = b"".join(parts)
    return b"\x30" + _der_len(len(body)) + body


def _make_test_rsa_pkcs8_pem() -> tuple[str, int, int]:
    """Generate a deterministic 512-bit RSA keypair in PKCS#8 PEM for RS256 unit testing."""
    # Two known 256-bit primes (test-only; never for real cryptography).
    p = 2**255 - 19
    q = 2**255 - 31
    # Ensure p, q are prime via Fermat/Miller-Rabin? Pick verified primes close to 2**255:
    # 2**255 - 19 is prime (Curve25519 prime!). Find next prime below it:
    def _is_probable_prime(n: int) -> bool:
        if n < 2 or n % 2 == 0:
            return False
        d, s = n - 1, 0
        while d % 2 == 0:
            d //= 2
            s += 1
        for a in (2, 3, 5, 7, 11, 13, 17):
            x = pow(a, d, n)
            if x == 1 or x == n - 1:
                continue
            for _ in range(s - 1):
                x = pow(x, 2, n)
                if x == n - 1:
                    break
            else:
                return False
        return True

    q = p - 2
    while not _is_probable_prime(q):
        q -= 2
    e = 65537
    n = p * q
    phi = (p - 1) * (q - 1)
    assert math.gcd(e, phi) == 1
    d = pow(e, -1, phi)

    rsa_pkcs1 = _der_seq([_der_int(0), _der_int(n), _der_int(e), _der_int(d), _der_int(p), _der_int(q),
                          _der_int(d % (p - 1)), _der_int(d % (q - 1)), _der_int(pow(q, -1, p))])
    alg_id = _der_seq([b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x01\x01", b"\x05\x00"])
    pk_octets = b"\x04" + _der_len(len(rsa_pkcs1)) + rsa_pkcs1
    pkcs8 = _der_seq([_der_int(0), alg_id, pk_octets])
    b64 = base64.b64encode(pkcs8).decode("ascii")
    pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(b64[i : i + 64] for i in range(0, len(b64), 64)) + "\n-----END PRIVATE KEY-----\n"
    return pem, n, e


def test_vertex_rs256_jwt_signature_verifies_mathematically():
    pem, n, e = _make_test_rsa_pkcs8_pem()
    jwt = vertex_auth.build_jwt_assertion("svc@proj.iam.gserviceaccount.com", pem, now=1_700_000_000)
    parts = jwt.split(".")
    assert len(parts) == 3
    sig_b64 = parts[2] + "=" * (-len(parts[2]) % 4)
    sig = base64.urlsafe_b64decode(sig_b64)
    # RSA public verification: sig^e mod n == PKCS#1 v1.5 padded SHA-256 DigestInfo
    k = (n.bit_length() + 7) // 8
    recovered = pow(int.from_bytes(sig, "big"), e, n).to_bytes(k, "big")
    import hashlib
    expected_tail = b"\x00" + vertex_auth._SHA256_DIGEST_INFO + hashlib.sha256(f"{parts[0]}.{parts[1]}".encode()).digest()
    assert recovered.startswith(b"\x00\x01\xff")
    assert recovered.endswith(expected_tail)


def test_agent_uses_free_aistudio_first_and_fails_over_to_paid_vertex_only_on_outage(client, tmp_path, monkeypatch):
    pem, _, _ = _make_test_rsa_pkcs8_pem()
    sa_file = tmp_path / "vertex-sa.json"
    sa_file.write_text(json.dumps({
        "client_email": "vertex-sa@test-proj.iam.gserviceaccount.com",
        "private_key": pem,
        "project_id": "test-proj",
    }), encoding="utf-8")

    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "AIza-free-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_MODEL", raising=False)
    monkeypatch.setenv("SYNTAX_STACK_VERTEX_PROJECT", "test-proj")
    monkeypatch.setenv("SYNTAX_STACK_VERTEX_LOCATION", "global")
    monkeypatch.setenv("SYNTAX_STACK_VERTEX_SA_FILE", str(sa_file))
    vertex_auth.reset()

    seen: list[tuple[str, dict]] = []

    def fake_post(url, **kwargs):
        seen.append((url, kwargs.get("headers") or {}))
        if url == vertex_auth.OAUTH_TOKEN_URL:
            return httpx.Response(200, json={"access_token": "ya29.test-token", "expires_in": 3600},
                                  request=httpx.Request("POST", url))
        if "generativelanguage.googleapis.com" in url:
            return httpx.Response(503, json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "busy"}},
                                  request=httpx.Request("POST", url))
        assert "aiplatform.googleapis.com/v1/projects/test-proj/locations/global/publishers/google/models/gemini-3.8-flash:generateContent" in url
        assert kwargs["headers"].get("Authorization") == "Bearer ya29.test-token"
        return httpx.Response(200, json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {
                    "role": "model",
                    "parts": [{"functionCall": {"name": "respond", "args": {
                        "text": "Ich lerne Deutsch — I am learning German.",
                        "mood": "happy",
                    }}}],
                },
            }]
        }, request=httpx.Request("POST", url))

    monkeypatch.setattr(tutor, "http_post", fake_post)

    # First call: tries free AI Studio 3.8 -> 503, free AI Studio 3.5-lite -> 503, then succeeds on paid Vertex 3.8!
    r1 = client.post("/api/misaki/chat", headers={"X-Lang": "en"},
                     json={"messages": [{"role": "user", "text": "Give me a German sentence"}], "voice": False})
    assert r1.status_code == 200
    assert r1.json()["source"] == "ai"
    assert "Deutsch" in r1.json()["text"]
    urls = [u for u, _ in seen]
    assert "generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash" in urls[0]
    assert "generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite" in urls[1]
    assert urls[2] == vertex_auth.OAUTH_TOKEN_URL
    assert "aiplatform.googleapis.com" in urls[3]

    # Second call during 60s cooldown: skips overloaded free AI Studio and reuses cached OAuth2 Bearer token!
    seen.clear()
    r2 = client.post("/api/misaki/chat", headers={"X-Lang": "en"},
                     json={"messages": [{"role": "user", "text": "One more please"}], "voice": False})
    assert r2.status_code == 200
    assert r2.json()["source"] == "ai"
    assert len(seen) == 1
    assert "aiplatform.googleapis.com" in seen[0][0]
