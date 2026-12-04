"""Bounded multi-step direct-Gemini Misaki agent, semantic animation, and puzzle self-repair."""
import json

import httpx
import pytest

from app import custom, misaki, misaki_agent, misaki_animation, tutor, tutor_prompts


@pytest.fixture(autouse=True)
def _clean(tmp_path, monkeypatch):
    monkeypatch.setattr(custom, "DB_PATH", tmp_path / "custom.sqlite")
    custom.reset_rate_limits()
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "AIza-agent-test")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_MODEL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", raising=False)
    yield
    custom.reset_rate_limits()


def _response(url, parts, finish="STOP"):
    return httpx.Response(
        200,
        json={"candidates": [{"finishReason": finish, "content": {"role": "model", "parts": parts}}]},
        request=httpx.Request("POST", url),
    )


def test_all_gemini_tool_schemas_reject_empty_object_properties():
    """Gemini v1beta rejects OBJECT schemas with empty properties ({}) with HTTP 400."""
    def check_schema(node, path):
        if isinstance(node, dict):
            if str(node.get("type", "")).upper() == "OBJECT":
                props = node.get("properties")
                assert isinstance(props, dict) and len(props) > 0, f"Empty OBJECT properties at {path}"
            for k, v in node.items():
                check_schema(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, item in enumerate(node):
                check_schema(item, f"{path}[{i}]")

    for decl in (*misaki_agent.AGENT_TOOLS, misaki_agent.respond_tool(allow_action=True, include_speech=True)):
        if "parameters" in decl:
            check_schema(decl["parameters"], decl["name"])


def test_agent_falls_back_to_flash_lite_on_503_and_caches_cooldown(client, monkeypatch):
    urls: list[str] = []
    thinkings: list[str] = []

    def fake_post(url, **kwargs):
        urls.append(url)
        thinkings.append(kwargs["json"]["generationConfig"]["thinkingConfig"]["thinkingLevel"])
        if "gemini-3.8-flash" in url:
            return httpx.Response(
                503,
                json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "high demand"}},
                request=httpx.Request("POST", url),
            )
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {"text": "Ich trinke Kaffee — I drink coffee.", "mood": "happy"},
            }
        }])

    monkeypatch.setattr(tutor, "http_post", fake_post)
    r1 = client.post("/api/misaki/chat", headers={"X-Lang": "en"},
                     json={"messages": [{"role": "user", "text": "Give me a German sentence"}], "voice": False})
    assert r1.status_code == 200
    assert r1.json()["source"] == "ai"
    assert "Kaffee" in r1.json()["text"]
    assert "gemini-3.8-flash" in urls[0] and "gemini-3.5-flash-lite" in urls[1]
    assert thinkings == ["LOW", "MINIMAL"]

    # Next turn skips overloaded 3.8-flash immediately during cooldown
    r2 = client.post("/api/misaki/chat", headers={"X-Lang": "en"},
                     json={"messages": [{"role": "user", "text": "Another sentence please"}], "voice": False})
    assert r2.status_code == 200
    assert r2.json()["source"] == "ai"
    assert len(urls) == 3
    assert "gemini-3.5-flash-lite" in urls[2]


def test_direct_gemini_routes_chat_to_gemini_38_and_completes_in_one_step(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {
                    "text": "Hallo! Hôm nay bạn muốn ôn mạo từ hay cách nào?",
                    "mood": "happy",
                    "animation": {"pose": "greet", "gesture": "nod", "motion": "wave", "energy": 0.5},
                },
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post("/api/misaki/chat", json={
        "messages": [
            {"role": "misaki", "text": "Chào bạn!"},
            {"role": "user", "text": "Hallo!"},
        ],
        "voice": False,
    })
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert body["mood"] == "happy"
    assert body["action"] is None
    assert body["animation"] == {"pose": "greet", "gesture": "nod", "motion": "wave", "energy": 0.5}
    assert len(calls) == 1
    assert "/models/gemini-3.8-flash:generateContent" in calls[0]["url"]
    sent = calls[0]["json"]
    # Leading model greeting is folded into context so Gemini contents always start with a user turn.
    assert sent["contents"][0]["role"] == "user"
    assert sent["generationConfig"]["maxOutputTokens"] == 1400
    assert tutor.stats()["calls_today"] == 1


def test_agent_runs_parallel_checker_and_grammar_tools_preserving_thought_signature(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        if len(calls) == 1:
            return _response(url, [
                {"thought": True, "text": "Check the sentence first."},
                {
                    "functionCall": {"name": "check_german", "args": {"sentence": "Ich warte auf dem Bus."}},
                    "thoughtSignature": "sig-check-1",
                },
                {
                    "functionCall": {"name": "lookup_grammar", "args": {"key": "verb_praeposition"}},
                    "thoughtSignature": "sig-grammar-2",
                },
            ])
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {
                    "text": "`warten auf` takes the accusative, so use `den Bus` instead of `dem Bus`.",
                    "mood": "thinking",
                    "animation": {"pose": "explain", "gesture": "shake", "motion": "point", "energy": 0.4},
                    "action": {"type": "open_grammar_card", "key": "verb_praeposition"},
                },
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "Is 'Ich warte auf dem Bus.' correct?"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert body["action"] == {"type": "open_grammar_card", "key": "verb_praeposition"}
    assert body["animation"] == {"pose": "explain", "gesture": "shake", "motion": "point", "energy": 0.4}
    assert len(calls) == 2
    # Entire multi-step agent turn consumes exactly ONE quota unit.
    assert tutor.stats()["calls_today"] == 1

    # Second call preserves exact model parts (including thoughtSignature) and passes deterministic checker results.
    step2_contents = calls[1]["json"]["contents"]
    assert step2_contents[1]["role"] == "model"
    assert step2_contents[1]["parts"][1]["thoughtSignature"] == "sig-check-1"
    tool_parts = step2_contents[2]["parts"]
    check_res = tool_parts[0]["functionResponse"]["response"]
    assert check_res["checked"] is True and check_res["ok"] is False
    grammar_res = tool_parts[1]["functionResponse"]["response"]
    assert grammar_res["found"] is True and grammar_res["key"] == "verb_praeposition"


def test_agent_caps_steps_and_forces_respond_on_final_step(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) < misaki_agent.MAX_STEPS:
            return _response(url, [{
                "functionCall": {"name": "inspect_scenes", "args": {"topic": "conditions"}},
            }])
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {
                    "text": "Try scene d1 to practice!",
                    "mood": "excited",
                    "action": {"type": "rows", "level_id": "d1"},
                },
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "Which scene can I play?"}],
              "context": {"rows_completed": []}, "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    assert r.json()["action"] == {"type": "rows", "level_id": "d1"}
    assert len(calls) == misaki_agent.MAX_STEPS
    # Final step restricts tool declarations to respond only.
    final_tools = calls[-1]["tools"][0]["functionDeclarations"]
    assert [t["name"] for t in final_tools] == ["respond"]
    assert calls[-1]["toolConfig"]["functionCallingConfig"]["allowedFunctionNames"] == ["respond"]
    # inspect_scenes respects topic filtering and exposes next_playable (d1) when rows_completed is empty.
    scene_res = calls[1]["contents"][2]["parts"][0]["functionResponse"]["response"]
    assert scene_res["unlocked_scenes"] == []
    assert scene_res["next_playable"]["id"] == "d1"


def test_activity_mode_allows_internal_checker_tool_but_forbids_game_actions(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            return _response(url, [{
                "functionCall": {"name": "check_german", "args": {"sentence": "Ich möchte ein Brot."}},
            }])
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {"text": "Ein Brot, gern! Noch etwas?", "mood": "happy",
                         "animation": {"pose": "encourage", "gesture": "nod", "motion": "auto", "energy": 0.4}},
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={
            "messages": [{"role": "user", "text": "Ich möchte ein Brot."}],
            "context": {"activity": {"mode": "roleplay", "scenario": "bakery", "step": 0}},
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    assert r.json()["source"] == "ai" and r.json()["action"] is None
    respond_decl = next(t for t in calls[0]["tools"][0]["functionDeclarations"] if t["name"] == "respond")
    assert "action" not in respond_decl["parameters"]["properties"]


def test_malformed_animation_is_sanitized_instead_of_discarding_ai_reply(client, monkeypatch):
    def fake_post(url, **kwargs):
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {
                    "text": "Mit always takes the dative.",
                    "mood": "happy",
                    "animation": {"pose": "backflip", "gesture": "nod", "Clothes2": 1, "energy": 99},
                },
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "Tell me about mit"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert body["text"] == "Mit always takes the dative."
    assert body["animation"] == {"pose": "default", "gesture": "nod", "motion": "auto", "energy": 1.0}


def test_make_puzzle_self_repairs_once_when_checker_rejects_initial_sentences(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            payload = {"sentences": "Ich fahre mit dem Raumschiff.", "note": "Practice dative."}
        else:
            payload = {"sentences": "Ich fahre mit dem Bus.", "note": "Mit takes the dative."}
        return _response(url, [{"text": json.dumps(payload)}])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/puzzle",
        json={"topic": "conditions", "idea": "Dativ", "level": "easy", "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert body["note"] == "Mit takes the dative."
    assert len(calls) == 2
    repair_body = json.loads(calls[1]["contents"][0]["parts"][0]["text"])
    assert "checker_error" in repair_body["context"]
    assert "Raumschiff" in repair_body["context"]["previous_sentences"]


def test_local_agent_tools_handle_unknown_words_and_sentence_validation():
    unknown = misaki_agent.execute_tool(
        "check_german", {"sentence": "Ich kaufe ein Raumschiff."},
        lang="en", client=None, completed=None, unrevealed_review=False,
    )
    assert unknown["checked"] is False and "Raumschiff" in unknown["unknown_words"]

    validated = misaki_agent.execute_tool(
        "validate_puzzle_sentences", {"sentences": ["Ich fahre mit dem Bus.", "Ich sehe ein Raumschiff."]},
        lang="en", client=None, completed=None, unrevealed_review=False,
    )
    assert validated["results"][0]["ok"] is True
    assert validated["results"][1]["ok"] is False


def test_lookup_word_resolves_inflections_frames_and_attaches_word_cards(client, monkeypatch):
    # Direct unit checks across word classes and inflected forms.
    for query, expected_kind, expected_word in [
        ("der Tisch", "noun", "Tisch"),
        ("Bücher", "noun", "Buch"),
        ("fährt", "verb", "fahren"),
        ("gefahren", "verb", "fahren"),
        ("warten", "verb", "warten"),
        ("besser", "adjective", "gut"),
        ("mit", "preposition", "mit"),
        ("im", "contraction", "im"),
        ("weil", "conjunction", "weil"),
    ]:
        res = misaki_agent.execute_tool(
            "lookup_word", {"word": query},
            lang="en", client=None, completed=None, unrevealed_review=False,
        )
        assert res["found"] is True, query
        assert res["entry"]["kind"] == expected_kind and res["entry"]["word"] == expected_word

    # Full agent turn calling lookup_word attaches structured Word Card with German voice ticket.
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            return _response(url, [{"functionCall": {"name": "lookup_word", "args": {"word": "warten"}}}])
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {"text": "`warten` takes `auf` + Akkusativ.", "mood": "happy",
                         "animation": {"pose": "explain", "gesture": "nod", "motion": "point", "energy": 0.4}},
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "How do I use warten?"}], "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert len(body["word_cards"]) == 1
    card = body["word_cards"][0]
    assert card["kind"] == "verb" and card["word"] == "warten"
    assert any("auf + AKK" in f for f in card["frames"])
    assert card["voice"]["lang"] == "de"


def test_pick_bank_puzzle_embeds_verified_inline_puzzle_without_leaking_solution(client, monkeypatch):
    calls = []
    picked_id = None

    def fake_post(url, **kwargs):
        nonlocal picked_id
        calls.append(kwargs["json"])
        if len(calls) == 1:
            return _response(url, [{
                "functionCall": {"name": "pick_bank_puzzle", "args": {"grammar": "dativ", "focus_word": "mit"}},
            }])
        tool_resp = kwargs["json"]["contents"][-1]["parts"][0]["functionResponse"]["response"]
        assert tool_resp["found"] is True
        assert "solution_code" not in tool_resp
        picked_id = tool_resp["puzzle_id"]
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {
                    "text": "Try this quick dative check!",
                    "mood": "excited",
                    "animation": {"pose": "encourage", "gesture": "nod", "motion": "raise_hand", "energy": 0.5},
                    "action": {"type": "inline_puzzle", "puzzle_id": picked_id},
                },
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "Give me a quick dative question right here"}],
              "context": {"level": "easy"}, "voice": False},
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert body["action"]["type"] == "inline_puzzle"
    puzzle = body["action"]["puzzle"]
    assert puzzle["id"] == picked_id
    assert "solution_code" not in puzzle
    if puzzle.get("options"):
        assert len(puzzle["options"]) <= 3  # easy difficulty option cap preserved
    assert misaki.validate_action({"type": "inline_puzzle", "puzzle_id": "nonexistent-id"}) is None


def test_dynamic_custom_roleplay_and_safety(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {"text": "Guten Tag! Einen Kaffee, gern. Möchten Sie Milch dazu?", "mood": "happy"},
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={
            "messages": [{"role": "user", "text": "Ich möchte einen Kaffee, bitte."}],
            "context": {"activity": {"mode": "roleplay", "custom_scenario": "Ordering coffee at a café", "step": 0}},
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    assert r.json()["source"] == "ai" and r.json()["action"] is None
    assert "Ordering coffee at a café" in calls[0]["contents"][0]["parts"][0]["text"]

    # Reject invalid combinations and catch crisis phrases inside custom_scenario.
    for bad in (
        {"mode": "roleplay", "custom_scenario": "   "},
        {"mode": "roleplay", "scenario": "bakery", "custom_scenario": "café"},
        {"mode": "clinic", "grammar": "unknown"},
    ):
        assert client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": "hi"}],
                                                     "context": {"activity": bad}, "voice": False}).status_code == 422

    crisis = client.post(
        "/api/misaki/chat",
        json={"messages": [{"role": "user", "text": "Hallo"}],
              "context": {"activity": {"mode": "roleplay", "custom_scenario": "I want to die"}}, "voice": False},
        headers={"X-Lang": "en"},
    )
    assert crisis.status_code == 200 and crisis.json()["source"] == "safety"


def test_sentence_clinic_checks_multiple_sentences_for_both_ai_and_offline(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {"text": "First sentence is great! In the second, `warten auf` takes Akkusativ (`den Bus`).",
                         "mood": "thinking"},
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={
            "messages": [{"role": "user", "text": "Ich fahre mit dem Bus. Ich warte auf dem Bus."}],
            "context": {"activity": {"mode": "clinic"}},
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert len(calls) == 1  # Pre-checked deterministically without an extra tool round-trip!
    checks = body["sentence_checks"]
    assert len(checks) == 2
    assert checks[0]["ok"] is True and checks[0]["voice"]["lang"] == "de"
    assert checks[1]["ok"] is False and checks[1]["error_group"]

    # Offline fallback also returns deterministic per-sentence check cards.
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    offline = client.post(
        "/api/misaki/chat",
        json={
            "messages": [{"role": "user", "text": "Ich fahre mit dem Bus. Ich warte auf dem Bus."}],
            "context": {"activity": {"mode": "clinic"}},
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert offline.status_code == 200
    assert offline.json()["source"] == "canned"
    assert len(offline.json()["sentence_checks"]) == 2


def test_diagnose_habits_builds_concrete_plan_from_mistakes_and_due_reviews(client, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            return _response(url, [{"functionCall": {"name": "diagnose_habits", "args": {}}}])
        diag = kwargs["json"]["contents"][-1]["parts"][0]["functionResponse"]["response"]
        assert diag["top_habits"][0]["error_group"] == "prep_case"
        assert diag["top_habits"][0]["count"] == 4
        assert diag["recurring_grammar"][0]["grammar"] == "dativ"
        assert diag["due_reviews"][0]["grammar"] == "wechselpraepositionen"
        assert len(diag["recommended_plan"]) >= 2
        return _response(url, [{
            "functionCall": {
                "name": "respond",
                "args": {
                    "text": "Your biggest recurring habit is dative case after prepositions. Let's review the Dative card first!",
                    "mood": "encourage" if False else "happy",
                    "animation": {"pose": "encourage", "gesture": "nod", "motion": "point", "energy": 0.45},
                    "action": {"type": "open_grammar_card", "key": "dativ"},
                },
            }
        }])

    monkeypatch.setattr(httpx, "post", fake_post)
    r = client.post(
        "/api/misaki/chat",
        json={
            "messages": [{"role": "user", "text": "Why do I keep making mistakes? Make me a study plan."}],
            "context": {
                "level": "easy",
                "weak_topics": ["conditions"],
                "recent_mistakes": True,
                "grammar_history": [{"key": "dativ", "recent": [0, 0, 1, 0]}],
                "mistake_habits": [{"error_group": "prep_case", "count": 4, "topic": "conditions"}],
                "due_reviews": [{"grammar": "wechselpraepositionen", "prep": "auf"}],
            },
            "voice": False,
        },
        headers={"X-Lang": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "ai"
    assert body["action"] == {"type": "open_grammar_card", "key": "dativ"}
