"""Live classroom Teacher Co-Pilot: auth, privacy, aggregate briefing, and verified follow-up sets."""
import json

import httpx
import pytest

from app import bank, custom, rooms


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(rooms, "DB_PATH", tmp_path / "rooms.sqlite")
    monkeypatch.setattr(custom, "DB_PATH", tmp_path / "custom.sqlite")
    rooms._ready.clear()
    rooms.reset_rate_limits()
    custom.reset_rate_limits()
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    yield
    rooms.reset_rate_limits()
    custom.reset_rate_limits()


def _open_room_with_answers(client):
    created = client.post("/api/rooms", json={"level": "easy", "title": "A1 Morning"}).json()
    code, key = created["code"], created["teacher_key"]
    p1 = client.post(f"/api/rooms/{code}/join", json={"nickname": "SecretStudentAlpha"}).json()
    p2 = client.post(f"/api/rooms/{code}/join", json={"nickname": "SecretStudentBeta"}).json()

    # Grab two real bank puzzles and log verified wrong + right answers.
    pz1 = bank.select_puzzle(kind="rescue", topic="conditions", tier=1, level="easy",
                             template_id=None, exclude_ids=[], exclude_templates=[])
    pz2 = bank.select_puzzle(kind="rescue", topic="variables", tier=1, level="easy",
                             template_id=None, exclude_ids=[pz1["id"]], exclude_templates=[])

    wrong_res = {"correct": False, "error_group": "prep_case"}
    right_res = {"correct": True, "error_group": None}
    rooms.log_answer(code, p1["player_token"], pz1, None, wrong_res)
    rooms.log_answer(code, p2["player_token"], pz1, None, wrong_res)
    rooms.log_answer(code, p1["player_token"], pz2, None, right_res)
    return code, key, pz1


def test_copilot_requires_teacher_key_and_handles_empty_room(client):
    created = client.post("/api/rooms", json={"level": "easy"}).json()
    code, key = created["code"], created["teacher_key"]
    assert client.post(f"/api/rooms/{code}/copilot").status_code == 403
    assert client.post(f"/api/rooms/{code}/copilot", headers={"X-Teacher-Key": "wrong"}).status_code == 403
    assert client.post(f"/api/rooms/{code}/copilot/followup", headers={"X-Teacher-Key": "wrong"}).status_code == 403
    assert client.post("/api/rooms/ZZZZZ/copilot", headers={"X-Teacher-Key": key}).status_code == 404

    empty = client.post(f"/api/rooms/{code}/copilot", headers={"X-Teacher-Key": key, "X-Lang": "en"})
    assert empty.status_code == 200
    body = empty.json()
    assert body["source"] == "canned" and body["can_build_followup"] is False and body["stats"]["answers"] == 0


def test_copilot_briefing_is_privacy_safe_and_builds_verified_followup_set(client, monkeypatch):
    code, key, pz1 = _open_room_with_answers(client)

    # 1. Offline canned briefing still computes exact stats & misconceptions.
    offline = client.post(f"/api/rooms/{code}/copilot", headers={"X-Teacher-Key": key, "X-Lang": "en"}).json()
    assert offline["source"] == "canned"
    assert offline["stats"] == {"players": 2, "answers": 3, "correct": 1, "accuracy_pct": 33}
    assert offline["focus_topic"] == "conditions"
    assert offline["top_misconceptions"][0]["key"] == "prep_case"
    assert offline["can_build_followup"] is True

    # 2. Direct Gemini AI briefing never leaks student nicknames into the prompt payload.
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "AIza-copilot-test")
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        payload = {"summary": "Accuracy is 33%. Students struggled most with case after prepositions.",
                   "teaching_tip": "Review mit + Dativ vs auf + Akkusativ with two quick board examples."}
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(payload)}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    ai_res = client.post(f"/api/rooms/{code}/copilot", headers={"X-Teacher-Key": key, "X-Lang": "en"}).json()
    assert ai_res["source"] == "ai"
    assert "33%" in ai_res["summary"]
    sent_text = json.dumps(calls[0])
    assert "SecretStudentAlpha" not in sent_text and "SecretStudentBeta" not in sent_text

    # 3. 1-click follow-up set builds a real checker-verified custom set from missed puzzles.
    follow = client.post(f"/api/rooms/{code}/copilot/followup", headers={"X-Teacher-Key": key, "X-Lang": "en"})
    assert follow.status_code == 200
    fbody = follow.json()
    assert fbody["set"]["id"] and len(fbody["set"]["puzzles"]) >= 1
    assert fbody["focus_topic"] == "conditions"
