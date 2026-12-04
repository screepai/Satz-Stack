"""Zero-dependency Vertex AI authentication & endpoint helper (paid failover when free AI Studio fails).

Supports:
  1. Google Service Account JSON file (`SYNTAX_STACK_VERTEX_SA_FILE`, or `/var/lib/syntax-stack/vertex-sa.json`
     when `SYNTAX_STACK_VERTEX_PROJECT` is set) using stdlib RS256 JWT -> OAuth2 Bearer token (cached ~50 min).
  2. Optional Vertex Express API key (`SYNTAX_STACK_VERTEX_API_KEY`).

Never logs private keys, JWTs, or access tokens.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
VERTEX_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
DEFAULT_SA_FILE = Path("/var/lib/syntax-stack/vertex-sa.json")

# DER DigestInfo prefix for SHA-256 (RFC 8017 Section 9.2)
_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")

_lock = threading.Lock()
_token_cache: tuple[str, str, float] = ("", "", 0.0)  # (cache_key, bearer_token, expires_monotonic)


def reset() -> None:
    global _token_cache
    with _lock:
        _token_cache = ("", "", 0.0)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _read_der_tlv(buf: bytes, offset: int) -> tuple[int, bytes, int]:
    """Parse one ASN.1 DER tag-length-value element."""
    if offset >= len(buf):
        raise ValueError("unexpected end of DER data")
    tag = buf[offset]
    offset += 1
    if offset >= len(buf):
        raise ValueError("truncated DER length")
    first = buf[offset]
    offset += 1
    if first < 0x80:
        length = first
    else:
        num_bytes = first & 0x7F
        if num_bytes == 0 or offset + num_bytes > len(buf):
            raise ValueError("invalid DER length")
        length = int.from_bytes(buf[offset : offset + num_bytes], "big")
        offset += num_bytes
    end = offset + length
    if end > len(buf):
        raise ValueError("DER value exceeds buffer")
    return tag, buf[offset:end], end


def _parse_rsa_private_key_pem(pem: str) -> tuple[int, int]:
    """Extract RSA modulus ``n`` and private exponent ``d`` from PKCS#8 or PKCS#1 PEM."""
    lines = [line.strip() for line in pem.replace("\\n", "\n").splitlines() if line.strip() and not line.startswith("-----")]
    der = base64.b64decode("".join(lines))
    tag, seq, _ = _read_der_tlv(der, 0)
    if tag != 0x30:
        raise ValueError("expected DER SEQUENCE")
    t0, _ver, pos = _read_der_tlv(seq, 0)
    if t0 != 0x02:
        raise ValueError("expected version INTEGER")
    t1, v1, pos = _read_der_tlv(seq, pos)
    if t1 == 0x30:
        # PKCS#8 PrivateKeyInfo: version, AlgorithmIdentifier, OCTET STRING(RSAPrivateKey)
        t2, pk_octets, _ = _read_der_tlv(seq, pos)
        if t2 != 0x04:
            raise ValueError("expected PKCS#8 OCTET STRING")
        tag_inner, rsa_seq, _ = _read_der_tlv(pk_octets, 0)
        if tag_inner != 0x30:
            raise ValueError("expected inner RSAPrivateKey SEQUENCE")
        _, _, pos = _read_der_tlv(rsa_seq, 0)  # version
        _, n_bytes, pos = _read_der_tlv(rsa_seq, pos)
        _, _e_bytes, pos = _read_der_tlv(rsa_seq, pos)
        _, d_bytes, _ = _read_der_tlv(rsa_seq, pos)
    elif t1 == 0x02:
        # PKCS#1 RSAPrivateKey: version, n, e, d, ...
        n_bytes = v1
        _, _e_bytes, pos = _read_der_tlv(seq, pos)
        _, d_bytes, _ = _read_der_tlv(seq, pos)
    else:
        raise ValueError("unsupported RSA private key structure")
    n = int.from_bytes(n_bytes, "big")
    d = int.from_bytes(d_bytes, "big")
    if n <= 0 or d <= 0:
        raise ValueError("invalid RSA key parameters")
    return n, d


def sign_rs256(message: bytes, private_key_pem: str) -> bytes:
    """Compute an RFC 8017 RSASSA-PKCS1-v1_5 SHA-256 signature using pure Python."""
    n, d = _parse_rsa_private_key_pem(private_key_pem)
    k = (n.bit_length() + 7) // 8
    digest_info = _SHA256_DIGEST_INFO + hashlib.sha256(message).digest()
    ps_len = k - len(digest_info) - 3
    if ps_len < 8:
        raise ValueError("RSA key too small for SHA-256")
    em = b"\x00\x01" + (b"\xff" * ps_len) + b"\x00" + digest_info
    sig_int = pow(int.from_bytes(em, "big"), d, n)
    return sig_int.to_bytes(k, "big")


def build_jwt_assertion(client_email: str, private_key_pem: str, *, now: Optional[int] = None) -> str:
    iat = int(now if now is not None else time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    claims = _b64url(json.dumps({
        "iss": client_email,
        "scope": VERTEX_SCOPE,
        "aud": OAUTH_TOKEN_URL,
        "iat": iat,
        "exp": iat + 3600,
    }, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{claims}".encode("ascii")
    signature = _b64url(sign_rs256(signing_input, private_key_pem))
    return f"{header}.{claims}.{signature}"


def _sa_file_path() -> Optional[Path]:
    explicit = (os.getenv("SYNTAX_STACK_VERTEX_SA_FILE") or "").strip()
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    return DEFAULT_SA_FILE if DEFAULT_SA_FILE.is_file() else None


def _load_service_account() -> Optional[dict]:
    path = _sa_file_path()
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    email = str(data.get("client_email") or data.get("email") or "").strip()
    key = str(data.get("private_key") or data.get("privateKey") or "").strip()
    project = str(data.get("project_id") or "").strip()
    if not email or not key:
        return None
    return {"email": email, "private_key": key, "project_id": project, "path": str(path)}


def project_id() -> str:
    env_proj = (os.getenv("SYNTAX_STACK_VERTEX_PROJECT") or "").strip()
    if env_proj:
        return env_proj
    sa = _load_service_account()
    return sa["project_id"] if sa else ""


def location() -> str:
    return (os.getenv("SYNTAX_STACK_VERTEX_LOCATION") or "").strip() or "global"


def configured() -> bool:
    """True when paid Vertex AI failover is configured (API key or service account + project)."""
    if (os.getenv("SYNTAX_STACK_VERTEX_API_KEY") or "").strip():
        return True
    return bool(project_id() and _load_service_account())


def endpoint(model: str) -> str:
    """Return the Vertex AI generateContent URL for ``model``."""
    proj = project_id()
    loc = location()
    if proj:
        host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
        return f"https://{host}/v1/projects/{proj}/locations/{loc}/publishers/google/models/{model}:generateContent"
    return f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"


def auth_headers(*, post_fn=None) -> dict[str, str]:
    """Return HTTP auth headers for Vertex AI (API key or cached OAuth2 Bearer token)."""
    global _token_cache
    api_key = (os.getenv("SYNTAX_STACK_VERTEX_API_KEY") or "").strip()
    if api_key:
        return {"x-goog-api-key": api_key}
    sa = _load_service_account()
    if not sa:
        raise ValueError("Vertex AI service account not configured")

    cache_key = f"{sa['path']}:{sa['email']}"
    now = time.monotonic()
    with _lock:
        if _token_cache[0] == cache_key and _token_cache[1] and now < _token_cache[2]:
            return {"Authorization": f"Bearer {_token_cache[1]}"}

    assertion = build_jwt_assertion(sa["email"], sa["private_key"])
    do_post = post_fn or (lambda url, **kw: httpx.post(url, trust_env=False, **kw))
    resp = do_post(
        OAUTH_TOKEN_URL,
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        },
        timeout=10.0,
    )
    resp.raise_for_status()
    payload = resp.json()
    token = str(payload.get("access_token") or "").strip()
    expires_in = max(60, min(3600, int(payload.get("expires_in") or 3600)))
    if not token:
        raise ValueError("Vertex OAuth2 response missing access_token")
    with _lock:
        _token_cache = (cache_key, token, time.monotonic() + expires_in - 300)
    return {"Authorization": f"Bearer {token}"}
