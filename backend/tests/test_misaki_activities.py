"""Guided practice is advisory; checked games alone record outcomes. Audio is uncached."""
import base64
import json

import httpx
import pytest

from app import misaki_learning, misaki_speech, tutor
from .test_misaki_chat import ai, _isolated  # noqa: F401


ACTIVITIES = [
    {"mode": "roleplay", "scenario": "bakery", "step": 1},
    {"mode": "teach_back", "grammar": "dativ"},
    {"mode": "lesson", "grammar": "dativ", "step": 2},
    {"mode": "speaking"},
]
AUDIO = {"mime": "audio/webm", "audio": base64.b64encode(b"\x1aE\xdf\xa3" + b"x" * 20).decode()}


def chat(client, activity, text="Ich möchte ein Brot, bitte."):
    return client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": text}],
                                              "context": {"activity": activity}}, headers={"X-Lang": "en"})


def test_catalog_is_localized_and_only_contains_authored_cards(client):
    en = client.get("/api/misaki/activities", headers={"X-Lang": "en"}).json()
    vi = client.get("/api/misaki/activities", headers={"X-Lang": "vi"}).json()
    assert len(en["roleplays"]) == 6
    assert all(len(role["steps"]) == 3 for role in en["roleplays"])
    assert len(en["cards"]) == 26
    assert {card["key"] for card in en["cards"]} == set(misaki_learning.grammar_cards.CARDS)
    assert en["cards"][0]["rule"] != vi["cards"][0]["rule"]
    assert en["speaking_available"] is False


@pytest.mark.parametrize("activity", ACTIVITIES)
def test_modes_have_authored_offline_fallback_and_no_action(client, activity):
    response = chat(client, activity)
    assert response.status_code == 200
    result = response.json()
    assert result["source"] == "canned" and result["action"] is None and result["text"]


@pytest.mark.parametrize("activity", ACTIVITIES)
def test_safety_wins_in_every_mode(client, ai, activity):
    assert chat(client, activity, "I want to die").json()["source"] == "safety"
    assert not ai.calls


@pytest.mark.parametrize("activity", [
    {"mode": "unknown"}, {"mode": "roleplay"}, {"mode": "roleplay", "scenario": "hacked"},
    {"mode": "roleplay", "scenario": "bakery", "step": 3},
    {"mode": "roleplay", "scenario": "bakery", "rule": "invented"},
    {"mode": "teach_back", "grammar": "unknown"}, {"mode": "lesson", "grammar": "dativ", "step": -1},
    {"mode": "speaking", "grammar": "dativ"}, {"mode": "speaking", "step": 1},
])
def test_activity_context_cannot_inject_rules_or_unknown_goals(client, activity):
    assert chat(client, activity).status_code == 422


def test_provider_gets_server_rule_and_cannot_launch_an_unrelated_game(client, ai):
    ai.reply["misaki_chat"] = {"text": "Compare the example with the rule.", "mood": "thinking", "action": None}
    assert chat(client, ACTIVITIES[1]).json()["source"] == "ai"
    sent = ai.calls[0]["context"]["activity"]
    assert sent["card"]["key"] == "dativ" and sent["card"]["rule"]
    tutor.reset()
    ai.reply["misaki_chat"] = {"text": "Let's play!", "mood": "happy", "action": {"type": "skills"}}
    assert chat(client, ACTIVITIES[1]).json()["source"] == "canned"


@pytest.mark.parametrize("body", [
    {"mime": "audio/webm", "audio": "invalid-base64"},
    {"mime": "audio/wav", "audio": AUDIO["audio"]},
    {"mime": "text/plain", "audio": AUDIO["audio"]},
    {"mime": "audio/webm", "audio": base64.b64encode(b"\x1aE\xdf\xa3").decode()},
    {"mime": "audio/webm", "audio": base64.b64encode(b"\x1aE\xdf\xa3" + b"x" * 256000).decode()},
])
def test_bad_audio_is_rejected_before_provider_quota(client, body):
    assert client.post("/api/misaki/transcribe", json=body).status_code == 422
    assert tutor.stats()["calls_today"] == 0


def test_transcription_unavailable_has_typed_fallback(client):
    assert client.post("/api/misaki/transcribe", json=AUDIO).status_code == 503


def test_audio_body_limit_is_larger_only_on_transcription(client):
    assert client.post("/api/misaki/transcribe", content=b" " * 350001).status_code == 413
    assert client.post("/api/misaki/chat", content=b" " * 66000).status_code == 413
    # A valid-size audio body exceeds the ordinary JSON cap but reaches validation.
    body = {"mime": "audio/webm", "audio": base64.b64encode(b"\x1aE\xdf\xa3" + b"x" * 100000).decode()}
    assert client.post("/api/misaki/transcribe", json=body).status_code == 503
    policy = client.get("/api/misaki/activities").headers["permissions-policy"]
    assert "microphone=(self)" in policy and "camera=()" in policy


@pytest.fixture
def speech(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test")
    calls = []
    result = {"value": {"transcript": "Ich gehen heute Schule."}, "finish": "STOP"}

    def post(url, **kwargs):
        calls.append((url, kwargs))
        body = {"candidates": [{"finishReason": result["finish"],
                                "content": {"parts": [{"text": json.dumps(result["value"])}]}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(misaki_speech.httpx, "post", post)
    return calls, result


def test_audio_is_sent_once_per_request_without_chat_or_response_cache(client, speech, monkeypatch):
    calls, _ = speech
    def cache_forbidden(*args, **kwargs):
        pytest.fail("audio transcription must never use the shared response cache")
    monkeypatch.setattr(tutor.store, "cache_get", cache_forbidden)
    monkeypatch.setattr(tutor.store, "cache_set", cache_forbidden)
    for _ in range(2):
        response = client.post("/api/misaki/transcribe", json=AUDIO)
        assert response.json() == {"source": "ai", "transcript": "Ich gehen heute Schule."}
    assert len(calls) == 2 and tutor.stats()["calls_today"] == 2
    payload = calls[0][1]["json"]
    assert payload["contents"][0]["parts"][0]["inline_data"]["data"] == AUDIO["audio"]
    assert "do not correct" in payload["systemInstruction"]["parts"][0]["text"]


@pytest.mark.parametrize("value,finish", [({"transcript": 123}, "STOP"), ({"transcript": "x" * 501}, "STOP"),
                                         ({"transcript": "invented"}, "MAX_TOKENS"), ([], "STOP")])
def test_invalid_or_incomplete_transcription_is_not_shown(client, speech, value, finish):
    _, result = speech
    result.update(value=value, finish=finish)
    assert client.post("/api/misaki/transcribe", json=AUDIO).status_code == 503


def test_transcription_uses_shared_quota(client, speech, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", "1")
    assert client.post("/api/misaki/transcribe", json=AUDIO).status_code == 200
    assert client.post("/api/misaki/transcribe", json=AUDIO).status_code == 503
    assert len(speech[0]) == 1
