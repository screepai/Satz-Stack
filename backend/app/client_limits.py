"""Hashed device and IP buckets shared by existing limiter seams."""
import hashlib
import ipaddress
import os

from . import store


_PROXY_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
)


def is_trusted_proxy(peer_host: str | None) -> bool:
    """True when forwarded headers (CF-Connecting-IP, X-Forwarded-*) from ``peer_host`` may be trusted.

    Controlled by ``SYNTAX_STACK_TRUST_PROXY`` ('1'/'true'/'yes' to trust any peer, '0'/'false'/'no' to trust none).
    By default, trusts loopback, RFC1918/ULA private proxy peers (Cloudflare Tunnel / Docker / local nginx) and
    FastAPI's TestClient, while ignoring spoofed headers from direct public-internet peers."""
    env = os.getenv("SYNTAX_STACK_TRUST_PROXY", "").strip().lower()
    if env in ("1", "true", "yes"):
        return True
    if env in ("0", "false", "no"):
        return False
    if not peer_host:
        return False
    if peer_host in ("testclient", "localhost"):
        return True
    try:
        addr = ipaddress.ip_address(peer_host)
        return any(addr in net for net in _PROXY_NETS)
    except ValueError:
        return False


def identity(client, device=None):
    ip = client[0] if isinstance(client, tuple) else client
    return (ip, device) if device else client


def request_client(request):
    peer = request.client.host if request.client else None
    forwarded = request.headers.get("cf-connecting-ip", "").strip() if is_trusted_proxy(peer) else ""
    ip = forwarded or peer
    device = request.headers.get("x-device-id", "").strip()
    return identity(ip, device if 0 < len(device) <= 64 else None)


def keys(client):
    ip, device = client if isinstance(client, tuple) else (client, None)
    def hashed(value):
        return hashlib.sha256(value.encode()).hexdigest()[:20]
    ip_key = hashed("ip:" + (ip or "unknown"))
    return (hashed("device:" + device), ip_key) if device else (ip_key,)


def buckets(key, limit, ip_limit=None):
    keys_ = key if isinstance(key, tuple) else (key,)
    return [(k, limit if i == 0 else (ip_limit or limit * 10)) for i, k in enumerate(keys_)]


def take(hits, buckets_, now, window, record=True, *, scope="client"):
    return store.take(scope, hits, buckets_, now, window, record)
