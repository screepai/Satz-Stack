"""German tutor slice: checked evidence, practice actions and server-issued pronunciation."""
import base64
import io
import json
import time
import wave

import pytest

from app import bank, misaki, misaki_voice, rows, tutor, tutor_prompts

TARGET = "Ich warte auf den Bus."
GOAL = {"subj": "ich", "verb": "warten", "pps": [{"prep": "auf", "noun": "Bus"}]}


@pytest.fixture(autouse=True)
def german(monkeypatch):
    monkeypatch.setattr(bank, "content_language", lambda: "de")
    for name in ("SYNTAX_STACK_TUTOR_URL", "SYNTAX_STACK_TUTOR_TOKEN", "SYNTAX_STACK_GEMINI_API_KEY",
                 "SYNTAX_STACK_TUTOR_DAILY_LIMIT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(params=bank.BASE_TYPES)
def puzzle(request, monkeypatch):
    typ = request.param
    lines = [{"id": f"w{i}", "text": text, "indent": 0}
             for i, text in enumerate(["Ich", "warte", "auf", "den", "Bus"])]
    data = {"lang": "de", "goal": GOAL, "lines": lines}
    code = TARGET
    if typ == "fill_blank":
        code = "Ich warte auf ___ Bus."
        options = [{"id": "ok", "text": "den"}, {"id": "bad", "text": "dem"}]
    elif typ == "predict_output":
        options = [{"id": "ok", "text": TARGET}, {"id": "bad", "text": "Ich warte auf dem Bus."}]
    elif typ == "find_bug":
        code = "Ich warte auf dem Bus."
        lines[3]["text"] = "dem"
        data["bug_line"] = "w3"
        options = [{"id": "ok", "line_id": "w3", "text": "den"},
                   {"id": "bad", "line_id": "w3", "text": "dem"}]
    else:
        options = []
    data["options"] = options
    row = {"id": "de-tutor-test", "template_id": "de-test", "topic": "conditions", "tier": 1,
           "type": typ, "code": code, "solution_code": TARGET, "expected_output": "",
           "prompt": "Tôi đang đợi xe buýt.", "prompt_en": "I'm waiting for the bus.",
           "hints": ["Xem giới từ và cách."] * 3, "hints_en": ["Check the preposition and case."] * 3,
           "explanation": "warten auf + Akkusativ.", "explanation_en": "warten auf takes the accusative.",
           "data": data}
    monkeypatch.setattr(bank, "get_puzzle", lambda pid: row)
    return row


def answer(puzzle, correct=True, reveal=False):
    if puzzle["type"] == "parsons":
        ids = ["w0", "w1", "w2", "w3", "w4"] if correct else ["w0", "w2", "w3", "w4", "w1"]
        return {"order": [{"line_id": item, "indent": 0} for item in ids], "reveal": reveal}
    return {"option_id": "ok" if correct else "bad", "reveal": reveal}


@pytest.mark.parametrize("lang", ["vi", "en"])
@pytest.mark.parametrize("task", ["coach", "explain", "debrief", "misaki_chat", "misaki_puzzle"])
def test_german_prompts_and_tools_selected_by_content(task, lang):
    req = tutor_prompts.build_request({"task": task, "lang": lang, "context": {}}, tutor_prompts.DEFAULT_MODEL)
    prompt = req["systemInstruction"]["parts"][0]["text"]
    assert "tiếng Đức" in prompt and "Python" not in prompt
    assert "A1" in prompt and "A2" in prompt
    if task == "misaki_chat":
        tools = req["tools"][0]["functionDeclarations"]
        assert tools == tutor_prompts.CHAT_TOOLS
        assert "make_puzzle" in {tool["name"] for tool in tools}


@pytest.mark.parametrize("topic", misaki.TOPICS)
def test_practice_intent_uses_german_bank(topic):
    raw={"type":"rescue","mode":"practice","level":"intermediate","focus_topic":topic}
    action=misaki.validate_action(raw)
    assert action == raw
    reply=misaki.validate_chat_reply({"function_calls":[{"name":"rescue","args":{
        "text":"Luyện cùng chủ đề nhé.","mood":"happy",**{k:v for k,v in raw.items() if k != "type"}}}]})
    assert reply["action"] == action


@pytest.mark.parametrize("text,topic", [("Mạo từ", "variables"), ("Cách và giới từ", "conditions"),
                                       ("Động từ", "loops"), ("Trật tự câu", "functions")])
def test_canned_german_topics_offer_practice(text, topic):
    reply = misaki.canned_chat([{"role": "user", "text": text}], {"level": "beginner"})
    assert reply["action"] == {"type": "rescue", "mode": "practice", "level": "beginner", "focus_topic": topic}
    assert "Python" not in reply["text"]


def test_rows_recommendation_and_safety(client):
    reply = client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": "Nên chơi gì?"}],
                                               "context": {"level": "beginner"}}).json()
    assert reply["action"] == {"type": "rows", "level_id": "d1"}
    assert misaki.rows_level_ids() == {"d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18", "d19"}
    assert misaki.validate_action({"type": "rows", "level_id": "r1"}) is None
    assert misaki.chat([{"role": "user", "text": "I want to die"}], None, None)["source"] == "safety"
    for text in ("Hi", "something unrelated"):
        assert "Python" not in misaki.canned_chat([{"role": "user", "text": text}])["text"]


@pytest.fixture
def feedback(monkeypatch):
    calls = []
    def capture(task, context, fallback, **kwargs):
        calls.append((task, context))
        return {"text": fallback, "source": "canned"}
    monkeypatch.setattr(tutor, "feedback", capture)
    return calls


def assert_evidence(context):
    assert {"sentence", "error_group", "message", "phrases", "goal", "verb_frame"} <= context.keys()
    assert context["goal"] == GOAL
    assert context["verb_frame"] and "code" not in context and "trace" not in context


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_rescue_tutor_evidence(client, puzzle, feedback, lang):
    url = f"/api/puzzle/{puzzle['id']}"
    response = client.post(url + "/explain?coach=true", json=answer(puzzle, False), headers={"X-Lang": lang})
    assert response.status_code == 200
    task, context = feedback[-1]
    assert task == "coach"
    assert_evidence(context)
    assert context["sentence"] and context["error_group"] and context["phrases"]
    assert context["solution"] is None and "expected" not in context
    if puzzle["type"] != "parsons":
        assert "'den'" not in context["message"]
    response = client.post(url + "/explain?coach=true", json=answer(puzzle, False, True), headers={"X-Lang": lang})
    assert response.status_code == 200 and feedback[-1][0] == "explain"
    assert feedback[-1][1]["solution"] == TARGET
    assert client.get(url + "/hint?level=1&coach=true", headers={"X-Lang": lang}).status_code == 200
    assert_evidence(feedback[-1][1])
    # Debrief uses checked attempts, including their actual sentence and phrase evidence.
    response = client.post("/api/rescue/debrief", json={"level": "beginner", "mode": "rescue", "end_reason": "nofit",
        "wrong": [{"puzzle_id": puzzle["id"], "kind": "rescue", **answer(puzzle, False)}],
        "right": [{"puzzle_id": puzzle["id"], "kind": "rescue", **answer(puzzle)}]}, headers={"X-Lang": lang})
    assert response.status_code == 200
    assert feedback[-1][0] == "debrief"
    assert_evidence(feedback[-1][1]["mistakes"][0])
    assert_evidence(feedback[-1][1]["correct_attempts"][0])
    assert feedback[-1][1]["mistakes"][0]["solution"] is None


@pytest.mark.parametrize("lang", ["vi", "en"])
@pytest.mark.parametrize("lid", ["d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18", "d19"])
def test_satz_coach_and_review(client, feedback, lang, lid):
    lv = rows.get_level(lid)
    good, bad = rows.canonical_rows(lv), rows.practice_rows(lv)
    for payload in ({"rows": bad}, {"rows": bad, "preview": True},
                    {"rows": good, "review": True, "previous_rows": bad}):
        response = client.post(f"/api/rows/levels/{lid}/hint?level=1", json=payload, headers={"X-Lang": lang})
        assert response.status_code == 200
        task, context = feedback[-1]
        assert context["lang"] == "de" and len(context["sentences"]) == lv["rows"]
        assert "code" not in context and "trace" not in context
        assert {"sentence", "error_group", "message", "phrases", "goal", "verb_frame"} <= context.keys()
        if payload.get("review"):
            assert task == "explain" and context["correct"] is True
            assert context["previous_attempt"]["correct"] is False
        else:
            assert task == "coach" and context["error_group"]


@pytest.mark.parametrize("configured,limit", [(True, "500"), (False, "500"), (True, "0")])
def test_german_rescue_sentence_tickets(client, monkeypatch, puzzle, configured, limit):
    if configured:
        monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", limit)
    url = f"/api/puzzle/{puzzle['id']}/answer"
    assert "sentence_voice" not in client.post(url, json=answer(puzzle, False)).json()
    for payload in (answer(puzzle), answer(puzzle, False, True)):
        reply = client.post(url, json=payload).json()
        if configured and limit != "0":
            voice = reply["sentence_voice"]
            assert voice["transcript"] == TARGET and voice["lang"] == "de"
            assert misaki_voice.read_ticket(voice["ticket"]) == {"text": TARGET, "lang": "de"}
        else:
            assert "sentence_voice" not in reply


@pytest.mark.parametrize("configured,limit", [(True, "500"), (False, "500"), (True, "0")])
def test_satz_sentence_tickets_are_per_correct_row(client, monkeypatch, configured, limit):
    if configured:
        monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", limit)
    lv = rows.get_level("d1")
    for board in (rows.canonical_rows(lv), rows.practice_rows(lv)):
        result = client.post("/api/rows/levels/d1/run", json={"rows": board}).json()
        for sentence in result["sentences"]:
            if sentence["passed"] and configured and limit != "0":
                target = lv["sentences"][sentence["row"]]["target"]
                assert misaki_voice.read_ticket(sentence["sentence_voice"]["ticket"]) == {"text": target, "lang": "de"}
            else:
                assert "sentence_voice" not in sentence


@pytest.mark.parametrize("lang", ["de", "vi", "en"])
def test_ticket_language_reaches_mocked_tts(client, monkeypatch, lang):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x01" * 480)
    calls = []
    def post(url, **kwargs):
        calls.append(kwargs["json"])
        import httpx
        return httpx.Response(200, request=httpx.Request("POST", url), json={"steps": [{
            "type": "model_output", "content": [{"type": "audio", "data": base64.b64encode(buffer.getvalue()).decode()}]}]})
    monkeypatch.setattr(tutor.httpx, "post", post)
    voice = misaki_voice.issue(TARGET, lang)
    response = client.post("/api/misaki/voice", json={"ticket": voice["ticket"], "text": "client text", "lang": "en"})
    assert response.status_code == 200 and response.content == buffer.getvalue()
    request = calls[-1]
    part = request["input"][0]["content"][0]
    assert part["text"] == TARGET
    assert "German pronunciation" in part["annotations"][0]["style"]
    assert request["generation_config"]["speech_config"] == [{"voice": "Leda"}]
    if lang != "de":
        assert ("Vietnamese" if lang == "vi" else "English") in part["annotations"][0]["style"]
    tampered = voice["ticket"].replace(f".{lang}.", ".ja.")
    assert client.post("/api/misaki/voice", json={"ticket": tampered}).status_code == 403


def test_chat_reply_speech_keeps_german_pronunciation(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts")
    monkeypatch.setattr(tutor, "ask_json", lambda *args, **kwargs: {
        "text": "Sau auf ở đây dùng Akkusativ: Ich warte auf den Bus.", "mood": "happy", "source": "ai", "action": None})
    reply = client.post("/api/misaki/chat", json={"messages": [{"role": "user", "text": "giải thích"}], "voice": True}).json()
    speech = misaki_voice.read_ticket(reply["voice"]["ticket"])
    assert speech["lang"] == "vi" and speech["text"] == reply["text"]
    request = tutor_prompts.build_voice_request({"context": speech})
    part = request["input"][0]["content"][0]
    assert part["text"] == reply["text"]
    assert "pronunciation" not in part["text"] and "Speak only" not in part["text"]
    assert part["annotations"] == [{"type": "speech_metadata", "style":
        "pronounce German words and sentences with German pronunciation; speak the rest in Vietnamese"}]


def test_german_stream_preserves_language_on_tts_fallback(client, monkeypatch):
    import httpx
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts")
    requests = []
    real_client = httpx.AsyncClient
    def upstream(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(429)
        events = [{"event_type": "step.delta", "delta": {
            "type": "audio", "mime_type": "audio/l16", "data": "AAECAw=="}},
            {"event_type": "interaction.completed"}]
        return httpx.Response(200, text="".join(f"data: {json.dumps(event)}\n\n" for event in events))
    monkeypatch.setattr(tutor.httpx, "AsyncClient",
                        lambda **opts: real_client(transport=httpx.MockTransport(upstream), **opts))
    ticket = misaki_voice.issue(TARGET, "de")["ticket"]
    response = client.post("/api/misaki/voice", json={"ticket": ticket, "stream": True})
    assert response.status_code == 200 and response.content == b"\0\1\2\3"
    assert len(requests) == 2
    assert all(req["input"] == [{"type": "user_input", "content": [{
        "type": "text", "text": TARGET,
        "annotations": [{"type": "speech_metadata", "style": "natural German pronunciation"}],
    }]}] for req in requests)
    assert tutor.stats()["calls_today"] == 1


def test_existing_unexpired_voice_ticket_remains_readable(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-tts")
    payload = f"{int(time.time()) + 60}.{base64.urlsafe_b64encode(TARGET.encode()).decode()}"
    ticket = f"{payload}.{misaki_voice._signature(b'test-tts', payload)}"
    assert misaki_voice.read_ticket(ticket) == {"text": TARGET}
