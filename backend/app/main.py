"""Satz Stack backend: FastAPI app. API under /api, static frontend at / (if ../frontend exists)."""
from __future__ import annotations

from . import client_limits, store

import asyncio
import base64
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Annotated, Any, Literal, Optional
from urllib.parse import urlsplit

from contextlib import asynccontextmanager

from .diagnostics import CHECKER_GROUPS, FEEDBACK_GROUPS

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, model_validator

from . import bank, custom, drill, hints, i18n, lexicon_api, misaki, misaki_learning, misaki_live, misaki_speech, misaki_vision, misaki_voice, nicknames, pvp, ranked, reinforce_store, rescue_engine, rooms, rows, rows_engine, rows_runs, stories, tutor
from .i18n import tr
from .difficulty import Level, STANDARD
from . import dashboard_updates, play_links, room_copilot, room_exports, sync, tournament
from .misaki_limits import LIMITS as MISAKI_LIMITS
from . import listen_tts
from .misaki_profile import LearnerProfile
from .misaki_reinforcement import OutcomeMode, ReinforcementSnapshot, StrategyName, SurfaceMode
from .puzzle_sessions import PlayCredentials, PlayContext


# The interactive API docs (/docs, /redoc, /openapi.json) are a free map of the API, so they are off
# unless SYNTAX_STACK_API_DOCS=1 (handy locally).
_DOCS = os.getenv("SYNTAX_STACK_API_DOCS", "").strip() in ("1", "true", "yes")
@asynccontextmanager
async def _lifespan(_app):
    store.kind()
    yield
    pvp.shutdown()  # a deploy / restart ends every live 1v1 match (reason server_restart, no rating change)


app = FastAPI(title="Satz Stack API", version="1.0", lifespan=_lifespan,
              docs_url="/docs" if _DOCS else None, redoc_url="/redoc" if _DOCS else None,
              openapi_url="/openapi.json" if _DOCS else None)
sync.register_routes(app)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
)

# Largest request body accepted. Real requests are a few KB (the biggest is a Wort Rescue
# /next with every puzzle seen this game); without a limit a single 100 MB body would be parsed
# into memory before validation even starts.
MAX_BODY_BYTES = 64 * 1024
# A ranked or verified Satz Rows run's move list (up to 3000 moves, ~35 bytes each) is the one legitimately big body.
MAX_FINISH_BODY_BYTES = 192 * 1024
_FINISH_PATH = re.compile(r"^/api/(rows/)?runs/[0-9a-f]{16}/finish$")


class _BodyTooLarge(Exception):
    """Internal sentinel caught by _BodyLimit to answer cleanly with HTTP 413 instead of 500."""


class _BodyLimit:
    """Pure ASGI middleware: 413 for a declared or streamed body over the limit; 400 for conflicting Content-Length."""

    def __init__(self, app, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        if scope["method"] in ("POST", "PUT") and (scope.get("path") == "/api/sync" or
                                                       scope.get("path", "").startswith("/api/sync/")):
            return await self.app(scope, receive, send)  # sync bounds its own stream before JSON parsing
        limit = MAX_FINISH_BODY_BYTES if _FINISH_PATH.match(scope.get("path", "")) else self.limit
        if scope.get("path") == "/api/misaki/transcribe":
            limit = 350_000  # bounded base64 audio; other API requests retain their existing caps
        elif scope.get("path") == "/api/misaki/photo":
            limit = 1_400_000  # bounded base64 photo for Snap & Learn Photo Clinic
        cl_values = [v.strip() for k, v in (scope.get("headers") or []) if k.lower() == b"content-length"]
        if len(set(cl_values)) > 1:
            response = JSONResponse({"detail": tr("Yêu cầu không hợp lệ.", "Invalid request.")}, status_code=400)
            return await response(scope, receive, send)
        declared = cl_values[0] if cl_values else b""
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"detail": tr("Yêu cầu quá lớn.", "The request is too large.")}, status_code=413)
            return await response(scope, receive, send)
        seen = 0
        exceeded = False
        started = False

        async def guarded_send(message):
            nonlocal started
            if exceeded:
                return  # suppress FastAPI's 400 parse error; _BodyLimit responds with 413 below
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        async def limited():
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    raise _BodyTooLarge()
            return message

        try:
            await self.app(scope, limited, guarded_send)
        except _BodyTooLarge:
            pass
        if exceeded and not started:
            response = JSONResponse({"detail": tr("Yêu cầu quá lớn.", "The request is too large.")}, status_code=413)
            await response(scope, receive, send)


app.add_middleware(_BodyLimit, limit=MAX_BODY_BYTES)  # added last = runs first
# Language of the request (header ``X-Lang: en|vi``, default vi) for every message built while it is served; the
# outermost middleware, so the 413 above is localized too. See app/i18n.py.
app.add_middleware(i18n.LangMiddleware)


def _client_ip(request: Request) -> Optional[str]:
    """The visitor's IP: Cloudflare's CF-Connecting-IP when present, else the direct peer."""
    return client_limits.request_client(request)


# Cache policy for responses that pass through a CDN (Cloudflare caches .css/.js by default and
# otherwise falls back to its own 4-hour TTL). The frontend's files have fixed names and the JS
# modules import each other by plain relative paths, so a long cache would serve old CSS next to
# new JS after a deploy. Code and pages therefore revalidate every time (cheap: StaticFiles answers
# a matching ETag with 304); images and icons change rarely and may be cached for a day.
_REVALIDATE = (".html", ".css", ".js", ".json", ".xml", ".txt")
_CACHE_A_DAY = (".png", ".ico", ".svg")


# Browser hardening sent on every response. The page itself also gets a Content-Security-Policy
# (see _index), which needs the import map's hash.
_SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=(), payment=(), usb=()",
}


@app.middleware("http")
async def _cache_headers(request, call_next):
    response = await call_next(request)
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    path = request.url.path
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    elif request.query_params.get("v") and path.endswith((".css", ".js")) and response.status_code == 200:
        # versioned by render_index(): the URL changes on every deploy, so cache it for good
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path == "/" or path.endswith(_REVALIDATE):
        response.headers["Cache-Control"] = "no-cache"
    elif path.endswith(_CACHE_A_DAY):
        response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.exception_handler(bank.BankError)
async def _bank_error(_, exc: bank.BankError):
    body = {"detail": str(exc)}
    if code := getattr(exc, "code", None):  # e.g. ``round_over`` from a room-race deadline
        body["code"] = code
    return JSONResponse(body, status_code=exc.status)


@app.exception_handler(custom.CustomError)
async def _custom_error(_, exc: custom.CustomError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


@app.exception_handler(rows.RowsError)
async def _rows_error(_, exc: rows.RowsError):
    return JSONResponse({"detail": str(exc)}, status_code=422)


@app.exception_handler(rows.LevelNotFound)
async def _level_not_found(_, exc: rows.LevelNotFound):
    return JSONResponse({"detail": exc.args[0]}, status_code=404)


# --------------------------------------------------------------------------- models

Topic = Literal["variables", "conditions", "loops", "functions"]
Kind = Literal["rescue", "debug", "last_commit"]


class NextRequest(PlayCredentials):
    grammar: Optional[str] = Field(default=None, max_length=80)
    set_id: Optional[str] = Field(default=None, max_length=80)
    listen: bool = False
    listen_disabled: bool = False
    met_grammar: list[str] = Field(default_factory=list, max_length=80)
    topic: Optional[Topic] = None
    tier: Optional[Literal[1, 2, 3]] = None
    level: Level = STANDARD
    kind: Kind = "rescue"
    template_id: Optional[str] = Field(default=None, max_length=80)
    different_from: Optional[str] = Field(default=None, min_length=1, max_length=80)
    # list caps: far above real play (a game sees well under 200 puzzles; the client sends the last 500)
    exclude_ids: list[str] = Field(default_factory=list, max_length=1000)
    exclude_templates: list[str] = Field(default_factory=list, max_length=50)
    # The bug line the player tapped in a live 1v1 match.
    bug: Optional[int] = Field(default=None, ge=1, le=1_000_000)


class CustomSetRequest(BaseModel):
    # Sentence validation belongs to custom, so errors use the request's language.
    text: str
    level: Level = STANDARD


class MisakiMessage(BaseModel):
    role: Literal["user", "misaki"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MISAKI_LIMITS["message_chars"])]


class OrderItem(BaseModel):
    line_id: str = Field(max_length=40)
    indent: int


class MisakiAttempt(BaseModel):
    puzzle_id: str = Field(max_length=80)
    option_id: Optional[str] = Field(default=None, max_length=40)
    order: Optional[list[OrderItem]] = Field(default=None, max_length=30)
    reveal: bool = False


class MisakiPuzzleReview(BaseModel):
    set_id: Optional[str] = Field(default=None, pattern=r"^[a-z2-7]{8}$")  # accepted from older clients
    attempts: list[MisakiAttempt] = Field(min_length=1, max_length=MISAKI_LIMITS["review_attempts"])


class TokenPlacement(BaseModel):
    id: str = Field(max_length=40)
    col: int


class RowPlacement(BaseModel):
    row: int
    tokens: list[TokenPlacement] = Field(default_factory=list, max_length=30)


class MisakiRowsReview(BaseModel):
    level_id: str = Field(pattern=r"^d[0-9]{1,3}$")
    rows: list[RowPlacement] = Field(max_length=30)
    previous_rows: Optional[list[RowPlacement]] = Field(default=None, max_length=30)


class MisakiGrammarHistory(BaseModel):
    key: str = Field(pattern=r"^[a-z_]{1,40}$")
    recent: list[Literal[0, 1]] = Field(min_length=1, max_length=MISAKI_LIMITS["grammar_recent"])


class MisakiMistakeHabit(BaseModel):
    error_group: str = Field(min_length=1, max_length=MISAKI_LIMITS["error_group_chars"])
    count: int = Field(ge=1, le=200)
    topic: Optional[Topic] = None


class MisakiDueReview(BaseModel):
    grammar: str = Field(pattern=r"^[a-z_]{1,40}$")
    prep: Optional[str] = Field(default=None, max_length=24)
    verb: Optional[str] = Field(default=None, max_length=32)
    conjunction: Optional[str] = Field(default=None, max_length=24)


class StoryCheckRequest(BaseModel):
    answers: dict[Annotated[str, StringConstraints(pattern=r"^q\d+$")], Literal["a", "b", "c"]] = Field(default_factory=dict, max_length=10)


class MisakiDiaryEntry(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    mode: OutcomeMode
    grammar: Optional[str] = Field(default=None, pattern=r"^[a-z_]{1,40}$")
    passed: Optional[int] = Field(default=None, ge=0, le=MISAKI_LIMITS["diary_count_max"])
    total: Optional[int] = Field(default=None, ge=0, le=MISAKI_LIMITS["diary_count_max"])
    note: Optional[str] = Field(default=None, max_length=MISAKI_LIMITS["diary_note_chars"])


class MisakiContext(BaseModel):
    profile: Optional[LearnerProfile] = None
    activity: Optional[misaki_learning.ActivitySpec] = None
    level: Optional[Level] = None
    weak_topics: list[Topic] = Field(default_factory=list, max_length=MISAKI_LIMITS["weak_topics"])
    recent_mistakes: bool = False
    mistake_habits: list[MisakiMistakeHabit] = Field(default_factory=list, max_length=MISAKI_LIMITS["mistake_habits"])
    due_reviews: list[MisakiDueReview] = Field(default_factory=list, max_length=MISAKI_LIMITS["due_reviews"])
    rows_completed: Optional[list[str]] = Field(default=None, max_length=40)
    puzzle_review: Optional[MisakiPuzzleReview] = None
    rows_review: Optional[MisakiRowsReview] = None
    puzzle_request: Optional[Literal["review", "follow_up"]] = None
    previous_action: Optional[dict[str, Any]] = Field(default=None, max_length=8)
    memory: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MISAKI_LIMITS["memory_chars"])]] = Field(default_factory=list, max_length=MISAKI_LIMITS["memory_items"])
    grammar_history: list[MisakiGrammarHistory] = Field(default_factory=list, max_length=MISAKI_LIMITS["grammar_history"])
    reinforcement: Optional[ReinforcementSnapshot] = None
    diary: list[MisakiDiaryEntry] = Field(default_factory=list, max_length=MISAKI_LIMITS["diary_entries"])
    leeches: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MISAKI_LIMITS["leech_chars"])]] = Field(default_factory=list, max_length=MISAKI_LIMITS["leeches"])


class MisakiVoiceOptions(BaseModel):
    voice: bool = True
    voice_language: Optional[Literal["vi", "en", "ja"]] = None
    defer_voice_translation: bool = False

    def translation_language(self) -> Optional[str]:
        return self.voice_language if self.voice and self.voice_language != i18n.cur() else None


class MisakiChatRequest(MisakiVoiceOptions):
    messages: list[MisakiMessage] = Field(min_length=1, max_length=MISAKI_LIMITS["messages"])
    context: Optional[MisakiContext] = None
    rehearsal: bool = False

    @model_validator(mode="after")
    def _last_is_user(self):
        if self.messages[-1].role != "user":
            raise ValueError("the last message must be from the user")
        return self


class MisakiReinforceOutcomeRequest(BaseModel):
    """Strictly enum-only anonymized outcome report (zero PII, zero free text)."""
    mode: OutcomeMode
    grammar: Optional[str] = Field(default=None, pattern=r"^[a-z_]{1,40}$")
    error_group: Optional[Literal[FEEDBACK_GROUPS]] = None
    strategy: Optional[StrategyName] = None
    passed: bool


class MisakiVoiceRequest(BaseModel):
    ticket: str = Field(min_length=1, max_length=4096)
    stream: bool = False


class MisakiTranscribeRequest(BaseModel):
    audio: str = Field(min_length=1, max_length=misaki_speech.MAX_AUDIO_BASE64)
    mime: Literal["audio/webm", "audio/ogg", "audio/mp4", "audio/wav"]


class MisakiPhotoRequest(BaseModel):
    image: str = Field(min_length=1, max_length=misaki_vision.MAX_IMAGE_BASE64)
    mime: Literal["image/jpeg", "image/png", "image/webp"]
    note: str = Field(default="", max_length=MISAKI_LIMITS["photo_note_chars"])


class MisakiPuzzleRequest(MisakiVoiceOptions):
    topic: Topic
    idea: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    level: Level = STANDARD
    from_puzzles: Optional[list[Annotated[str, StringConstraints(max_length=80)]]] = Field(
        default=None, min_length=1, max_length=5)


class ReviewFocus(BaseModel):
    grammar: str = Field(max_length=40)
    prep: Optional[str] = Field(default=None, pattern=r"^[a-zäöüß]{1,24}$")
    conjunction: Optional[str] = Field(default=None, pattern=r"^[a-zäöüß]{1,24}$")
    verb: Optional[str] = Field(default=None, pattern=r"^[a-zäöüß]{1,32}$")


class MisakiReviewPuzzleRequest(BaseModel):
    focus: ReviewFocus
    puzzle_id: Optional[str] = Field(default=None, max_length=80)
    level_id: Optional[str] = Field(default=None, pattern=r"^d[0-9]{1,3}$")
    row: Optional[int] = Field(default=None, ge=0, le=29)
    level: Level = STANDARD
    exclude_ids: list[Annotated[str, StringConstraints(max_length=80)]] = Field(default_factory=list, max_length=4)


class PuzzleSubmission(BaseModel):
    option_id: Optional[str] = Field(default=None, max_length=40)
    order: Optional[list[OrderItem]] = Field(default=None, max_length=30)
    line_id: Optional[str] = Field(default=None, max_length=40)
    reveal: bool = False


MistakeCounts = dict[Literal[FEEDBACK_GROUPS], Annotated[int, Field(strict=True, ge=0, le=1000000)]]


class AnswerRequest(PuzzleSubmission, PlayCredentials):
    mistake_counts: MistakeCounts = Field(default_factory=dict)
    habit_groups: list[Literal[CHECKER_GROUPS]] = Field(default_factory=list, max_length=len(CHECKER_GROUPS))
    previous: Optional[PuzzleSubmission] = None
    left: Optional[int] = Field(default=None, ge=0, le=100_000)  # tournament fair play: times the player left the page


class RoomCreateRequest(BaseModel):
    level: Level = STANDARD
    title: Optional[str] = Field(default=None, max_length=200)  # real limit (40) is a 422 in rooms.py
    names: Literal["random", "free"] = "random"
    set_id: Optional[str] = Field(default=None, max_length=80)

    @model_validator(mode="before")
    @classmethod
    def _one_source(cls, values):
        if isinstance(values, dict) and values.get("set_id") is not None and any(
                key in values for key in ("level", "topic")):
            raise ValueError("set_id cannot be combined with level or topic")
        return values


class RoomJoinRequest(BaseModel):
    # Ignored in "random" rooms; in "free" rooms the real limit (20) is a 422 in rooms.py
    nickname: Optional[str] = Field(default=None, max_length=200)
    device_id: Optional[str] = Field(default=None, max_length=64)  # re-attaches a returning device to its player


class TournamentCreateRequest(BaseModel):
    rounds: int = Field(default=3, ge=1, le=tournament.MAX_ROUNDS)
    round_s: Literal[180, 300, 420] = 300
    teams: Literal[0, 2, 3, 4] = 0
    team_pick: Literal["random", "teacher"] = "random"


class TournamentTeamsRequest(BaseModel):
    teams: Literal[0, 2, 3, 4]
    team_pick: Literal["random", "teacher"] = "random"


class TournamentTeamRequest(BaseModel):
    player_id: str = Field(max_length=32)
    team: Optional[int] = Field(default=None, ge=1, le=4)  # None: back to "no team" (teacher picks, before round 1)


class TournamentFinalRequest(BaseModel):
    action: Literal["start", "cancel", "show"] = "start"
    player_ids: Optional[list[Annotated[str, Field(max_length=32)]]] = Field(default=None, max_length=2)  # a tie: the pick


class TournamentRoundRequest(BaseModel):
    level: Optional[Level] = None  # default: the room's level


class TournamentVoidRequest(BaseModel):
    player_id: str = Field(max_length=32)
    round_no: int = Field(ge=1, le=tournament.MAX_ROUNDS)
    undo: bool = False


class TournamentPlayRequest(BaseModel):
    player_token: str = Field(max_length=64)


class RoomProgressRequest(BaseModel):
    player_token: str = Field(max_length=64)
    score: int = Field(ge=0, le=10_000_000)
    status: Literal["playing", "crash", "nofit"]
    bugs_fixed: int = Field(ge=0, le=1_000_000)


class RunRequest(BaseModel):
    mistake_counts: dict[Annotated[int, Field(ge=0, le=29)], MistakeCounts] = Field(default_factory=dict)
    habit_groups: list[Literal[CHECKER_GROUPS]] = Field(default_factory=list, max_length=len(CHECKER_GROUPS))
    reveal_row: Optional[int] = Field(default=None, ge=0, le=29)
    rows: list[RowPlacement] = Field(default_factory=list, max_length=30)
    trace: bool = False
    prediction: Optional[str] = Field(default=None, max_length=240)
    run_id: Optional[str] = Field(default=None, max_length=32)  # a verified run (docs/syntax-rows.md#8-verified-satz-rows-runs): recorded
    run_token: Optional[str] = Field(default=None, max_length=64)


class RowsHintRequest(RunRequest):
    trace_step: Optional[int] = Field(default=None, ge=0)
    review: bool = False
    previous_rows: Optional[list[RowPlacement]] = Field(default=None, max_length=30)
    preview: bool = False


class WrongAttempt(BaseModel):
    puzzle_id: str = Field(max_length=80)
    kind: Kind
    option_id: Optional[str] = Field(default=None, max_length=40)
    order: Optional[list[OrderItem]] = Field(default=None, max_length=30)
    line_id: Optional[str] = Field(default=None, max_length=40)


class DebriefRequest(BaseModel):
    level: Level
    mode: Literal["rescue", "practice"]
    end_reason: Literal["crash", "nofit"]
    wrong: list[WrongAttempt] = Field(default_factory=list, max_length=12)
    right: list[WrongAttempt] = Field(default_factory=list, max_length=12)


class RunCreateRequest(BaseModel):
    kind: Literal["ranked", "race"]
    level: Optional[Level] = None  # required for "ranked"; a race brings its own level
    nickname: str = Field(max_length=200)  # real limit (20) is a 422 in rooms.py
    device_id: str = Field(max_length=64)
    race: Optional[str] = Field(default=None, max_length=16)


class RunFinishRequest(BaseModel):
    run_token: str = Field(max_length=64)
    # Entries are checked by the replay (a malformed move makes the run "rejected"); only the size is bounded here.
    moves: list[dict[str, Any]] = Field(max_length=rescue_engine.MAX_MOVES)
    client_score: Optional[int] = Field(default=None, ge=0, le=10_000_000)  # logged only, never trusted
    left: Optional[int] = Field(default=None, ge=0, le=100_000)  # tournament fair play (see AnswerRequest.left)


class RowsRunCreateRequest(BaseModel):
    device_id: str = Field(max_length=64)
    scenes: list[str] = Field(min_length=1, max_length=40)  # authored scene ids, checked in rows_runs


class RowsRunTokenRequest(BaseModel):
    run_token: str = Field(max_length=64)


class RowsRunFinishRequest(BaseModel):
    run_token: str = Field(max_length=64)
    moves: list[dict[str, Any]] = Field(max_length=rows_engine.MAX_MOVES)  # checked by the replay
    client_score: Optional[int] = Field(default=None, ge=0, le=10_000_000)  # logged only, never trusted


class RaceCreateRequest(BaseModel):
    level: Level
    nickname: str = Field(max_length=200)
    device_id: str = Field(max_length=64)


class PvpStartRequest(BaseModel):
    level: Level
    nickname: str = Field(max_length=200)  # checked against the generated-name catalogue
    device_id: str = Field(max_length=64)


class PvpQueueRequest(PvpStartRequest):
    # The queue treats unrecognized hints as missing so an optional hint cannot block a match.
    input_kind: Any = None
    grammar_skill: Any = None


class PvpBotRequest(PvpStartRequest):
    misaki: Optional[int] = Field(default=None, ge=1, le=4)   # Misaki's ladder level (docs/pvp.md section 5)
    training: bool = False


class PvpJoinRequest(BaseModel):
    nickname: str = Field(max_length=200)
    device_id: str = Field(max_length=64)


# Topic names, as the frontend shows them (frontend/js/pieces.js: TOPIC_NAMES).
TOPIC_NAMES_VI = {"variables": "Mạo từ", "conditions": "Cách & giới từ", "loops": "Động từ", "functions": "Trật tự câu"}
TOPIC_NAMES_EN = {"variables": "Articles", "conditions": "Cases & prepositions", "loops": "Verbs", "functions": "Word order"}


# --------------------------------------------------------------------------- Wort Rescue


@app.get("/api/health")
def health():
    return {"ok": True, "puzzles": bank.count_puzzles(), "tutor": tutor.stats(), "store": store.kind()}


@app.get("/api/drill/articles")
def article_drill(level: Level = STANDARD, n: int = Query(default=20, ge=5, le=40)):
    return drill.articles(level, n)


@app.get("/api/grammar")
def grammar_cards(response: Response):
    from .grammar_cards import CARDS
    response.headers["Cache-Control"] = "public, max-age=86400"
    return list(CARDS.values())


@app.get("/api/grammar/{key}/audio/{index}")
def grammar_example_audio(key: str, index: int, alt: int = Query(default=0, ge=0, le=1)):
    from .grammar_cards import CARDS
    examples = CARDS.get(key, {}).get("examples", [])
    if not 0 <= index < len(examples) or (alt and "alt" not in examples[index]):
        raise HTTPException(404, "Example not found")
    speech_audio = listen_tts.issue(examples[index]["alt" if alt else "de"])
    if speech_audio is None:
        raise HTTPException(503, "Listening audio unavailable")
    return {"speech_audio": speech_audio}


@app.get("/api/grammar-points")
def grammar_points():
    return bank.grammar_points()


@app.post("/api/puzzle/next")
def puzzle_next(req: NextRequest):
    play = req.resolve()
    if req.grammar is not None:
        if req.grammar not in bank.KEYS or req.set_id is not None or req.has_scope_fields():
            raise HTTPException(422, "Invalid grammar filter or incompatible play context.")
    if req.different_from is not None and (req.grammar is None or req.kind != "rescue"):
        raise HTTPException(422, "A required alternate puzzle needs a rescue grammar filter.")
    if room_puzzle := play.serve_room(req.exclude_ids):
        row, level = room_puzzle
        return bank.public_puzzle(row, level)
    if req.kind == "debug":
        if not req.template_id:
            raise HTTPException(422, tr("kind 'debug' cần có template_id.", "kind 'debug' needs a template_id."))
    elif req.kind == "rescue" and req.grammar is None and (req.topic is None or req.tier is None):
        raise HTTPException(422, tr("kind 'rescue' cần có topic và tier.", "kind 'rescue' needs a topic and a tier."))
    if scored := play.serve_scored(kind=req.kind, topic=req.topic, tier=req.tier, template_id=req.template_id, bug=req.bug):
        row, level, alias = scored
        return {**bank.public_puzzle(row, level), "id": alias}  # the browser sees the serve's alias, not the bank id

    listening = play.mode == "practice"
    def pick(exclude_ids):
        if req.different_from is not None:
            exclude_ids = [*exclude_ids, req.different_from]
        return bank.select_puzzle(
            kind=req.kind, topic=req.topic, tier=req.tier, level=req.level, template_id=req.template_id,
            exclude_ids=exclude_ids, exclude_templates=req.exclude_templates, grammar=req.grammar,
            met_grammar=req.met_grammar,
            exclude_types=("listen",) if req.listen_disabled or not listening or not listen_tts.available() else ())
    try:
        row = pick(req.exclude_ids)
    except bank.NotFound:
        if not req.exclude_ids:
            raise
        # The browser keeps seen ids across games: when all of them are seen, repeat one instead of failing.
        # (Only here: ranked runs and live matches above keep their own exhaustion rules.)
        row = pick([])
    public = bank.public_puzzle(row, req.level)
    if req.listen and listening and row["type"] == "parsons":
        public["speech"] = bank.german_answer_sentence(row, order=row["data"]["solution"])
        if audio_url := listen_tts.issue(public["speech"]):
            public["speech_audio"] = audio_url
    return public


@app.post("/api/puzzle/{puzzle_id}/cant-listen")
def cant_listen(puzzle_id: str, req: NextRequest):
    row = bank.get_puzzle(puzzle_id)
    if row["type"] != "listen" or req.resolve().mode != "practice" or req.set_id:
        raise HTTPException(422, "Only an unscored listening puzzle can be swapped.")
    replacement = req.model_copy(update={"topic": row["topic"], "tier": row["tier"], "kind": "rescue",
                                        "template_id": None, "listen_disabled": True,
                                        "exclude_ids": [*req.exclude_ids, puzzle_id]})
    return {"puzzle": puzzle_next(replacement), "listen_disabled": True, "no_penalty": True}


@app.get("/api/listen/{token}.wav")
def listen_audio(token: str, request: Request):
    return Response(listen_tts.audio(token, _client_ip(request)), media_type="audio/wav",
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


def _get_puzzle(puzzle_id: str) -> dict:
    return PlayContext("practice").puzzle(puzzle_id)[0]


@app.post("/api/puzzle/{puzzle_id}/answer")
def puzzle_answer(puzzle_id: str, req: AnswerRequest):
    play = req.resolve()
    alias, puzzle_id = puzzle_id, play.real_id(puzzle_id)
    row, classroom = play.puzzle(puzzle_id)
    is_custom = custom.is_custom_id(puzzle_id)
    if req.reveal and not play.scored and not is_custom:
        ranked.guard_live_round(puzzle_id)  # scored answers never reveal, so only open ones need the block
    result = bank.check_answer(
        row, option_id=req.option_id,
        order=[o.model_dump() for o in req.order] if req.order is not None else None,
        line_id=req.line_id, reveal=req.reveal, mistake_counts=req.mistake_counts, scored=play.scored,
        habit_groups=() if play.in_room else req.habit_groups)
    play.record_answer(row, req.option_id, result, classroom=classroom, left=req.left)
    if result["solution_code"] and not is_custom:
        if voice := misaki_voice.issue(row["solution_code"], "de"):
            result["sentence_voice"] = voice
    if row["type"] == "listen":
        result["speech_audio"] = listen_tts.issue(row["solution_code"])
    if alias != puzzle_id:
        result["puzzle_id"] = puzzle_id  # answered now: the browser keeps the bank id for its review, rematch and debrief
    return result


@app.get("/api/puzzle/{puzzle_id}/hint")
def puzzle_hint(puzzle_id: str, request: Request, level: int = Query(..., ge=1, le=4), coach: bool = False,
                credentials: PlayCredentials = Depends()):
    play = credentials.resolve()
    puzzle_id = play.real_id(puzzle_id)
    puzzle, _ = play.puzzle(puzzle_id)
    if not custom.is_custom_id(puzzle_id):
        ranked.guard_live_round(puzzle_id, credentials.run_id, credentials.run_token)
    if level == 4 and puzzle["type"] != "listen":
        raise HTTPException(422, "Only listening puzzles have four hints.")
    hint = hints.puzzle_hint(puzzle, level)
    hint["grammar"] = puzzle.get("grammar")
    play.record_hint(puzzle_id, level)
    if coach and not custom.is_custom_id(puzzle_id):
        public = bank.public_puzzle(puzzle)
        context = {**bank.german_context(puzzle, public["code"] if public["type"] != "parsons" else ""),
                   "prompt": public["prompt"], "type": public["type"], "hint_level": level,
                   "reference": hint["text"]}
        return {"level": level, "grammar": puzzle.get("grammar"), **tutor.feedback("coach", context, hint["text"], client=_client_ip(request))}
    return hint


@app.post("/api/puzzle/{puzzle_id}/explain")
def puzzle_explain(puzzle_id: str, req: AnswerRequest, request: Request, coach: bool = False,
                   level: Level = STANDARD):
    play = req.resolve()
    puzzle_id = play.real_id(puzzle_id, answered_only=True)
    puzzle, _ = play.puzzle(puzzle_id)
    if not custom.is_custom_id(puzzle_id):
        ranked.guard_live_round(puzzle_id, req.run_id, req.run_token)
        if play.scored and play.complete and not play.has_answered(puzzle_id):
            raise HTTPException(409, tr("Hãy trả lời câu đố trước khi xem giải thích.",
                                        "Answer the puzzle before asking for an explanation."))
    order = [item.model_dump() for item in req.order] if req.order is not None else None
    scored = play.scored
    result = bank.check_answer(puzzle, option_id=req.option_id, order=order,
                               reveal=(req.reveal if coach else True) and not scored)
    if result["correct"] and not coach:
        raise HTTPException(422, tr("Câu trả lời này đã đúng.", "This answer is already correct."))
    if custom.is_custom_id(puzzle_id):
        return {"text": result["explanation"] or result["message"], "source": "canned"}
    evidence = bank.attempt_context(puzzle, result, option_id=req.option_id, order=order)
    completed = result["solution_code"] is not None
    if coach:
        evidence["correct"] = result["correct"]
        evidence["follow_up_available"] = False
        if result["correct"] and req.previous:
            previous = req.previous
            previous_order = [o.model_dump() for o in previous.order] if previous.order is not None else None
            try:
                before = bank.check_answer(puzzle, option_id=previous.option_id, order=previous_order,
                                           reveal=True)
                if not before["correct"]:
                    evidence["previous_attempt"] = bank.attempt_context(
                        puzzle, before, option_id=previous.option_id, order=previous_order)
            except bank.BankError:
                pass  # the current checked answer is still usable
    reply = tutor.feedback("explain" if completed or not coach and not scored else "coach",
                           evidence, result["explanation"] or result["message"], client=_client_ip(request))
    return reply


@app.get("/api/puzzle/{puzzle_id}/rematch")
def puzzle_rematch(puzzle_id: str, request: Request, level: Level = STANDARD):
    if custom.is_custom_id(puzzle_id):
        custom.get_puzzle(puzzle_id)
        raise HTTPException(422, tr("Câu đố tự tạo không có bản luyện lại.", "Custom puzzles have no rematch."))
    original = bank.get_puzzle(puzzle_id)
    followup = bank.select_puzzle(
        kind="rescue", topic=original["topic"], tier=original["tier"], level=level,
        template_id=original["template_id"], exclude_ids=[original["id"]], exclude_templates=[],
    )
    intro = tutor.feedback("rematch", {
        "lang": "de",
        "previous_prompt": i18n.pick(original, "prompt"), "next_prompt": i18n.pick(followup, "prompt"),
        "topic": original["topic"], "hint": i18n.pick(followup, "hints")[0],
    }, tr("Thử áp dụng lại quy tắc vừa gặp vào câu đố mới này.",
          "Try applying the rule you just met to this new puzzle."), client=_client_ip(request))
    return {**intro, "puzzle": bank.public_puzzle(followup, level)}


@app.post("/api/rescue/debrief")
def rescue_debrief(req: DebriefRequest, request: Request):
    """End-of-run summary. Everything in the context comes from the bank; the client sends ids only."""
    mistakes: list[dict] = []
    for item in req.wrong:
        try:
            puzzle = bank.get_puzzle(item.puzzle_id)
        except bank.NotFound:
            continue  # unknown ids are skipped silently
        diagnosis = None
        evidence = {}
        if item.option_id is not None or item.order is not None or item.line_id is not None:
            try:
                result = bank.check_answer(
                    puzzle, option_id=item.option_id, line_id=item.line_id, reveal=False,
                    order=[o.model_dump() for o in item.order] if item.order is not None else None)
                if result["correct"]:
                    continue
                diagnosis = result["message"]
                evidence = bank.attempt_context(puzzle, result, option_id=item.option_id,
                                               order=[o.model_dump() for o in item.order] if item.order is not None else None)
            except bank.BankError:
                pass  # an invalid attempt only loses its diagnosis
        mistakes.append({"topic": puzzle["topic"], "type": puzzle["type"],
                         "template_id": puzzle["template_id"], "prompt": i18n.pick(puzzle, "prompt"),
                         "diagnosis": diagnosis, **evidence})
    strengths: dict[str, int] = {}
    correct_attempts: list[dict] = []
    for item in req.right:
        try:
            puzzle = bank.get_puzzle(item.puzzle_id)
            result = bank.check_answer(puzzle, option_id=item.option_id, line_id=item.line_id,
                                       order=[o.model_dump() for o in item.order] if item.order is not None else None)
        except bank.BankError:
            continue
        if result["correct"]:
            topic = puzzle["topic"]
            strengths[topic] = strengths.get(topic, 0) + 1
            correct_attempts.append(bank.attempt_context(puzzle, result, option_id=item.option_id,
                order=[o.model_dump() for o in item.order] if item.order is not None else None))
    if not mistakes and not strengths:
        raise HTTPException(422, tr("Không có lỗi nào để tổng kết.", "There are no mistakes to sum up."))
    topic_counts: dict[str, int] = {}
    for m in mistakes:
        topic_counts[m["topic"]] = topic_counts.get(m["topic"], 0) + 1
    focus_counts = topic_counts or strengths
    focus_topic = max(focus_counts, key=focus_counts.get)  # ties: first in order of appearance
    count = topic_counts.get(focus_topic, 0)
    names_vi = TOPIC_NAMES_VI
    names_en = TOPIC_NAMES_EN
    fallback = tr(
        f"Ván này bạn sai nhiều nhất ở chủ đề {names_vi.get(focus_topic, focus_topic)} ({count} lần). "
        "Hãy chơi Luyện tập chủ đề này để quen lại quy tắc trước ván sau.",
        f"In this game you made the most mistakes in {names_en.get(focus_topic, focus_topic)} "
        f"({count} time{'' if count == 1 else 's'}). "
        "Play Practice on this topic to get used to the rule again before your next game.") if count else tr(
        "Bạn có thể thử một bài Luyện tập cùng chủ đề để củng cố kỹ năng.",
        "Try one more Practice round on this topic to reinforce the skill.")
    if strengths:
        strength = max(strengths, key=strengths.get)
        fallback = tr(f"Bạn đã giải đúng {strengths[strength]} câu về {names_vi[strength]}. ",
                      f"You answered {strengths[strength]} on {names_en[strength]} correctly. ") + fallback
    if req.end_reason == "crash":
        fallback += tr(" Nhớ rằng hai câu trả lời sai sẽ kết thúc một ván Wort Rescue.",
                       " Remember that two wrong answers end a Wort Rescue game.")
    context = {"level": req.level, "mode": req.mode, "end_reason": req.end_reason,
               "topic_counts": topic_counts, "focus_topic": focus_topic, "mistakes": mistakes}
    context["lang"] = "de"
    if strengths:
        context["correct_topic_counts"] = strengths
    if correct_attempts:
        context["correct_attempts"] = correct_attempts
    reply = tutor.feedback("debrief", context, fallback, client=_client_ip(request))
    return {**reply, "focus_topic": focus_topic}


@app.post("/api/custom/sets")
def custom_create(req: CustomSetRequest, request: Request):
    return custom.create_set(req.text, req.level, _client_ip(request))


@app.get("/api/custom/sets/{set_id}")
def custom_get(set_id: str, level: Level = STANDARD):
    return custom.get_set(set_id, level)


# --------------------------------------------------------------------------- Chat with Misaki (docs/misaki.md)


def _attach_voice(reply: dict, text_key: str, req: MisakiVoiceOptions, client: Optional[str]) -> dict:
    spoken = reply.pop("speech_text", None)
    if req.voice and not reply.get("recording") and reply["source"] != "safety" and tutor.configured() and tutor.daily_limit():
        language = req.translation_language()
        text = reply[text_key]
        if language and not spoken and req.defer_voice_translation:
            if voice := misaki_voice.issue(text, i18n.cur(), translate_to=language):
                reply["voice"] = voice
            return reply
        spoken = (spoken or misaki.translate_speech(text, language, client)) if language else text
        speech_lang = (language or i18n.cur())
        if spoken and (voice := misaki_voice.issue(spoken, speech_lang)):
            reply["voice"] = voice
    return reply


@app.post("/api/misaki/chat")
def misaki_chat(req: MisakiChatRequest, request: Request):
    """A reply from Misaki; no learner profile is stored. Normal tutor caching applies."""
    client = _client_ip(request)
    reply = misaki.chat([m.model_dump() for m in req.messages],
                        req.context.model_dump() if req.context else None, client,
                        voice_language=req.translation_language(), rehearsal=req.rehearsal)
    return _attach_voice(reply, "text", req, client)


@app.post("/api/misaki/chat/stream")
async def misaki_chat_stream(req: MisakiChatRequest, request: Request):
    """SSE streaming variant of /api/misaki/chat emitting tool status events before the final reply."""
    client = _client_ip(request)
    lang_code = i18n.cur()
    voice_lang = req.translation_language()
    messages = [m.model_dump() for m in req.messages]
    ctx = req.context.model_dump() if req.context else None
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def push(event: dict) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, event)

    def worker() -> None:
        token = i18n.set_lang(lang_code)
        try:
            reply = misaki.chat(messages, ctx, client, voice_language=voice_lang,
                                rehearsal=req.rehearsal, on_event=push)
            attached = _attach_voice(reply, "text", req, client)
            push({"type": "done", "reply": attached})
        except HTTPException as exc:
            push({"type": "error", "status": exc.status_code, "detail": str(exc.detail)})
        except Exception:
            push({"type": "error", "status": 500, "detail": "Misaki chat stream failed"})
        finally:
            i18n.reset_lang(token)

    async def stream():
        task = asyncio.create_task(run_in_threadpool(worker))
        try:
            while True:
                event = await queue.get()
                etype = event.get("type")
                if etype == "status":
                    yield f"event: status\ndata: {json.dumps({'tool': event.get('tool')}, ensure_ascii=False)}\n\n"
                elif etype == "cards":
                    payload = {k: event[k] for k in ("word_cards", "sentence_checks") if event.get(k)}
                    if payload:
                        yield f"event: cards\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                elif etype == "done":
                    yield f"event: done\ndata: {json.dumps(event['reply'], ensure_ascii=False)}\n\n"
                    break
                elif etype == "error":
                    yield f"event: error\ndata: {json.dumps({'status': event.get('status', 500), 'detail': event.get('detail', '')}, ensure_ascii=False)}\n\n"
                    break
        finally:
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )


@app.post("/api/misaki/reinforce/outcome", status_code=204)
def misaki_reinforce_outcome(req: MisakiReinforceOutcomeRequest, request: Request):
    """Record one strictly anonymized, verifier-checked learning outcome for Levels 3 & 4."""
    if not reinforce_store.take_outcome_slot(_client_ip(request)):
        raise HTTPException(429, tr("Bạn gửi quá nhanh, đợi một chút nhé.", "Too many outcome updates; please slow down."))
    from . import tutor_prompts
    reinforce_store.record_event(
        kind="outcome",
        mode=req.mode,
        grammar=req.grammar if req.grammar in bank.KEYS else None,
        error_group=req.error_group,
        strategy=req.strategy,
        passed=req.passed,
        playbook_version=tutor_prompts.active_playbook_version(),
    )
    return Response(status_code=204)


@app.get("/api/lexicon")
def get_lexicon():
    """Full read-only A1-A2 German dictionary catalog (static at runtime, safe to cache)."""
    return JSONResponse(lexicon_api.catalog(), headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/lexicon/audio/{entry_id:path}")
def get_lexicon_audio(entry_id: str):
    """Issue an on-demand signed German voice ticket for one lexicon entry."""
    if len(entry_id) > 80:
        raise HTTPException(404, tr("Không tìm thấy từ trong từ điển.", "Word not found in dictionary."))
    try:
        voice = lexicon_api.audio_ticket(entry_id)
    except KeyError as exc:
        raise HTTPException(404, tr("Không tìm thấy từ trong từ điển.", "Word not found in dictionary.")) from exc
    if not voice:
        raise HTTPException(503, tr("Giọng đọc chưa sẵn sàng.", "German audio is unavailable right now."))
    return {"voice": voice}


@app.get("/api/stories")
def list_stories():
    """Graded A1-A2 Hören & Lesen story catalog (never leaks quiz answers)."""
    return JSONResponse(stories.catalog(i18n.cur()), headers={"Cache-Control": "public, max-age=3600", "Vary": "X-Lang"})


@app.get("/api/stories/{story_id}")
def get_story(story_id: str):
    """Return one graded A1-A2 story with lines, lexicon vocab cards, and unrevealed questions."""
    try:
        return stories.get_story(story_id, i18n.cur())
    except KeyError as exc:
        raise HTTPException(404, tr("Không tìm thấy bài đọc/nghe này.", "Story not found.")) from exc


@app.post("/api/stories/{story_id}/check")
def check_story(story_id: str, req: StoryCheckRequest):
    """Deterministically verify comprehension answers for one graded story."""
    try:
        return stories.check_answers(story_id, req.answers, i18n.cur())
    except KeyError as exc:
        raise HTTPException(404, tr("Không tìm thấy bài đọc/nghe này.", "Story not found.")) from exc


@app.get("/api/stories/{story_id}/audio/{line_index}")
def get_story_line_audio(story_id: str, line_index: int):
    """Issue on-demand German audio (signed Misaki PCM ticket and/or Piper WAV) for one story line."""
    try:
        payload = stories.line_audio(story_id, line_index)
    except (KeyError, IndexError) as exc:
        raise HTTPException(404, tr("Không tìm thấy câu thoại này.", "Story line not found.")) from exc
    if not payload.get("voice") and not payload.get("speech_audio"):
        raise HTTPException(503, tr("Giọng đọc chưa sẵn sàng.", "German audio is unavailable right now."))
    return payload


@app.get("/api/misaki/activities")
def misaki_activities():
    return misaki_learning.catalog()


@app.post("/api/misaki/transcribe")
def misaki_transcribe(req: MisakiTranscribeRequest, request: Request):
    try:
        result = misaki_speech.transcribe(req.audio, req.mime, _client_ip(request), lang=i18n.cur())
    except ValueError as exc:
        raise HTTPException(422, tr("Đoạn ghi âm không hợp lệ.", "Invalid audio clip.")) from exc
    if result["source"] != "ai":
        raise HTTPException(503, tr("Chưa nhận dạng được giọng nói. Bạn có thể gõ câu thay thế.",
                                     "Speech recognition is unavailable. You can type your sentence instead."))
    return result


@app.post("/api/misaki/photo")
def misaki_photo(req: MisakiPhotoRequest, request: Request):
    try:
        result = misaki_vision.analyze_photo(req.image, req.mime, _client_ip(request), note=req.note, lang=i18n.cur())
    except ValueError as exc:
        raise HTTPException(422, tr("Ảnh không hợp lệ hoặc quá lớn (tối đa ~900 KB).",
                                    "Invalid or oversized image (max ~900 KB).")) from exc
    if result["source"] not in {"ai", "safety"}:
        raise HTTPException(503, tr("Chưa phân tích được ảnh lúc này. Bạn có thể gõ câu tiếng Đức vào Sửa câu nhé.",
                                    "Photo analysis is unavailable right now. You can type the German sentences into Sentence Clinic instead."))
    return result


@app.post("/api/misaki/puzzle")
def misaki_puzzle(req: MisakiPuzzleRequest, request: Request):
    client = _client_ip(request)
    reply = misaki.make_puzzle(req.topic, req.idea, req.level, client,
                               voice_language=req.translation_language(), from_puzzles=req.from_puzzles)
    return _attach_voice(reply, "note", req, client)


@app.post("/api/misaki/review-puzzle")
def misaki_review_puzzle(req: MisakiReviewPuzzleRequest):
    focus = req.focus.model_dump(exclude_none=True)
    if focus["grammar"] not in bank.KEYS:
        raise HTTPException(422, "Unknown grammar point.")
    if req.puzzle_id and req.level_id is None and req.row is None:
        original = _get_puzzle(req.puzzle_id)
    elif req.puzzle_id is None and req.level_id and req.row is not None:
        original = rows.review_source(rows.get_level(req.level_id), req.row)
    else:
        raise HTTPException(422, "A review needs one puzzle or one scene row.")
    variant = bank.review_variant(original, focus, req.exclude_ids)
    if not variant:
        raise bank.NotFound(tr("Chưa có câu mới cho quy tắc này.", "There isn't a fresh example for this rule yet."))
    return {"puzzle": bank.public_puzzle(variant, req.level), "label": bank.review_label(focus)}


@app.websocket("/api/misaki/live/ws")
async def misaki_live_ws(websocket: WebSocket, lang: str = Query(default="vi"), scenario: str = Query(default="", max_length=120)):
    """Real-time bidirectional Gemini 3.8 Live voice relay with server-side grammar verification."""
    site_host = websocket.url.netloc
    peer_host = websocket.client.host if websocket.client else None
    public_host = urlsplit(play_links.public_base(headers=websocket.headers, scheme="https" if websocket.url.scheme == "wss" else "http",
                                                  netloc=site_host, peer_host=peer_host)).netloc
    if not misaki_live.origin_allowed(websocket.headers.get("origin"), {site_host, public_host}):
        await websocket.close(code=1008)  # before accept: the handshake is refused (HTTP 403)
        return
    # Same (ip, device) identity as HTTP routes so the IP bucket always applies; browsers cannot set
    # headers on a WebSocket, so the device id may come from the query string (it only narrows the device bucket).
    who = client_limits.request_client(websocket)
    if not isinstance(who, tuple):
        dev = (websocket.query_params.get("device_id") or "").strip()
        if 0 < len(dev) <= 64:
            who = client_limits.identity(who, dev)
    await misaki_live.run_live_session(
        websocket,
        client=who,
        lang=lang,
        scenario=scenario.strip() or None,
    )


@app.post("/api/misaki/voice")
async def misaki_speech_stream(req: MisakiVoiceRequest, request: Request):
    speech = misaki_voice.read_ticket(req.ticket)
    if not speech:
        raise HTTPException(403, "Giọng nói này không còn khả dụng.")
    client = _client_ip(request)
    if language := speech.pop("translate_to", None):
        translated = await run_in_threadpool(misaki.translate_speech, speech["text"], language, client)
        if not translated:
            raise HTTPException(503, "Giọng nói của Misaki chưa sẵn sàng. Bạn thử lại sau nhé.")
        speech = {"text": translated.replace("`", ""), "lang": language}
    if req.stream and os.getenv("SYNTAX_STACK_GEMINI_API_KEY", "").strip():
        audio = tutor.stream_voice(speech, client, max_bytes=misaki_voice.MAX_WAV_BYTES)
        first = await anext(audio, None)
        if first is not None:
            async def chunks():
                try:
                    yield first
                    async for chunk in audio:
                        yield chunk
                finally:
                    await audio.aclose()

            return StreamingResponse(chunks(), media_type="application/octet-stream",
                                     headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})
        raise HTTPException(503, "Giọng nói của Misaki chưa sẵn sàng. Bạn thử lại sau nhé.")
    wav = await run_in_threadpool(misaki_voice.synthesize, speech, client)
    if not wav:
        raise HTTPException(503, "Giọng nói của Misaki chưa sẵn sàng. Bạn thử lại sau nhé.")
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------- live classroom


def _join_url(request: Request, code: str) -> str:
    return rooms.join_url(code, headers=request.headers, scheme=request.url.scheme,
                          netloc=request.url.netloc)


@app.post("/api/rooms")
def rooms_create(req: RoomCreateRequest, request: Request):
    made = rooms.create_room(req.level, req.title, _client_ip(request), req.names, set_id=req.set_id)
    return {**made, "join_url": _join_url(request, made["code"])}


@app.get("/api/rooms/{code}")
def rooms_get(code: str):
    return rooms.room_info(code)


@app.post("/api/rooms/{code}/join")
def rooms_join(code: str, req: RoomJoinRequest, request: Request):
    return rooms.join_room(code, req.nickname, req.device_id, client=_client_ip(request))


@app.post("/api/rooms/{code}/players/{player_id}/kick", status_code=204)
def rooms_kick(code: str, player_id: str, x_teacher_key: Optional[str] = Header(default=None)):
    rooms.kick_player(code, player_id, x_teacher_key)
    return Response(status_code=204)


@app.post("/api/rooms/{code}/progress", status_code=204)
def rooms_progress(code: str, req: RoomProgressRequest):
    rooms.record_progress(code, req.player_token, req.score, req.status, req.bugs_fixed)
    return Response(status_code=204)


@app.get("/api/rooms/{code}/summary")
def rooms_summary(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    return rooms.summary(code, x_teacher_key)


@app.post("/api/rooms/{code}/copilot")
def rooms_copilot(code: str, request: Request, x_teacher_key: Optional[str] = Header(default=None)):
    return room_copilot.briefing(code, x_teacher_key, _client_ip(request))


@app.post("/api/rooms/{code}/copilot/followup")
def rooms_copilot_followup(code: str, request: Request, x_teacher_key: Optional[str] = Header(default=None)):
    return room_copilot.followup_set(code, x_teacher_key, _client_ip(request))


@app.get("/api/rooms/{code}/updates")
async def rooms_updates(code: str, request: Request, x_teacher_key: Optional[str] = Header(default=None),
                        since: Optional[str] = Query(default=None, max_length=48)):
    code = await run_in_threadpool(rooms.check_teacher_access, code, x_teacher_key)
    revision = await dashboard_updates.wait_for_client(request.receive, "room", code, since)
    if revision is None:
        return Response(status_code=204)
    snapshot = await run_in_threadpool(rooms.summary, code, x_teacher_key)
    return JSONResponse({"revision": revision, "snapshot": snapshot}, headers={"Cache-Control": "no-store"})


@app.post("/api/rooms/{code}/tournament")
def tournament_create(code: str, req: TournamentCreateRequest, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.create(code, x_teacher_key, req.rounds, req.round_s, req.teams, req.team_pick)


@app.post("/api/rooms/{code}/tournament/teams")
def tournament_teams(code: str, req: TournamentTeamsRequest, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.set_teams(code, x_teacher_key, req.teams, req.team_pick)


@app.post("/api/rooms/{code}/tournament/team")
def tournament_team(code: str, req: TournamentTeamRequest, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.move_player(code, x_teacher_key, req.player_id, req.team)


@app.post("/api/rooms/{code}/tournament/final")
async def tournament_final(code: str, req: TournamentFinalRequest, x_teacher_key: Optional[str] = Header(default=None)):
    res = await asyncio.to_thread(tournament.final_action, code, x_teacher_key, req.action, req.player_ids)
    if req.action in ("start", "show"):
        pvp.ensure_runner(asyncio.get_running_loop())
    return res


@app.post("/api/rooms/{code}/tournament/round")
def tournament_round(code: str, req: TournamentRoundRequest, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.start_round(code, x_teacher_key, req.level)


@app.post("/api/rooms/{code}/tournament/end-round")
def tournament_end_round(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.end_round(code, x_teacher_key)


@app.post("/api/rooms/{code}/tournament/void")
def tournament_void(code: str, req: TournamentVoidRequest, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.void_round(code, x_teacher_key, req.player_id, req.round_no, req.undo)


@app.post("/api/rooms/{code}/tournament/done")
def tournament_done(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    return tournament.finish(code, x_teacher_key)


@app.get("/api/rooms/{code}/tournament")
async def tournament_poll(code: str, request: Request, player_token: str = Query(max_length=64),
                          since: Optional[int] = Query(default=None, ge=0)):
    """Student long-poll: at once when ``rev > since`` (or without ``since``), else after a change or WAIT_S."""
    code = await run_in_threadpool(tournament.check_player, code, player_token)
    mark = dashboard_updates.current("tournament", code)   # before the read: a change in between wakes the wait
    view = await run_in_threadpool(tournament.student_view, code, player_token)
    if since is not None and view["rev"] <= since:
        if await dashboard_updates.wait_for_client(request.receive, "tournament", code, mark) is None:
            return Response(status_code=204)
        view = await run_in_threadpool(tournament.student_view, code, player_token)
    return JSONResponse(view, headers={"Cache-Control": "no-store"})


@app.post("/api/rooms/{code}/tournament/play")
def tournament_play(code: str, req: TournamentPlayRequest):
    return tournament.play(code, req.player_token)


@app.get("/api/rooms/{code}/export/students.csv")
def rooms_export_students(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    return room_exports.export(code, x_teacher_key, "students", {})


@app.get("/api/rooms/{code}/export/answers.csv")
def rooms_export_answers(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    names = TOPIC_NAMES_EN if i18n.cur() == "en" else TOPIC_NAMES_VI
    return room_exports.export(code, x_teacher_key, "answers", names)


@app.post("/api/rooms/{code}/close")
def rooms_close(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    return rooms.close_room(code, x_teacher_key)


@app.delete("/api/rooms/{code}", status_code=204)
def rooms_delete(code: str, x_teacher_key: Optional[str] = Header(default=None)):
    rooms.delete_room(code, x_teacher_key)
    return Response(status_code=204)


@app.get("/api/rooms/{code}/qr.svg")
def rooms_qr(code: str, request: Request):
    info = rooms.room_info(code)
    svg = rooms.qr_svg(_join_url(request, info["code"]))
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=300"})


# --------------------------------------------------------------------------- ranked runs and races


@app.get("/api/nickname")
def nickname_new(request: Request):
    """A fresh generated nickname; 60 per minute per client IP."""
    ranked.take_nickname_slot(_client_ip(request))
    return {"nickname": nicknames.generate()}


@app.post("/api/runs")
def runs_create(req: RunCreateRequest, request: Request):
    return ranked.create_run(req.kind, req.level, req.nickname, req.device_id, req.race, _client_ip(request))


@app.post("/api/runs/{run_id}/finish")
def runs_finish(run_id: str, req: RunFinishRequest):
    return ranked.finish_run(run_id, req.run_token, req.moves, req.client_score, req.left)


@app.get("/api/leaderboard")
def leaderboard(level: Level, period: Literal["day", "week", "all"] = "all",
                device_id: Optional[str] = Query(default=None, max_length=64)):
    return ranked.leaderboard(level, period, device_id)


@app.post("/api/races")
def races_create(req: RaceCreateRequest, request: Request):
    made = ranked.create_race(req.level, req.nickname, req.device_id, _client_ip(request))
    base = play_links.public_base(headers=request.headers, scheme=request.url.scheme, netloc=request.url.netloc)
    return {**made, "url": f"{base}/?race={made['code']}"}


@app.get("/api/races/{code}")
def races_get(code: str, device_id: Optional[str] = Query(default=None, max_length=64)):
    return ranked.race_info(code, device_id)


@app.get("/api/races/{code}/updates")
async def races_updates(code: str, request: Request, since: Optional[str] = Query(default=None, max_length=48),
                        device_id: Optional[str] = Query(default=None, max_length=64)):
    code = await run_in_threadpool(ranked.check_race_access, code)
    revision = await dashboard_updates.wait_for_client(request.receive, "race", code, since)
    if revision is None:
        return Response(status_code=204)
    snapshot = await run_in_threadpool(ranked.race_info, code, device_id)
    return JSONResponse({"revision": revision, "snapshot": snapshot}, headers={"Cache-Control": "no-store"})


# --------------------------------------------------------------------------- real-time 1v1 (docs/pvp.md)


@app.get("/api/pvp/policy")
def pvp_policy():
    return pvp.timing_policy()


@app.post("/api/pvp/queue")
def pvp_queue(req: PvpQueueRequest, request: Request):
    return pvp.queue_join(req.level, req.nickname, req.device_id, _client_ip(request),
                          input_kind=req.input_kind, grammar_skill=req.grammar_skill)


@app.delete("/api/pvp/queue/{ticket}", status_code=204)
def pvp_queue_leave(ticket: str):
    pvp.queue_leave(ticket)
    return Response(status_code=204)


@app.post("/api/pvp/private")
def pvp_private(req: PvpStartRequest, request: Request):
    made = pvp.private_create(req.level, req.nickname, req.device_id, _client_ip(request))
    base = play_links.public_base(headers=request.headers, scheme=request.url.scheme, netloc=request.url.netloc)
    return {**made, "url": f"{base}/?duel={made['code']}"}


@app.post("/api/pvp/private/{code}/join")
def pvp_private_join(code: str, req: PvpJoinRequest, request: Request):
    return pvp.private_join(code, req.nickname, req.device_id, _client_ip(request))


@app.post("/api/pvp/bot")
def pvp_bot_match(req: PvpBotRequest, request: Request):
    return pvp.bot_start(req.level, req.nickname, req.device_id, _client_ip(request), req.misaki, req.training)


@app.get("/api/pvp/misaki")
def pvp_misaki(device_id: str = Query(default="", max_length=64)):
    return pvp.misaki_status(device_id)


@app.websocket("/api/pvp/ws")
async def pvp_ws(ws: WebSocket, ticket: str = Query(default="", max_length=64),
                 lang: Optional[str] = Query(default=None, max_length=8)):
    """``?ticket=...&lang=en|vi``: ``lang`` is this player's display language (per connection; missing = ``vi``)."""
    site_host = ws.url.netloc
    peer_host = ws.client.host if ws.client else None
    public_host = urlsplit(play_links.public_base(headers=ws.headers, scheme="https" if ws.url.scheme == "wss" else "http",
                                                  netloc=site_host, peer_host=peer_host)).netloc
    if not misaki_live.origin_allowed(ws.headers.get("origin"), {site_host, public_host}):
        await ws.close(code=1008)
        return
    await pvp.serve_socket(ws, ticket, lang)


@app.websocket("/api/pvp/watch")
async def pvp_watch(ws: WebSocket, token: str = Query(default="", max_length=64)):
    """``?token=...``: a read-only spectator of a classroom tournament final (docs/tournament.md 16.4)."""
    site_host = ws.url.netloc
    peer_host = ws.client.host if ws.client else None
    public_host = urlsplit(play_links.public_base(headers=ws.headers, scheme="https" if ws.url.scheme == "wss" else "http",
                                                  netloc=site_host, peer_host=peer_host)).netloc
    if not misaki_live.origin_allowed(ws.headers.get("origin"), {site_host, public_host}):
        await ws.close(code=1008)
        return
    await pvp.serve_watch(ws, token)


# --------------------------------------------------------------------------- Satz Rows


@app.get("/api/rows/levels")
def rows_levels():
    return rows.list_levels()


def _rows_level(level_id: str):
    return custom.get_rows_level(level_id) if level_id.startswith("c-") else rows.get_level(level_id)


@app.get("/api/rows/levels/{level_id}")
def rows_level(level_id: str):
    return rows.public_level(_rows_level(level_id))


@app.post("/api/rows/levels/{level_id}/run")
def rows_run(level_id: str, req: RunRequest):
    lv = _rows_level(level_id)
    if req.reveal_row is not None and rows_runs.in_run(req.run_id, req.run_token, level_id):
        raise HTTPException(422, tr("Không xem đáp án trong ván tính điểm.", "Answers are not shown in a scored game."))
    revealed = rows.row_answer(lv, req.reveal_row) if req.reveal_row is not None else None
    result = rows.run_level(lv, [r.model_dump() for r in req.rows], include_trace=req.trace,
                            prediction=req.prediction, habit_groups=req.habit_groups)
    rows_runs.record_check(req.run_id, req.run_token, level_id, [r.model_dump() for r in req.rows], result)
    result["feedback"] = None
    if not result["passed"]:
        row = result["row"]
        hint = hints.rows_hint(lv, 1, result["error_group"], question=bool(lv["sentences"][row]["check"].get("question")))
        result["feedback"] = hints.stepped_feedback(result, req.mistake_counts.get(row, {}), hint["text"])
    for sentence in result["sentences"]:
        sentence.pop("_tutor_guard", None)
        if sentence["passed"]:
            if voice := misaki_voice.issue(lv["sentences"][sentence["row"]]["target"], "de"):
                sentence["sentence_voice"] = voice
    if revealed is not None:
        result["revealed_answer"] = revealed
    return result


@app.post("/api/rows/runs")
def rows_runs_create(req: RowsRunCreateRequest, request: Request):
    return rows_runs.create_run(req.device_id, req.scenes, _client_ip(request))


@app.post("/api/rows/runs/{run_id}/next")
def rows_runs_next(run_id: str, req: RowsRunTokenRequest):
    return rows_runs.next_scene(run_id, req.run_token)


@app.post("/api/rows/runs/{run_id}/finish")
def rows_runs_finish(run_id: str, req: RowsRunFinishRequest):
    return rows_runs.finish_run(run_id, req.run_token, req.moves, req.client_score)


@app.get("/api/rows/levels/{level_id}/practice")
def rows_practice(level_id: str):
    return {"rows": rows.practice_rows(_rows_level(level_id))}


@app.get("/api/rows/levels/{level_id}/hint")
def rows_hint(level_id: str, level: int = Query(..., ge=1, le=3),
              error_group: Optional[Literal[CHECKER_GROUPS]] = None,
              run_id: Optional[str] = Query(default=None, max_length=32),
              run_token: Optional[str] = Query(default=None, max_length=64)):
    config = _rows_level(level_id)
    rows_runs.record_hint(run_id, run_token, level_id, level)
    sentences = config.get("sentences") or []
    question = bool(sentences) and all(s.get("check", {}).get("question") for s in sentences)
    return hints.rows_hint(config, level, error_group, question=question)


@app.post("/api/rows/levels/{level_id}/hint")
def rows_coach(level_id: str, req: RowsHintRequest, request: Request,
               level: int = Query(..., ge=1, le=3)):
    config = _rows_level(level_id)
    rows_runs.record_hint(req.run_id, req.run_token, level_id, level)
    if level_id.startswith("c-"):
        if req.review:
            raise HTTPException(422, tr("Misaki không nhận xét bộ câu đố tự tạo.",
                                        "Misaki doesn't review custom puzzle sets."))
        return hints.rows_hint(config, level, None)
    diagnosis = rows.run_level(config, [row.model_dump() for row in req.rows],
                               include_trace=req.trace_step is not None)
    row = diagnosis["row"]
    question = row is not None and bool(config["sentences"][row]["check"].get("question"))
    hint = hints.rows_hint(config, level, diagnosis["error_group"], question=question)
    if diagnosis["passed"] and not req.review:
        return hint
    context = {**rows.tutor_context(config, diagnosis), "hint_level": level, "tier": level, "reference": hint["text"]}
    task, fallback = "coach", hint["text"]
    if req.review:
        task = "explain"
        context["next_step"] = "try another scene" if diagnosis["passed"] else "review the relevant sentence"
        fallback = diagnosis["message"]
        if diagnosis["passed"]:
            fallback += tr(" Thử một cảnh khác để luyện tiếp nhé.", " Try another scene to keep practicing.")
        if req.previous_rows is not None:
            before = rows.run_level(config, [row.model_dump() for row in req.previous_rows])
            if not before["passed"]:
                context["previous_attempt"] = rows.tutor_context(config, before)
    if req.trace_step is not None:
        steps = diagnosis["trace"]["steps"]
        if req.trace_step >= len(steps):
            raise HTTPException(422, tr("Không có cụm từ này trong câu.", "This phrase is not in the sentence."))
        context["current_phrase"] = steps[req.trace_step]
    return {"level": level, **tutor.feedback(task, context, fallback, client=_client_ip(request))}


# --------------------------------------------------------------------------- static frontend

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


def build_id() -> str:
    """A short id that changes whenever the frontend code changes.

    ``SYNTAX_STACK_BUILD`` (e.g. the git commit) wins when set; otherwise it is a hash of the
    shipped HTML, CSS, JS, and JSON, so a redeploy with changed files produces a new id.
    """
    env = os.getenv("SYNTAX_STACK_BUILD", "").strip()
    if env:
        return re.sub(r"[^A-Za-z0-9._-]", "", env)[:12] or "dev"
    h = hashlib.sha1()
    for p in sorted(FRONTEND_DIR.rglob("*")):
        if p.is_file() and p.suffix in (".html", ".css", ".js", ".json") and "_screens" not in p.parts:
            h.update(p.relative_to(FRONTEND_DIR).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:10]


def render_index(build: str) -> str:
    """index.html with every stylesheet and module URL stamped with ``?v=<build>``.

    The JS modules import each other by plain relative paths (``./game.js``), so an import map
    re-points each module URL at its versioned twin. A CDN therefore never pairs new HTML with
    old CSS/JS after a deploy: new code always has new URLs.
    """
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'((?:href|src)=")((?:css|js)/[^"?#]+\.(?:css|js))"', rf'\1\2?v={build}"', html)
    modules = sorted(p.relative_to(FRONTEND_DIR).as_posix() for p in (FRONTEND_DIR / "js").glob("*.js"))
    importmap = json.dumps({"imports": {f"/{m}": f"/{m}?v={build}" for m in modules}}, indent=1)
    tag = f'<script type="importmap">\n{importmap}\n</script>\n'
    return html.replace('<script type="module"', tag + '<script type="module"', 1)


def content_security_policy(html: str, ws_origin: str = "") -> str:
    """CSP for the page: own scripts plus the inline import map (allowed by its exact hash), Google
    Fonts, Cloudflare Web Analytics and Live2D's Cubism Core (one exact file), nothing else. The JSON-LD block is data, not script, so
    CSP does not apply to it. Cloudflare's inline bot-detection snippet stays blocked on purpose:
    it changes on every request, so it can only be allowed with 'unsafe-inline'.

    ``connect-src`` also names the site's own WebSocket origin (``wss://host``) explicitly: ``'self'`` covers
    ws:/wss: in current Chrome and Firefox but not in every Safari, and nothing but the own origin is opened."""
    hashes = [
        "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"
        for body in re.findall(r'<script type="importmap">(.*?)</script>', html, re.S)
    ]
    return "; ".join([
        "default-src 'self'",
        # Cloudflare Web Analytics: the beacon script, which reports to cloudflareinsights.com
        # Live2D Cubism Core (Chat with Misaki): Live2D's official file, by its exact path
        "script-src 'self' https://static.cloudflareinsights.com " + " ".join(hashes)
        + " https://cubism.live2d.com/sdk-web/cubismcore/live2dcubismcore.min.js",
        "style-src 'self' 'unsafe-inline'",  # inline style="--c:..." on LEDs
        "font-src 'self'",  # Be Vietnam Pro is served from vendor/fonts
        "img-src 'self' data:",
        ("connect-src 'self' https://cloudflareinsights.com" + (f" {ws_origin}" if ws_origin else "")),
        "manifest-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


if FRONTEND_DIR.is_dir():
    BUILD_ID = build_id()
    _INDEX_HTML = render_index(BUILD_ID)
    _INDEX_CSP = content_security_policy(_INDEX_HTML)
    _CSP_BY_ORIGIN: dict[str, str] = {}

    def _ws_origin(request: Request) -> str:
        """``wss://host`` (``ws://host`` over plain http) of the site as the visitor reaches it (same rules as the
        public URL of a duel link); empty when the host looks wrong."""
        peer_host = request.client.host if request.client else None
        base = play_links.public_base(headers=request.headers, scheme=request.url.scheme, netloc=request.url.netloc,
                                      peer_host=peer_host)
        return play_links.websocket_origin(base)

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    def _index(request: Request) -> HTMLResponse:
        origin = _ws_origin(request)
        csp = _INDEX_CSP
        if origin:
            csp = _CSP_BY_ORIGIN.get(origin)
            if csp is None:
                csp = content_security_policy(_INDEX_HTML, origin)
                if len(_CSP_BY_ORIGIN) < 32:  # bounded: a visitor can pick the Host header
                    _CSP_BY_ORIGIN[origin] = csp
        return HTMLResponse(_INDEX_HTML, headers={"Cache-Control": "no-cache", "X-Build": BUILD_ID,
                                                  "Content-Security-Policy": csp})

    # mounted last so it never shadows /api or the rendered index above
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
