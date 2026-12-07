"""Real-time 1v1 matches (Wort Rescue "Đối kháng"). Contract: docs/pvp.md.

Everything lives in this process's memory (single process, no persistence): the tickets, the queue, the private
duel codes and the live matches. Only the Elo ratings are stored (``ranked.sqlite``). A deploy or restart ends all
live matches (``server_restart``, no rating change).

Trust model: the server is authoritative. It runs both players' games with the rules engine
(``rescue_engine.RescueGame(mode="pvp")``, the same rules as ``frontend/js/game.js``), deals the same seed to both,
picks every puzzle (deterministically from the match seed), checks every answer and applies its outcome. The browser
only sends intentions (place / bomb / shuffle / undo / resign) and renders what the server pushes.

Threads: the WebSocket handlers and the clock run on the event loop; the puzzle endpoints (``serve_puzzle``,
``record_hint``, ``record_answer``) run in FastAPI's thread pool. One module-wide re-entrant lock protects all state;
messages to browsers go through a per-connection asyncio queue (``Conn.send`` is safe from any thread).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import secrets
import threading
import time
from collections import deque
from typing import Any, Callable, Optional

from . import bank, client_limits, i18n, nicknames, play_links, player_identity, pvp_bot, pvp_coach, ranked
from .i18n import tr
from .difficulty import LEVELS
from . import rescue_engine as E
from .state_machine import StateMachine

PVP_MATCH_MACHINE = StateMachine.define("pvp_match", {
    "lobby": ("playing", "over"),
    "playing": ("over",),
    "over": ("playing",),  # private duel rematch starts a new round on the same sockets
})

log = logging.getLogger("syntax_stack.pvp")
# Uvicorn configures this logger's parent at INFO, so diagnostics reach the server console by default.
diagnostics = logging.getLogger("uvicorn.error.pvp")

# --- limits (docs/pvp.md section 7) and timings (seconds of match clock)
MAX_LIVE_MATCHES = 200
MAX_TICKETS = 2000
MAX_MESSAGE_BYTES = 4096
MAX_ACTIONS_PER_S = 10           # real time; more are dropped
OUTBOX_LIMIT = 512               # queued messages per connection before it is cut off
COUNTDOWN_S = 3
GRACE_S = 20
AWAY_BUDGET_S = 30.0             # total time a human may spend disconnected during play, per match (all drops together)
OVERTIME_AT_S = 240
OVERTIME_EVERY_S = 20
LAND_DELAY_S = 4.0               # incoming lines land by themselves this long after the queue went from empty to non-empty
LAND_DELAY_OVERTIME_S = 2.0      # ... and this long once overtime has started (match time >= OVERTIME_AT_S)
LOCK_LIMIT_S = 40.0              # a lock must be answered within this (from its creation, opened or not) ...
LOCK_LIMIT_BOSS_S = 70.0         # ... a boss lock (two puzzles) within this; then it turns into a bug line
OPPONENT_PUSH_S = 0.25           # opponent board pushes: at most 4 per second
PRIVATE_TTL_S = 600              # a private duel code lives 10 minutes without a second player
LOBBY_TIMEOUT_S = 60             # two players paired but not both ready within this: the match is cancelled
QUEUE_TIMEOUT_S = 300            # waiting in the quick-match queue
QUEUE_FRESH_S = 15               # a queued ticket must have its socket open within this, and be away at most this long
QUEUE_INPUT_BONUS = 25          # similarity bonuses are in Elo points
QUEUE_GRAMMAR_BONUS = 50
REMATCH_S = 60                   # a private duel can be played again when both press "rematch" within this
KEEP_OVER_S = 300                # a finished match stays this long so that a reconnecting client still gets `end`
STALE_UNSEEN_S = 120             # tickets / matches nobody ever connected to are dropped after this
TICK_S = 0.1
SPEED = 1.0                      # tests: > 1 runs the match clock faster
MAX_SERVED_PER_PLAYER = 1000
HISTORY_IDS = 500
HISTORY_TEMPLATES = 3
SUGGEST_EVERY_S = 3.0            # training: a `suggest` more often than this (real time) is dropped
FINAL_LOBBY_S = 300              # a classroom final (docs/tournament.md 16.4): the students have this long to open it
MAX_WATCHERS = 8                 # spectator sockets per match (the projector, a second screen)
COACH_LOOK_S = 0.5               # training: how often the coach looks at the player's board (besides after every change)


def timing_policy() -> dict[str, float]:
    """Public rules for the lobby help and standalone simulator."""
    return {
        "countdown_s": COUNTDOWN_S, "disconnect_grace_s": GRACE_S, "away_budget_s": AWAY_BUDGET_S,
        "overtime_at_s": OVERTIME_AT_S, "overtime_every_s": OVERTIME_EVERY_S,
        "land_delay_s": LAND_DELAY_S, "land_delay_overtime_s": LAND_DELAY_OVERTIME_S,
        "lock_limit_s": LOCK_LIMIT_S, "lock_limit_boss_s": LOCK_LIMIT_BOSS_S,
        "private_ttl_s": PRIVATE_TTL_S, "rematch_s": REMATCH_S, "suggest_every_s": SUGGEST_EVERY_S,
    }


# Error texts sent over the socket: ``(Vietnamese, English)``, chosen by the receiving player's ``lang``.
_ERR = {
    "bad_message": ("Tin nhắn không hợp lệ.", "That message is not valid."),
    "not_playing": ("Ván đấu chưa bắt đầu hoặc đã kết thúc.", "The match has not started or is already over."),
    "illegal": ("Nước đi không hợp lệ.", "That move is not valid."),
    "stale_state": ("Có dòng lỗi mới vừa tới. Hãy xem lại bàn rồi đặt khối.",
                    "A new bug line just arrived. Look at the board again, then place the block."),
    "not_training": ("Gợi ý chỉ có trong chế độ luyện tập cùng Misaki.",
                     "Hints are only available in practice mode with Misaki."),
    "no_rematch": ("Không thể đấu lại ván này.", "This match can't be played again."),
}


def now() -> float:
    """The match clock (monotonic seconds, scaled by ``SPEED`` in tests)."""
    return time.monotonic() * SPEED


def _real() -> float:
    return time.monotonic()


class PvpError(ranked.RankedError):
    """An error with an explicit HTTP status; the message is in the language of the request (``tr``)."""


# --------------------------------------------------------------------------- registry

_lock = threading.RLock()
_tickets: dict[str, "Player"] = {}
_matches: dict[str, "Match"] = {}
_queues: dict[str, list["Player"]] = {lv: [] for lv in LEVELS}
_private: dict[str, "Match"] = {}
_expired_codes: dict[str, float] = {}     # private codes that ran out: they answer 410 (not 404) for an hour
_watch: dict[str, "Match"] = {}           # spectator token -> match (tournament finals)
_runner: Optional[asyncio.Task] = None
_runner_loop: Optional[asyncio.AbstractEventLoop] = None


def reset() -> None:
    """Forget everything (tests)."""
    global _runner, _runner_loop
    with _lock:
        _tickets.clear()
        _matches.clear()
        _private.clear()
        _expired_codes.clear()
        _watch.clear()
        for q in _queues.values():
            q.clear()
        task, _runner, _runner_loop = _runner, None, None
    if task is not None and not task.done():
        try:
            task.get_loop().call_soon_threadsafe(task.cancel)
        except RuntimeError:
            pass


def live_matches() -> int:
    return sum(1 for m in _matches.values() if m.phase != "over")


# --------------------------------------------------------------------------- connections


class Conn:
    """One WebSocket and its outbox. ``send`` may be called from any thread."""

    def __init__(self, ws: Any, loop: asyncio.AbstractEventLoop):
        self.ws, self.loop = ws, loop
        self.q: asyncio.Queue = asyncio.Queue(maxsize=OUTBOX_LIMIT)
        self.dead = False

    def send(self, msg: dict) -> None:
        self._submit(json.dumps(msg, separators=(",", ":"), ensure_ascii=False))

    def close(self, code: int = 1000) -> None:
        self._submit(("close", code))

    def _submit(self, item: Any) -> None:
        try:
            self.loop.call_soon_threadsafe(self._put, item)
        except RuntimeError:  # the loop is gone (shutdown)
            self.dead = True

    def _put(self, item: Any) -> None:
        if self.dead:
            return
        try:
            self.q.put_nowait(item)
        except asyncio.QueueFull:  # a client that does not read: cut it off, it will reconnect
            self.dead = True
            asyncio.ensure_future(self._kill())

    async def _kill(self) -> None:
        try:
            await self.ws.close(1013)
        except Exception:  # noqa: BLE001
            pass

    async def pump(self) -> None:
        try:
            while True:
                item = await self.q.get()
                if isinstance(item, tuple):
                    await self.ws.close(item[1])
                    return
                await self.ws.send_text(item)
        except Exception:  # noqa: BLE001 - the peer is gone; the receive loop notices too
            self.dead = True


# --------------------------------------------------------------------------- players, puzzles


class Served:
    """A puzzle served to a player for one lock part or one bug line."""

    __slots__ = ("id", "kind", "topic", "template_id", "grammar", "tier", "bug_id", "hint", "answered", "correct")

    def __init__(self, row: dict, kind: str, tier: int, bug_id: Optional[int]):
        self.id, self.kind, self.tier, self.bug_id = row["id"], kind, tier, bug_id
        self.topic, self.template_id = row["topic"], row["template_id"]
        self.grammar = row.get("grammar")
        self.hint = 0
        self.answered = False
        self.correct: Optional[bool] = None


class Player:
    """One side of a match; also the ticket holder (``ticket`` is the secret that opens the socket)."""

    def __init__(self, level: str, nickname: str, device_hash: Optional[str], kind: str, bot: bool = False):
        self.ticket = secrets.token_hex(16)
        self.token = secrets.token_hex(16)        # the match_token of the HTTP puzzle endpoints
        self.level, self.nickname, self.device_hash, self.kind, self.bot = level, nickname, device_hash, kind, bot
        self.created = self.last_seen = now()
        self.conn: Optional[Conn] = None
        self.connected = bot
        self.ready = bot
        self.rating: Optional[int] = None
        self.queue_input: Optional[str] = None
        self.queue_grammar: Optional[int] = None
        self.match: Optional["Match"] = None
        self.index = -1
        self.game: Optional[E.RescueGame] = None
        self.rev = 0
        self.dropped_at: Optional[float] = None
        self.grace: float = GRACE_S               # the grace of the current drop: min(GRACE_S, away budget left at the drop)
        self.away_used = 0.0                      # match clock: time spent away in earlier drops this match (see AWAY_BUDGET_S)
        self.final: Optional[dict] = None
        self.land_at: Optional[float] = None      # match clock: when the pending rows land by themselves (docs rule 4)
        self.land_total_s: Optional[float] = None
        self.lock_at: Optional[float] = None      # match clock: when the open lock times out (docs rule 14)
        self.stamps: deque = deque()              # real times of recent messages (rate limit)
        self.opp_dirty = True
        self.opp_pushed = -1e9
        # puzzles
        self.served: dict[str, Served] = {}
        self.aliases: dict[str, str] = {}         # alias -> bank id of the puzzles served over HTTP (tournament.md 16.1)
        self.history: list[tuple[str, str]] = []
        self.counts: dict[tuple, int] = {}
        self.lock_parts: list[Served] = []
        self.lock_opened = False
        self.lock_debugger = False
        self.open_debug: Optional[Served] = None
        self.brain: Optional[pvp_bot.BotBrain] = None
        # Misaki (docs/pvp.md section 5): the chosen ladder level (None: the generic "Máy" bot), training mode, coach
        self.misaki: Optional[int] = None
        self.training = False
        self.coach: Optional[pvp_coach.Coach] = None
        self.last_suggest = -1e9
        self.last_look = -1e9
        self.replay_moves: deque[dict] = deque(maxlen=5)
        # Display language of this player's connection (docs: ``lang=en|vi`` on the WebSocket URL). It only chooses the
        # text of messages sent to this player; the match itself (seed, puzzles, rules) never reads it.
        self.lang = i18n.cur()

    def send(self, msg: dict) -> None:
        if self.conn is not None:
            self.conn.send(msg)

    def away_left(self, t: Optional[float] = None) -> float:
        """Seconds of the match's away budget (AWAY_BUDGET_S) still unspent, rounded to 0.1; a drop in progress counts."""
        t = now() if t is None else t
        used = self.away_used + (max(0.0, t - self.dropped_at) if self.dropped_at is not None else 0.0)
        return round(max(0.0, AWAY_BUDGET_S - used), 1)

    @property
    def opponent(self) -> Optional["Player"]:
        return self.match.sides[1 - self.index] if self.match else None

    def reset_lock(self) -> None:
        self.lock_parts = []
        self.lock_opened = False
        self.lock_debugger = False


# --------------------------------------------------------------------------- views (JSON for the browser)


def _cells_view(grid: list) -> list:
    return [[None if not x else {"topic": x["topic"], "bug": x["bug"], "bugId": x["bug_id"]} for x in row]
            for row in grid]


def _piece_view(p: Optional[E.Piece]) -> Optional[dict]:
    if p is None:
        return None
    h = max(r for r, _ in p.cells) + 1
    w = max(c for _, c in p.cells) + 1
    return {"id": p.id, "shape": p.shape, "cells": [list(x) for x in p.cells], "w": w, "h": h, "topic": p.topic}


def replay_lesson(moves: deque[dict]) -> Optional[dict]:
    """Find a recent turn where Misaki sees a better plan. The snapshot contains only the player's own state."""
    best = None
    priority = (-1, float("-inf"))
    for position in reversed(moves):
        occ, normal = pvp_bot.board_bits(position["grid"])
        tray = position["tray"]
        args = (occ, normal, tray, len(position["pending"]), pvp_bot.LADDER[3]["beam"],
                pvp_bot.SUGGEST_ACCURACY, position["combo_left"])
        suggested = pvp_bot.search(*args)
        if suggested is None:
            continue
        proposed = (suggested.i, suggested.r, suggested.c)
        played = suggested if proposed == position["played"] else pvp_bot.search(*args, first_move=position["played"])
        if played is None:
            continue
        change = (suggested.steps - played.steps, suggested.score - played.score)
        if change < (0, 0.0):
            proposed, suggested, change = position["played"], played, (0, 0.0)
        if change <= priority:
            continue
        priority = change
        best = {"grid": position["grid"], "tray": [_piece_view(piece) for piece in tray],
                "turn": position["turn"], "pending": position["pending"], "streak": position["streak"],
                "played": list(position["played"]), "suggested": list(proposed),
                "playedSteps": played.steps, "suggestedSteps": suggested.steps}
    return best


def _template_of(topic: str, template_id: Optional[str]) -> str:
    return template_id or f"{topic}_bug"


def state_view(p: Player) -> dict:
    g = p.game
    lock = None
    t = now()
    land_in = round(p.land_at - t, 1) if p.land_at is not None and g.pending else None
    lock_in = round(p.lock_at - t, 1) if p.lock_at is not None and g.lock else None
    if g.lock:
        lock = {**{k: g.lock[k] for k in ("rows", "cols", "count", "tier", "boss", "topic")},
                "cells": [list(x) for x in g.lock["cells"]], "debugger": p.lock_debugger}
    return {
        "grid": _cells_view(g.grid), "tray": [_piece_view(x) for x in g.tray], "score": g.score, "streak": g.streak,
        "placements": g.placements, "combo": g.combo, "duelShuffleEarned": g.duel_shuffle_earned,
        "items": dict(g.items), "pending": [{"topic": x["topic"], "templateId": _template_of(x["topic"], x["template_id"])}
                                            for x in g.pending],
        "bugLines": [{"id": b["id"], "cells": [list(x) for x in b["cells"]], "topic": b["topic"],
                      "templateId": _template_of(b["topic"], b["template_id"]), "grammar": b.get("grammar"),
                      "selfCaused": b.get("self_caused", False), "recoverCombo": b.get("recover_combo", False)}
                     for b in g.bug_lines],
        "lock": lock, "phase": g.phase, "status": g.status, "bestStreak": g.best_streak,
        "sent": g.sent, "received": g.received, "endReason": g.end_reason,
        "land_in": land_in, "land_total_s": p.land_total_s, "lock_in": lock_in, "away_left": p.away_left(t),
    }


def opponent_view(o: Player) -> dict:
    g = o.game
    grace = max(0, round(o.grace - (now() - o.dropped_at), 1)) if o.dropped_at is not None else None
    return {"grid": _cells_view(g.grid), "score": g.score, "pending": len(g.pending), "lock": g.phase == "locked",
            "phase": g.phase, "connected": o.connected, "grace_s": grace}


def _stats(p: Player) -> dict:
    g = p.game
    if g is None:
        return {"score": 0, "sent": 0, "received": 0, "locks": 0}
    return {"score": g.score, "sent": g.sent, "received": g.received, "locks": g.locks_cleared}


def _board_rows(g: E.RescueGame) -> list[str]:
    return ["".join("." if cell is None else "B" if cell["bug"] else "#" for cell in row) for row in g.grid]


# --------------------------------------------------------------------------- the match


class Match:
    def __init__(self, level: str, kind: str):
        self.id = secrets.token_hex(8)
        self.seed = secrets.randbits(32)
        self.level, self.kind = level, kind                # kind: queue | private | bot
        self.sides: list[Optional[Player]] = [None, None]
        self.phase = "lobby"                               # lobby | playing | over
        self.created = now()
        self.paired_at: Optional[float] = None
        self.countdown_at: Optional[float] = None
        self._last_sec: Optional[int] = None
        self.started_at = 0.0
        self.start_wall = 0.0
        self.next_overtime = 0
        self.ended_at = 0.0
        self.winner: Optional[int] = None
        self.reason: Optional[str] = None
        self.code: Optional[str] = None                    # private duels
        self.rematch = [False, False]                      # private duels: who asked for another round
        self.rematch_until: Optional[float] = None
        self.training = False                              # bot matches: Misaki also coaches (section 5.4)
        # tournament finals (kind "final", docs/tournament.md 16.4): read-only spectators and the result hook
        self.watch_token: Optional[str] = None
        self.watchers: set = set()
        self.watch_at = -1e9
        self.on_end: Optional[Callable[[str, Optional[int], str], None]] = None

    # ---- helpers ----
    def players(self) -> list[Player]:
        return [s for s in self.sides if s is not None]

    def humans(self) -> list[Player]:
        return [s for s in self.players() if not s.bot]

    def elapsed(self) -> float:
        return max(0.0, now() - self.started_at) if self.phase != "lobby" else 0.0

    def trace(self, event: str, **fields: Any) -> None:
        diagnostics.info("pvp %s", json.dumps({"event": event, "match": self.id, "seed": self.seed,
                                              "elapsed_s": round(self.elapsed(), 3), **fields}, separators=(",", ":")))

    def seat(self, p: Player, index: int) -> None:
        self.sides[index] = p
        p.match, p.index = self, index

    # ---- lobby ----
    def lobby_msg(self, p: Player) -> dict:
        o = p.opponent
        starts = None if self.countdown_at is None else max(0, math.ceil(self.countdown_at - now()))
        return {"t": "lobby", "you": {"nickname": p.nickname, "rating": p.rating}, "level": self.level,
                "opponent": None if o is None else self.opponent_lobby(o, p.lang), "starts_in": starts}

    @staticmethod
    def opponent_lobby(o: Player, lang: Optional[str] = None) -> dict:
        out = {"nickname": o.nickname, "bot": o.bot, "connected": o.connected, "rating": o.rating}
        if o.bot and o.misaki:
            # `misaki` / `title` are the level the player CHOSE; `plays_as` is the level she really plays at (one lower
            # in training mode)
            out.update({"misaki": o.misaki, "title": pvp_bot.title(o.misaki, lang), "training": o.training,
                        "plays_as": pvp_bot.effective_level(o.misaki, o.training)})
        return out

    def push_lobby(self) -> None:
        if self.phase != "lobby":
            return
        for p in self.players():
            p.send(self.lobby_msg(p))

    def cancel(self, code: str, message: str, message_en: Optional[str] = None) -> None:
        """End the match before it starts. Every player gets the text in their own language."""
        for p in self.players():
            p.send({"t": "error", "code": code, "message": tr(message, message_en or message, p.lang)})
            if p.conn is not None:
                p.conn.close(4000)
        self.phase = PVP_MATCH_MACHINE.require_transition(self.phase, "over")
        self.reason = code
        self.ended_at = now() - KEEP_OVER_S               # nothing to reconnect to: sweep at the next tick
        self.push_watchers(force=True)
        self.ended_hook(None, code)
        if code == "expired" and self.code and len(_expired_codes) < 5000:
            _expired_codes[self.code] = now()
        self.drop()

    def drop(self) -> None:
        _matches.pop(self.id, None)
        if self.code:
            _private.pop(self.code, None)
        if self.watch_token:
            _watch.pop(self.watch_token, None)
        for c in list(self.watchers):
            c.close(1000)
        self.watchers.clear()
        for p in self.players():
            _tickets.pop(p.ticket, None)

    def ended_hook(self, winner: Optional[int], reason: str) -> None:
        """Tell the owner of a tournament final how it ended (once). Runs with ``_lock`` held: the hook may take the rooms
        database lock but must never wait for ``_lock`` itself."""
        hook, self.on_end = self.on_end, None
        if hook is not None:
            try:
                hook(self.id, winner, reason)
            except Exception:  # noqa: BLE001 - the match itself is over either way
                log.exception("final result hook failed")

    # ---- spectators (tournament finals) ----
    def watch_msg(self) -> dict:
        sides = []
        for p in self.sides:
            if p is None:
                sides.append(None)
                continue
            v = {"nickname": p.nickname, "bot": p.bot, "misaki": p.misaki, "connected": p.connected, "ready": p.ready,
                 "score": 0, "pending": 0, "grid": None, "phase": None, "lock": False}
            if p.game is not None:
                v.update(opponent_view(p))
            v["stats"] = _stats(p)
            sides.append(v)
        starts = None if self.countdown_at is None else max(0, math.ceil(self.countdown_at - now()))
        return {"t": "watch", "phase": self.phase, "level": self.level, "elapsed": round(self.elapsed(), 1),
                "starts_in": starts, "overtime_at_s": OVERTIME_AT_S, "sides": sides,
                "winner": self.winner if self.phase == "over" else None,
                "reason": self.reason if self.phase == "over" else None}

    def push_watchers(self, force: bool = False) -> None:
        """The spectators see both boards at most four times a second (every tick would flood a projector on wifi)."""
        if not self.watchers:
            return
        t = now()
        if not force and t - self.watch_at < OPPONENT_PUSH_S:
            return
        self.watch_at = t
        msg = self.watch_msg()
        for c in list(self.watchers):
            if c.dead:
                self.watchers.discard(c)
            else:
                c.send(msg)

    # ---- sockets ----
    def attach(self, p: Player, conn: Conn) -> None:
        old = p.conn
        p.conn, p.connected, p.last_seen = conn, True, now()
        if old is not None and old is not conn:
            old.send({"t": "error", "code": "replaced",
                      "message": tr("Bạn đã mở ván đấu ở nơi khác.", "You opened this match somewhere else.", p.lang)})
            old.close(4001)
        if self.phase == "lobby":
            self.push_lobby()
        elif self.phase == "playing":
            back = p.dropped_at is not None
            if back and p.game is not None:                    # the timers stood still while the player was away
                away = max(0.0, now() - p.dropped_at)
                p.away_used += away
                p.land_at = None if p.land_at is None else p.land_at + away
                p.lock_at = None if p.lock_at is None else p.lock_at + away
            p.dropped_at = None
            self.send_start(p)
            self.push_state(p, bump=True)
            o = p.opponent
            if o is not None:
                p.opp_dirty = True
                if back:
                    o.send({"t": "opponent_status", "connected": True, "grace_s": 0})
                o.opp_dirty = True
        else:
            if p.final:
                final = dict(p.final)
                if "rematch_in" in final:
                    final["rematch_in"] = self.rematch_left() or 0
                p.send(final)
            if self.rematch_until is not None:                 # a private duel: the sockets stay open for a rematch
                p.send(self.rematch_msg(p))
            else:
                conn.close(1000)

    def rematch_msg(self, p: Player) -> dict:
        return {"t": "rematch_status", "you": self.rematch[p.index], "opponent": self.rematch[1 - p.index],
                "rematch_in": self.rematch_left()}

    def rematch_left(self) -> float | None:
        return max(0, round(self.rematch_until - now(), 1)) if self.rematch_until is not None else None

    def ask_rematch(self, p: Player) -> None:
        if self.phase != "over" or self.rematch_until is None or now() > self.rematch_until:
            return _error(p, "no_rematch")
        self.rematch[p.index] = True
        a, b = self.sides
        if a is not None and b is not None and all(s.connected and self.rematch[s.index] for s in (a, b)):
            return self.new_round()
        for s in self.humans():
            s.send(self.rematch_msg(s))

    def new_round(self) -> None:
        """Both players of a private duel asked for a rematch: a fresh seed, new tokens, the same sockets."""
        _matches.pop(self.id, None)
        self.id = secrets.token_hex(8)
        _matches[self.id] = self
        self.phase = "over"  # ensures rematch transition over -> playing even when tests invoke new_round() directly
        self.seed = secrets.randbits(32)
        self.winner = self.reason = None
        self.rematch, self.rematch_until = [False, False], None
        self.next_overtime = 0
        for p in self.players():
            p.token = secrets.token_hex(16)
            p.final, p.dropped_at, p.rev = None, None, 0
            p.away_used = 0.0                                   # (start() resets it too)
            p.grace = float(GRACE_S)
            p.served, p.history, p.counts, p.open_debug = {}, [], {}, None
            p.aliases = {}
            p.reset_lock()
            p.land_at = p.lock_at = None
            p.land_total_s = 0.0
            p.last_suggest = p.last_look = -1e9
            p.opp_pushed = -1e9
        self.start()

    def detach(self, p: Player, conn: Conn) -> None:
        if p.conn is not conn:
            return                                          # replaced by a newer socket
        p.conn, p.connected, p.last_seen = None, False, now()
        if self.phase == "lobby":
            self.countdown_at = None
            self.push_lobby()
        elif self.phase == "playing":
            p.dropped_at = now()
            p.grace = max(0.0, min(float(GRACE_S), AWAY_BUDGET_S - p.away_used))
            if p.grace <= 0:                                    # the away budget is spent: no grace, same path as an expired one
                self.check_grace(p.dropped_at)
                return
            o = p.opponent
            if o is not None:
                o.send({"t": "opponent_status", "connected": False, "grace_s": round(p.grace, 1)})
                o.opp_dirty = True
        elif self.rematch_until is not None and self.rematch[p.index]:
            self.rematch[p.index] = False                       # gone: the other player's wish can no longer be met
            for s in self.humans():
                s.send(self.rematch_msg(s))

    # ---- start ----
    def send_start(self, p: Player) -> None:
        p.send({"t": "start", "seed": self.seed, "level": self.level, "match_id": self.id, "match_token": p.token,
                "at": self.start_wall, "elapsed": round(self.elapsed(), 2), "overtime_at_s": OVERTIME_AT_S,
                "overtime_every_s": OVERTIME_EVERY_S, "suggest_every_s": SUGGEST_EVERY_S})

    def start(self) -> None:
        self.phase = PVP_MATCH_MACHINE.require_transition(self.phase, "playing")
        self.started_at = now()
        self.start_wall = time.time()
        self.countdown_at = None
        self.trace("start", kind=self.kind, level=self.level,
                   players=[{"side": p.index, "bot": p.bot, "misaki": p.misaki, "training": p.training}
                            for p in self.players()])
        for p in self.players():
            p.game = E.RescueGame(self.seed, self.level, "pvp")
            p.replay_moves.clear()
            p.land_at = p.lock_at = None
            p.away_used = 0.0
            if p.bot:
                chosen = p.misaki or pvp_bot.DEFAULT_BOT_LEVEL[self.level]
                p.brain = pvp_bot.BotBrain(self.seed, pvp_bot.effective_level(chosen, p.training), p.training,
                                           stream=f"bot:{p.index}")
                p.brain.next_at = self.started_at + p.brain.place_delay()
            elif self.training:
                p.coach = pvp_coach.Coach(self.seed)
                p.last_look = -1e9
            self.send_start(p)
            self.push_state(p, bump=True)
            p.opp_dirty = True

    # ---- pushes ----
    def sync_timers(self, p: Player, t: Optional[float] = None) -> None:
        """Keep ``p``'s two deadlines in step with the game (called before every state push, so every change to the
        pending queue or the lock passes through it). The landing timer starts when the queue goes from empty to
        non-empty and is never extended; it is cleared when the queue empties. The lock timer starts when the lock
        appears and is cleared when it is gone (answer, timeout, undo)."""
        g = p.game
        if g is None:
            return
        t = now() if t is None else t
        if g.phase == "over" or not g.pending:
            p.land_at = None
            p.land_total_s = None
        elif p.land_at is None:
            late = t - self.started_at >= OVERTIME_AT_S
            p.land_total_s = LAND_DELAY_OVERTIME_S if late else LAND_DELAY_S
            p.land_at = t + p.land_total_s
        if g.lock is None or g.phase == "over":
            p.lock_at = None
        elif p.lock_at is None:
            p.lock_at = t + (LOCK_LIMIT_BOSS_S if g.lock["boss"] else LOCK_LIMIT_S)

    def push_state(self, p: Player, bump: bool = True) -> None:
        self.sync_timers(p)
        if bump:
            p.rev += 1
        if p.conn is not None:
            p.send({"t": "state", "you": state_view(p), "rev": p.rev})

    def changed(self, p: Player) -> None:
        """``p``'s game changed: tell ``p`` (full state), mark both opponent views dirty and see whether the match is over."""
        self.push_state(p)
        p.opp_dirty = True
        o = p.opponent
        if o is not None:
            o.opp_dirty = True
        if p.game.phase == "over" and self.phase == "playing":
            self.finish(1 - p.index, p.game.end_reason or "nofit")
        elif p.coach is not None:
            self.coach_look(p)

    # ---- training mode: Misaki coaches (docs/pvp.md section 5.4) ----
    def coach_say(self, p: Player, msg: Optional[dict]) -> None:
        if msg is not None:
            p.send(msg)

    def coach_event(self, p: Player, kind: str, **kw: Any) -> None:
        if p.coach is not None and self.phase == "playing":
            self.coach_say(p, p.coach.event(kind, now(), lang=p.lang, **kw))

    def coach_look(self, p: Player) -> None:
        """The coach looks at the player's board (after every change and about twice a second)."""
        c = p.coach
        if c is None or self.phase != "playing" or p.game is None:
            return
        t = now()
        p.last_look = t
        self.coach_say(p, c.due(t, p.lang))
        self.coach_say(p, c.observe(p.game, t, p.lang))

    def push_opponents(self) -> None:
        t = now()
        for p in self.humans():
            o = p.opponent
            if p.conn is None or o is None or o.game is None or not p.opp_dirty or t - p.opp_pushed < OPPONENT_PUSH_S:
                continue
            p.opp_pushed, p.opp_dirty = t, False
            p.send({"t": "opponent", **opponent_view(o)})

    # ---- actions (the same code for a human's message and for the bot) ----
    def do_place(self, p: Player, i: int, r: int, c: int) -> bool:
        g = p.game
        pending = len(g.pending)
        before = _board_rows(g) if pending else None
        piece = g.tray[i] if 0 <= i < len(g.tray) else None
        if not p.bot and g.phase == "play" and piece is not None and g.can_place(piece, r, c):
            combo = g.clear_combo()
            p.replay_moves.append({"grid": _cells_view(g.grid), "tray": list(g.tray),
                                   "pending": [dict(row) for row in g.pending], "played": (i, r, c),
                                   "turn": g.placements + 1, "streak": g.streak,
                                   "combo_left": combo["left"] if combo else 0})
        res = g.place(i, r, c) if g.phase == "play" else None
        if res is None:
            return False
        if res["landed"]:
            self.trace("landing", side=p.index, move={"i": i, "r": r, "c": c},
                       cells=[[r + dr, c + dc] for dr, dc in piece.cells],
                       pending_before=pending, rows=res["landed"], received=g.received,
                       board_before=before, board_after=_board_rows(g), end_reason=g.end_reason)
        if res["lock"]:
            g.phase = "locked"
            p.reset_lock()
        if res["landed"] and g.phase != "over":
            p.send({"t": "landed", "rows": res["landed"]})
        self.changed(p)
        return True

    def do_bomb(self, p: Player, r: int, c: int) -> bool:
        g = p.game
        if g.phase != "play" or g.bomb(r, c) is None:
            return False
        self.changed(p)
        return True

    def do_shuffle(self, p: Player) -> bool:
        g = p.game
        if g.phase != "play" or not g.shuffle():
            return False
        self.changed(p)
        return True

    def do_undo(self, p: Player) -> bool:
        g = p.game
        if g.phase != "locked" or p.lock_opened or not g.undo():
            return False
        if p.replay_moves and p.replay_moves[-1]["turn"] > g.placements:
            p.replay_moves.pop()
        p.reset_lock()
        self.changed(p)
        return True

    # ---- puzzles ----
    def pick_puzzle(self, p: Player, kind: str, topic: str, tier: int, template: Optional[str],
                    bug_id: Optional[int], *, repair: Optional[dict] = None) -> dict:
        """The deterministic puzzle for this player's situation, recorded as served to them."""
        key = (kind, topic, tier, template) if not repair else (kind, topic, tier, repair["grammar"])
        n = p.counts.get(key, 0)
        rng = random.Random(f"{self.seed}:{kind}:{topic}:{tier}:{key[-1]}:{n}")
        hist = p.history[-HISTORY_IDS:]
        excluded = [h[0] for h in hist]
        tiers = tuple(dict.fromkeys((tier, 1, 2, 3))) if repair else (tier,)
        source = [repair["puzzle_id"]] if repair else []
        # Preserve the source and all pending puzzles while recycling completed questions in long duels.
        while True:
            for other_tier in tiers:
                try:
                    row = bank.select_puzzle(
                        kind="rescue" if repair else kind, topic=topic, tier=other_tier, level=self.level,
                        template_id=None if repair else template, grammar=repair["grammar"] if repair else None,
                        exclude_ids=[*excluded, *source],
                        exclude_templates=[h[1] for h in reversed(hist[-HISTORY_TEMPLATES:])], rng=rng, exclude_types=("listen",))
                    break
                except bank.NotFound:
                    continue
            else:
                oldest = next((pid for pid in excluded if pid in p.served and p.served[pid].answered), None)
                if oldest is None:
                    raise bank.NotFound("No alternate puzzle matches this lock.")
                excluded = [pid for pid in excluded if pid != oldest]
                continue
            break
        p.counts[key] = n + 1
        p.history.append((row["id"], row["template_id"]))
        sv = Served(row, kind, row.get("tier", tier), bug_id)
        p.served[row["id"]] = sv
        return row

    def serve(self, p: Player, kind: str, bug: Optional[int]) -> dict:
        """What ``POST /api/puzzle/next`` does for a valid match pair. Raises ``PvpError`` (409/422) when the
        player has nothing to solve."""
        g = p.game
        if self.phase != "playing" or g is None or g.phase == "over":
            raise PvpError(tr("Ván đấu đã kết thúc.",
                      "The match is over."), 409)
        if len(p.served) >= MAX_SERVED_PER_PLAYER:
            raise PvpError(tr("Đã dùng quá nhiều câu đố trong ván này.",
                      "Too many puzzles were used in this match."), 409)
        if kind == "rescue":
            lk = g.lock
            if g.phase != "locked" or lk is None:
                raise PvpError(tr("Bạn chưa có khóa nào cần giải.",
                      "You have no lock to solve right now."), 409)
            need = 2 if lk["boss"] else 1
            if p.lock_parts and not p.lock_parts[-1].answered:  # asked again: the same puzzle (no re-roll)
                return bank.get_puzzle(p.lock_parts[-1].id)
            if len(p.lock_parts) >= need:
                raise PvpError(tr("Khóa này đã có đủ câu đố.",
                      "This lock already has all its puzzles."), 409)
            tier = 3 if lk["boss"] else lk["tier"]
            row = self.pick_puzzle(p, "rescue", lk["topic"], tier, None, None)
            p.lock_parts.append(p.served[row["id"]])
            if not p.lock_opened:
                p.lock_opened = True
                p.lock_debugger = g.pvp_open_lock()           # a Debugger is spent automatically, as in Rescue
                self.changed(p)
            return row
        if kind == "debug":
            if g.phase != "play":
                raise PvpError(tr("Hãy giải khóa đang mở trước khi sửa dòng lỗi.",
                      "Solve the open lock before you fix a bug line."), 409)
            if bug is None:
                raise PvpError(tr("kind 'debug' cần có bug (id dòng lỗi).",
                      "kind 'debug' needs a bug (the id of the bug line)."), 422)
            bl = next((b for b in g.bug_lines if b["id"] == bug), None)
            if bl is None:
                raise PvpError(tr("Không có dòng lỗi này.",
                      "There is no such bug line."), 409)
            if p.open_debug is not None and not p.open_debug.answered and p.open_debug.bug_id == bug:
                return bank.get_puzzle(p.open_debug.id)
            row = None
            if bl.get("grammar"):
                try:
                    row = self.pick_puzzle(p, "debug", bl["topic"], bl["tier"], None, bug, repair=bl)
                except bank.NotFound:
                    pass
            if row is None:
                row = self.pick_puzzle(p, "debug", bl["topic"], 1, _template_of(bl["topic"], bl["template_id"]), bug)
            p.open_debug = p.served[row["id"]]
            return row
        raise PvpError(tr("Đối kháng không có Last Commit.",
                      "Duels have no Last Commit."), 422)

    def answered(self, p: Player, sv: Served, correct: bool) -> None:
        """The server checked the answer to ``sv``: apply it to the game when it is the player's current puzzle."""
        g = p.game
        if sv.answered:
            return                                              # the first answer counts
        sv.answered, sv.correct = True, correct
        if self.phase != "playing" or g is None or g.phase == "over":
            return
        if sv.kind == "rescue":
            if g.phase != "locked" or g.lock is None or not p.lock_parts or p.lock_parts[-1] is not sv:
                return
            if correct and len(p.lock_parts) < (2 if g.lock["boss"] else 1):
                return                                          # a boss lock: the second puzzle is next
            self.resolve_lock(p, [self.part_of(x) for x in p.lock_parts])
        elif sv.kind == "debug":
            if g.phase != "play" or p.open_debug is not sv:
                return
            p.open_debug = None
            bl = next((b for b in g.bug_lines if b["id"] == sv.bug_id), None)
            if bl is None:
                return
            if correct:
                g.fix_bug(sv.bug_id, grammar=sv.grammar, puzzle_id=sv.id)
            else:
                g.apply_debug_wrong(sv.topic, sv.template_id)
            self.changed(p)

    @staticmethod
    def part_of(sv: Served) -> dict:
        return {"correct": sv.correct, "hint": sv.hint, "topic": sv.topic, "template_id": sv.template_id,
                "grammar": sv.grammar, "puzzle_id": sv.id, "tier": sv.tier}

    def resolve_lock(self, p: Player, parts: list[dict]) -> None:
        """Resolve the player's open lock from its puzzle results (the first wrong one ends the list) and tell everyone.
        The one path of a correct answer, a wrong answer and a lock timeout."""
        g = p.game
        lines = g.lock["count"]
        res = g.pvp_resolve_lock(p.lock_debugger, parts)
        p.reset_lock()
        if p.coach is not None:
            if res["result"] == "bug":
                self.coach_event(p, "wrong", topic=res["topic"])
            else:
                if lines >= 2:
                    self.coach_event(p, "good", n=lines)
                if g.streak == 3:
                    self.coach_event(p, "streak", n=3)
        self.deliver(p, res)
        self.changed(p)

    def lock_timeout(self, p: Player) -> None:
        """The lock limit ran out: resolve the lock exactly as a wrong answer to its current puzzle. A puzzle that is
        open for it is marked answered, so a late answer finds nothing to apply."""
        g = p.game
        lk = g.lock
        parts = [self.part_of(x) for x in p.lock_parts if x.answered]
        cur = p.lock_parts[-1] if p.lock_parts and not p.lock_parts[-1].answered else None
        if cur is not None:
            cur.answered, cur.correct = True, False
            parts.append(self.part_of(cur))
        else:                                                  # no puzzle was open: the bug line asks for the topic's Debug puzzle
            parts.append({"correct": False, "hint": 0, "topic": lk["topic"],
                          "template_id": _template_of(lk["topic"], None)})
        self.trace("lock_timeout", side=p.index, topic=lk["topic"], boss=lk["boss"], count=lk["count"],
                   opened=p.lock_opened, streak=g.streak)
        if p.brain is not None:
            p.brain.reset()
        p.send({"t": "lock_timeout"})
        self.resolve_lock(p, parts)

    def timed_landing(self, p: Player) -> None:
        """The landing timer ran out with no lock open: all pending rows land now (as after a placement)."""
        g = p.game
        pending, before = len(g.pending), _board_rows(g)
        k = g.land_pending()
        g.check_no_fit()
        self.trace("timed_landing", side=p.index, pending_before=pending, rows=k, received=g.received,
                   board_before=before, board_after=_board_rows(g), end_reason=g.end_reason)
        if g.phase != "over":
            p.send({"t": "landed", "rows": k, "timed": True})
        self.changed(p)

    def tick_timers(self, t: float) -> None:
        """Rule 4 (timed landing) and rule 14 (lock limit) on the match clock ``t``. A player who is away is frozen."""
        for p in self.players():
            g = p.game
            if self.phase != "playing":
                return
            if g is None or g.phase == "over" or p.dropped_at is not None:
                continue
            if g.lock is not None:                              # the landing timer is held while a lock is open
                self.sync_timers(p, t)
                if t >= p.lock_at:
                    self.lock_timeout(p)                        # a landing that is due follows on the next tick
            elif g.pending:
                self.sync_timers(p, t)
                if t >= p.land_at:
                    self.timed_landing(p)

    def deliver(self, p: Player, res: dict) -> None:
        """Tell the sender what it sent / cancelled and queue the lines on the opponent."""
        send, cancelled = res["send"], res["cancelled"]
        if send or cancelled:
            p.send({"t": "sent", "lines": send, "cancelled": cancelled})
        if cancelled:
            self.coach_event(p, "cancel", n=cancelled)
        o = p.opponent
        if send and o is not None and o.game is not None and o.game.phase != "over":
            topic = res["topic"]
            entries = [{"topic": topic, "template_id": _template_of(topic, res["template_id"])}] * send
            o.game.queue_incoming(entries)
            self.trace("incoming", side=o.index, source="opponent", sender=p.index, rows=send,
                       pending=len(o.game.pending), received=o.game.received)
            o.send({"t": "incoming", "lines": send, "from_topic": topic})
            self.push_state(o)
            o.opp_dirty = p.opp_dirty = True
            self.coach_event(o, "incoming")
            if o.coach is not None:
                self.coach_look(o)

    def suggest(self, p: Player) -> None:
        """Training mode: Misaki's level-4 search on the player's own state (``{"t": "suggest"}``)."""
        if not self.training:
            return _error(p, "not_training")
        g = p.game
        if self.phase != "playing" or g is None or g.phase == "over":
            return _error(p, "not_playing")
        t = _real()
        if t - p.last_suggest < SUGGEST_EVERY_S:
            return                                              # at most one every 3 s: dropped silently
        p.last_suggest = t
        sg = pvp_bot.suggest(g)
        if sg is None:
            p.send({"t": "suggestion", "none": True, "why": pvp_coach.suggestion_text("none", lang=p.lang)})
        else:
            p.send({"t": "suggestion", "i": sg.i, "r": sg.r, "c": sg.c, "cells": sg.cells,
                    "why": pvp_coach.suggestion_text(sg.reason, sg.n, p.lang)})

    # ---- the end ----
    def finish(self, winner: Optional[int], reason: str) -> None:
        if self.phase == "over":
            return
        self.phase = PVP_MATCH_MACHINE.require_transition(self.phase, "over")
        self.winner, self.reason, self.ended_at = winner, reason, now()
        if self.kind == "private" and reason != "server_restart":
            self.rematch_until = self.ended_at + REMATCH_S
        self.trace("end", winner=winner, reason=reason,
                   players=[{"side": p.index, "bot": p.bot, **_stats(p),
                             "pending": len(p.game.pending) if p.game else 0,
                             "board": _board_rows(p.game) if p.game else None} for p in self.players()])
        humans = self.humans()
        rated: Optional[tuple] = None
        if (self.kind not in ("bot", "final") and len(humans) == 2 and reason not in ("both_disconnected", "server_restart")
                and humans[0].device_hash != humans[1].device_hash):
            a, b = self.sides
            score_a = 0.5 if winner is None else (1.0 if winner == 0 else 0.0)
            rated = ranked.pvp_apply_result(a.device_hash, b.device_hash, score_a)
        for p in self.players():
            g = p.game
            if g is not None and g.phase != "over":
                if winner == p.index:
                    g.phase = "over"              # the winner's board just stops (no end reason of its own)
                else:
                    g.end_game(reason)
        ladder: Optional[dict] = None                 # a match against Misaki: the ladder result (section 5.2)
        bot = next((x for x in self.players() if x.bot and x.misaki), None)
        if self.kind == "bot" and bot is not None and len(humans) == 1:
            ladder = {"level": bot.misaki, "unlocked_now": None}
            if not bot.training and winner is not None and reason not in ("both_disconnected", "server_restart"):
                ladder["unlocked_now"] = ranked.misaki_record(humans[0].device_hash, bot.misaki,
                                                              winner == humans[0].index)
        for p in humans:
            o = p.opponent
            who = "draw" if winner is None else ("you" if winner == p.index else "opponent")
            msg = {"t": "end", "winner": who, "reason": reason, "you": _stats(p),
                   "opponent": {**_stats(o), "nickname": o.nickname, "bot": o.bot}}
            if self.rematch_until is not None:
                msg["rematch_in"] = self.rematch_left()
            if rated is not None:
                before, after = rated[p.index]
                msg["rating"] = {"before": before, "after": after}
            if ladder is not None:
                msg["misaki"] = dict(ladder)
            if reason != "server_restart":
                if (lesson := replay_lesson(p.replay_moves)) is not None:
                    msg["replay"] = lesson
                if p.coach is not None and (tip := p.coach.result_tip(self.started_at, p.lang)):
                    msg["coach_tip"] = tip
            p.replay_moves.clear()
            p.final = msg
            if p.game is not None:
                self.push_state(p)
                if o is not None and o.game is not None:
                    p.send({"t": "opponent", **opponent_view(o)})
            p.send(msg)
            if self.kind == "private" and reason != "server_restart":
                p.send(self.rematch_msg(p))
            elif p.conn is not None:
                p.conn.close(1000)
        self.push_watchers(force=True)
        self.ended_hook(winner, reason)

    # ---- clock ----
    def tick(self) -> None:
        t = now()
        if self.phase == "lobby":
            self.tick_lobby(t)
            if self.phase == "lobby":
                self.push_watchers()
        elif self.phase == "playing":
            self.tick_playing(t)
            if self.phase == "playing":
                self.push_watchers()
        elif self.rematch_until is not None and t > self.rematch_until:
            self.rematch_until = None                           # the window closed: tell them and let go
            for p in self.humans():
                p.send({"t": "rematch_status", "you": False, "opponent": False, "expired": True})
                if p.conn is not None:
                    p.conn.close(1000)
        elif t - self.ended_at > KEEP_OVER_S:
            self.drop()

    def tick_lobby(self, t: float) -> None:
        a, b = self.sides
        ready = a is not None and b is not None and all(s.connected and s.ready for s in (a, b))
        if ready:
            if self.countdown_at is None:
                self.countdown_at = t + COUNTDOWN_S
                self._last_sec = None
            sec = max(0, math.ceil(self.countdown_at - t))
            if sec != self._last_sec:
                self._last_sec = sec
                self.push_lobby()
            if t >= self.countdown_at:
                self.start()
            return
        if self.countdown_at is not None:
            self.countdown_at = None
            self.push_lobby()
        limit = FINAL_LOBBY_S if self.kind == "final" else LOBBY_TIMEOUT_S
        if b is not None and self.paired_at is not None and t - self.paired_at > limit:
            self.cancel("lobby_timeout", "Hai người chơi chưa sẵn sàng, trận đấu bị hủy.",
                        "The two players were not ready in time, so the match was cancelled.")
        elif b is None and t - self.created > PRIVATE_TTL_S:
            self.cancel("expired", "Mã phòng đã hết hạn (10 phút).", "The room code has expired (10 minutes).")
        elif self.kind != "final" and not any(s.connected for s in self.humans()) and all(
                t - s.last_seen > STALE_UNSEEN_S for s in self.humans()):
            self.drop()                                         # everybody left the lobby long ago

    def tick_playing(self, t: float) -> None:
        # overtime: from 4:00 one bug line every 20 s to both players
        while t - self.started_at >= OVERTIME_AT_S + self.next_overtime * OVERTIME_EVERY_S:
            topic = random.Random(f"{self.seed}:overtime:{self.next_overtime}").choice(E.TOPICS)
            self.next_overtime += 1
            for p in self.players():
                if p.game.phase == "over":
                    continue
                p.game.queue_incoming([{"topic": topic, "template_id": f"{topic}_bug"}])
                self.trace("incoming", side=p.index, source="overtime", rows=1,
                           pending=len(p.game.pending), received=p.game.received)
                p.send({"t": "incoming", "lines": 1, "from_topic": topic, "overtime": True})
                self.push_state(p)
                p.opp_dirty = True
        self.tick_timers(t)
        # bots
        for p in self.players():
            if p.bot and self.phase == "playing":
                self.bot_act(p, t)
        # training: the coach looks at the human's board twice a second (deferred messages, the bug line timer)
        for p in self.humans():
            if p.coach is not None and self.phase == "playing" and t - p.last_look >= COACH_LOOK_S:
                self.coach_look(p)
        self.check_grace(t)
        if self.phase == "playing":
            self.push_opponents()

    def check_grace(self, t: float) -> None:
        """Disconnect grace: a player whose current drop has lasted its grace (``Player.grace``: at most GRACE_S and at most
        what is left of their AWAY_BUDGET_S) loses; when the other human is gone too, the match is a draw."""
        if self.phase != "playing":
            return
        expired = [p for p in self.humans() if p.dropped_at is not None and t - p.dropped_at >= p.grace]
        if expired:
            if all(not p.connected for p in self.humans()):
                self.finish(None, "both_disconnected")
            else:
                self.finish(1 - expired[0].index, "disconnect")

    # ---- the bot (Misaki, docs/pvp.md section 5) ----
    def bot_act(self, p: Player, t: float) -> None:
        """Run what the bot's brain wants now through the same code a human's messages and answers take."""
        g, brain = p.game, p.brain
        act = brain.step(g, t)
        if act is None:
            return
        kind = act[0]
        try:
            if kind == "solve":
                for ok in act[1]:
                    row = self.serve(p, "rescue", None)
                    self.answered(p, p.served[row["id"]], ok)
                    if g.phase != "locked":
                        break
            elif kind == "fix":
                row = self.serve(p, "debug", act[1])
                self.answered(p, p.served[row["id"]], act[2])
            elif kind == "place":
                self.do_place(p, act[1], act[2], act[3])
            elif kind == "bomb":
                self.do_bomb(p, act[1], act[2])
            elif kind == "shuffle":
                self.do_shuffle(p)
        except PvpError:                                        # e.g. the puzzle server refused: she tries again later
            log.exception("bot action failed")


# --------------------------------------------------------------------------- messages from a browser


def _is_int(x: Any) -> bool:
    return type(x) is int


def _error(p: Player, code: str, message: Optional[str] = None) -> None:
    pair = _ERR.get(code)
    p.send({"t": "error", "code": code, "message": message or (tr(*pair, p.lang) if pair else code)})


def handle_message(p: Player, conn: Conn, raw: str) -> None:
    """One text frame from a socket. Never raises."""
    try:
        with _lock:
            if p.conn is not conn:
                return
            t = _real()
            while p.stamps and t - p.stamps[0] >= 1.0:
                p.stamps.popleft()
            if len(p.stamps) >= MAX_ACTIONS_PER_S:
                return                                          # dropped
            p.stamps.append(t)
            try:
                msg = json.loads(raw)
            except ValueError:
                return _error(p, "bad_message")
            if not isinstance(msg, dict) or not isinstance(msg.get("t"), str):
                return _error(p, "bad_message")
            _dispatch(p, msg)
    except Exception:  # noqa: BLE001 - a bad message must never take the socket handler down
        log.exception("pvp message failed")


def _dispatch(p: Player, msg: dict) -> None:
    kind = msg["t"]
    m = p.match
    if kind == "ping":
        n = msg.get("n")
        p.send({"t": "pong", "n": n if isinstance(n, (int, float, str)) and not isinstance(n, bool)
                and len(str(n)) <= 32 else None})
        return
    if kind == "ready":                                          # also before an opponent was found
        if m is None or m.phase == "lobby":
            p.ready = True
        return
    if m is None:
        return _error(p, "not_playing")
    if kind == "suggest":
        return m.suggest(p)
    if kind == "rematch":
        return m.ask_rematch(p)
    if kind not in ("place", "bomb", "shuffle", "undo", "resign"):
        return _error(p, "bad_message")
    if m.phase != "playing" or p.game is None or p.game.phase == "over":
        return _error(p, "not_playing")
    if kind == "resign":
        return m.finish(1 - p.index, "resign")
    ok = False
    if kind == "place":
        if all(_is_int(msg.get(k)) for k in ("i", "r", "c")):
            # An attack arriving in transit must be shown before this placement can land it.
            if "received" in msg:
                received = msg["received"]
                if not _is_int(received) or received < 0:
                    return _error(p, "bad_message")
                if received != p.game.received:
                    m.trace("stale_place", side=p.index, seen_received=received, received=p.game.received,
                            move={"i": msg["i"], "r": msg["r"], "c": msg["c"]})
                    _error(p, "stale_state")
                    m.push_state(p)
                    return
            ok = m.do_place(p, msg["i"], msg["r"], msg["c"])
        else:
            return _error(p, "bad_message")
    elif kind == "bomb":
        if all(_is_int(msg.get(k)) for k in ("r", "c")):
            ok = m.do_bomb(p, msg["r"], msg["c"])
        else:
            return _error(p, "bad_message")
    elif kind == "shuffle":
        ok = m.do_shuffle(p)
    elif kind == "undo":
        ok = m.do_undo(p)
    if not ok:                                                  # illegal: say so and resync the browser
        _error(p, "illegal")
        m.push_state(p)


# --------------------------------------------------------------------------- the clock (one task for all matches)


async def _run() -> None:
    last_sweep = 0.0
    while True:
        await asyncio.sleep(TICK_S)
        with _lock:
            for m in list(_matches.values()):
                try:
                    m.tick()
                except Exception:  # noqa: BLE001
                    log.exception("pvp tick failed")
            t = now()
            if t - last_sweep >= 1.0:
                last_sweep = t
                _sweep(t)


def ensure_runner(loop: asyncio.AbstractEventLoop) -> None:
    global _runner, _runner_loop
    with _lock:
        if _runner is None or _runner.done() or _runner_loop is not loop:
            _runner_loop = loop
            _runner = loop.create_task(_run())


def _wake(p: Player) -> None:
    """Called from a worker thread: make sure the clock runs on the loop of a connected player."""
    c = p.conn
    if c is not None:
        c.loop.call_soon_threadsafe(ensure_runner, c.loop)


def _sweep(t: float) -> None:
    """Drop stale queue entries and tickets nobody ever used (called with the lock held)."""
    for level, q in _queues.items():
        for p in list(q):
            if not _alive(p, t):
                q.remove(p)
                if p.conn is not None:
                    p.send({"t": "error", "code": "queue_timeout",
                            "message": tr("Chưa tìm thấy đối thủ.", "No opponent was found yet.", p.lang)})
                    p.conn.close(4000)
                _tickets.pop(p.ticket, None)
    for code, at in list(_expired_codes.items()):
        if t - at > 3600:
            del _expired_codes[code]
    for tid, p in list(_tickets.items()):
        if p.match is None and p not in _queues.get(p.level, ()) and t - p.last_seen > STALE_UNSEEN_S:
            _tickets.pop(tid, None)
    for m in list(_matches.values()):
        if m.phase == "over" and t - m.ended_at > KEEP_OVER_S:
            m.drop()
        elif m.phase == "lobby" and m.kind == "final" and t - (m.paired_at or m.created) > FINAL_LOBBY_S:
            m.cancel("lobby_timeout", "Hai người chơi chưa sẵn sàng, trận đấu bị hủy.",
                     "The two players were not ready in time, so the match was cancelled.")
        elif m.phase == "lobby" and m.kind != "final" and t - m.created > PRIVATE_TTL_S + LOBBY_TIMEOUT_S:
            m.drop()


def _alive(p: Player, t: float) -> bool:
    if t - p.created > QUEUE_TIMEOUT_S:
        return False
    return p.conn is not None or t - p.last_seen < QUEUE_FRESH_S


# --------------------------------------------------------------------------- HTTP: matchmaking


def _new_player(level: str, nickname: str, device_id: str, client: Optional[str], kind: str) -> Player:
    nickname, device_hash = player_identity.generated_player(nickname, device_id)
    ranked.take_pvp_slot(client_limits.identity(client, device_id))
    p = Player(level, nickname, device_hash, kind)
    p.rating = ranked.pvp_rating(device_hash)
    return p


def _check_room() -> None:
    if len(_tickets) >= MAX_TICKETS or live_matches() >= MAX_LIVE_MATCHES:
        raise PvpError(tr("Máy chủ đang có quá nhiều trận đối kháng. Hãy thử lại sau ít phút.",
                      "The server has too many duels running. Please try again in a few minutes."), 503)


def _pair(level: str, kind: str, first: Player, second: Optional[Player]) -> Match:
    m = Match(level, kind)
    _matches[m.id] = m
    m.seat(first, 0)
    if second is not None:
        m.seat(second, 1)
        m.paired_at = now()
    return m


def _queue_distance(player: Player, other: Player) -> int:
    rating = ranked.PVP_START_RATING if player.rating is None else player.rating
    other_rating = ranked.PVP_START_RATING if other.rating is None else other.rating
    distance = abs(rating - other_rating)
    if player.queue_input and player.queue_input == other.queue_input:
        distance -= QUEUE_INPUT_BONUS
    if player.queue_grammar is not None and other.queue_grammar is not None:
        gap = abs(player.queue_grammar - other.queue_grammar)
        distance -= max(0, QUEUE_GRAMMAR_BONUS - 10 * gap)
    return distance


def queue_join(level: str, nickname: str, device_id: str, client: Optional[str], *,
               input_kind: Any = None, grammar_skill: Any = None) -> dict:
    p = _new_player(level, nickname, device_id, client, "queue")
    p.queue_input = input_kind if isinstance(input_kind, str) and input_kind in ("touch", "pointer") else None
    p.queue_grammar = grammar_skill if type(grammar_skill) is int and 0 <= grammar_skill <= 10 else None
    with _lock:
        _sweep(now())
        _check_room()
        _tickets[p.ticket] = p
        q = _queues[level]
        eligible = (other for other in q if other.device_hash != p.device_hash)
        other = min(eligible, key=lambda candidate: _queue_distance(p, candidate), default=None)
        if other is None:
            q.append(p)
        else:
            q.remove(other)
            for player in (p, other):
                player.queue_input = player.queue_grammar = None
            m = _pair(level, "queue", other, p)
            m.push_lobby()
            _wake(other)
    return {"ticket": p.ticket}


def queue_leave(ticket: str) -> None:
    with _lock:
        p = _tickets.get(ticket)
        if p is None or p.kind != "queue":
            raise PvpError(tr("Không tìm thấy vé này.",
                      "This ticket was not found."), 404)
        if p.match is None:
            _queues[p.level] = [x for x in _queues[p.level] if x is not p]
            _tickets.pop(ticket, None)
            return
        m = p.match
        if m.phase != "lobby":
            raise PvpError(tr("Trận đấu đã bắt đầu.",
                      "The match has already started."), 409)
        o = p.opponent
        if o is not None:                                       # the other player is told and may queue again
            o.send({"t": "error", "code": "opponent_left",
                    "message": tr("Đối thủ đã rời hàng chờ.", "Your opponent left the queue.", o.lang)})
            if o.conn is not None:
                o.conn.close(4000)
        if p.conn is not None:
            p.conn.close(4000)
        m.phase = PVP_MATCH_MACHINE.require_transition(m.phase, "over")
        m.reason = "opponent_left"
        m.ended_at = now() - KEEP_OVER_S
        m.drop()


def private_create(level: str, nickname: str, device_id: str, client: Optional[str]) -> dict:
    p = _new_player(level, nickname, device_id, client, "private")
    with _lock:
        _sweep(now())
        _check_room()
        for _ in range(50):
            code = play_links.new_code()
            if code not in _private:
                break
        else:  # pragma: no cover
            raise PvpError(tr("Không tạo được mã phòng, hãy thử lại.",
                      "Could not create a room code, please try again."), 503)
        _tickets[p.ticket] = p
        m = _pair(level, "private", p, None)
        m.code = code
        _private[code] = m
    return {"code": code, "ticket": p.ticket}


def private_join(code: str, nickname: str, device_id: str, client: Optional[str]) -> dict:
    code = play_links.invite_code(code)
    if code is None:
        raise PvpError(tr("Không tìm thấy phòng này.",
                      "This room was not found."), 404)
    nickname, device_hash = player_identity.generated_player(nickname, device_id)
    ranked.take_pvp_slot(client_limits.identity(client, device_id))
    with _lock:
        m = _private.get(code)
        if m is None:
            if code in _expired_codes:
                raise PvpError(tr("Phòng này đã hết hạn (10 phút).",
                      "This room has expired (10 minutes)."), 410)
            raise PvpError(tr("Không tìm thấy phòng này.",
                      "This room was not found."), 404)
        if m.sides[1] is not None:
            raise PvpError(tr("Phòng này đã đủ hai người.",
                      "This room already has two players."), 409)
        if now() - m.created > PRIVATE_TTL_S:
            m.cancel("expired", "Mã phòng đã hết hạn (10 phút).", "The room code has expired (10 minutes).")
            raise PvpError(tr("Phòng này đã hết hạn (10 phút).", "This room has expired (10 minutes)."), 410)
        if len(_tickets) >= MAX_TICKETS:
            raise PvpError(tr("Máy chủ đang có quá nhiều trận đối kháng. Hãy thử lại sau ít phút.",
                      "The server has too many duels running. Please try again in a few minutes."), 503)
        p = Player(m.level, nickname, device_hash, "private")
        p.rating = ranked.pvp_rating(device_hash)
        _tickets[p.ticket] = p
        m.seat(p, 1)
        m.paired_at = now()
        m.push_lobby()
        host = m.sides[0]
        if host is not None:
            _wake(host)
    return {"ticket": p.ticket}


def bot_start(level: str, nickname: str, device_id: str, client: Optional[str], misaki: Optional[int] = None,
              training: bool = False) -> dict:
    """A match against the bot. ``misaki`` (1..4) picks Misaki of that ladder level (403 while it is locked for the
    device); without it the generic "Máy <animal>" bot plays (ladder level from the game level). ``training``: section
    5.4 (needs ``misaki``; nothing ranked or unlocked)."""
    if training and not misaki:
        raise PvpError(tr("Chế độ luyện tập cần chọn một cấp của Misaki.",
                      "Practice mode needs a Misaki level to be chosen."), 422)
    if misaki is not None and not 1 <= misaki <= pvp_bot.MAX_LEVEL:
        raise PvpError(tr("Cấp của Misaki phải từ 1 đến 4.",
                      "Misaki's level must be from 1 to 4."), 422)
    _, device_hash = player_identity.generated_player(nickname, device_id)
    if misaki and misaki > ranked.misaki_unlocked(device_hash):
        raise PvpError(tr("Bạn chưa mở khóa cấp này của Misaki. Hãy thắng cấp trước đó.",
                      "You have not unlocked this Misaki level yet. Win against the level before it."), 403)
    p = _new_player(level, nickname, device_id, client, "bot")
    with _lock:
        _sweep(now())
        _check_room()
        name = pvp_bot.NAME if misaki else f"{tr('Máy', 'Bot')} {random.SystemRandom().choice(nicknames.animals())}"
        bot = Player(level, name, None, "bot", bot=True)
        bot.misaki, bot.training = misaki, bool(training)
        _tickets[p.ticket] = p
        m = _pair(level, "bot", p, bot)
        m.kind = "bot"
        m.training = bool(training)
    return {"ticket": p.ticket}


def final_create(level: str, nicknames_: list[str], misaki: Optional[int] = None,
                 on_end: Optional[Callable[[str, Optional[int], str], None]] = None) -> dict:
    """A classroom tournament final (docs/tournament.md 16.4): two students by their room nicknames, or one student
    against Misaki at ladder level ``misaki`` (the exhibition). The normal PvP rules; not rated, no rematch, no ladder.
    The tournament hands the tickets to the students itself. ``on_end(match_id, winner_side, reason)`` is called once
    when the match ends or is cancelled; ``winner_side`` is None for a draw or a cancellation.
    -> {match_id, tickets: [side 0, side 1 or None], watch}"""
    if len(nicknames_) != (1 if misaki else 2) or (misaki is not None and not 1 <= misaki <= pvp_bot.MAX_LEVEL):
        raise PvpError(tr("Trận chung kết cần đúng hai người chơi.", "A final needs exactly two players."), 422)
    with _lock:
        _sweep(now())
        _check_room()
        sides = [Player(level, n, None, "final") for n in nicknames_]
        if misaki:
            bot = Player(level, pvp_bot.NAME, None, "final", bot=True)
            bot.misaki = misaki
            sides.append(bot)
        m = _pair(level, "final", sides[0], sides[1])
        m.watch_token = secrets.token_hex(16)
        m.on_end = on_end
        _watch[m.watch_token] = m
        for p in sides:
            if not p.bot:
                _tickets[p.ticket] = p
        return {"match_id": m.id, "tickets": [None if p.bot else p.ticket for p in sides], "watch": m.watch_token}


def final_attach_hook(match_id: str, on_end: Callable[[str, Optional[int], str], None]) -> None:
    """Attach the tournament's end hook after it has persisted the match; fires immediately if already over."""
    with _lock:
        m = _matches.get(match_id)
        if m is None:
            on_end(match_id, None, "lost")
            return
        if m.phase == "over":
            on_end(m.id, m.winner, m.reason or "cancelled")
            return
        m.on_end = on_end


def final_cancel(match_id: str) -> bool:
    """The tournament gave up a final that has not started (its result hook is called with reason ``cancelled``).
    Returns True if the match was still waiting and was cancelled; False if it already started or is gone."""
    with _lock:
        m = _matches.get(match_id)
        if m is not None and m.phase == "lobby":
            m.cancel("cancelled", "Giáo viên đã hủy trận này.", "The teacher cancelled this match.")
            return True
        return False


def match_known(match_id: Optional[str]) -> bool:
    """Whether this process still holds the match (lock-free: callers may hold the rooms database lock)."""
    return bool(match_id) and match_id in _matches


async def serve_watch(ws: Any, token: str) -> None:
    """``GET /api/pvp/watch?token=...``: a read-only spectator (the classroom projector). It receives ``watch``
    messages with both boards and never sends anything that counts."""
    await ws.accept()
    loop = asyncio.get_running_loop()
    conn = Conn(ws, loop)
    with _lock:
        m = _watch.get(token) if isinstance(token, str) else None
        if m is not None and len(m.watchers) >= MAX_WATCHERS:
            m = None
        if m is not None:
            m.watchers.add(conn)
            conn.send(m.watch_msg())
    if m is None:
        await ws.send_text(json.dumps({"t": "error", "code": "bad_token",
                                       "message": tr("Trận này không còn để xem.", "This match can no longer be watched.")}))
        await ws.close(4404)
        return
    ensure_runner(loop)
    pump = asyncio.create_task(conn.pump())
    cut = False
    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            raw = msg.get("text")
            if raw is None:
                raw = msg.get("bytes")
            if raw is not None and len(raw if isinstance(raw, bytes) else raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
                conn.close(1009)
                cut = True
                break
    except Exception:  # noqa: BLE001 - the spectator is gone
        pass
    finally:
        with _lock:
            m.watchers.discard(conn)
        if cut:
            await asyncio.wait({pump}, timeout=1.0)
        pump.cancel()


def misaki_status(device_id: Any) -> dict:
    """``GET /api/pvp/misaki``: the ladder progress of a device."""
    device_hash = player_identity.device_hash(device_id)
    if device_hash is None:
        raise PvpError(tr("Mã thiết bị không hợp lệ.",
                      "That device id is not valid."), 422)
    return ranked.misaki_progress(device_hash)


# --------------------------------------------------------------------------- HTTP: puzzles of a live match


def _find(match_id: Any, token: Any) -> Optional[tuple[Match, Player]]:
    if not isinstance(match_id, str) or not isinstance(token, str) or not token or len(token) > 64:
        return None
    m = _matches.get(match_id)
    if m is None:
        return None
    for p in m.humans():
        if secrets.compare_digest(p.token, token):
            return m, p
    return None


def serve_puzzle(match_id: Any, token: Any, *, kind: str, bug: Optional[int], topic: Optional[str] = None,
                 template_id: Optional[str] = None) -> Optional[tuple[dict, str, str]]:
    """The puzzle for a valid ``(match_id, match_token)`` pair, picked by the server for the player's current lock
    (``kind`` rescue) or the bug line ``bug`` they tapped (``kind`` debug), and recorded. ``None`` when the pair is
    missing or invalid (the caller then serves a normal random puzzle); ``PvpError`` (409/422) when the pair is valid
    but there is nothing to solve."""
    if not match_id or not token:
        return None
    with _lock:
        found = _find(match_id, token)
        if found is None:
            return None
        m, p = found
        if kind == "debug" and bug is None and p.game is not None:
            # a client that only sends the bug line's template (and topic): the first bug line that matches
            bug = next((b["id"] for b in p.game.bug_lines
                        if _template_of(b["topic"], b["template_id"]) == template_id
                        and (topic is None or b["topic"] == topic)), None)
        row = m.serve(p, kind, bug)
        # asking again for the same open puzzle returns the same alias (``next`` is idempotent)
        alias = next((a for a, pid in p.aliases.items() if pid == row["id"]), None)
        if alias is None:
            alias = ranked.ALIAS_PREFIX + secrets.token_hex(10)
            p.aliases[alias] = row["id"]
        return row, m.level, alias


def resolve_alias(match_id: Any, token: Any, alias: str, *, answered_only: bool = False) -> Optional[str]:
    """The bank id behind a puzzle alias served to this player; None for anything else.
    When ``answered_only`` is True, returns None until that puzzle has been answered."""
    with _lock:
        found = _find(match_id, token)
        if not found:
            return None
        pid = found[1].aliases.get(alias)
        if pid is None:
            return None
        if answered_only:
            sv = found[1].served.get(pid)
            if sv is None or not sv.answered:
                return None
        return pid


def has_answered(match_id: Any, token: Any, puzzle_id: str) -> bool:
    """Whether ``puzzle_id`` was served and already answered by this player in the live match."""
    with _lock:
        found = _find(match_id, token)
        if not found:
            return False
        sv = found[1].served.get(puzzle_id)
        return sv is not None and sv.answered


def record_hint(match_id: Any, token: Any, puzzle_id: str, level: int) -> None:
    """Remember the highest hint level opened for a puzzle served to this player. Never raises."""
    if not match_id or not token:
        return
    try:
        with _lock:
            found = _find(match_id, token)
            sv = found[1].served.get(puzzle_id) if found else None
            if sv is not None and not sv.answered:
                sv.hint = max(sv.hint, level)
    except Exception:  # noqa: BLE001
        log.exception("pvp hint failed")


def record_answer(match_id: Any, token: Any, puzzle_id: str, correct: bool) -> None:
    """Apply the server-checked answer to the player's game (only for the puzzle served for their current lock or
    bug line; the first answer counts). Never raises."""
    if not match_id or not token:
        return
    try:
        with _lock:
            found = _find(match_id, token)
            if found is None:
                return
            m, p = found
            sv = p.served.get(puzzle_id)
            if sv is not None:
                m.answered(p, sv, bool(correct))
    except Exception:  # noqa: BLE001
        log.exception("pvp answer failed")


# --------------------------------------------------------------------------- WebSocket


async def serve_socket(ws: Any, ticket: str, lang: Optional[str] = None) -> None:
    """``GET /api/pvp/ws?ticket=...&lang=en|vi``: one player's live connection (a Starlette ``WebSocket``).

    ``lang`` is this connection's display language: every message sent to this player afterwards (coach lines, errors,
    suggestions, the opponent's Misaki title) is in it. Two players of one match may differ. Missing or unknown: ``vi``."""
    await ws.accept()
    lang_given = lang is not None
    lang = i18n.norm(lang)
    loop = asyncio.get_running_loop()
    conn = Conn(ws, loop)
    with _lock:
        p = _tickets.get(ticket) if isinstance(ticket, str) else None
    if p is None:
        await ws.send_text(json.dumps({"t": "error", "code": "bad_ticket",
                                       "message": tr("Vé không hợp lệ hoặc trận đấu đã kết thúc.",
                                                     "The ticket is not valid or the match is already over.", lang)}))
        await ws.close(4404)
        return
    ensure_runner(loop)
    pump = asyncio.create_task(conn.pump())
    cut = False
    try:
        with _lock:
            if _tickets.get(ticket) is not p:                   # ticket was swept or left queue while pump started
                conn.send({"t": "error", "code": "bad_ticket",
                           "message": tr("Vé không hợp lệ hoặc trận đấu đã kết thúc.",
                                         "The ticket is not valid or the match is already over.", lang)})
                conn.close(4404)
                cut = True
                return
            if lang_given:
                p.lang = lang                                   # no ``lang`` on the URL: keep the ticket's (X-Lang)
            m = p.match
            if m is None:                                       # waiting in the quick-match queue
                old = p.conn
                p.conn, p.connected, p.last_seen = conn, True, now()
                if old is not None and old is not conn:
                    old.send({"t": "error", "code": "replaced",
                              "message": tr("Bạn đã mở ván đấu ở nơi khác.", "You opened this match somewhere else.", p.lang)})
                    old.close(4001)
                conn.send({"t": "lobby", "you": {"nickname": p.nickname, "rating": p.rating}, "level": p.level,
                           "opponent": None, "starts_in": None})
            else:
                m.attach(p, conn)
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            raw = msg.get("text")
            if raw is None:
                raw = msg.get("bytes")
                if raw is not None and len(raw) <= MAX_MESSAGE_BYTES:
                    with _lock:
                        _error(p, "bad_message")
                    continue
            if raw is None or len(raw if isinstance(raw, bytes) else raw.encode("utf-8")) > MAX_MESSAGE_BYTES:
                conn.close(1009)
                cut = True
                break
            handle_message(p, conn, raw)
    except Exception as e:  # noqa: BLE001 - WebSocketDisconnect and friends: the client is gone
        if type(e).__name__ not in ("WebSocketDisconnect", "RuntimeError", "ConnectionClosedError"):
            log.exception("pvp socket failed")
    finally:
        with _lock:
            if p.match is not None:
                p.match.detach(p, conn)
            elif p.conn is conn:
                p.conn, p.connected, p.last_seen = None, False, now()
        if cut:                                                 # let the pump deliver the close frame
            await asyncio.wait({pump}, timeout=1.0)
        pump.cancel()


def shutdown() -> None:
    """The server is stopping: end every live match without a rating change."""
    with _lock:
        for m in list(_matches.values()):
            if m.phase == "playing":
                m.finish(None, "server_restart")
            elif m.phase == "lobby":
                m.cancel("server_restart", "Máy chủ đang khởi động lại.", "The server is restarting.")
