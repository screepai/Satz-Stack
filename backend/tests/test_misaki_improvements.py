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
