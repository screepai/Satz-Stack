import json

import pytest

from app import misaki_animation, misaki_voice, tutor, tutor_prompts
from .test_misaki_chat import ai, _isolated  # noqa: F401


def request(client, text="Why does mit take the dative?"):
    return client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": text}]},
                       headers={"X-Lang": "en"}).json()


def test_every_reply_has_a_speech_ticket_by_default_but_generation_waits_for_playback(client, ai):
    ai.reply["misaki_chat"] = {"text": "Mit takes the dative.", "mood": "thinking", "action": None}
    reply = request(client)
    assert misaki_voice.read_ticket(reply["voice"]["ticket"]) == {"text": reply["text"], "lang": "en"}
    assert [call["task"] for call in ai.calls] == ["misaki_chat"]
    # Compatibility for old text-only API callers; the app always requests speech.
    assert "voice" not in client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": "hi"}],
                                                           "voice": False}).json()


def test_crisis_never_has_a_performance_or_generated_speech(client, ai):
    reply = request(client, "I want to die")
    assert reply["source"] == "safety" and "voice" not in reply and "animation" not in reply
    assert not ai.calls


def test_native_reply_preserves_only_valid_expressive_channels(client, ai):
    animation = {"parameters": {"AngleX": 4, "AngleZ": -2, "ParamBrowLY": 0.2}, "gesture": "nod", "energy": 0.4}
    # A native reply tool is used because animation is presentation, never a game action.
    ai.reply["misaki_chat"] = {"function_calls": [{"name": "reply", "args": {
        "text": "Mit takes the dative.", "mood": "happy", "animation": animation}}]}
    result = request(client)
    assert result["source"] == "ai" and result["action"] is None and result["animation"] == animation


@pytest.mark.parametrize("animation", [
    {"parameters": {"Clothes2": 0}}, {"parameters": {"ParamMouthOpenY": 1}},
    {"parameters": {"AngleX": 13}}, {"parameters": {"AngleX": True}},
    {"parameters": {"AngleX": float("inf")}}, {"parameters": {"AngleX": float("nan")}},
    {"parameters": []}, {"gesture": "change-clothes"}, {"energy": -1}, {"energy": "0.5"},
    {"code": "anything"}, [],
])
def test_bad_animation_is_rejected(animation):
    with pytest.raises(ValueError):
        misaki_animation.validate(animation)


def test_bad_animation_falls_back_to_authored_reply(client, ai):
    ai.reply["misaki_chat"] = {"function_calls": [{"name": "reply", "args": {
        "text": "Mit takes the dative.", "mood": "happy", "animation": {"parameters": {"Clothes2": 1}}}}]}
    result = request(client)
    assert result["source"] == "canned" and "animation" not in result


def test_parameter_budget_is_exposed_only_on_reply_tool():
    tool = next(tool for tool in tutor_prompts.CHAT_TOOLS if tool["name"] == "reply")
    assert tool["parameters"]["properties"]["animation"]["properties"]["parameters"]["properties"]["AngleX"]["maximum"] == 12
    assert all("animation" not in tool["parameters"]["properties"] for tool in tutor_prompts.CHAT_TOOLS if tool["name"] != "reply")


@pytest.mark.parametrize("task", ["coach", "explain", "rematch", "debrief", "misaki_puzzle"])
def test_shared_library_is_retrieved_for_all_other_teaching_tasks(task, monkeypatch, ai):
    sent = []
    def ask(url, payload):
        sent.append(json.loads(payload))
        return "Check the dative rule."
    monkeypatch.setattr(tutor, "_ask", ask)
    tutor.feedback(task, {"grammar": "dativ", "correct": False}, "Authored hint", lang="en")
    evidence = sent[0]["context"]["retrieved_context"]
    assert any(doc["source"] == "dativ" for doc in evidence)
    assert any(doc["kind"] == "document" for doc in evidence)
    assert not any(doc["kind"] == "memory" for doc in evidence)


def test_audio_and_translation_tasks_do_not_retrieve_teaching_documents(monkeypatch, ai):
    from app import misaki_rag
    def unexpected(*args):
        pytest.fail("audio/translation must not retrieve teaching documents")
    monkeypatch.setattr(misaki_rag, "retrieve", unexpected)
    monkeypatch.setattr(tutor, "_ask", lambda *_: "Only the translation.")
    tutor.feedback("misaki_voice_translation", {"grammar": "dativ"}, "translation")


def test_actual_puzzle_generation_retrieves_from_topic_and_idea(client, ai):
    ai.reply["misaki_puzzle"] = {"sentences": "Ich fahre mit dem Bus.", "note": "Try the dative."}
    result = client.post("/api/misaki/puzzle", json={"topic": "conditions", "idea": "Dativ"},
                         headers={"X-Lang": "en"})
    assert result.status_code == 200
    sent = next(call for call in ai.calls if call["task"] == "misaki_puzzle")
    assert any(doc["source"] == "dativ" for doc in sent["context"]["retrieved_context"])


def test_unrevealed_goals_and_memory_are_not_used_as_retrieval_queries():
    from app import misaki_rag
    assert misaki_rag.retrieve_for_feedback({"goal": {"grammar": "dativ"}, "memory": ["dativ"],
                                          "solution": "dativ"}, [], "en") == []
