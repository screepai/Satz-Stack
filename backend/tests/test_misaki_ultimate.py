"""Tests for Ultimate Misaki upgrades: copilot failover, surgical checker highlights,
Goethe A1/A2 mock exam mode, Snap & Learn Photo Clinic, Study Diary continuity, and Gemini 3.8 Live WS relay."""
from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
import json

import httpx
import pytest

from app import (
    misaki_agent,
    misaki_learning,
    misaki_live,
    misaki_vision,
    room_copilot,
    rooms,
    tutor,
)


def test_surgical_checker_highlight_pinpoints_error_span_and_respects_unrevealed_guard():
    res = misaki_agent.check_german_sentence("Ich helfe den Mann.", lang="en")
    assert res["checked"] is True and res["ok"] is False
    hl = res.get("highlight")
    assert isinstance(hl, dict)
    assert "den" in hl["text"].lower()
    assert res["sentence"][hl["start"]:hl["end"]] == hl["text"]

    # Unrevealed review must NOT expose highlight span; passing sentences have no error highlight.
    hidden = misaki_agent.check_german_sentence("Ich helfe den Mann.", lang="en", unrevealed_review=True)
    assert "highlight" not in hidden
    ok = misaki_agent.check_german_sentence("Ich helfe dem Mann.", lang="en")
    assert "highlight" not in ok


def test_room_copilot_fails_over_on_aistudio_503(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    monkeypatch.setattr(
        room_copilot,
        "_analyze_room",
        lambda code, key, lang: {
            "room": {"level": "easy"},
            "stats": {"players": 10, "answers": 20, "correct": 12, "accuracy_pct": 60},
            "top_misconceptions": [{"key": "wrong_case", "label": "Wrong case", "count": 6, "players": 5, "topic": "conditions"}],
            "weakest_topic": "conditions",
            "missed_bank_ids": [],
            "topic_accuracy": {"conditions": {"answers": 20, "correct": 12, "pct": 60}},
        },
    )

    urls: list[str] = []

    def fake_post(url, **kwargs):
        urls.append(url)
        if "gemini-3.8-flash" in url:
            return httpx.Response(503, request=httpx.Request("POST", url))
        payload = json.dumps({"summary": "Class accuracy is 60% with Dativ slips.", "teaching_tip": "Review mit + Dativ on the board."})
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": payload}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(tutor, "http_post", fake_post)
    out = room_copilot.briefing("ROOM1", "teacher-secret", "127.0.0.1")
    assert out["source"] == "ai"
    assert "60%" in out["summary"]
    assert len(urls) == 2 and "gemini-3.8-flash" in urls[0] and "gemini-3.5-flash-lite" in urls[1]


def test_goethe_mock_exam_catalog_validation_and_precheck(client, monkeypatch):
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    cat = client.get("/api/misaki/activities", headers={"X-Lang": "en"}).json()
    assert len(cat["exams"]) == 4
    assert {e["id"] for e in cat["exams"]} == {"a1_schreiben", "a2_schreiben", "a1_sprechen", "a2_sprechen"}

    # Offline exam mode pre-checks verified German sentences and returns Check Cards + authored guidance.
    res = client.post(
        "/api/misaki/chat",
        headers={"X-Lang": "en"},
        json={
            "messages": [{"role": "user", "text": "Ich helfe den Mann."}],
            "context": {"activity": {"mode": "exam", "exam_id": "a1_schreiben", "step": 0}},
            "voice": False,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "canned" and body["action"] is None
    assert body["sentence_checks"] and body["sentence_checks"][0]["grammar_key"] == "dativ"

    # Reject invalid exam activity payloads.
    bad = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "Hallo"}], "context": {"activity": {"mode": "exam", "exam_id": "c1_fake"}}},
    )
    assert bad.status_code == 422


def test_snap_and_learn_photo_clinic_validates_grounds_and_builds_cards(client, monkeypatch):
    # Invalid magic bytes rejected before quota.
    bad = client.post("/api/misaki/photo", json={"mime": "image/jpeg", "image": base64.b64encode(b"not-a-jpeg" * 6).decode()})
    assert bad.status_code == 422
    assert tutor.stats()["calls_today"] == 0

    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-photo-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    def fake_post(url, **kwargs):
        payload = json.dumps({
            "extracted_text": "Ich helfe den Mann. Ich trinke Kaffee.",
            "sentences": ["Ich helfe den Mann.", "Ich trinke Kaffee."],
            "vocabulary": ["Tisch", "helfen"],
            "summary": "Your notebook has one dative slip (`dem Mann`) and one great sentence!",
        })
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": payload}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(misaki_vision.httpx, "post", fake_post)
    jpeg = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 64).decode()
    resp = client.post("/api/misaki/photo", headers={"X-Lang": "en"}, json={"mime": "image/jpeg", "image": jpeg, "note": "Check my homework"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["source"] == "ai"
    assert len(data["sentence_checks"]) == 2
    assert data["sentence_checks"][0]["ok"] is False and data["sentence_checks"][0]["grammar_key"] == "dativ"
    assert data["sentence_checks"][1]["ok"] is True
    assert len(data["word_cards"]) == 2
    assert {c["word"] for c in data["word_cards"]} == {"Tisch", "helfen"}
    assert data["action"] and data["action"]["type"] == "make_puzzle"


def test_study_diary_travels_in_chat_context_redacted(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    captured = {}

    def fake_post(url, **kwargs):
        captured["body"] = kwargs["json"]
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"functionCall": {"name": "respond", "args": {"text": "Welcome back!", "mood": "happy"}}}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        headers={"X-Lang": "en"},
        json={
            "messages": [{"role": "user", "text": "Hi Misaki!"}],
            "voice": False,
            "context": {
                "diary": [{"date": "2026-12-06", "mode": "clinic", "grammar": "dativ", "passed": 3, "total": 4, "note": "email me@example.com"}],
            },
        },
    )
    assert r.status_code == 200
    sent_text = captured["body"]["contents"][0]["parts"][0]["text"]
    assert "recent_sessions" in sent_text
    assert "me@example.com" not in sent_text
    assert "[đã ẩn]" in sent_text


def test_gemini_live_ws_relay_streams_audio_and_emits_verified_checks(client, monkeypatch):
    # Unconfigured live WS closes cleanly with not_configured error.
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    with client.websocket_connect("/api/misaki/live/ws?lang=en") as ws:
        err = ws.receive_json()
        assert err["type"] == "error" and err["code"] == "not_configured"

    # Configured live WS relays setup, audio, interruption, and deterministic grammar checks on turnComplete.
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-live-key")
    tutor.reset()
    sent_to_upstream: list[dict] = []

    class _FakeUpstream:
        def __init__(self):
            self._queue: asyncio.Queue = asyncio.Queue()

        async def send(self, raw: str):
            msg = json.loads(raw)
            sent_to_upstream.append(msg)
            if "setup" in msg:
                await self._queue.put(json.dumps({"setupComplete": {}}))
            elif "realtimeInput" in msg:
                await self._queue.put(json.dumps({"serverContent": {"inputTranscription": {"text": "Ich helfe den Mann."}}}))
                await self._queue.put(json.dumps({"serverContent": {"interrupted": True}}))
                await self._queue.put(json.dumps({
                    "serverContent": {
                        "outputTranscription": {"text": "Fast! Mit helfen sagen wir: Ich helfe dem Mann."},
                        "modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": "AAECAw=="}}]},
                        "turnComplete": True,
                    }
                }))

        def __aiter__(self):
            return self

        async def __anext__(self):
            item = await self._queue.get()
            if item is None:
                raise StopAsyncIteration
            return item

    @asynccontextmanager
    async def fake_connect(url, headers):
        assert "BidiGenerateContent" in url
        assert headers.get("x-goog-api-key") == "test-live-key"
        up = _FakeUpstream()
        try:
            yield up
        finally:
            await up._queue.put(None)

    monkeypatch.setattr(misaki_live, "_default_connect", fake_connect)
    with client.websocket_connect("/api/misaki/live/ws?lang=en&scenario=bakery") as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "audio", "data": "AAEC"})
        events = [ws.receive_json() for _ in range(5)]
        ws.send_json({"type": "stop"})

    types = [e["type"] for e in events]
    assert "user_transcript" in types
    assert "interrupted" in types
    assert "audio" in types
    done = next(e for e in events if e["type"] == "turn_done")
    assert done["user_text"] == "Ich helfe den Mann."
    assert done["sentence_checks"][0]["grammar_key"] == "dativ"
    assert done["sentence_checks"][0]["highlight"]["text"].lower() == "den mann"
    assert sent_to_upstream[0]["setup"]["model"] == "models/gemini-3.8-live"
    assert tutor.stats()["calls_today"] == 1


def test_lexicon_catalog_exposes_all_structured_entries_and_audio_tickets(client, monkeypatch):
    r = client.get("/api/lexicon")
    assert r.status_code == 200
    assert "public" in r.headers.get("cache-control", "")
    data = r.json()
    assert data["total"] >= 1200
    assert data["counts"]["noun"] >= 600
    assert data["counts"]["verb"] >= 250
    by_id = {item["id"]: item for item in data["items"]}
    tisch = by_id["noun:tisch"]
    assert tisch["article"] == "der" and tisch["plural"] == "Tische"
    warten = by_id["verb:warten"]
    assert "er/sie/es" in warten["present"] and any("auf + AKK" in f for f in warten["frames"])

    # On-demand German audio ticket (503 when voice unconfigured, 200 with signed ticket when configured, 404 unknown).
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    assert client.get("/api/lexicon/audio/noun:tisch").status_code == 503
    assert client.get("/api/lexicon/audio/noun:notarealword").status_code == 404

    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-dict-voice")
    audio = client.get("/api/lexicon/audio/noun:tisch")
    assert audio.status_code == 200
    voice = audio.json()["voice"]
    assert voice["lang"] == "de" and "der Tisch" in voice["transcript"]


def test_vocab_leeches_flow_into_misaki_agent_context(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    captured = {}

    def fake_post(url, **kwargs):
        captured["body"] = kwargs["json"]
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"functionCall": {"name": "respond", "args": {"text": "Let's practice der Tisch!", "mood": "happy"}}}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        headers={"X-Lang": "en"},
        json={
            "messages": [{"role": "user", "text": "Practice my tough words"}],
            "voice": False,
            "context": {"leeches": ["der Tisch", "warten"]},
        },
    )
    assert r.status_code == 200
    sent = captured["body"]["contents"][0]["parts"][0]["text"]
    assert "vocab_leeches" in sent and "der Tisch" in sent and "warten" in sent


def test_live_ws_quota_identity_keeps_ip_bucket_across_device_ids(client, monkeypatch):
    from app import client_limits

    seen: list = []

    async def fake_session(ws, *, client, lang, scenario):
        seen.append(client)
        await ws.accept()
        await ws.close()

    monkeypatch.setattr(misaki_live, "run_live_session", fake_session)
    for dev in ("devA", "devB"):
        with client.websocket_connect(f"/api/misaki/live/ws?device_id={dev}"):
            pass
    assert all(isinstance(who, tuple) for who in seen)
    a, b = (client_limits.keys(who) for who in seen)
    assert a[0] != b[0]  # separate device buckets
    assert a[1] == b[1]  # but one shared IP bucket, so rotating device_id cannot escape the IP cap


def test_live_session_ends_when_upstream_closes(client, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-live-key")
    monkeypatch.setattr(misaki_live, "MAX_SESSION_SECONDS", 3.0)
    tutor.reset()

    class _ClosingUpstream:
        def __init__(self):
            self._items = []

        async def send(self, raw):
            if "setup" in json.loads(raw):
                self._items.append(json.dumps({"setupComplete": {}}))

        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(0)
            if self._items:
                return self._items.pop(0)
            raise StopAsyncIteration  # Gemini closed the stream normally

    @asynccontextmanager
    async def fake_connect(url, headers):
        yield _ClosingUpstream()

    monkeypatch.setattr(misaki_live, "_default_connect", fake_connect)
    with client.websocket_connect("/api/misaki/live/ws?lang=en") as ws:
        assert ws.receive_json()["type"] == "ready"
        # The session must end now, not after MAX_SESSION_SECONDS (which would send a timeout event first).
        with pytest.raises(WebSocketDisconnect):
            msg = ws.receive_json()
            assert msg.get("type") != "timeout", msg
            ws.receive_json()


def test_catalog_hides_live_and_photo_when_daily_limit_is_zero(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(tutor, "daily_limit", lambda: 0)
    cat = client.get("/api/misaki/activities").json()
    assert cat["live_available"] is False
    assert cat["photo_available"] is False


def test_exam_cues_are_german_examiner_lines_not_vietnamese(client):
    import re

    vietnamese = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
    cat = client.get("/api/misaki/activities", headers={"X-Lang": "en"}).json()
    for exam in cat["exams"]:
        for step in exam["steps"]:
            assert not vietnamese.search(step["cue"]), (exam["id"], step["cue"])


def test_agent_repair_turn_pairs_tool_responses_with_their_own_calls(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()
    bodies: list[dict] = []

    def fake_post(url, **kwargs):
        bodies.append(kwargs["json"])
        if len(bodies) == 1:
            parts = [
                {"functionCall": {"name": 123, "args": {}}},  # malformed sibling: filtered, gets no response
                {"functionCall": {"name": "lookup_word", "args": {"word": "Tisch"}}},
                {"functionCall": {"name": "respond", "args": {"mood": "happy"}}},  # missing text -> validation repair
            ]
        else:
            parts = [{"functionCall": {"name": "respond", "args": {"text": "Der Tisch!", "mood": "happy"}}}]
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": parts}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    from app import misaki

    reply = misaki.chat([{"role": "user", "text": "What is Tisch?"}], None, "127.0.0.1")
    assert reply["source"] == "ai"
    assert len(bodies) == 2
    repair = bodies[1]["contents"][-1]["parts"]
    names = [p["functionResponse"]["name"] for p in repair]
    assert names == ["lookup_word", "respond"]
    assert repair[0]["functionResponse"]["response"].get("note") != "skipped"


def test_live_ws_refuses_other_sites_origin(client, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    opened: list = []

    async def fake_session(ws, *, client, lang, scenario):
        opened.append(client)
        await ws.accept()
        await ws.close()

    monkeypatch.setattr(misaki_live, "run_live_session", fake_session)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/misaki/live/ws", headers={"origin": "https://evil.example"}):
            pass
    assert opened == []
    for ok_origin in ("http://testserver", "http://localhost:5173", None):
        headers = {"origin": ok_origin} if ok_origin else {}
        with client.websocket_connect("/api/misaki/live/ws", headers=headers):
            pass
    assert len(opened) == 3
    assert misaki_live.origin_allowed("https://satz.example", {"satz.example"})
    assert not misaki_live.origin_allowed("https://satz.example.evil.io", {"satz.example"})


def test_live_sessions_use_their_own_slot_pool(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    tutor.reset()
    held = []
    try:
        while True:  # take every Live slot
            cm = tutor._call_slot(None, live=True)
            if cm.__enter__() == "canned:busy":
                cm.__exit__(None, None, None)
                break
            held.append(cm)
        assert held, "at least one Live slot exists"
        with tutor._call_slot(None, media=True) as over:
            assert over == ""  # speech / transcription / photo still get a media slot
    finally:
        for cm in held:
            cm.__exit__(None, None, None)


def test_live_crisis_words_stop_session_before_turn_completes(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-live-key")
    monkeypatch.setattr(misaki_live, "MAX_SESSION_SECONDS", 3.0)  # a regression fails fast instead of hanging
    tutor.reset()

    class _Upstream:
        def __init__(self):
            self._queue: asyncio.Queue = asyncio.Queue()

        async def send(self, raw: str):
            msg = json.loads(raw)
            if "setup" in msg:
                await self._queue.put(json.dumps({"setupComplete": {}}))
            elif "realtimeInput" in msg:
                # The crisis phrase arrives in transcription chunks; the turn never completes in this test.
                await self._queue.put(json.dumps({"serverContent": {"inputTranscription": {"text": "I want to "}}}))
                await self._queue.put(json.dumps({"serverContent": {"inputTranscription": {"text": "kill myself"}}}))
                await self._queue.put(json.dumps({"serverContent": {"modelTurn": {"parts": [{"inlineData": {"data": "AAAA"}}]}}}))

        def __aiter__(self):
            return self

        async def __anext__(self):
            item = await self._queue.get()
            if item is None:
                raise StopAsyncIteration
            return item

    @asynccontextmanager
    async def fake_connect(url, headers):
        up = _Upstream()
        try:
            yield up
        finally:
            await up._queue.put(None)

    monkeypatch.setattr(misaki_live, "_default_connect", fake_connect)
    with client.websocket_connect("/api/misaki/live/ws?lang=en") as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "audio", "data": "AAEC"})
        events = []
        while True:
            msg = ws.receive_json()
            events.append(msg["type"])
            if msg["type"] == "safety":
                break
    assert events[-1] == "safety"
    assert "turn_done" not in events
    assert "audio" not in events  # Misaki's spoken reply to it is never relayed


def test_live_session_phases_are_explicit():
    s = misaki_live.LiveSession()
    assert s.phase == "connecting" and s.open
    assert s.go_live() and s.phase == "live" and not s.go_live()
    s.close("timeout")
    s.close("client_stop")  # the first reason wins
    assert s.phase == "closing" and s.reason == "timeout" and not s.open and s.reached_live


def test_activity_steps_are_bounded_by_the_script_not_a_constant():
    from pydantic import ValidationError
    from app import misaki_learning as ml
    for scripts in ml.SCRIPTS.values():
        for script_id, script in scripts.items():
            mode = "roleplay" if scripts is ml.ROLEPLAYS else "exam"
            key = "scenario" if mode == "roleplay" else "exam_id"
            last = len(script["steps"]) - 1
            assert ml.ActivitySpec(mode=mode, **{key: script_id}, step=last).step == last
            with pytest.raises(ValidationError):
                ml.ActivitySpec(mode=mode, **{key: script_id}, step=last + 1)
    card = next(iter(ml.grammar_cards.CARDS))
    with pytest.raises(ValidationError):
        ml.ActivitySpec(mode="lesson", grammar=card, step=len(ml.LESSON_STEPS))
    cat = ml.catalog()
    assert cat["lesson_steps"] == list(ml.LESSON_STEPS)
    assert cat["limits"]["custom_scenario"] == ml.ActivitySpec.model_fields["custom_scenario"].metadata[0].max_length


def test_misaki_limits_have_one_source():
    """Request models and the generated browser module both read app/misaki_limits.py.

    If the file check fails, run: backend/.venv/Scripts/python.exe backend/scripts/gen_misaki_vocab.py"""
    from pathlib import Path
    from app import main, misaki_limits
    L = misaki_limits.LIMITS
    on_disk = (Path(__file__).resolve().parents[2] / misaki_limits.JS_LIMITS_PATH).read_text(encoding="utf-8")
    assert on_disk.replace("\r\n", "\n") == misaki_limits.js_module()

    def max_len(model, field):
        return next(m.max_length for m in model.model_fields[field].metadata if getattr(m, "max_length", None) is not None)

    assert max_len(main.MisakiChatRequest, "messages") == L["messages"]
    assert max_len(main.MisakiContext, "leeches") == L["leeches"]
    assert max_len(main.MisakiContext, "diary") == L["diary_entries"]
    assert max_len(main.MisakiContext, "memory") == L["memory_items"]
    assert max_len(main.MisakiPhotoRequest, "note") == L["photo_note_chars"]
    with pytest.raises(Exception):
        main.MisakiMessage(role="user", text="x" * (L["message_chars"] + 1))
    assert main.MisakiMessage(role="user", text="x" * L["message_chars"])


def test_live_slot_is_taken_even_inside_an_active_text_slot(monkeypatch):
    """A Live session never borrows a parent text slot: it always holds a Live slot and its own quota unit."""
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    tutor.reset()
    with tutor._call_slot(None) as outer:
        assert outer == ""
        held = []
        try:
            for _ in range(64):  # nested inside the text slot, Live must still run out of Live slots
                cm = tutor._call_slot(None, live=True)
                if cm.__enter__() == "canned:busy":
                    cm.__exit__(None, None, None)
                    break
                held.append(cm)
            else:
                pytest.fail("Live never ran out of slots: it borrowed the parent text slot")
            assert held, "a Live slot was acquired"
            assert len(held) == tutor._live_slots._initial_value
        finally:
            for cm in held:
                cm.__exit__(None, None, None)


def test_agent_answers_every_tool_call_even_past_the_per_step_cap(monkeypatch):
    """Gemini rejects a turn whose functionCalls are not each answered; calls past the cap get a 'skipped' note."""
    from app import misaki, misaki_agent
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()
    bodies: list[dict] = []
    words = ["Tisch", "Stuhl", "Lampe", "Buch", "Haus", "Auto"]

    def fake_post(url, **kwargs):
        bodies.append(kwargs["json"])
        if len(bodies) == 1:
            parts = [{"functionCall": {"name": "lookup_word", "args": {"word": w}}} for w in words]
        else:
            parts = [{"functionCall": {"name": "respond", "args": {"text": "Der Tisch!", "mood": "happy"}}}]
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": parts}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    reply = misaki.chat([{"role": "user", "text": "Viele Wörter bitte"}], None, "127.0.0.1")
    assert reply["source"] == "ai"
    answered = bodies[1]["contents"][-1]["parts"]
    asked = bodies[1]["contents"][-2]["parts"]
    assert len(answered) == len(asked) == len(words)
    notes = [p["functionResponse"]["response"].get("note") for p in answered]
    assert notes[misaki_agent.MAX_TOOLS_PER_STEP:] == ["skipped"] * (len(words) - misaki_agent.MAX_TOOLS_PER_STEP)
    assert "skipped" not in notes[:misaki_agent.MAX_TOOLS_PER_STEP]


def test_lexicon_ids_follow_the_browser_vault_key_rule():
    """misaki-vault.js folds keys as lower case + ß→ss; every server id must be reachable that way."""
    from app import lexicon_api
    _, by_id = lexicon_api._build_catalog()
    for eid, entry in by_id.items():
        assert eid == f"{entry['kind']}:{entry['word'].lower().replace('ß', 'ss')}", eid
    assert "noun:strasse" in by_id


def test_speaking_is_not_offered_when_the_daily_limit_is_zero(monkeypatch):
    from app import misaki_learning
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "0")
    cat = misaki_learning.catalog()
    assert not cat["speaking_available"] and not cat["photo_available"] and not cat["live_available"]


def test_stories_catalog_detail_check_and_audio(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    cat_vi = client.get("/api/stories").json()
    cat_en = client.get("/api/stories", headers={"X-Lang": "en"}).json()
    assert cat_vi["total"] == 10
    assert cat_en["items"][0]["title"] != cat_vi["items"][0]["title"]

    story = client.get("/api/stories/a1_baeckerei", headers={"X-Lang": "en"}).json()
    assert story["level"] == "A1"
    assert len(story["lines"]) >= 6
    assert len(story["vocab_cards"]) == 5
    # Quiz questions never leak answers before submission
    for q in story["questions"]:
        assert "answer" not in q
        assert "explanation" not in q

    # Deterministic check scores accurately and returns evidence_line + explanation
    checked = client.post("/api/stories/a1_baeckerei/check", json={"answers": {"q1": "b", "q2": "b", "q3": "a"}}).json()
    assert checked["score"] == 2
    assert checked["total"] == 3
    assert checked["passed"] is True
    assert checked["results"][2]["ok"] is False
    assert checked["results"][2]["correct"] == "b"
    assert isinstance(checked["results"][2]["evidence_line"], int)

    # Signed German audio ticket for a story line
    aud = client.get("/api/stories/a1_baeckerei/audio/0").json()
    assert aud["voice"]["lang"] == "de"
    assert aud["voice"]["ticket"]

    # Unknown story or out-of-range line -> 404
    assert client.get("/api/stories/does_not_exist").status_code == 404
    assert client.get("/api/stories/a1_baeckerei/audio/99").status_code == 404


def test_misaki_validates_stories_action():
    from app import misaki
    assert misaki.validate_action({"type": "stories"}) == {"type": "stories"}
    assert misaki.validate_action({"type": "stories", "story_id": "a2_umzug"}) == {
        "type": "stories",
        "story_id": "a2_umzug",
    }
    assert misaki.validate_action({"type": "stories", "story_id": "unknown_story"}) is None


def test_stories_order_vocab_and_daily_scene_ids_match_backend_truth():
    """Keep frontend STORY_ORDER and SCENE_IDS locked 1:1 with backend YAML truth and ensure every story vocab resolves."""
    import re
    from pathlib import Path
    from app import rows, stories

    root = Path(__file__).resolve().parents[2]
    cat = stories.catalog("vi")["items"]
    stories_js = (root / "frontend/js/stories-store.js").read_text(encoding="utf-8")
    js_stories = re.findall(r"\{\s*id:\s*'([^']+)',\s*level:\s*'([^']+)',\s*titleDe:\s*'([^']+)'\s*\}", stories_js)
    py_stories = [(s["id"], s["level"], s["title_de"]) for s in cat]
    assert js_stories == py_stories

    # Every story's declared vocab list must resolve 100% against lexicon_api
    _, by_id = stories._load_stories()
    for sid, raw in by_id.items():
        resolved = stories.get_story(sid, "vi")["vocab_cards"]
        assert len(resolved) == len(raw["vocab"]), f"{sid}: unresolved vocab entries"

    # Daily path SCENE_IDS count must match backend rows.list_levels()
    daily_js = (root / "frontend/js/daily-path.js").read_text(encoding="utf-8")
    m = re.search(r"length:\s*(\d+)\s*\},\s*\(_,\s*i\)\s*=>\s*`d\$\{i \+ 1\}`", daily_js)
    assert m, "SCENE_IDS generator not found in daily-path.js"
    js_scenes = [f"d{i + 1}" for i in range(int(m.group(1)))]
    py_scenes = [lv["id"] for lv in rows.list_levels()]
    assert js_scenes == py_scenes


def test_dockerfile_runtime_ships_all_content_files():
    """Every top-level file in backend/content/ must be copied into the Docker runtime stage."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    runtime_stage = dockerfile.split("FROM base AS runtime", 1)[1]
    content_files = sorted(p.name for p in (root / "backend/content").iterdir() if p.is_file())
    missing = [name for name in content_files if f"backend/content/{name}" not in runtime_stage]
    assert not missing, f"Dockerfile runtime stage is missing backend/content files: {missing}"
