"""In-memory hashed device and IP buckets shared by existing limiter seams."""
import hashlib


def identity(client, device=None):
    ip = client[0] if isinstance(client, tuple) else client
    return (ip, device) if device else client


def request_client(request):
    ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else None)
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


def take(hits, buckets_, now, window, record=True):
    for old in [k for k, v in hits.items() if not v or v[-1] <= now - window]:
        del hits[old]
    recent = [(key, cap, [t for t in hits.get(key, []) if t > now - window]) for key, cap in buckets_]
    if any(len(values) >= cap for _, cap, values in recent):
        return False
    if record:
        for key, _, values in recent:
            hits[key] = values + [now]
    return True
