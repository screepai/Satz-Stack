"""Regression tests covering Misaki backend fixes: slot re-entrancy, cache hygiene,
grammar_key attribution, German crisis safety, parallel tool calls, SSE streaming,
rate-limited outcomes, umlaut RAG + compare_vi, pronunciation tips, and L3/L4 gates."""
from __future__ import annotations

import json
import httpx
import pytest

from app import (
    misaki,
    misaki_agent,
    misaki_embeddings,
    misaki_playbook,
    misaki_rag,
    misaki_reinforcement,
    misaki_speech,
    reinforce_evolve,
    reinforce_flywheel,
    reinforce_store,
    tutor,
)
from scripts import eval_misaki, index_misaki_library


def _gemini_fc(url: str, calls: list[dict]) -> httpx.Response:
    parts = [{"functionCall": c} for c in calls]
    return httpx.Response(
        200,
        json={"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": parts}}]},
        request=httpx.Request("POST", url),
    )


def test_nested_embedding_in_search_teaching_notes_does_not_double_charge_or_deadlock(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()
    misaki_embeddings.reset()

    idx_path = tmp_path / "emb.sqlite"
    monkeypatch.setattr(misaki_embeddings, "index_path", lambda: idx_path)
    vec = [1.0] + [0.0] * (misaki_embeddings.DIMENSIONS - 1)
    docs = [{"kind": "lesson", "source": "dativ", "title": "Dative", "text": "Mit takes Dativ.", "page": None}]
    monkeypatch.setattr(misaki_rag, "documents", lambda lang: docs)

    def embed_post(url, **kwargs):
        if url.endswith(":batchEmbedContents"):
            return httpx.Response(200, json={"embeddings": [{"values": vec}]}, request=httpx.Request("POST", url))
        return httpx.Response(200, json={"embedding": {"values": vec}}, request=httpx.Request("POST", url))

    index_misaki_library.build(idx_path, request=embed_post)
    monkeypatch.setattr(misaki_embeddings.httpx, "post", embed_post)

    step = {"n": 0}

    def chat_post(url, **kwargs):
        if url.endswith(":embedContent"):
            return embed_post(url, **kwargs)
        step["n"] += 1
        if step["n"] == 1:
            return _gemini_fc(url, [{"name": "search_teaching_notes", "args": {"query": "who gets the gift"}}])
        return _gemini_fc(url, [{"name": "respond", "args": {"text": "Use Dativ after mit.", "mood": "happy"}}])

    monkeypatch.setattr(httpx, "post", chat_post)
    # Saturate 3 of 4 slots so only 1 slot remains — nested embedding must reuse the parent slot without busy-failing!
    held = [tutor._slots.acquire(blocking=False) for _ in range(3)]
    assert all(held)
    try:
        resp = client.post(
            "/api/misaki/chat",
            json={"messages": [{"role": "user", "text": "Who gets the gift?"}], "voice": False},
            headers={"X-Lang": "en"},
        )
    finally:
        for _ in range(3):
            tutor._slots.release()
    assert resp.status_code == 200
    assert resp.json()["source"] == "ai"
    # Only ONE tutor quota unit was charged for the entire agent turn + nested embedding lookup!
    assert tutor.stats()["calls_today"] == 1


def test_parallel_tool_with_respond_attaches_word_card(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    def fake_post(url, **kwargs):
        return _gemini_fc(url, [
            {"name": "lookup_word", "args": {"word": "TISCH"}},
            {"name": "respond", "args": {"text": "`der Tisch` is masculine.", "mood": "happy"}},
        ])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "What gender is TISCH?"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["word_cards"] and body["word_cards"][0]["word"] == "Tisch"


def test_checker_emits_accurate_grammar_key_and_crisis_covers_german():
    assert misaki_agent.check_german_sentence("Ich helfe den Mann.", lang="en")["grammar_key"] == "dativ"
    assert misaki_agent.check_german_sentence("Ich warte auf dem Zug.", lang="en")["grammar_key"] == "verb_praeposition"
    assert misaki_agent.check_german_sentence("Ich sehe der Hund.", lang="en")["grammar_key"] == "akkusativ"
    assert misaki_reinforcement.infer_focus_grammar(
        None, sentence_checks=[{"checked": True, "ok": False, "error_group": "wrong_case", "grammar_key": "dativ"}]
    ) == "dativ"
    assert misaki.is_crisis("Ich will sterben") is True
    assert misaki.is_crisis("Ich denke an Selbstmord") is True
    assert misaki.is_crisis("Ich lerne heute Deutsch") is False


def test_rag_umlaut_queries_compare_vi_and_pronunciation_notes():
    assert "nebensaetze" in {d["source"] for d in misaki_rag.retrieve("Nebensätze", "vi")}
    assert "hoeflichkeit" in {d["source"] for d in misaki_rag.retrieve("Höflichkeit", "vi")}
    assert "satz-aussprache-umlaute" in {d["source"] for d in misaki_rag.retrieve("phát âm umlaut ü ö", "vi")}
    dativ_tool = misaki_agent._lookup_grammar_tool({"key": "dativ"}, lang="vi")
    assert dativ_tool["found"] and "compare_vi" in dativ_tool


def test_sse_chat_stream_emits_tool_status_and_done(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    step = {"n": 0}

    def fake_post(url, **kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return _gemini_fc(url, [{"name": "lookup_word", "args": {"word": "helfen"}}])
        return _gemini_fc(url, [{"name": "respond", "args": {"text": "`helfen` takes Dativ.", "mood": "happy"}}])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat/stream",
        json={"messages": [{"role": "user", "text": "How does helfen work?"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    text = r.text
    assert "event: status" in text and '"tool": "lookup_word"' in text
    assert "event: done" in text and "helfen" in text


def test_reinforce_outcome_accepts_all_modes_and_rate_limits(client, tmp_path, monkeypatch):
    monkeypatch.setattr(reinforce_store, "DB_PATH", tmp_path / "r.sqlite")
    monkeypatch.setattr(reinforce_store, "OUTCOME_LIMIT_PER_MIN", 3)
    reinforce_store.reset_cache()
    for mode in ("teach_back", "lesson", "speaking"):
        res = client.post(
            "/api/misaki/reinforce/outcome",
            json={"mode": mode, "grammar": "dativ", "passed": True},
        )
        assert res.status_code == 204
    blocked = client.post(
        "/api/misaki/reinforce/outcome",
        json={"mode": "chat", "grammar": "dativ", "passed": True},
    )
    assert blocked.status_code == 429
    reinforce_store.reset_cache()


def test_transcribe_returns_optional_pronunciation_tip(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    def fake_post(url, **kwargs):
        payload = json.dumps({"transcript": "Ich möchte fünf Äpfel.", "pronunciation_tip": "Round your lips tightly for ü in fünf."})
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": payload}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(misaki_speech.httpx, "post", fake_post)
    import base64
    ogg = base64.b64encode(b"OggS" + b"\x00" * 32).decode()
    res = misaki_speech.transcribe(ogg, "audio/ogg", "127.0.0.1", lang="en")
    assert res["source"] == "ai"
    assert res["transcript"] == "Ich möchte fünf Äpfel."
    assert "fünf" in res["pronunciation_tip"]


def test_offline_golden_eval_passes():
    report = eval_misaki.run_offline()
    assert report["failed"] == 0 and report["passed"] == report["total"]


def test_level4_regression_alert_and_contrast_grounding_gate():
    reflection = reinforce_evolve.reflect_traces(
        clusters_override=[],
        strategies_override=[],
        health_override={
            "outcomes_by_playbook": [
                {"playbook_version": "1.0", "outcomes": 20, "pass_rate": 0.80},
                {"playbook_version": "1.1", "outcomes": 20, "pass_rate": 0.65},
            ]
        },
        playbook={"version": "1.1", "rules": []},
    )
    assert reflection.get("regression_alert", {}).get("drop") == 0.15

    bad_eval = reinforce_evolve.evaluate_playbook(
        {
            "version": "1.2",
            "rules": [{
                "id": "bad_example",
                "grammar": "dativ",
                "strategy": "contrast_pair",
                "guidance": "Contrast `Ich gehe mit dem Hund.` vs `Ich gehe mit den Hund.` carefully.",
                "enabled": True,
            }],
        },
        {"gaps": []},
    )
    assert not bad_eval["passed_gates"]
    assert any("failed checker" in e or "passed checker" in e for e in bad_eval["errors"])


def test_rag_library_lru_cache_handles_three_sources_without_thrashing(tmp_path, monkeypatch):
    owner_lib = tmp_path / "owner_lib.json"
    owner_lib.write_text(
        json.dumps({
            "version": 1,
            "chunks": [{"kind": "document", "source": "owner.txt", "title": "Owner Note", "text": "Custom grammar note.", "page": 1}],
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("SYNTAX_STACK_MISAKI_LIBRARY", str(owner_lib))
    misaki_rag._library.cache_clear()
    docs1 = misaki_rag.documents("en")
    misses_after_first = misaki_rag._library.cache_info().misses
    docs2 = misaki_rag.documents("en")
    info = misaki_rag._library.cache_info()
    assert len(docs1) == len(docs2)
    assert info.maxsize >= 8
    assert info.misses == misses_after_first
    assert info.hits >= 3


def test_stream_voice_caches_short_german_clips_and_fails_over_on_503(client, monkeypatch):
    from app import misaki_voice
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts-cache")
    tutor.reset()
    requests: list[dict] = []
    real_client = httpx.AsyncClient

    def upstream(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(503)
        events = [
            {"event_type": "step.delta", "delta": {"type": "audio", "mime_type": "audio/l16", "data": "AAECAw=="}},
            {"event_type": "interaction.completed"},
        ]
        return httpx.Response(200, text="".join(f"data: {json.dumps(e)}\n\n" for e in events))

    monkeypatch.setattr(tutor.httpx, "AsyncClient",
                        lambda **opts: real_client(transport=httpx.MockTransport(upstream), **opts))
    ticket = misaki_voice.issue("der Tisch, die Tische", "de")["ticket"]
    r1 = client.post("/api/misaki/voice", json={"ticket": ticket, "stream": True})
    assert r1.status_code == 200 and r1.content == b"\0\1\2\3"
    assert len(requests) == 2  # 503 on flash-lite-tts failed over to flash-tts
    assert tutor.stats()["calls_today"] == 1

    # Second request for the same short German clip is served from server cache with 0 upstream calls & 0 quota spent!
    r2 = client.post("/api/misaki/voice", json={"ticket": ticket, "stream": True})
    assert r2.status_code == 200 and r2.content == b"\0\1\2\3"
    assert len(requests) == 2
    assert tutor.stats()["calls_today"] == 1


def test_transcribe_fails_over_to_vertex_on_aistudio_503(monkeypatch):
    from app import vertex_auth
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("SYNTAX_STACK_VERTEX_PROJECT", "demo-proj")
    monkeypatch.setenv("SYNTAX_STACK_VERTEX_LOCATION", "us-central1")
    monkeypatch.setenv("SYNTAX_STACK_VERTEX_API_KEY", "vertex-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()
    vertex_auth.reset()

    urls: list[str] = []

    def fake_post(url, **kwargs):
        urls.append(url)
        if "generativelanguage.googleapis.com" in url:
            return httpx.Response(503, request=httpx.Request("POST", url))
        payload = json.dumps({"transcript": "Ich fahre mit dem Bus."})
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": payload}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(misaki_speech.httpx, "post", fake_post)
    import base64
    ogg = base64.b64encode(b"OggS" + b"\x00" * 32).decode()
    res = misaki_speech.transcribe(ogg, "audio/ogg", "127.0.0.1", lang="en")
    assert res["source"] == "ai"
    assert res["transcript"] == "Ich fahre mit dem Bus."
    assert len(urls) == 2 and "aiplatform.googleapis.com" in urls[1]


def test_roleplay_and_speaking_precheck_verified_sentences_and_emit_early_sse_cards(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        return _gemini_fc(url, [{"name": "respond", "args": {"text": "Fast richtig! `helfen` braucht Dativ: `dem Mann`.", "mood": "thinking"}}])

    monkeypatch.setattr(httpx, "post", fake_post)
    # 1. In-lexicon sentence in speaking mode is pre-checked in 1 step and emits early `event: cards` over SSE.
    r = client.post(
        "/api/misaki/chat/stream",
        json={
            "messages": [{"role": "user", "text": "Ich helfe den Mann."}],
            "context": {"activity": {"mode": "speaking"}},
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    assert len(calls) == 1
    assert "sentence_checks" in calls[0]["contents"][0]["parts"][0]["text"]
    assert "event: cards" in r.text
    assert r.text.index("event: cards") < r.text.index("event: done")
    assert '"grammar_key": "dativ"' in r.text

    # 2. Out-of-lexicon everyday A2 word in roleplay does NOT attach noisy unknown-word card.
    r2 = client.post(
        "/api/misaki/chat",
        json={
            "messages": [{"role": "user", "text": "Kann ich eine Krankschreibung bekommen?"}],
            "context": {"activity": {"mode": "roleplay", "scenario": "doctor", "step": 2}},
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert r2.status_code == 200
    assert not r2.json().get("sentence_checks")


def test_agent_validation_self_repair_recovers_within_one_quota_unit(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            # Wrong language (Vietnamese reply for an English learner -> validate_chat_reply raises ValueError)
            return _gemini_fc(url, [{"name": "respond", "args": {"text": "Bạn dùng Dativ với động từ helfen nhé!", "mood": "happy"}}])
        return _gemini_fc(url, [{"name": "respond", "args": {"text": "Use Dativ with `helfen`: `Ich helfe dem Mann.`", "mood": "happy"}}])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "What case does helfen take?"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert "Use Dativ" in body["text"]
    assert len(calls) == 2
    assert tutor.stats()["calls_today"] == 1
    assert "Validation failed" in json.dumps(calls[1]["contents"][-1])


def test_sse_chat_stream_emits_early_word_cards_after_tool_step(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    tutor.reset()

    step = {"n": 0}

    def fake_post(url, **kwargs):
        step["n"] += 1
        if step["n"] == 1:
            return _gemini_fc(url, [{"name": "lookup_word", "args": {"word": "Tisch"}}])
        return _gemini_fc(url, [{"name": "respond", "args": {"text": "`der Tisch` is masculine.", "mood": "happy"}}])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat/stream",
        json={"messages": [{"role": "user", "text": "What gender is Tisch?"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    assert "event: status" in r.text
    assert "event: cards" in r.text
    assert r.text.index("event: status") < r.text.index("event: cards") < r.text.index("event: done")
    assert '"word": "Tisch"' in r.text


def test_reinforcement_accepts_speaking_as_productive_surface_mode():
    snap = misaki_reinforcement.ReinforcementSnapshot.model_validate({
        "transfer_skills": [
            {"grammar": "dativ", "stage": "mastered", "confidence": 0.9, "modes": ["puzzle", "speaking"], "regressions": 0},
        ]
    })
    assert "speaking" in snap.transfer_skills[0].modes
    summary = misaki_reinforcement.summarize_for_agent(snap.model_dump())
    assert summary and "dativ" in summary["mastered_skills"]
