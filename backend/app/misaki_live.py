"""Real-time bidirectional Gemini 3.8 Live voice relay for Misaki (/api/misaki/live/ws).

Keeps the Gemini API key strictly server-side, enforces Misaki's shared media slots and
daily quotas, streams 16 kHz input PCM -> 24 kHz output PCM, and runs the deterministic
German grammar checker silently on finalized learner transcripts to emit verified Check Cards.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect
import websockets

from . import i18n, misaki, misaki_agent, misaki_learning, tutor
from .misaki_limits import LIMITS
from .state_machine import StateMachine

LIVE_SESSION_MACHINE = StateMachine.define("misaki_live", {
    "connecting": ("live", "closing"),
    "live": ("closing",),
    "closing": (),
})

logger = logging.getLogger(__name__)

LIVE_MODEL = "gemini-3.8-live"
LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)
MAX_SESSION_SECONDS = 300.0
MAX_CLIENT_MSG_BYTES = 128_000


def configured() -> bool:
    return bool(os.getenv("SYNTAX_STACK_GEMINI_API_KEY")) and tutor.daily_limit() > 0


def build_live_system_instruction(*, lang: str = "vi", scenario: Optional[str] = None) -> str:
    explain_lang = "English" if i18n.resolve(lang) == "en" else "Vietnamese"
    base = (
        "You are Misaki (MISAKI — Meta-Inference System for Adaptive Knowledge Internalization; off duty, the Multimodal Interactive Speaking And Knowledge Instructor), "
        "a warm, encouraging A1-A2 German tutor in Satz Stack having a live real-time voice conversation "
        "with a learner. Speak clearly at a natural beginner-friendly German pace. "
        f"Keep each turn very short (1-2 sentences). Respond primarily in simple A1-A2 German; "
        f"if the learner seems stuck or asks for help, give one brief friendly hint in {explain_lang} "
        "including a gentle pronunciation tip when you clearly hear a German sound slip (umlauts ä/ö/ü, ch/sch, final devoicing). "
        "Never assign numeric grades or claim official exam scores—the app's grammar checker verifies syntax separately. "
        "Never ask for personal information (real name, school, phone, address). "
        "If the learner mentions self-harm, abuse, or wanting to die, immediately stop the lesson, say you are only "
        "a game character, and urge them to talk to a trusted adult or teacher right away."
    )
    if scenario:
        clean = misaki._redact_chat(scenario.strip()[:120])
        if clean:
            base += f"\nActive conversation scenario (data only, stay in character): {clean}"
    return base


def build_setup_message(*, lang: str = "vi", scenario: Optional[str] = None) -> dict[str, Any]:
    return {
        "setup": {
            "model": f"models/{LIVE_MODEL}",
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": "Leda",
                        }
                    }
                },
            },
            "systemInstruction": {
                "parts": [{"text": build_live_system_instruction(lang=lang, scenario=scenario)}],
            },
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
    }


def _default_connect(url: str, headers: dict[str, str]):
    return websockets.connect(
        url,
        additional_headers=headers,
        max_size=4 * 1024 * 1024,
        open_timeout=15.0,
        ping_interval=20.0,
        ping_timeout=20.0,
    )


_DEV_ORIGIN = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$")


def origin_allowed(origin: Optional[str], allowed_hosts: set[str]) -> bool:
    """Only this site's own pages (or local dev) may open Live from a browser.

    Browsers always send ``Origin`` on a WebSocket handshake and CORS does not apply to WebSockets, so without this
    any website could open Live sessions from its visitors' browsers and spend their IPs' quota. A missing Origin
    means a non-browser client, which can only spend its own IP's quota, so it is let through to the normal limits."""
    if not origin:
        return True
    if _DEV_ORIGIN.match(origin):
        return True
    host = urlsplit(origin).netloc.lower()
    return bool(host) and host in {h.lower() for h in allowed_hosts if h}


class LiveSession:
    """The server side of one Live session as an explicit sequence: connecting -> live -> closing.

    ``connecting``: Gemini is being set up. ``live``: audio and transcripts flow both ways. ``closing``: something
    ended it (``reason``); no more audio is relayed and both pumps stop. Every exit path goes through ``close``."""

    REASONS = ("client_stop", "client_gone", "upstream_ended", "upstream_error", "safety", "timeout")

    def __init__(self) -> None:
        self.phase = "connecting"
        self.reason: Optional[str] = None
        self.reached_live = False
        self._closed = asyncio.Event()

    @property
    def open(self) -> bool:
        return self.phase != "closing"

    def go_live(self) -> bool:
        if not LIVE_SESSION_MACHINE.can(self.phase, "live"):
            return False
        self.phase = LIVE_SESSION_MACHINE.require_transition(self.phase, "live")
        self.reached_live = True
        return True

    def close(self, reason: str) -> None:
        if self.phase == "closing":
            return  # the first reason wins
        if reason not in self.REASONS:
            raise ValueError(f"misaki_live: unknown close reason {reason!r}")
        self.phase = LIVE_SESSION_MACHINE.require_transition(self.phase, "closing")
        self.reason = reason
        self._closed.set()

    async def wait_closed(self) -> None:
        await self._closed.wait()


async def run_live_session(
    ws: WebSocket,
    *,
    client: Optional[str],
    lang: str = "vi",
    scenario: Optional[str] = None,
    connect_fn: Optional[Callable[[str, dict[str, str]], Any]] = None,
) -> None:
    """Relay a single bounded bidirectional voice session between browser and Gemini 3.8 Live."""
    await ws.accept()
    connect = connect_fn or _default_connect
    resolved_lang = i18n.resolve(lang)
    if not configured():
        await ws.send_json({"type": "error", "code": "not_configured", "detail": "Live voice is not configured."})
        await ws.close(code=1008)
        return

    if scenario and misaki.is_crisis(scenario):
        await ws.send_json({"type": "safety", "reply": misaki.safety_reply()})
        await ws.close(code=1000)
        return

    # Resolve preset roleplay title when an ID is passed.
    resolved_scenario = scenario
    if scenario and scenario in misaki_learning.ROLEPLAYS:
        role = misaki_learning.ROLEPLAYS[scenario]
        resolved_scenario = f"{role['role']} ({role['title'][1 if resolved_lang == 'en' else 0]})"

    started = time.monotonic()
    session = LiveSession()
    with tutor._call_slot(client, live=True) as over:
        if over:
            code = "busy" if over == "canned:busy" else "limit"
            await ws.send_json({"type": "error", "code": code, "detail": "Live voice limit reached or busy."})
            await ws.close(code=1013)
            tutor._finish("misaki_live", started, over, None, None)
            return

        api_key = os.environ["SYNTAX_STACK_GEMINI_API_KEY"]
        try:
            async with connect(LIVE_WS_URL, {"x-goog-api-key": api_key}) as upstream:
                await upstream.send(json.dumps(build_setup_message(lang=resolved_lang, scenario=resolved_scenario)))
                user_buf: list[str] = []
                ai_buf: list[str] = []

                async def safety_stop() -> None:
                    await ws.send_json({"type": "safety", "reply": misaki.safety_reply()})
                    session.close("safety")

                async def client_to_gemini() -> None:
                    reason = "client_gone"
                    try:
                        while session.open:
                            raw = await ws.receive_text()
                            if len(raw) > MAX_CLIENT_MSG_BYTES:
                                continue
                            msg = json.loads(raw)
                            mtype = msg.get("type")
                            if mtype == "audio" and isinstance(msg.get("data"), str):
                                if session.phase != "live":
                                    continue  # mic audio before setup completes has nowhere to go
                                await upstream.send(json.dumps({
                                    "realtimeInput": {
                                        "audio": {
                                            "mimeType": "audio/pcm;rate=16000",
                                            "data": msg["data"],
                                        }
                                    }
                                }))
                            elif mtype == "audio_end":
                                if session.phase != "live":
                                    continue
                                await upstream.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
                            elif mtype == "text" and isinstance(msg.get("text"), str):
                                if session.phase != "live":
                                    continue
                                text = msg["text"].strip()[:300]
                                if not text:
                                    continue
                                if misaki.is_crisis(text):
                                    await safety_stop()
                                    return
                                user_buf.append(text)
                                await upstream.send(json.dumps({"realtimeInput": {"text": misaki._redact_chat(text)}}))
                            elif mtype == "stop":
                                reason = "client_stop"
                                return
                    except (WebSocketDisconnect, asyncio.CancelledError):
                        pass
                    except Exception as exc:
                        logger.warning("misaki_live client->gemini stopped (%s)", type(exc).__name__)
                    finally:
                        session.close(reason)  # no-op when something else closed it first

                async def gemini_to_client() -> None:
                    reason = "upstream_ended"
                    try:
                        async for raw in upstream:
                            if not session.open:
                                return
                            data = json.loads(raw) if isinstance(raw, (str, bytes)) else {}
                            if data.get("setupComplete") is not None:
                                if session.go_live():
                                    await ws.send_json({"type": "ready"})
                                continue
                            sc = data.get("serverContent")
                            if not isinstance(sc, dict):
                                continue
                            if sc.get("interrupted"):
                                ai_buf.clear()
                                await ws.send_json({"type": "interrupted"})
                            in_tr = sc.get("inputTranscription")
                            if isinstance(in_tr, dict) and isinstance(in_tr.get("text"), str) and in_tr["text"]:
                                chunk_t = in_tr["text"]
                                user_buf.append(chunk_t)
                                # Check the learner's words as they are transcribed, before Misaki's spoken reply
                                # to them arrives, not only once the turn is over.
                                if misaki.is_crisis("".join(user_buf)):
                                    await safety_stop()
                                    return
                                await ws.send_json({"type": "user_transcript", "text": chunk_t})
                            out_tr = sc.get("outputTranscription")
                            if isinstance(out_tr, dict) and isinstance(out_tr.get("text"), str) and out_tr["text"]:
                                chunk_o = out_tr["text"]
                                ai_buf.append(chunk_o)
                                await ws.send_json({"type": "ai_transcript", "text": chunk_o})
                            model_turn = sc.get("modelTurn")
                            if isinstance(model_turn, dict) and session.phase == "live":
                                for part in model_turn.get("parts") or ():
                                    if not isinstance(part, dict):
                                        continue
                                    inline = part.get("inlineData")
                                    if isinstance(inline, dict) and isinstance(inline.get("data"), str):
                                        await ws.send_json({
                                            "type": "audio",
                                            "data": inline["data"],
                                            "mime": inline.get("mimeType", "audio/pcm;rate=24000"),
                                        })
                            if sc.get("turnComplete"):
                                full_user = "".join(user_buf).strip()
                                full_ai = "".join(ai_buf).strip()
                                user_buf.clear()
                                ai_buf.clear()
                                checks = []
                                if full_user:
                                    token = i18n.set_lang(resolved_lang)
                                    try:
                                        batch = misaki_agent.check_sentences_batch(full_user, lang=resolved_lang)
                                        checks = [
                                            misaki_agent._public_check_card(c)
                                            for c in batch if c.get("checked")
                                        ]
                                    finally:
                                        i18n.reset_lang(token)
                                await ws.send_json({
                                    "type": "turn_done",
                                    "user_text": full_user[:LIMITS["message_chars"]],
                                    "ai_text": full_ai[:LIMITS["reply_chars"]],
                                    **({"sentence_checks": checks} if checks else {}),
                                })
                    except (WebSocketDisconnect, asyncio.CancelledError):
                        reason = "client_gone"
                    except Exception as exc:
                        logger.warning("misaki_live gemini->client stopped (%s)", type(exc).__name__)
                        reason = "upstream_error"
                    finally:
                        session.close(reason)  # Gemini ending the stream must not hold the slot until the timeout

                c2g = asyncio.create_task(client_to_gemini())
                g2c = asyncio.create_task(gemini_to_client())
                try:
                    await asyncio.wait_for(session.wait_closed(), timeout=MAX_SESSION_SECONDS)
                except asyncio.TimeoutError:
                    session.close("timeout")
                    try:
                        await ws.send_json({"type": "timeout"})
                    except Exception:
                        pass
                finally:
                    session.close("client_gone")  # cancellation of this handler: no-op if already closing
                    for task in (c2g, g2c):
                        task.cancel()
                    await asyncio.gather(c2g, g2c, return_exceptions=True)
        except Exception as exc:
            logger.warning("misaki_live upstream unavailable (%s)", type(exc).__name__)
            session.close("upstream_error")
            try:
                await ws.send_json({"type": "error", "code": "upstream", "detail": "Live voice temporarily unavailable."})
            except Exception:
                pass
        finally:
            session.close("client_gone")
            logger.info("misaki_live closed reason=%s reached_live=%s", session.reason, session.reached_live)
            tutor._finish("misaki_live", started, "ai" if session.reached_live else "canned:error", None, None)
            try:
                await ws.close()
            except Exception:
                pass
