"""Article practice, mistake-derived Misaki sets, and classrooms sharing custom sets."""
import json
import re
import sqlite3
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import bank, custom, custom_gen, drill, lexicon, misaki, rooms, tutor, tutor_prompts
from .ranked_bot import answer_body


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for module in (custom, rooms):
        monkeypatch.setattr(module, "DB_PATH", tmp_path / f"{module.__name__.split('.')[-1]}.sqlite")
        monkeypatch.setattr(module, "_db_path_cache", None)
        module.reset_rate_limits()
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    yield
    custom.reset_rate_limits()
    rooms.reset_rate_limits()


@pytest.mark.parametrize("level", bank.LEVELS)
@pytest.mark.parametrize("n", [5, 20, 40])
def test_article_shape_and_sample(client, level, n):
    response = client.get("/api/drill/articles", params={"level": level, "n": n})
    assert response.status_code == 200
    assert set(response.json()) == {"nouns"}
    nouns = response.json()["nouns"]
    assert len(nouns) == len({noun["lemma"] for noun in nouns}) == n
    levels = drill._noun_levels(lexicon.DEFAULT_PATH)
    for noun in nouns:
        assert set(noun) == {"lemma", "gender", "plural", "vi", "en"}
        assert noun["gender"] in {"m", "f", "n"}
        assert noun["plural"] is None or isinstance(noun["plural"], str)
        assert noun["vi"].strip() and noun["en"].strip()
        assert levels[noun["lemma"]] in ({"A1"} if level == "beginner" else {"A1", "A2"})


@pytest.mark.parametrize("level", bank.LEVELS)
def test_article_pool_levels_and_missing_glosses(client, monkeypatch, level):
    noun = lexicon.load_lexicon().nouns["Hund"]
    nouns = {name: replace(noun, lemma=name, **extra) for name, extra in [
        ("A", {}), ("B", {}), ("C", {"vi": ""}), ("D", {"en": " "}), ("E", {})]}
    monkeypatch.setattr(lexicon, "load_lexicon", lambda: SimpleNamespace(nouns=nouns))
    monkeypatch.setattr(drill, "_noun_levels", lambda path: dict(A="A1", B="A2", C="A1", D="A1", E="B1"))
    response = client.get("/api/drill/articles", params={"level": level, "n": 5})
    assert {n["lemma"] for n in response.json()["nouns"]} == ({"A"} if level == "beginner" else {"A", "B"})


@pytest.mark.parametrize("query", ["n=4", "n=41", "n=no", "level=expert"])
def test_article_bounds(client, query):
    assert client.get("/api/drill/articles?" + query).status_code == 422


def test_article_defaults(client):
    assert len(client.get("/api/drill/articles").json()["nouns"]) == 20


@pytest.mark.parametrize("text", ["der/die/das", "noun genders", "giống của danh từ", "article drill"])
def test_article_chat_offer(client, text):
    reply = client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": text}]}).json()
    assert reply["source"] == "canned" and reply["action"] == {"type": "article_drill"}


def test_article_action_and_recommendation(client):
    assert "article_drill" in misaki.ACTION_TYPES
    assert misaki.validate_action({"type": "article_drill", "extra": 1}) == {"type": "article_drill"}
    reply = client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": "what should I play"}],
                        "context": {"weak_topics": ["variables"]}}).json()
    assert reply["action"] == {"type": "article_drill"}


@pytest.mark.parametrize("value", [True, False])
def test_mistake_action_boolean(value):
    action = {"type": "make_puzzle", "topic": "loops", "idea": "", "from_mistakes": value}
    assert misaki.validate_action(action) == action
    decoded = tutor_prompts.decode_chat_call([{"name": "make_puzzle", "args": {
        "text": "Practice", "mood": "happy", "topic": "loops", "from_mistakes": value}}])
    assert misaki.validate_action(decoded["action"]) == action


@pytest.mark.parametrize("value", [1, "true", None, [], {}])
def test_mistake_action_rejects_non_boolean(value):
    assert misaki.validate_action({"type": "make_puzzle", "topic": "loops", "from_mistakes": value}) is None


@pytest.mark.parametrize("text", ["I keep making mistakes", "ôn lại lỗi sai", "practice my mistakes", "sai hoài"])
def test_mistake_chat_offer_requires_context(client, text):
    body = {"messages": [{"role": "user", "text": text}], "context": {"recent_mistakes": True, "weak_topics": ["loops"]}}
    reply = client.post("/api/misaki/chat", json=body).json()
    assert reply["action"] == {"type": "make_puzzle", "topic": "loops", "idea": "", "from_mistakes": True}
    body["context"]["recent_mistakes"] = False
    action = client.post("/api/misaki/chat", json=body).json()["action"]
    assert not action or not action.get("from_mistakes")


def test_ai_and_n8n_have_matching_new_actions():
    tools = {tool["name"]: tool for tool in tutor_prompts.CHAT_TOOLS}
    assert "article_drill" in tools
    assert tools["make_puzzle"]["parameters"]["properties"]["from_mistakes"]["type"] == "BOOLEAN"
    flow = json.loads((Path(__file__).resolve().parents[2] / "deploy/n8n-tutor.json").read_text(encoding="utf-8"))
    js = next(n for n in flow["nodes"] if n["name"] == "Build tutor request")["parameters"]["jsCode"]
    constants = {m[1]: json.loads(m[2]) for m in re.finditer(r"^const (misakiChat|chatTools) = (.*);$", js, re.M)}
    assert constants == {"misakiChat": tutor_prompts.MISAKI_CHAT, "chatTools": tutor_prompts.CHAT_TOOLS}
    assert misaki._ai_context([], {"recent_mistakes": True}, [])["learner"]["recent_mistakes"] is True


@pytest.mark.parametrize("typ", bank.TYPES)
def test_mistake_set_from_each_real_bank_type(client, all_rows, monkeypatch, typ):
    row = next(r for r in all_rows if r["type"] == typ and not r["debug_only"])
    monkeypatch.setattr(tutor, "configured", lambda: True)
    monkeypatch.setattr(tutor, "ask_json", lambda *a, **kw: pytest.fail("Mistake sets must not need AI"))
    response = client.post("/api/misaki/puzzle", json={"topic": "functions", "from_puzzles": [row["id"]]},
                           headers={"X-Lang": "en"})
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["source"] == "canned" and "recent mistakes" in reply["note"]
    assert reply["set"]["sentences"] == [row["solution_code"]]
    assert custom.misaki_puzzles(reply["set"]["id"])


def test_mistake_set_ignores_custom_unknown_and_duplicates(client, all_rows, monkeypatch):
    row = all_rows[0]
    actual_get = bank.get_puzzle
    calls = []

    def get(pid):
        assert not pid.startswith("c-")
        calls.append(pid)
        return actual_get(pid)

    monkeypatch.setattr(bank, "get_puzzle", get)
    response = client.post("/api/misaki/puzzle", json={"topic": "variables", "from_puzzles": [
        "c-aaaaaaaa-1", "unknown", row["id"], row["id"]]})
    assert response.status_code == 200, response.text
    made = response.json()
    assert made["set"]["sentences"] == [row["solution_code"]]
    assert "lỗi sai gần đây" in made["note"]
    assert calls == ["unknown", row["id"], row["id"]]


def test_mistake_set_drops_rejected_sentence(client, all_rows, monkeypatch):
    first, second = all_rows[:2]
    actual_get = bank.get_puzzle
    monkeypatch.setattr(bank, "get_puzzle", lambda pid: {**actual_get(pid), "solution_code": "Flibberty."}
                        if pid == first["id"] else actual_get(pid))
    reply = client.post("/api/misaki/puzzle", json={"topic": "loops", "from_puzzles": [first["id"], second["id"]]})
    assert reply.status_code == 200, reply.text
    assert reply.json()["set"]["sentences"] == [second["solution_code"]]


@pytest.mark.parametrize("rejected", [False, True])
def test_mistake_set_falls_back_to_topic(client, all_rows, monkeypatch, rejected):
    ids = ["c-aaaaaaaa-1", "unknown"]
    if rejected:
        row = all_rows[0]
        ids = [row["id"]]
        monkeypatch.setattr(bank, "get_puzzle", lambda pid: {**row, "solution_code": "Flibberty."})
    response = client.post("/api/misaki/puzzle", json={"topic": "loops", "from_puzzles": ids})
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["set"]["topic"] == "loops" and "recent mistakes" not in reply["note"]


@pytest.mark.parametrize("ids", [[], ["x"] * 6, ["x" * 81], [1]])
def test_from_puzzles_bounds(client, ids):
    assert client.post("/api/misaki/puzzle", json={"topic": "loops", "from_puzzles": ids}).status_code == 422


def make_room(client, *, from_misaki=False, prefixed=True):
    made = custom.create_set("Wir rufen die Oma an.", "intermediate", "test", from_misaki=from_misaki)
    response = client.post("/api/rooms", json={"set_id": ("c-" if prefixed else "") + made["id"], "title": "Class"})
    assert response.status_code == 200, response.text
    room = response.json()
    joined = client.post(f"/api/rooms/{room['code']}/join", json={}).json()
    return made, room, joined


def summary(client, room):
    response = client.get(f"/api/rooms/{room['code']}/summary", headers={"X-Teacher-Key": room["teacher_key"]})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("from_misaki,prefixed", [(False, True), (True, False)])
def test_room_set_create_serve_answer_results(client, from_misaki, prefixed):
    made, room, player = make_room(client, from_misaki=from_misaki, prefixed=prefixed)
    assert room["set_id"] == player["set_id"] == "c-" + made["id"]
    assert client.get(f"/api/rooms/{room['code']}").json()["set_id"] == room["set_id"]
    auth = {"room": room["code"], "player_token": player["player_token"]}
    seen = []
    for public in made["puzzles"]:
        response = client.post("/api/puzzle/next", json={**auth, "exclude_ids": seen})
        assert response.status_code == 200, response.text
        assert response.json() == public
        assert "solution_code" not in response.json() and "rows_level" not in response.json()
        row = custom.get_puzzle(public["id"])
        if not seen:
            for _ in range(2):
                wrong = client.post(f"/api/puzzle/{row['id']}/answer", json={**auth, **answer_body(row, False)})
                assert wrong.status_code == 200 and not wrong.json()["correct"]
            results = summary(client, room)
            assert results["totals"] == {"players": 1, "answers": 2, "correct": 0}
            assert results["unsolved"][0]["prompt"] == row["prompt"]
            assert results["top_mistakes"]
        answer = client.post(f"/api/puzzle/{row['id']}/answer", json={**auth, **answer_body(row, True)})
        assert answer.status_code == 200 and answer.json()["correct"]
        seen.append(row["id"])
    assert client.post("/api/puzzle/next", json={**auth, "exclude_ids": seen}).status_code == 404
    results = summary(client, room)
    assert results["set_id"] == room["set_id"]
    assert results["totals"] == {"players": 1, "answers": len(seen) + 2, "correct": len(seen)}
    assert results["players"][0]["correct"] == len(seen)
    assert sum(cell["answers"] for topic in results["grid"].values() for cell in topic.values()) == len(seen) + 2
    assert results["unsolved"] == []
    response = client.post(f"/api/rooms/{room['code']}/progress", json={
        "player_token": player["player_token"], "score": 99999, "status": "playing", "bugs_fixed": 999})
    assert response.status_code == 204
    assert summary(client, room)["players"][0]["score"] < 99999


def test_room_set_survives_source_expiry(client):
    made, room, player = make_room(client)
    with sqlite3.connect(custom.DB_PATH) as con:
        con.execute("UPDATE custom_sets SET created_at = ?", (custom._now() - custom.TTL_S - 1,))
    assert client.get(f"/api/custom/sets/{made['id']}").status_code == 404
    auth = {"room": room["code"], "player_token": player["player_token"]}
    puzzle = client.post("/api/puzzle/next", json=auth).json()
    row = rooms.get_room_puzzle(room["code"], player["player_token"], puzzle["id"])
    response = client.post(f"/api/puzzle/{puzzle['id']}/answer", json={**auth, **answer_body(row, True)})
    assert response.status_code == 200 and response.json()["correct"]
    assert summary(client, room)["totals"]["correct"] == 1


@pytest.mark.parametrize("set_id", ["c-aaaaaaaa", "aaaaaaaa", "invalid", "c-aaaaaaaa-1", ""])
def test_room_unknown_set(client, set_id):
    assert client.post("/api/rooms", json={"set_id": set_id}).status_code == 404


def test_room_expired_set(client):
    made = custom.create_set("Wir rufen die Oma an.", "intermediate", "test")
    with sqlite3.connect(custom.DB_PATH) as con:
        con.execute("UPDATE custom_sets SET created_at = ?", (custom._now() - custom.TTL_S - 1,))
    assert client.post("/api/rooms", json={"set_id": "c-" + made["id"]}).status_code == 404


@pytest.mark.parametrize("choice", [{"level": "intermediate"}, {"topic": "variables"}, {"level": "beginner", "topic": "loops"}])
def test_room_rejects_mixed_sources(client, choice):
    assert client.post("/api/rooms", json={"set_id": "c-aaaaaaaa", **choice}).status_code == 422


def test_room_set_auth_and_membership(client, all_rows):
    made, room, player = make_room(client)
    auth = {"room": room["code"], "player_token": player["player_token"]}
    assert client.post("/api/puzzle/next", json={**auth, "player_token": "bad"}).status_code == 403
    other = custom.create_set("Der Hund ist hier.", "intermediate", "test")
    row = custom.get_puzzle(other["puzzles"][0]["id"])
    assert client.post(f"/api/puzzle/{row['id']}/answer", json={**auth, **answer_body(row, True)}).status_code == 404
    row = all_rows[0]
    assert client.post(f"/api/puzzle/{row['id']}/answer", json={**auth, **answer_body(row, True)}).status_code == 200
    assert summary(client, room)["totals"]["answers"] == 0
