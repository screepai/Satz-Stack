"""Optional tutor (n8n webhook, or Gemini directly) for validated game context.

Two providers, picked on every call: ``n8n`` when ``SYNTAX_STACK_TUTOR_URL`` and ``SYNTAX_STACK_TUTOR_TOKEN`` are set
(preferred), else ``gemini`` when ``SYNTAX_STACK_GEMINI_API_KEY`` is set (REST call straight to Gemini, the request is
built in ``tutor_prompts.py`` exactly as the n8n flow builds it), else nothing (always canned). Both go through the same
``_run`` core below, so quotas, slots, cache, logging and the canned fallback behave identically.

Every tutor attempt ends in exactly one outcome: ``ai`` (fresh reply), ``cached`` (reply served from
the reply cache, no outbound call) or ``canned:<reason>`` with reason ``not_configured``,
``busy``, ``limit``, ``client_limit``, ``leak``, ``blocked`` or ``error``. One INFO line is logged per attempt (task,
outcome, latency in ms); the context, the reply text and the client are never logged.

Daily quotas count real outbound calls (cache hits are free): a global one
(``SYNTAX_STACK_TUTOR_DAILY_LIMIT``, protects cost) and a per-client one
(``SYNTAX_STACK_TUTOR_CLIENT_LIMIT``, stops one visitor from using up the global quota for everyone),
plus a 250-call IP ceiling when a device id is present. Both providers time out after 20 seconds.
Clients are identified by hashes of their device and IP, forgotten at local midnight.
"""
from __future__ import annotations

from . import client_limits, store

import asyncio
import base64
import copy
import hashlib
import json
import logging
import os
import re
import time
from collections import OrderedDict
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from threading import BoundedSemaphore, Lock, local as _thread_local
from typing import Any, Callable, Optional

import httpx

from . import i18n, tutor_prompts, vertex_auth

logger = logging.getLogger(__name__)
_slots = BoundedSemaphore(4)
_media_slots = BoundedSemaphore(4)
# Live voice sessions hold a slot for up to 5 minutes, so they get their own pool and never starve short
# speech / transcription / photo calls. Size with SYNTAX_STACK_LIVE_SLOTS (default 2).
_live_slots = BoundedSemaphore(max(1, int(os.getenv("SYNTAX_STACK_LIVE_SLOTS", "2") or 2)))
_slot_state = _thread_local()
_ORIG_HTTPX_POST = httpx.post
_ORIG_ASYNC_CLIENT = httpx.AsyncClient
_http_client = httpx.Client(trust_env=False, limits=httpx.Limits(max_connections=16, max_keepalive_connections=8))
_async_voice_clients: "OrderedDict[int, httpx.AsyncClient]" = OrderedDict()
_VOICE_TIMEOUT = httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=10.0)


@asynccontextmanager
async def _voice_http_client():
    """Reuse a pooled AsyncClient per event loop in production; respect monkeypatched httpx.AsyncClient in tests."""
    if httpx.AsyncClient is not _ORIG_ASYNC_CLIENT:
        async with httpx.AsyncClient(timeout=12, trust_env=False) as session:
            yield session
        return
    loop_id = id(asyncio.get_running_loop())
    client = _async_voice_clients.get(loop_id)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=_VOICE_TIMEOUT,
            trust_env=False,
            limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
        )
        _async_voice_clients[loop_id] = client
        _async_voice_clients.move_to_end(loop_id)
        while len(_async_voice_clients) > 4:
            _async_voice_clients.popitem(last=False)
    else:
        _async_voice_clients.move_to_end(loop_id)
    yield client


def http_post(url: str, *, httpx_module=httpx, **kwargs) -> httpx.Response:
    """Pooled HTTP POST in production; delegates to ``httpx.post`` when monkeypatched in tests."""
    if httpx_module.post is not _ORIG_HTTPX_POST:
        return httpx_module.post(url, trust_env=False, **kwargs)
    return _http_client.post(url, **kwargs)

CACHE_SIZE = 128
VOICE_CACHE_SIZE = 96
VOICE_CACHE_MAX_BYTES = 16_000_000
VOICE_CACHE_MAX_CLIP_BYTES = 480_000
VOICE_CACHE_MAX_TEXT = 160
DEFAULT_DAILY_LIMIT = 500
DEFAULT_CLIENT_LIMIT = 40
MAX_TRACKED_CLIENTS = 20_000  # memory bound; beyond it new clients are treated as over quota

_lock = Lock()
_cache: "OrderedDict[tuple[str, str, str], Any]" = OrderedDict()
_voice_cache: "OrderedDict[tuple[str, str], bytes]" = OrderedDict()
_voice_cache_bytes = 0
_day: date = date.today()
_calls = _ai = _fallback = _leaks = _blocked = 0
_per_client: dict[str, int] = {}
_model_cooldown: dict[str, float] = {}
MODEL_COOLDOWN_S = 60.0
_TRANSIENT_HTTP = frozenset((429, 500, 502, 503, 504))


SAFETY_SETTINGS = [{"category": "HARM_CATEGORY_" + category, "threshold": "BLOCK_LOW_AND_ABOVE"}
                   for category in ("HARASSMENT", "HATE_SPEECH", "SEXUALLY_EXPLICIT", "DANGEROUS_CONTENT")]


class ProviderBlocked(ValueError):
    pass


def _is_blocked(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid provider response")
    return bool(data.get("blocked") or data.get("promptFeedback", {}).get("blockReason")
                or data.get("finish_reason") == "SAFETY"
                or any(c.get("finishReason") == "SAFETY" for c in data.get("candidates", [])))


def _check_usable(data):
    if _is_blocked(data) or not any(
            value.strip() if isinstance(value, str) else value
            for value in (data.get(k) for k in ("text", "function_calls", "sentences", "audio"))):
        raise ProviderBlocked()


def request_tutor(url: str, payload: str, *, timeout: float) -> dict:
    response = http_post(
        url, content=payload,
        headers={"Content-Type": "application/json",
                 "X-Syntax-Stack-Token": os.environ["SYNTAX_STACK_TUTOR_TOKEN"]},
        timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Invalid tutor response")
    return data


GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_PREFIX = "gemini:"   # pseudo-URL (part of the cache key) that routes a call to the direct Gemini provider


def gemini_model(task: str) -> str:
    if task == tutor_prompts.VOICE_TASK:
        return tutor_prompts.VOICE_MODEL
    return (os.getenv("SYNTAX_STACK_GEMINI_MODEL") or "").strip() or tutor_prompts.default_model(task)


def is_transient_gemini_error(exc: Exception) -> bool:
    """True for temporary Gemini demand/outage failures (429, 5xx, timeout) that should try a fallback model."""
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _TRANSIENT_HTTP
    return False


def mark_model_unavailable(model: str, *, backend: str = "aistudio", cooldown_s: float = MODEL_COOLDOWN_S) -> None:
    key = model if ":" in model else f"{backend}:{model}"
    with _lock:
        _model_cooldown[key] = time.monotonic() + cooldown_s


def gemini_candidates(task: str, *, primary: Optional[str] = None) -> list[str]:
    """Ordered AI Studio model names for a task (kept for backward compatibility)."""
    return [m for b, m in gemini_route_candidates(task, primary=primary) if b == "aistudio"] or [primary or gemini_model(task)]


def gemini_route_candidates(task: str, *, primary: Optional[str] = None) -> list[tuple[str, str]]:
    """Ordered ``(backend, model)`` pairs: free AI Studio first, paid Vertex AI only as failover."""
    explicit = (os.getenv("SYNTAX_STACK_GEMINI_MODEL") or "").strip()
    first = primary or gemini_model(task)
    models = [first]
    if not explicit and first != tutor_prompts.DEFAULT_MODEL:
        models.append(tutor_prompts.DEFAULT_MODEL)

    chain: list[tuple[str, str]] = [("aistudio", m) for m in models]
    if vertex_auth.configured():
        chain.extend(("vertex", m) for m in models)

    now = time.monotonic()
    with _lock:
        fresh = [(b, m) for b, m in chain if _model_cooldown.get(f"{b}:{m}", 0.0) <= now]
    free = [item for item in chain if item[0] == "aistudio"]
    return fresh or [free[-1] if free else chain[-1]]


def gemini_endpoint_and_headers(backend: str, model: str) -> tuple[str, dict[str, str]]:
    if backend == "vertex":
        return vertex_auth.endpoint(model), vertex_auth.auth_headers(post_fn=http_post)
    return GEMINI_ENDPOINT.format(model=model), {"x-goog-api-key": os.environ["SYNTAX_STACK_GEMINI_API_KEY"]}


def post_gemini_with_fallback(task: str, build_request: Callable[[str], dict], *, timeout: float,
                              httpx_module=httpx) -> tuple[httpx.Response, str]:
    """POST one generateContent request down the task's route chain, skipping to the next model on transient errors.

    ``build_request`` receives the chosen model (some requests tune thinking per model). Returns the raised-for-status
    response and the model that answered; non-transient errors and the last candidate's error propagate."""
    candidates = gemini_route_candidates(task)
    last_exc: Optional[Exception] = None
    for idx, (backend, chosen) in enumerate(candidates):
        try:
            endpoint, headers = gemini_endpoint_and_headers(backend, chosen)
            response = http_post(endpoint, httpx_module=httpx_module, json=build_request(chosen),
                                 headers=headers, timeout=timeout)
            response.raise_for_status()
            return response, chosen
        except Exception as exc:
            if idx < len(candidates) - 1 and is_transient_gemini_error(exc):
                mark_model_unavailable(chosen, backend=backend)
                last_exc = exc
                continue
            raise
    raise last_exc or ValueError(f"{task}: no Gemini candidates")


def request_gemini(model: str, payload: str, *, timeout: float) -> dict:
    """Call Gemini directly (free AI Studio first, paid Vertex AI only on transient failure).

    Keys and bearer tokens travel only in headers (never in the URL, never logged)."""
    body = json.loads(payload)
    voice = body.get("task") == tutor_prompts.VOICE_TASK
    if voice:
        request = tutor_prompts.build_voice_request(body)
        response = http_post(
            tutor_prompts.VOICE_ENDPOINT,
            json=request,
            headers={"x-goog-api-key": os.environ["SYNTAX_STACK_GEMINI_API_KEY"]},
            timeout=timeout,
        )
        if response.status_code in _TRANSIENT_HTTP:
            return {"status": response.status_code}
        response.raise_for_status()
        return tutor_prompts.parse_voice_response(response.json())

    task = body.get("task")
    candidates = gemini_route_candidates(task, primary=model)
    last_exc: Optional[Exception] = None
    for idx, (backend, chosen) in enumerate(candidates):
        has_fallback = idx < len(candidates) - 1
        request = tutor_prompts.build_request(body, chosen)
        request["safetySettings"] = SAFETY_SETTINGS
        try:
            url, headers = gemini_endpoint_and_headers(backend, chosen)
            response = http_post(
                url,
                json=request,
                headers=headers,
                timeout=timeout,
            )
            response.raise_for_status()
        except Exception as exc:
            if has_fallback and is_transient_gemini_error(exc):
                mark_model_unavailable(chosen, backend=backend)
                nb, nm = candidates[idx + 1]
                logger.warning("Gemini %s:%s unavailable (%s); falling back to %s:%s",
                               backend, chosen, type(exc).__name__, nb, nm)
                last_exc = exc
                continue
            raise
        data = response.json()
        if _is_blocked(data):
            raise ProviderBlocked()
        result = tutor_prompts.parse_response(data, task)
        _check_usable(result)
        return result
    raise last_exc or ValueError("No Gemini candidate succeeded")


def _call(url: str, payload: str) -> dict:
    if url.startswith(GEMINI_PREFIX):
        return request_gemini(url[len(GEMINI_PREFIX):], payload, timeout=20)
    result = request_tutor(url, payload, timeout=20)
    if json.loads(payload).get("task") in {"coach", "explain", "debrief", "rematch", "misaki_chat", "misaki_puzzle", tutor_prompts.VOICE_TRANSLATION_TASK} or _is_blocked(result):
        _check_usable(result)
    return result


def _ask(url: str, payload: str) -> str:
    text = _call(url, payload).get("text")
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 750:
        raise ValueError("Missing or invalid tutor text")
    return text.strip()


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


def daily_limit() -> int:
    return _env_int("SYNTAX_STACK_TUTOR_DAILY_LIMIT", DEFAULT_DAILY_LIMIT)


def client_limit() -> int:
    return _env_int("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", DEFAULT_CLIENT_LIMIT)


def client_key(ip: Optional[str]) -> Optional[str]:
    """Opaque per-day key for a client IP (never stored or logged in clear)."""
    if not ip:
        return None
    keys = client_limits.keys(ip)
    return keys if len(keys) > 1 else keys[0]



def provider() -> Optional[str]:
    """``"n8n"`` (preferred), ``"gemini"`` (direct, key only) or ``None``."""
    if os.getenv("SYNTAX_STACK_TUTOR_URL") and os.getenv("SYNTAX_STACK_TUTOR_TOKEN"):
        return "n8n"
    if os.getenv("SYNTAX_STACK_GEMINI_API_KEY"):
        return "gemini"
    return None


def configured() -> bool:
    return provider() is not None


def _roll_day() -> None:
    """Reset the counters at local midnight. Caller holds ``_lock``."""
    global _day, _calls, _ai, _fallback, _leaks, _blocked
    today = date.today()
    if today != _day:
        _day, _calls, _ai, _fallback = today, 0, 0, 0
        _per_client.clear()
        _leaks = _blocked = 0


def stats(*, include_store: bool = False) -> dict:
    """Keep the original default schema; health also exposes the active store."""
    with _lock:
        _roll_day()
        counters = store.daily_stats(_day, {"calls_today": _calls, "ai_today": _ai,
                                           "fallback_today": _fallback, "leak_today": _leaks,
                                           "blocked_today": _blocked})
        result = {"configured": configured(), "provider": provider(), **counters,
                  "limit": daily_limit(), "client_limit": client_limit()}
        if include_store:
            result["store"] = store.kind()
        return result


def reset() -> None:
    """Clear process-local cache and counters (used by tests)."""
    global _day, _calls, _ai, _fallback, _leaks, _blocked, _voice_cache_bytes
    with _lock:
        _cache.clear()
        _voice_cache.clear()
        _voice_cache_bytes = 0
        _per_client.clear()
        _model_cooldown.clear()
        _leaks = _blocked = 0
        _day, _calls, _ai, _fallback = date.today(), 0, 0, 0
    vertex_auth.reset()


def _finish(task: str, started: float, outcome: str, value: Any, fallback: Any) -> tuple[Any, str]:
    global _ai, _fallback, _leaks, _blocked
    ms = round((time.monotonic() - started) * 1000)
    if outcome.startswith("canned"):
        with _lock:
            _roll_day()
            _fallback += 1
            if outcome == "canned:blocked":
                _blocked += 1
            if outcome == "canned:leak":
                _leaks += 1
            names = ["fallback_today"]
            if outcome in {"canned:blocked", "canned:leak"}:
                names.append("blocked_today" if outcome == "canned:blocked" else "leak_today")
            store.daily_increment(_day, names)
        value, source = fallback, "canned"
    else:
        source = "ai"
        if outcome == "ai":
            with _lock:
                _ai += 1
                store.daily_increment(_day, ["ai_today"])
    logger.info("tutor task=%s outcome=%s latency_ms=%d", task, outcome, ms)
    return value, source


@contextmanager
def _call_slot(client: Optional[str], *, media: bool = False, live: bool = False):
    global _calls
    media = media or live  # live sessions follow the media rules (own quota unit, no nested reuse)
    # Nested helper calls (e.g. RAG query embeddings inside an active chat agent turn)
    # reuse the parent's slot and quota unit instead of deadlocking or double-charging.
    if not media and getattr(_slot_state, "active", False):
        yield ""
        return
    sem = _live_slots if live else _media_slots if media else _slots
    if not sem.acquire(blocking=False):
        yield "canned:busy"
        return
    prev_active = getattr(_slot_state, "active", False)
    try:
        who = client_key(client)
        limit, per_client = daily_limit(), client_limit()
        with _lock:
            _roll_day()
            buckets = client_limits.buckets(who, per_client, 250) if who else []

            def memory():
                global _calls
                if _calls >= limit:
                    return "canned:limit"
                if any(_per_client.get(k, 0) >= cap or (k not in _per_client and len(_per_client) >= MAX_TRACKED_CLIENTS) for k, cap in buckets):
                    return "canned:client_limit"
                _calls += 1
                for k, _ in buckets:
                    _per_client[k] = _per_client.get(k, 0) + 1
                return ""

            over = store.daily_take(_day, limit, buckets, memory)
        if not over and not media:
            _slot_state.active = True
        yield over
    finally:
        if not media:
            _slot_state.active = prev_active
        sem.release()


def _provider_context(value: Any, guards: list[dict]) -> Any:
    if isinstance(value, list):
        return [_provider_context(item, guards) for item in value]
    if not isinstance(value, dict):
        return value
    guard = value.get("_tutor_guard")
    if guard:
        guards.append(guard)
    result = {key: _provider_context(item, guards) for key, item in value.items()
              if key != "_tutor_guard"}
    if guard and "goal" in result:
        goal = {} if guard.get("hidden") else guard["goal"]
        result["goal"] = {key: goal[key] for key in ("subj", "verb") if key in goal}
        result["goal"].update({key: ([{} for _ in item] if isinstance(item, list) else {})
                               for key, item in goal.items() if key in ("obj", "obj2", "pps")})
    return result


def _leaks_answer(reply: Any, guards: list[dict]) -> bool:
    from .checker import check_sentence, sentence_tokens
    from .lexicon import LexiconError, load_lexicon

    def texts(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from texts(item)
        elif isinstance(value, list):
            for item in value:
                yield from texts(item)

    def words(text):
        return re.findall(r"[^\W\d_]+", text.casefold())

    try:
        nouns = {word.casefold(): word for word in load_lexicon().noun_forms}
        for text in texts(reply):
            normalized = " " + " ".join(words(text)) + " "
            for guard in guards:
                if any(" " + " ".join(words(phrase)) + " " in normalized for phrase in guard["phrases"]):
                    return True
            # Sentence boundaries and quotation marks also isolate German examples in prose.
            quoted = re.findall(r"'([^'\n]+)'", text)
            for span in quoted + re.split(r'[.!?;:\n"\u201c\u201d\u201e\u00ab\u00bb`\u2018\u2019]', text):
                span = span.strip(" -'()[]")
                if not span:
                    continue
                tokens = sentence_tokens(span)
                tokens = [nouns.get(token.casefold(), token.lower()) for token in tokens]
                for guard in guards:
                    try:
                        if check_sentence(tokens, guard["goal"]).ok:
                            return True
                    except LexiconError:
                        continue
        return False
    except Exception as exc:
        logger.warning("Tutor leak check failed (%s)", type(exc).__name__)
        return True


def _run(task: str, context: dict, fallback: Any, client: Optional[str], lang: Optional[str],
         ask: Callable[[str, str], Any], *, cache: bool = True, media: bool = False) -> tuple[Any, str]:
    """Shared core of ``feedback`` and ``ask_json``: configuration check, quotas, cache, slots, logging.

    ``ask(url, payload)`` makes the call and returns the validated reply (a string or a dict); it raises
    ``ValueError`` & co. for a bad reply. Returns ``(reply, "ai")`` or ``(fallback, "canned")``."""
    lang = i18n.resolve(lang)
    started = time.monotonic()
    kind = provider()
    if kind is None:
        return _finish(task, started, "canned:not_configured", None, fallback)
    url = os.environ["SYNTAX_STACK_TUTOR_URL"] if kind == "n8n" else GEMINI_PREFIX + gemini_model(task)
    limit = daily_limit()
    if limit == 0:
        return _finish(task, started, "canned:limit", None, fallback)
    guards: list[dict] = []
    context = _provider_context(context, guards)
    from .grammar_cards import summaries
    cards = summaries(context, lang)
    if cards:
        context = {**context, "grammar_cards": cards}
    try:
        from . import bank
        content_lang = context.get("lang", bank.content_language())
        payload = json.dumps({"task": task, "lang": lang, "context": context,
                              "content_language": content_lang}, ensure_ascii=False)
    except (TypeError, ValueError):
        return _finish(task, started, "canned:error", None, fallback)
    key = (url, lang, payload)
    with _lock:
        hit = store.cache_get(key, _cache) if cache else None
    if hit is not None:
        value, outcome = hit
        # Different private goals can share the trimmed provider cache key.
        if outcome == "ai" and guards and _leaks_answer(value, guards):
            return _finish(task, started, "canned:leak", None, fallback)
        return _finish(task, started, "cached" if outcome == "ai" else outcome, copy.deepcopy(value), fallback)
    with _call_slot(client, media=media) as over:
        if over:
            return _finish(task, started, over, None, fallback)
        try:
            call_payload = payload
            if task in {"coach", "explain", "rematch", "debrief", "misaki_puzzle"}:
                from .misaki_rag import retrieve_for_feedback
                if excerpts := retrieve_for_feedback(context, cards, lang, client):
                    enriched = {**context, "retrieved_context": excerpts}
                    call_payload = json.dumps({"task": task, "lang": lang, "context": enriched,
                                               "content_language": content_lang}, ensure_ascii=False)
            reply = ask(url, call_payload)
            outcome = "canned:leak" if guards and _leaks_answer(reply, guards) else "ai"
        except ProviderBlocked:
            reply, outcome = fallback, "canned:blocked"
        except httpx.HTTPStatusError as exc:
            err_status = ""
            try:
                err_obj = exc.response.json().get("error")
                raw_status = err_obj.get("status") if isinstance(err_obj, dict) else None
                if isinstance(raw_status, str) and re.fullmatch(r"[A-Z0-9_]{1,40}", raw_status):
                    err_status = " " + raw_status
            except Exception:
                pass
            logger.warning("Tutor unavailable (HTTPStatusError %s%s)", exc.response.status_code, err_status)
            return _finish(task, started, "canned:error", None, fallback)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError) as exc:
            logger.warning("Tutor unavailable (%s)", type(exc).__name__)
            return _finish(task, started, "canned:error", None, fallback)
        if outcome == "canned:leak":
            reply = fallback
        if cache:
            with _lock:
                store.cache_set(key, (copy.deepcopy(reply), outcome), _cache, CACHE_SIZE)
        return _finish(task, started, outcome, reply, fallback)


def _voice_cache_key(speech: dict) -> Optional[tuple[str, str]]:
    """Only cache short deterministic German clips (word cards, puzzle sentences, check cards)."""
    if speech.get("lang") != "de":
        return None
    text = speech.get("text")
    if isinstance(text, str) and 0 < len(text) <= VOICE_CACHE_MAX_TEXT:
        return ("de", text)
    return None


def _voice_cache_get(key: tuple[str, str]) -> Optional[bytes]:
    with _lock:
        clip = _voice_cache.get(key)
        if clip is not None:
            _voice_cache.move_to_end(key)
        return clip


def _voice_cache_put(key: tuple[str, str], pcm: bytes) -> None:
    global _voice_cache_bytes
    if not pcm or len(pcm) > VOICE_CACHE_MAX_CLIP_BYTES:
        return
    with _lock:
        old = _voice_cache.pop(key, None)
        if old is not None:
            _voice_cache_bytes -= len(old)
        _voice_cache[key] = pcm
        _voice_cache_bytes += len(pcm)
        while len(_voice_cache) > VOICE_CACHE_SIZE or _voice_cache_bytes > VOICE_CACHE_MAX_BYTES:
            _, evicted = _voice_cache.popitem(last=False)
            _voice_cache_bytes -= len(evicted)


async def stream_voice(speech: dict, client: Optional[str], *, max_bytes: int):
    """Relay Gemini's 24 kHz mono PCM audio within the same tutor quota and concurrency limit."""
    started = time.monotonic()
    cache_key = _voice_cache_key(speech)
    if cache_key is not None:
        cached = _voice_cache_get(cache_key)
        if cached is not None and len(cached) <= max_bytes:
            _finish(tutor_prompts.VOICE_TASK, started, "cached", None, None)
            for offset in range(0, len(cached), 24_000):
                yield cached[offset:offset + 24_000]
            return
    count = 0
    captured = bytearray() if cache_key is not None else None
    with _call_slot(client, media=True) as over:
        if over:
            _finish(tutor_prompts.VOICE_TASK, started, over, None, None)
            return
        outcome = "canned:error"
        try:
            async with _voice_http_client() as session:
                for fallback in (False, True):
                    body = tutor_prompts.build_voice_request({"context": {**speech, "fallback": fallback}})
                    body.update(stream=True, response_format={"type": "audio", "mime_type": "audio/l16", "sample_rate": 24000})
                    try:
                        async with session.stream("POST", tutor_prompts.VOICE_ENDPOINT, json=body,
                                                  headers={"x-goog-api-key": os.environ["SYNTAX_STACK_GEMINI_API_KEY"]}) as response:
                            if response.status_code in _TRANSIENT_HTTP and not fallback:
                                continue
                            response.raise_for_status()
                            async for line in response.aiter_lines():
                                if not line.startswith("data: {"):
                                    continue
                                event = json.loads(line[6:])
                                if event.get("event_type") == "interaction.completed" and count:
                                    outcome = "ai"
                                    if cache_key is not None and captured is not None:
                                        _voice_cache_put(cache_key, bytes(captured))
                                    return
                                delta = event.get("delta", {})
                                if event.get("event_type") != "step.delta" or delta.get("type") != "audio":
                                    continue
                                encoded = delta["data"]
                                mime = delta.get("mime_type", "audio/l16").lower()
                                if mime.split(";", 1)[0] != "audio/l16" or len(encoded) > 4 * ((max_bytes + 2) // 3):
                                    raise ValueError("Invalid speech stream format")
                                pcm = base64.b64decode(encoded, validate=True)
                                if count + len(pcm) > max_bytes or len(pcm) % 2:
                                    raise ValueError("Invalid speech stream length")
                                if pcm:
                                    count += len(pcm)
                                    if captured is not None and len(captured) + len(pcm) <= VOICE_CACHE_MAX_CLIP_BYTES:
                                        captured.extend(pcm)
                                    elif captured is not None:
                                        captured = None
                                    yield pcm
                            raise ValueError("Incomplete speech stream")
                    except httpx.TimeoutException:
                        if not fallback and count == 0:
                            continue
                        raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("Tutor voice stream unavailable (%s)", type(exc).__name__)
            if count:
                raise RuntimeError("Incomplete Misaki voice stream") from None
        finally:
            _finish(tutor_prompts.VOICE_TASK, started, outcome, None, None)


def feedback(task: str, context: dict, fallback: str, client: Optional[str] = None,
             lang: Optional[str] = None) -> dict:
    """Ask the tutor; ``client`` is the requester's IP (used only for the per-client quota).

    ``lang`` (``"vi"`` / ``"en"``, default: the request's) is sent to the provider in the body of every task so the reply is
    written in that language, and is part of the cache key so a reply is never served to the other language."""
    text, source = _run(task, context, fallback, client, lang, lambda url, payload: _ask(url, payload))
    return {"text": text, "source": source}


def ask_json(task: str, context: dict, fallback: dict, validate: Callable[[dict], dict],
             client: Optional[str] = None, lang: Optional[str] = None, *, cache: bool = True) -> dict:
    """Like ``feedback`` for tasks that need a structured reply (``misaki_chat``, ``misaki_puzzle``).

    Same quotas, slots, cache, day roll and log line. ``validate(raw_reply_object)`` returns the cleaned dict or raises
    ``ValueError`` / ``KeyError`` / ``TypeError``; any such error means the AI failed. Returns
    ``{**validated, "source": "ai"}`` or ``{**fallback, "source": "canned"}``."""
    def ask(url: str, payload: str) -> dict:
        raw = _call(url, payload)
        if task == tutor_prompts.VOICE_TASK and raw.get("status") in _TRANSIENT_HTTP:
            body = json.loads(payload)
            body["context"]["fallback"] = True
            raw = _call(url, json.dumps(body, ensure_ascii=False))
        return validate(raw)

    value, source = _run(task, context, fallback, client, lang, ask, cache=cache,
                         media=(task == tutor_prompts.VOICE_TASK))
    return {**value, "source": source}
