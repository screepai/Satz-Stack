"""Invite codes and public origins used by multiplayer entry points."""
import os
import re
import secrets

from . import client_limits

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 5
_CODE = re.compile(rf"[{_CODE_ALPHABET}]{{{_CODE_LENGTH}}}")
_HOST = re.compile(r"[A-Za-z0-9.\-]+(:\d{1,5})?|\[[0-9A-Fa-f:.]+\](:\d{1,5})?")


def new_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def invite_code(value: str | None) -> str | None:
    code = (value or "").strip().upper()
    return code if _CODE.fullmatch(code) else None


def public_base(*, headers, scheme: str, netloc: str, peer_host: str | None = None) -> str:
    """The configured public URL, or the origin seen through a trusted reverse proxy."""
    if base := os.getenv("SYNTAX_STACK_PUBLIC_URL", "").strip().rstrip("/"):
        return base
    trust = True if peer_host is None else client_limits.is_trusted_proxy(peer_host)
    proto = (headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower() if trust else ""
    if proto not in ("http", "https"):
        proto = scheme
    host = (headers.get("x-forwarded-host") or "").split(",")[0].strip() if trust else ""
    if not _HOST.fullmatch(host):
        host = headers.get("host") or netloc
    return f"{proto}://{host}"


def websocket_origin(base: str) -> str:
    scheme, _, host = base.partition("://")
    if scheme not in ("http", "https") or not _HOST.fullmatch(host):
        return ""
    return ("wss://" if scheme == "https" else "ws://") + host
