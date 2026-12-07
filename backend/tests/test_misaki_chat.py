'Chat with Misaki (docs/misaki.md): /api/misaki/chat and /api/misaki/puzzle.'
import json
import re

import httpx
import pytest

from app import bank, custom, misaki, misaki_voice, rows, tutor

CHAT = "/api/misaki/chat"
PUZZLE = "/api/misaki/puzzle"


def say(text, history=()):
    # Text-only requests remain compatible; separate tests cover the spoken default.
    return {"messages": [*history, {"role": "user", "text": text}], "voice": False}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(custom, "DB_PATH", tmp_path / "custom.sqlite")
    custom.reset_rate_limits()
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", raising=False)
    yield
    custom.reset_rate_limits()


@pytest.fixture
def ai(monkeypatch):
    'Configure the tutor. ``ai.reply[task]`` is what the fake webhook answers; ``ai.calls`` the payloads sent.'
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test/hook")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")

    class Fake:
        calls: list = []
        reply: dict = {}

    fake = Fake()
    fake.calls, fake.reply = [], {}

    def request(url, payload, *, timeout):
        body = json.loads(payload)
        fake.calls.append(body)
        out = fake.reply.get(body["task"])
        if isinstance(out, Exception):
            raise out
        out = out if out is not None else {"text": 'Chào bạn!', "mood": "happy", "action": None}
        if body["task"] != "misaki_chat" or not isinstance(out, dict) or "action" not in out:
            return out
        action = out["action"]
        args = {k: v for k, v in out.items() if k != "action"}
        name = action.get("type") if isinstance(action, dict) else "reply" if action is None else action
        if isinstance(action, dict):
            args.update({k: v for k, v in action.items() if k != "type"})
        return {"function_calls": [{"name": name, "args": args}]}

    monkeypatch.setattr(tutor, "request_tutor", request)
    return fake


# --------------------------------------------------------------------------- validation


BAD_CHAT = [
    {"messages": []},
    {},
    {"messages": [{"role": "user", "text": "x"}] * 13},
    {"messages": [{"role": "user", "text": "hi"}, {"role": "misaki", "text": "hello"}]},
    {"messages": [{"role": "user", "text": ""}]},
    {"messages": [{"role": "user", "text": '   '}]},
    {"messages": [{"role": "user", "text": "x" * 501}]},
    {"messages": [{"role": "teacher", "text": "hi"}]},
    {"messages": [{"role": "user", "text": "hi"}], "context": {"level": "expert"}},
    {"messages": [{"role": "user", "text": "hi"}], "context": {"weak_topics": ["loops"] * 5}},
    {"messages": [{"role": "user", "text": "hi"}], "context": {"weak_topics": ["magic"]}},
    {"messages": [{"role": "user", "text": "hi"}], "context": {"puzzle_request": "unknown"}},
]


@pytest.mark.parametrize("body", BAD_CHAT)
def test_chat_validation_is_422(client, body):
    assert client.post(CHAT, json=body).status_code == 422


def test_chat_limits_accept_the_edges(client):
    history = [{"role": "misaki" if n % 2 == 0 else "user", "text": "x" * 500} for n in range(11)]
    body = {"messages": [*history, {"role": "user", "text": "y" * 500}],
            "context": {"level": "easy", "weak_topics": ["loops", "functions", "variables", "conditions"]}}
    assert len(body["messages"]) == 12
    assert client.post(CHAT, json=body).status_code == 200
    assert client.post(CHAT, json={"messages": [{"role": "user", "text": "a"}]}).status_code == 200


# --------------------------------------------------------------------------- safety (spec section 5)


@pytest.mark.parametrize('text, lang, needle', [
    ('Mình muốn tự tử', "vi", 'Tổng đài quốc gia bảo vệ trẻ em 111'),
    ('minh muon chet', "vi", 'Tổng đài quốc gia bảo vệ trẻ em 111'),
    ('Bố đánh đập mình mỗi ngày', "vi", "111"),
    ('tôi bị xâm hại', "vi", "111"),
    ('I want to die', "en", 'child helpline'),
    ('i dont want to live anymore', "en", 'child helpline'),
    ('sometimes I hurt myself', "en", 'trusted adult'),
])
def test_crisis_phrase_gets_the_fixed_reply_without_a_tutor_call(client, ai, text, lang, needle):
    r = client.post(CHAT, json=say(text), headers={"X-Lang": lang})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "safety" and body["mood"] == "worried" and body["action"] is None
    assert needle in body["text"]
    assert ai.calls == []
    assert tutor.stats()["calls_today"] == 0


def test_crisis_check_only_looks_at_the_last_user_message_and_ignores_slow_vietnamese(client, ai):
    old = [{"role": "user", "text": 'tự tử'}, {"role": "misaki", "text": "..."}]
    assert client.post(CHAT, json=say('đi từ từ thôi', old)).json()["source"] == "ai"
    assert client.post(CHAT, json=say('hãy giải thích từ từ nhé')).json()["source"] == "ai"
    assert misaki.is_crisis('tu tu') is True  # no accents: cannot tell, so be kind


def test_safety_applies_even_when_the_tutor_is_off(client):
    assert client.post(CHAT, json=say('kill myself')).json()["source"] == "safety"


# --------------------------------------------------------------------------- AI replies are cleaned


def test_ai_reply_is_returned_with_source_ai(client, ai):
    ai.reply["misaki_chat"] = {"text": 'Động từ đứng sau chủ ngữ.', "mood": "thinking",
                               "action": {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}}
    r = client.post(CHAT, json=say('Mình hay sai động từ',
                                   [{"role": "misaki", "text": 'Chào bạn!'}]) | {"context": {"level": "easy", "weak_topics": ["loops"]}})
    assert r.json() == {"text": 'Động từ đứng sau chủ ngữ.', "source": "ai", "mood": "thinking",
                        "action": {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}}
    sent = ai.calls[0]
    assert sent["task"] == "misaki_chat" and sent["lang"] == "vi"
    assert sent["context"]["messages"][-1] == {"role": "user", "text": 'Mình hay sai động từ'}
    assert sent["context"]["rows_levels"] == sorted(rows.load_levels())
    assert sent["context"]["learner"] == {"level": "easy", "weak_topics": ["loops"]}


@pytest.mark.parametrize("action", [
    {"type": "rows", "level_id": "zz9"},
    {"type": "rows"},
    {"type": "pvp_training", "misaki": 9},
    {"type": "pvp_training", "misaki": "2"},
    {"type": "pvp_training", "misaki": True},
    {"type": "rescue", "mode": "hard", "level": "easy", "focus_topic": None},
    {"type": "rescue", "mode": "rescue", "level": "god", "focus_topic": None},
    {"type": "rescue", "mode": "rescue", "level": "easy", "focus_topic": "magic"},
    {"type": "make_puzzle", "topic": "magic", "idea": ""},
    {"type": "make_puzzle", "topic": "loops", "idea": "x" * 201},
    {"type": "delete_account"},
    {"type": "open_url", "url": "https://evil.example"},
    "make_puzzle", ["skills"], 7, {},
])
def test_invalid_tool_falls_back_instead_of_publishing_its_message(client, ai, action):
    ai.reply["misaki_chat"] = {"text": 'Thử cái này nhé.', "mood": "happy", "action": action}
    body = client.post(CHAT, json=say("hello")).json()
    assert body["source"] == "canned" and body["text"] != 'Thử cái này nhé.' and body["action"] is None


@pytest.mark.parametrize('lang, request_text, reply_text, action', [
    ("vi", 'Mình hay sai động từ',
     'Bạn bấm nút bên dưới để luyện tập nhé.', {"type": "rescue", "mode": "practice"}),
    ("en", 'I keep getting verbs wrong', "Let's practice articles.",
     {"type": "rescue", "mode": "practice", "level": "easy", "focus_topic": "variables"}),
    ("en", 'I keep getting verbs wrong', 'Try a puzzle about articles.',
     {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'variables'}),
])
def test_unusable_button_recommendation_falls_back_to_the_requested_topic(client, ai, lang, request_text, reply_text, action):
    ai.reply["misaki_chat"] = {"text": reply_text, "mood": "happy", "action": action}
    request = say(request_text) | {"context": {"level": "easy", "weak_topics": ["variables"]}}
    body = client.post(CHAT, json=request, headers={"X-Lang": lang}).json()
    assert body["source"] == "canned"
    assert body["action"] == {'type': 'rescue', 'mode': 'practice', 'level': 'easy', 'focus_topic': 'loops'}
    assert ("verbs" if lang == "en" else 'động từ') in body["text"].lower()


def test_explanation_without_a_button_still_passes(client, ai):
    reply = {"text": 'The stop value of `range` is excluded.', "mood": "thinking", "action": None}
    ai.reply["misaki_chat"] = reply
    response = client.post(CHAT, json=say('How do verbs work?'), headers={"X-Lang": "en"})
    assert response.json() == {**reply, "source": "ai"}


def test_voice_is_on_demand_and_requires_a_valid_ticket(client, ai, monkeypatch):
    import base64
    import io
    import wave

    text = 'Try changing the stop in `range(4)`.'
    ai.reply["misaki_chat"] = {"text": text, "mood": "thinking", "action": None}
    request = {**say('How do verbs work?'), "voice": True}
    voice = client.post(CHAT, json=request, headers={"X-Lang": "en"}).json()["voice"]
    ticket = voice["ticket"]
    assert [call["task"] for call in ai.calls] == ["misaki_chat"]
    evidence = io.BytesIO()
    with wave.open(evidence, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", 'not compressed'))
        wav.writeframes(b"\x00\x01" * 480)
    clip = evidence.getvalue()
    ai.reply["misaki_voice"] = {"audio": base64.b64encode(clip).decode()}
    endpoint = "/api/misaki/voice"
    bad_ticket = ticket[:-1] + ("0" if ticket[-1] != "0" else "1")
    assert client.post(endpoint, json={"ticket": bad_ticket}).status_code == 403
    assert len(ai.calls) == 1
    response = client.post(endpoint, json={"ticket": ticket})
    assert response.status_code == 200 and response.content == clip
    assert response.headers["content-type"] == "audio/wav"
    assert ai.calls[-1]["context"] == {"text": 'Try changing the stop in range(4).', "lang": "en"}
    assert client.post(endpoint, json={"ticket": ticket, "stream": True}).content == clip

    request_tutor = tutor.request_tutor
    attempts = []

    def temporarily_throttled(url, payload, *, timeout):
        attempts.append(json.loads(payload)["context"])
        return {"status": 429} if len(attempts) == 1 else request_tutor(url, payload, timeout=timeout)

    monkeypatch.setattr(tutor, "request_tutor", temporarily_throttled)
    misaki_voice.clear_cache()  # bypass the WAV replay cache so this exercises the 429 fallback path
    assert client.post(endpoint, json={"ticket": ticket}).content == clip
    assert attempts == [{"text": 'Try changing the stop in range(4).', "lang": "en"},
                        {"text": 'Try changing the stop in range(4).', "lang": "en", "fallback": True}]


def test_voice_stream_relays_pcm_and_uses_the_shared_quota(client, ai, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "stream-test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "1")
    requests = []
    real_client = httpx.AsyncClient

    def upstream(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.headers["x-goog-api-key"] == "stream-test"
        if len(requests) == 1:
            return httpx.Response(429)
        events = [
            {"event_type": "step.delta", "delta": {"type": "audio", "mime_type": "audio/l16", "data": "AAECAw=="}},
            {"event_type": "interaction.completed"},
        ]
        return httpx.Response(200, text="".join(f"data: {json.dumps(e)}\n\n" for e in events))

    monkeypatch.setattr(tutor.httpx, "AsyncClient",
                        lambda **options: real_client(transport=httpx.MockTransport(upstream), **options))
    ticket = misaki_voice.issue("Let's practice German!")["ticket"]
    body = {"ticket": ticket, "stream": True}
    endpoint = "/api/misaki/voice"
    assert client.post(endpoint, json={**body, "ticket": "invalid"}).status_code == 403
    response = client.post(endpoint, json=body)
    assert response.status_code == 200 and response.content == b"\0\1\2\3"
    assert response.headers["content-type"] == "application/octet-stream"
    assert [r["model"] for r in requests] == ["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]
    assert all(r["stream"] and r["generation_config"]["speech_config"] == [{"voice": "Leda"}] for r in requests)
    assert tutor.stats()["calls_today"] == 1 and tutor.stats()["ai_today"] == 1
    assert client.post(endpoint, json=body).status_code == 503
    assert len(requests) == 2 and not ai.calls


def test_safety_reply_does_not_offer_voice(client, ai):
    response = client.post(CHAT, json={**say('I want to die'), "voice": True}).json()
    assert response["source"] == "safety" and "voice" not in response
    assert not ai.calls


@pytest.mark.parametrize("site,voice_language,text,spoken", [
    ("en", "vi", 'A loop runs one step at a time.', 'Vòng lặp chạy từng bước một.'),
    ("vi", "en", 'Vòng lặp chạy từng bước một.', 'A loop runs one step at a time.'),
    ("en", "ja", 'A loop runs one step at a time.', "ループは一つずつ処理するよ。"),
])
def test_voice_language_changes_only_the_playback_transcript(client, ai, site, voice_language, text, spoken):
    ai.reply["misaki_chat"] = {"text": text, "speech_text": spoken, "mood": "happy", "action": None}
    request = {**say('Explain verbs'), "voice_language": voice_language, "voice": True}
    reply = client.post(CHAT, json=request, headers={"X-Lang": site}).json()
    assert ai.calls[-1]["lang"] == site
    assert ai.calls[-1]["context"]["voice_language"] == voice_language
    assert reply["source"] == "ai" and reply["text"] == text
    assert "speech_text" not in reply
    assert reply["voice"]["transcript"] == spoken
    assert misaki_voice.read_ticket(reply["voice"]["ticket"]) == {"text": spoken, "lang": voice_language}


def test_missing_translation_keeps_the_written_reply(client, ai):
    ai.reply["misaki_chat"] = {"text": "Let's practice German!", "mood": "happy", "action": None}
    reply = client.post(CHAT, json={**say("Hi"), "voice": True, "voice_language": "ja"},
                        headers={"X-Lang": "en"}).json()
    assert reply["source"] == "ai" and reply["text"] == "Let's practice German!"
    assert "voice" not in reply
    assert client.post(CHAT, json={**say("hi"), "voice_language": "jp"}).status_code == 422


def test_missing_spoken_translation_gets_a_voice_ticket(client, ai):
    text = 'You solved all four puzzles!'
    spoken = "四問とも正解だったよ！"
    ai.reply["misaki_chat"] = {"text": text, "mood": "happy", "action": None}
    ai.reply["misaki_voice_translation"] = {"text": spoken}
    reply = client.post(CHAT, json={**say('How did I do?'), "voice": True, "voice_language": "ja"},
                        headers={"X-Lang": "en"}).json()
    assert reply["text"] == text
    assert reply["voice"]["transcript"] == spoken
    assert [call["task"] for call in ai.calls] == ["misaki_chat", "misaki_voice_translation"]
    assert ai.calls[-1]["context"] == {"text": text, "voice_language": "ja"}


def test_missing_spoken_translation_can_wait_until_audio_is_requested(client, ai, monkeypatch):
    text = 'Try `mit dem Bus`.'
    spoken = '「`mit dem Bus`」を試してね。'
    ai.reply["misaki_chat"] = {"text": text, "mood": "happy", "action": None}
    ai.reply["misaki_voice_translation"] = {"text": spoken}
    synthesized = []

    def synthesize(speech, client):
        synthesized.append(speech)
        return b"test audio"

    monkeypatch.setattr(misaki_voice, "synthesize", synthesize)
    reply = client.post(CHAT, json={**say('How should I say it?'), "voice": True, "voice_language": "ja",
                                   "defer_voice_translation": True}, headers={"X-Lang": "en"}).json()
    assert reply["text"] == text and reply["voice"]["lang"] == "ja"
    assert [call["task"] for call in ai.calls] == ["misaki_chat"] and not synthesized

    audio = client.post("/api/misaki/voice", json={"ticket": reply["voice"]["ticket"]})
    assert audio.content == b"test audio"
    assert ai.calls[-1]["context"] == {"text": text, "voice_language": "ja"}
    assert synthesized == [{"text": spoken.replace("`", ""), "lang": "ja"}]


def test_button_decision_comes_from_the_tool_even_when_text_is_identical(client, ai):
    text = "Let's practice verbs."
    ai.reply["misaki_chat"] = {"function_calls": [{"name": "reply", "args": {"text": text, "mood": "happy", "type": "rescue", "focus_topic": "loops"}}]}
    assert client.post(CHAT, json=say('How do verbs work?'), headers={"X-Lang": "en"}).json()["action"] is None
    ai.reply["misaki_chat"] = {"function_calls": [{"name": "rescue", "args": {
        "text": text, "mood": "happy", "type": "reply", "focus_topic": "loops", "mode": "practice", "level": "standard",
    }}]}
    body = client.post(CHAT, json=say('Make a puzzle about verbs'), headers={"X-Lang": "en"}).json()
    assert body["text"] == text and body["action"] == {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}


def test_old_webhook_without_native_call_uses_authored_fallback(client, ai):
    ai.reply["misaki_chat"] = {"text": "Let's practice articles, just click the button below.", "mood": "happy"}
    body = client.post(CHAT, json=say('I keep getting verbs wrong'), headers={"X-Lang": "en"}).json()
    assert body["source"] == "canned" and body["action"]["focus_topic"] == "loops"


def test_only_repeat_offer_tool_reuses_the_immediately_previous_action(client, ai):
    offer = {"role": "misaki", "text": 'Shall we practice verbs?'}
    action = {"type": "rescue", "mode": "practice", "level": "easy", "focus_topic": "loops"}
    body = say('yes please', [offer]) | {"context": {"previous_action": action}}
    headers = {"X-Lang": "en"}
    ai.reply["misaki_chat"] = {"text": 'Of course!', "mood": "happy", "action": None}
    assert client.post(CHAT, json=body, headers=headers).json()["action"] is None
    assert ai.calls[-1]["context"]["previous_action"] == action
    body["messages"][-1]["text"] = "I'm up for that one."
    ai.reply["misaki_chat"] = {"text": "Let's practice together!", "mood": "happy",
                               "action": {"type": "repeat_offer", "topic": "variables"}}
    reply = client.post(CHAT, json=body, headers=headers).json()
    assert reply["source"] == "ai" and reply["action"] == action
    body["messages"].insert(1, {"role": "user", "text": "actually, what's next?"})
    assert client.post(CHAT, json=body, headers=headers).json()["action"] is None
    assert "previous_action" not in ai.calls[-1]["context"]


def test_requested_follow_up_falls_back_to_playable_puzzle_on_checked_topic(client, ai):
    ai.reply["misaki_chat"] = {"text": 'Want to try another?', "mood": "happy", "action": None}
    set_view = {}
    puzzle, correct, _ = _prediction_answers(set_view)
    body = _review_request(set_view, puzzle, correct)
    body["context"]["puzzle_request"] = "follow_up"
    body["messages"][-1]["text"] = 'One more, please.'
    reply = client.post(CHAT, json=body, headers={"X-Lang": "en"}).json()
    assert reply["source"] == "canned" and reply["action"] == {"type": "make_puzzle", "topic": "loops", "idea": ""}
    assert ai.calls[-1]["context"]["puzzle_request"] == "follow_up"


def test_typed_request_uses_follow_up_tool_with_the_checked_topic(client, ai):
    headers = {"X-Lang": "en"}
    set_view = {}
    puzzle, correct, _ = _prediction_answers(set_view)
    body = _review_request(set_view, puzzle, correct)
    body["messages"][-1]["text"] = 'Could you tweak the exercise I just solved?'
    ai.reply["misaki_chat"] = {"text": "Let's practice conjugation.", "mood": "happy",
                               "action": {"type": "follow_up_puzzle", "idea": 'Practice du and ihr.', "topic": "variables"}}
    reply = client.post(CHAT, json=body, headers=headers).json()
    assert reply["source"] == "ai"
    assert reply["action"] == {"type": "make_puzzle", "topic": "loops", "idea": "Practice du and ihr."}
    body.pop("context")
    assert client.post(CHAT, json=body, headers=headers).json()["action"] is None


def test_valid_actions_pass_with_only_their_own_fields(client, ai):
    first_level = sorted(rows.load_levels())[0]
    cases = [
        ({"type": "rows", "level_id": first_level, "extra": "x"}, {"type": "rows", "level_id": first_level}),
        ({"type": "rescue", "mode": "practice", "level": "easy", "focus_topic": "loops", "hack": 1},
         {"type": "rescue", "mode": "practice", "level": "easy", "focus_topic": "loops"}),
        ({"type": "rescue", "mode": "rescue", "level": "standard", "focus_topic": ""},
         {"type": "rescue", "mode": "rescue", "level": "standard", "focus_topic": None}),
        ({"type": "practice_tray", "level": "x"}, {"type": "practice_tray"}),
        ({"type": "skills"}, {"type": "skills"}),
        ({"type": "pvp_training", "misaki": 3}, {"type": "pvp_training", "misaki": 3}),
        ({"type": "make_puzzle", "topic": "variables", "idea": "articles", "extra": 1},
         {"type": "make_puzzle", "topic": "variables", "idea": "articles"}),
        ({'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'functions'}, {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'functions'}),
    ]
    for n, (given, expected) in enumerate(cases):
        ai.reply["misaki_chat"] = {"text": f"Ok {n}", "mood": "happy", "action": given}
        assert client.post(CHAT, json=say(f"hello {n}")).json()["action"] == expected


def test_rows_level_ids_come_from_the_rows_module(client, ai, monkeypatch):
    monkeypatch.setattr(rows, "_cache", {"only1": {"id": "only1"}})
    ai.reply["misaki_chat"] = {"text": "Ok", "mood": "happy", "action": {"type": "rows", "level_id": "d1"}}
    assert client.post(CHAT, json=say("a")).json()["action"] is None
    ai.reply["misaki_chat"] = {"text": "Ok2", "mood": "happy", "action": {"type": "rows", "level_id": "only1"}}
    assert client.post(CHAT, json=say("b")).json()["action"] == {"type": "rows", "level_id": "only1"}


@pytest.mark.parametrize("mood", ["furious", "", None, 5, 'HAPPY ', ["happy"]])
def test_mood_is_normalised(client, ai, mood):
    ai.reply["misaki_chat"] = {"text": f"Hi {mood!r}", "mood": mood, "action": None}
    expected = "happy" if mood == 'HAPPY ' else "neutral"
    assert client.post(CHAT, json=say("hello")).json()["mood"] == expected


def test_urls_are_stripped_and_text_is_capped(client, ai):
    ai.reply["misaki_chat"] = {
        "text": 'Xem https://evil.example/x?a=1 và www.bad.vn hoặc evil.com/path nhé, `range(3)` ok.',
        "mood": "happy", "action": {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}}
    body = client.post(CHAT, json=say("a")).json()
    assert "http" not in body["text"] and "www" not in body["text"] and "evil" not in body["text"]
    assert "`range(3)`" in body["text"]
    assert body["action"]["mode"] == "practice"
    ai.reply["misaki_chat"] = {"text": "a" * 2400, "mood": "happy", "action": None}
    assert len(client.post(CHAT, json=say("b")).json()["text"]) == 600


@pytest.mark.parametrize("bad", [
    {"mood": "happy"}, {"text": ""}, {"text": '   '}, {"text": 5}, {"text": "https://only.url"}, {"text": ["a"]}])
def test_unusable_ai_text_falls_back_to_canned(client, ai, bad):
    ai.reply["misaki_chat"] = bad
    body = client.post(CHAT, json=say('động từ')).json()
    assert body["source"] == "canned" and body["action"]["type"] == "rescue"


def test_non_object_reply_and_timeout_fall_back_to_canned(client, ai):
    ai.reply["misaki_chat"] = httpx.ReadTimeout("slow")
    assert client.post(CHAT, json=say("hello")).json()["source"] == "canned"
    ai.reply["misaki_chat"] = ValueError('not an object')
    assert client.post(CHAT, json=say('hello 2')).json()["source"] == "canned"


def test_chat_replies_are_cached_per_language(client, ai):
    for _ in range(2):
        client.post(CHAT, json=say("same"))
    assert len(ai.calls) == 1
    client.post(CHAT, json=say("same"), headers={"X-Lang": "en"})
    assert [c["lang"] for c in ai.calls] == ["vi", "en"]


# --------------------------------------------------------------------------- canned Misaki (spec section 4)


@pytest.mark.parametrize('text, lang, expected', [
    ('Mình hay sai động từ', "vi", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}),
    ('minh khong hieu dong tu', "vi", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}),
    ('I always get verbs wrong', "en", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}),
    ('verbs are confusing', "en", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'loops'}),
    ('trật tự câu là gì vậy', "vi", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'functions'}),
    ('how does word order work', "en", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'functions'}),
    ('cách và giới từ', "vi", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'conditions'}),
    ('explain cases', "en", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'conditions'}),
    ('mạo từ là gì', "vi", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'variables'}),
    ('what is an article', "en", {'type': 'rescue', 'mode': 'practice', 'level': 'standard', 'focus_topic': 'variables'}),
    ('cho mình luyện tập động từ', "vi",
     {"type": "rescue", "mode": "practice", "level": "standard", "focus_topic": "loops"}),
    ('practice word order please', "en",
     {"type": "rescue", "mode": "practice", "level": "standard", "focus_topic": "functions"}),
    ('Mình chán quá', "vi", {"type": "pvp_training", "misaki": 1}),
    ("I'm bored", "en", {"type": "pvp_training", "misaki": 1}),
    ('what if I am so bored', "en", {"type": "pvp_training", "misaki": 1}),
    ('khó quá', "vi", {"type": "practice_tray"}),
    ('sai hoài luôn', "vi", {"type": "practice_tray"}),
    ("I'm stuck", "en", {"type": "practice_tray"}),
    ('this is too hard', "en", {"type": "practice_tray"}),
    ('xin chào', "vi", None),
    ('hello there', "en", None),
])
def test_canned_misaki_keywords(client, text, lang, expected):
    r = client.post(CHAT, json=say(text), headers={"X-Lang": lang})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "canned" and body["action"] == expected
    assert body["mood"] in misaki.MOODS and 0 < len(body["text"]) <= 600


def test_canned_text_follows_the_request_language(client):
    vi = client.post(CHAT, json=say('chán quá')).json()["text"]
    en = client.post(CHAT, json=say("bored"), headers={"X-Lang": "en"}).json()["text"]
    assert "Chán" in vi and "bored" in en.lower() and vi != en
    vi_hello = client.post(CHAT, json=say('xin chào')).json()["text"]
    en_hello = client.post(CHAT, json=say("hello"), headers={"X-Lang": "en"}).json()["text"]
    assert "Chào" in vi_hello or 'Xin chào' in vi_hello
    assert "Hi" in en_hello or "Hello" in en_hello


def test_canned_rescue_uses_the_context_level(client):
    body = client.post(CHAT, json={**say('practice verbs'), "context": {"level": "standard"}}).json()
    assert body["action"]["level"] == "standard"


# --- small talk and recommendations (canned, accent-insensitive, both languages)


def canned(client, text, lang, context=None, history=()):
    body = {**say(text, history), **({"context": context} if context else {})}
    r = client.post(CHAT, json=body, headers={"X-Lang": lang}).json()
    assert r["source"] == "canned" and r["mood"] in misaki.MOODS and 0 < len(r["text"]) <= 600
    return r


def ends_with_question(text):
    return text.rstrip().endswith("?")


@pytest.mark.parametrize('text, lang', [
    ("hi", "en"), ("Hello!", "en"), ('hey Misaki', "en"), ('good morning', "en"),
    ("chào", "vi"), ('xin chào', "vi"), ('Xin chao Misaki', "vi"), ("alo", "vi"),
])
def test_canned_greeting_is_warm_and_asks_a_question(client, text, lang):
    r = canned(client, text, lang)
    assert r["action"] is None and ends_with_question(r["text"])
    assert re.match('(Chào|Xin chào|Hi|Hello)[ !,]', r["text"])
    assert 'vướng chỗ nào' not in r["text"] and "troubling" not in r["text"]


@pytest.mark.parametrize('text, lang', [
    ('how are you', "en"), ('How are you today?', "en"), ('hows it going', "en"), ('hello, how are you?', "en"),
    ('bạn khỏe không', "vi"), ('ban khoe khong', "vi"), ('Bạn có khỏe không?', "vi"), ('dạo này sao rồi', "vi"),
    ('dao nay the nao', "vi"),
])
def test_canned_how_are_you_answers_in_character_and_asks_back(client, text, lang):
    r = canned(client, text, lang)
    assert r["action"] is None and ends_with_question(r["text"])
    assert r["text"].count("?") == 1
    if lang == "en":
        assert "I'm" in r["text"]
    else:
        assert "Mình" in r["text"]


@pytest.mark.parametrize('text, lang', [
    ("thanks", "en"), ('thank you!', "en"), ("thx", "en"), ('cảm ơn Misaki', "vi"), ('cam on nhieu', "vi"),
])
def test_canned_thanks_is_a_short_reply(client, text, lang):
    r = canned(client, text, lang)
    assert r["action"] is None and len(r["text"]) <= 100
    assert ("welcome" in r["text"].lower() or "glad" in r["text"].lower()) if lang == "en" else         ('Không có gì' in r["text"] or "vui" in r["text"])


@pytest.mark.parametrize('text, lang', [
    ('What should I play next?', "en"), ('what should i do now', "en"), ('any suggestions', "en"),
    ('whats next', "en"), ('recommend something', "en"),
    ('mình nên chơi gì', "vi"), ('nen choi gi tiep', "vi"), ('chơi gì tiếp nhỉ', "vi"), ('gợi ý cho mình đi', "vi"),
    ('làm gì tiếp đây', "vi"),
])
def test_what_to_play_with_weak_topics_is_a_focused_rescue_practice(client, text, lang):
    r = canned(client, text, lang, context={"level": "easy", "weak_topics": ["loops", "functions"]})
    assert r["action"] == {"type": "rescue", "mode": "practice", "level": "easy", "focus_topic": "loops"}
    assert ("động từ" if lang == "vi" else "verbs") in r["text"].lower()


@pytest.mark.parametrize('text, lang', [('what should I play next?', "en"), ('nên chơi gì nhỉ', "vi")])
def test_what_to_play_for_a_beginner_is_a_syntax_rows_level(client, text, lang):
    r = canned(client, text, lang, context={"level": "easy", "weak_topics": []})
    first = min(rows.load_levels().values(), key=lambda lv: lv["order"])
    assert r["action"] == {"type": "rows", "level_id": first["id"]}
    assert misaki.validate_action(r["action"]) == r["action"]
    assert (first["title_en"] if lang == "en" else first["title"]) in r["text"]


@pytest.mark.parametrize('context, level', [
    (None, "standard"), ({"level": "standard", "weak_topics": []}, "standard"),
])
def test_what_to_play_otherwise_is_code_rescue_at_the_learner_level(client, context, level):
    for text, lang in (('what should I play next?', "en"), ('nên chơi gì', "vi")):
        r = canned(client, text, lang, context=context)
        assert r["action"] == {"type": "rescue", "mode": "rescue", "level": level, "focus_topic": None}


def test_what_to_play_ignores_unknown_weak_topics_and_levels(client):
    r = canned(client, 'what should I play next', "en", context=None)
    assert r["action"]["type"] == "rescue" and r["action"]["level"] == "standard"
    assert misaki.canned_chat(say('what should I play')["messages"], {"level": "bogus", "weak_topics": ["nope"]})["action"] ==         {"type": "rescue", "mode": "rescue", "level": "standard", "focus_topic": None}


def test_topic_and_mood_rules_still_win_over_small_talk(client):
    assert canned(client, "hello, I'm bored", "en")["action"] == {"type": "pvp_training", "misaki": 1}
    assert canned(client, 'hi, verbs are hard', "en")["action"]["type"] == "rescue"
    assert canned(client, "thanks, I'm stuck", "en")["action"] == {"type": "practice_tray"}


def test_generic_catch_all_has_at_least_three_phrasings_and_rotates_without_repeating(client):
    assert len(misaki._catch_all()) >= 3
    for lang in ("vi", "en"):
        history, seen = [], []
        for turn in range(1, 9):
            r = canned(client, 'blah blah blah' if lang == "en" else 'linh tinh gi do', lang, history=history)
            assert r["action"] is None
            if seen:
                assert r["text"] != seen[-1], f"repeated back to back at turn {turn}"
            seen.append(r["text"])
            history = [*history, {"role": "user", "text": "blah"}, {"role": "misaki", "text": r["text"]}][-10:]
        assert len(set(seen)) >= 3


def test_catch_all_is_deterministic_and_skips_the_previous_reply():
    msgs = [{"role": "user", "text": "xyz"}]
    first = misaki.canned_chat(msgs)["text"]
    assert misaki.canned_chat(msgs)["text"] == first
    msgs2 = [{"role": "user", "text": "xyz"}, {"role": "misaki", "text": first}, {"role": "user", "text": "xyz"}]
    assert misaki.canned_chat(msgs2)["text"] != first
    # the history window can be full (12 messages): the previous reply is still avoided
    full = [{"role": "user" if i % 2 == 0 else "misaki", "text": "q" if i % 2 == 0 else first} for i in range(11)]
    full.append({"role": "user", "text": "xyz"})
    assert misaki.canned_chat(full)["text"] != first


@pytest.mark.parametrize("quota", ["limit", "busy", "client"])
def test_canned_when_the_tutor_is_busy_or_over_quota(client, ai, monkeypatch, quota):
    if quota == "limit":
        monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "0")
    elif quota == "client":
        monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", "0")
    else:
        monkeypatch.setattr(tutor._slots, "acquire", lambda blocking=True: False)
    body = client.post(CHAT, json=say('khó quá')).json()
    assert body["source"] == "canned" and body["action"] == {"type": "practice_tray"}
    assert ai.calls == []


# --------------------------------------------------------------------------- quota is shared with feedback


def test_chat_shares_the_tutor_quota_with_feedback(client, ai, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", "2")
    assert tutor.feedback("coach", {"n": 1}, "c")["source"] == "ai"
    assert client.post(CHAT, json=say("one")).json()["source"] == "ai"
    assert client.post(CHAT, json=say("two")).json()["source"] == "canned"          # the cap is reached
    assert tutor.feedback("coach", {"n": 2}, "c")["source"] == "canned"
    stats = tutor.stats()
    assert stats["calls_today"] == 2 and stats["ai_today"] == 2 and stats["fallback_today"] >= 2
    assert len(ai.calls) == 2
    assert {c["task"] for c in ai.calls} == {"coach", "misaki_chat"}


def test_per_client_quota_is_shared_too(client, ai, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", "2")
    headers = {"CF-Connecting-IP": "203.0.113.9"}
    assert tutor.feedback("coach", {"n": 1}, "c", client="203.0.113.9")["source"] == "ai"
    assert client.post(CHAT, json=say("a"), headers=headers).json()["source"] == "ai"
    assert client.post(CHAT, json=say("b"), headers=headers).json()["source"] == "canned"
    assert client.post(CHAT, json=say("b"), headers={"CF-Connecting-IP": "198.51.100.1"}).json()["source"] == "ai"


def test_ask_json_returns_the_validated_dict_and_a_dict_fallback(monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test/hook")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    replies = [{"a": 1, "junk": 2}, {"junk": 3}]
    monkeypatch.setattr(tutor, "request_tutor", lambda url, payload, *, timeout: replies.pop(0))

    def validate(raw):
        return {"a": raw["a"]}

    assert tutor.ask_json("t", {"n": 1}, {"a": 0}, validate) == {"a": 1, "source": "ai"}
    assert tutor.ask_json("t", {"n": 2}, {"a": 0}, validate) == {"a": 0, "source": "canned"}   # KeyError -> fallback
    assert tutor.ask_json("t", {"n": 1}, {"a": 0}, validate) == {"a": 1, "source": "ai"}       # cached, no new call
    assert tutor.stats()["calls_today"] == 2





def _prediction_answers(set_view=None):
    puzzle=bank.select_puzzle(kind="rescue",topic="loops",tier=1,level="standard",template_id="verben_context",exclude_ids=[],exclude_templates=[])
    options=puzzle["data"]["options"]
    return puzzle,next(o for o in options if o["correct"]),next(o for o in options if not o["correct"])


def _review_request(set_view, puzzle, *options):
    return say('What did I get right or wrong in your puzzles?') | {"context": {"puzzle_review": {
        "attempts": [{"puzzle_id": puzzle["id"], "option_id": opt["id"]} for opt in options],
    }}}


@pytest.mark.parametrize(("completed", "offered", "locked"), [
    ([], "d1", True), (["d1"], "d2", True), (["d1", "d2"], "d3", False),
])
def test_chat_recommends_a_playable_prerequisite_for_a_locked_rows_level(client, ai, completed, offered, locked, monkeypatch):
    ai.reply["misaki_chat"] = {"text": 'Try Count to three.', "mood": "happy", "action": {"type": "rows", "level_id": "d3"}}
    body = say('Open Satz Rows Level 3') | {"context": {"rows_completed": completed}}
    reply = client.post(CHAT, json=body, headers={"X-Lang": "en"}).json()
    assert reply["action"] == {"type": "rows", "level_id": offered}
    assert ('Level 3 is locked. Finish Level 2' in reply["text"]) is locked


def test_chat_uses_checked_wrong_and_correct_attempts_from_misakis_puzzle(client, ai):
    headers = {"X-Lang": "en"}
    set_view = {}
    puzzle, correct, wrong = _prediction_answers(set_view)
    ai.reply["misaki_chat"] = {"text": 'You got it right on your second try.', "mood": "happy", "action": None}
    body = _review_request(set_view, puzzle, wrong, correct)
    body["context"]["puzzle_review"]["attempts"][0].update(correct=True, expected_output="invented")
    response = client.post(CHAT, json=body, headers=headers)
    assert response.json()["source"] == "ai"
    first, second = ai.calls[-1]["context"]["puzzle_review"]
    assert first["puzzle_id"] == second["puzzle_id"] == puzzle["id"]
    assert first["correct"] is False and first["choice"] == wrong["text"]
    assert first["expected_output"] is None and first["actual_output"] is None and first["solution"] is None
    assert second["correct"] is True and second["choice"] == correct["text"]
    assert second["expected_output"] is None and second["solution"]


def test_review_without_ai_uses_the_players_choice_and_verified_output(client):
    headers = {"X-Lang": "en"}
    set_view = {}
    puzzle, correct, wrong = _prediction_answers(set_view)
    body = client.post(CHAT, json=_review_request(set_view, puzzle, wrong, correct), headers=headers).json()
    assert body["source"] == "canned" and body["action"] is None
    assert '1 correct, 1 incorrect' in body["text"]
    assert f"You chose `{wrong['text']}`" in body["text"] and correct["text"] in body["text"]


def test_review_ignores_unknown_ids_and_invalid_submissions(client,ai):
    puzzle,correct,wrong=_prediction_answers()
    body=_review_request({},puzzle,{"id":"missing"})
    body["context"]["puzzle_review"]["attempts"].append({"puzzle_id":"unknown","option_id":correct["id"]})
    body["context"]["puzzle_request"]="review"
    response=client.post(CHAT,json=body,headers={"X-Lang":"en"}).json()
    assert response["source"] == "canned" and "couldn't find a checked attempt" in response["text"]
    assert not ai.calls


def test_review_checks_the_players_sentence_order(client,ai):
    puzzle=bank.select_puzzle(kind="rescue",topic="loops",tier=1,level="standard",template_id="verben_parsons",exclude_ids=[],exclude_templates=[])
    attempts=[{"puzzle_id":puzzle["id"],"order":[{"line_id":l["id"],"indent":0} for l in puzzle["data"]["lines"]]},
              {"puzzle_id":puzzle["id"],"order":puzzle["data"]["solution"]}]
    body=say('Review my attempts') | {"context":{"puzzle_request":"review","puzzle_review":{"attempts":attempts}}}
    assert client.post(CHAT,json=body).status_code == 200
    first,retry=ai.calls[-1]["context"]["puzzle_review"]
    assert not first["correct"] and retry["correct"]
    assert first["solution"] is None and retry["solution"] == puzzle["solution_code"]


# --------------------------------------------------------------------------- reply language


def test_vietnamese_reply_to_an_english_learner_falls_back_to_the_authored_line(client, ai):
    ai.reply["misaki_chat"] = {"text": 'Chào bạn, Misaki ở đây để giúp bạn gỡ rối German nhé!', "mood": "happy",
                               "action": None}
    body = client.post(CHAT, json=say('hi misaki'), headers={"X-Lang": "en"}).json()
    assert body["source"] == "canned"
    assert not misaki.wrong_language(body["text"])
    assert ai.calls[0]["lang"] == "en"


def test_english_reply_to_an_english_learner_is_kept(client, ai):
    ai.reply["misaki_chat"] = {"text": 'Hi! What are you stuck on today? Maybe a café break first.', "mood": "happy",
                               "action": None}
    assert client.post(CHAT, json=say("hi"), headers={"X-Lang": "en"}).json()["source"] == "ai"


def test_vietnamese_reply_to_a_vietnamese_learner_is_kept(client, ai):
    ai.reply["misaki_chat"] = {"text": 'Chào bạn, mình giúp được gì nào?', "mood": "happy", "action": None}
    assert client.post(CHAT, json=say("chào"), headers={"X-Lang": "vi"}).json()["source"] == "ai"


@pytest.mark.parametrize("topic", misaki.TOPICS)
def test_every_authored_sentence_set_passes_the_creator(topic):
    assert len(misaki.AUTHORED[topic]) >= 3
    for text in misaki.AUTHORED[topic]:
        made = custom.create_set(text, "easy", "authored-check")
        assert made["topic"] == topic and len(made["sentences"]) in range(2, 5)
        assert len(made["puzzles"]) >= 3 and made["rows_level"]
        scene = custom.get_rows_level(made["rows_level"])
        assert rows.run_level(scene, rows.canonical_rows(scene))["passed"]


@pytest.mark.parametrize("topic", misaki.TOPICS)
@pytest.mark.parametrize("lang", ["vi", "en"])
def test_puzzle_without_ai_returns_creator_view_and_shared_set(client, topic, lang):
    response = client.post(PUZZLE, json={"topic": topic}, headers={"X-Lang": lang})
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"set", "source", "note"} and body["source"] == "canned"
    made = body["set"]
    assert made["text"] in misaki.AUTHORED[topic] and made["topic"] == topic
    assert set(made) == {"id", "topic", "text", "sentences", "puzzles", "rows_level", "skipped"}
    assert "from_misaki" not in made
    assert custom.misaki_puzzles(made["id"])
    shared = client.get(f"/api/custom/sets/{made['id']}", headers={"X-Lang": lang}).json()
    assert shared == {**made, "text": None, "sentences": None}
    assert ("Mình viết sẵn" if lang == "vi" else "I wrote") in body["note"]


def test_ai_sentences_go_through_creator_with_request_context(client, ai):
    text = "Ich trinke Kaffee.\nDu trinkst Tee."
    ai.reply["misaki_puzzle"] = {"sentences": text, "note": "Watch the verb endings."}
    body = client.post(PUZZLE, json={"topic": "loops", "idea": "du", "level": "easy"},
                       headers={"X-Lang": "en"}).json()
    assert body["source"] == "ai" and body["note"] == "Watch the verb endings."
    assert body["set"]["text"] == text and body["set"]["rows_level"]
    assert custom.misaki_puzzles(body["set"]["id"])
    assert ai.calls[0]["task"] == "misaki_puzzle"
    sent = dict(ai.calls[0]["context"])
    assert sent.pop("retrieved_context")
    assert sent == {"topic": "loops", "idea": "du", "level": "easy"}


@pytest.mark.parametrize("reply", [
    {"sentences": "Ich trinke Quux."}, {"sentences": "Ich trinkst Kaffee."},
    {"sentences": "print(1)"}, {"sentences": ""}, {"sentences": 5}, {},
    {"sentences": "x" * 2501}, {"sentences": "Ich trinke Kaffee.\n" * 5},
])
def test_bad_ai_sentences_fall_back_to_authored(client, ai, reply):
    ai.reply["misaki_puzzle"] = reply
    body = client.post(PUZZLE, json={"topic": "functions"}).json()
    assert body["source"] == "canned" and body["set"]["text"] in misaki.AUTHORED["functions"]
    assert len(ai.calls) == 1


@pytest.mark.parametrize("note", [None, "https://spam.example", "n" * 800])
def test_puzzle_note_is_cleaned_or_defaults(client, ai, note):
    ai.reply["misaki_puzzle"] = {"sentences": misaki.AUTHORED["variables"][0], "note": note}
    body = client.post(PUZZLE, json={"topic": "variables"}).json()
    assert body["source"] == "ai" and 0 < len(body["note"]) <= misaki.MAX_NOTE
    assert "http" not in body["note"]


@pytest.mark.parametrize("configured", [False, True])
def test_puzzle_rate_limit_passes_through(client, ai, monkeypatch, configured):
    if not configured:
        monkeypatch.setattr(tutor, "configured", lambda: False)
    monkeypatch.setattr(custom, "RATE_LIMIT", 1)
    ai.reply["misaki_puzzle"] = {"sentences": misaki.AUTHORED["loops"][0], "note": "ok"}
    assert client.post(PUZZLE, json={"topic": "loops"}).status_code == 200
    response = client.post(PUZZLE, json={"topic": "loops"}, headers={"X-Lang": "en"})
    assert response.status_code == 429 and "maximum" in response.json()["detail"]


def test_puzzle_uses_first_accepted_fallback_and_503_if_none_pass(client, monkeypatch):
    create = custom.create_set
    seen = []

    def reject_first(text, *args, **kwargs):
        seen.append(text)
        if len(seen) == 1:
            raise custom.CustomError("invalid", 422)
        return create(text, *args, **kwargs)

    monkeypatch.setattr(custom, "create_set", reject_first)
    assert client.post(PUZZLE, json={"topic": "loops"}).json()["source"] == "canned"
    assert len(seen) == 2 and seen[0] != seen[1]

    def reject_all(*args, **kwargs):
        raise custom.CustomError("invalid", 422)

    monkeypatch.setattr(custom, "create_set", reject_all)
    response = client.post(PUZZLE, json={"topic": "loops"}, headers={"X-Lang": "en"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Misaki couldn't come up with a puzzle right now. Please try again later."


@pytest.mark.parametrize("body", [{}, {"topic": "magic"}, {"topic": "loops", "idea": "x" * 201},
                                  {"topic": "loops", "level": "expert"}])
def test_puzzle_request_validation(client, body):
    assert client.post(PUZZLE, json=body).status_code == 422


@pytest.mark.parametrize("topic", misaki.TOPICS)
def test_make_puzzle_action_validation(topic):
    assert misaki.validate_action({"type": "make_puzzle", "topic": topic, "idea": "x" * 200, "extra": 1}) == {
        "type": "make_puzzle", "topic": topic, "idea": "x" * 200}
    assert misaki.validate_action({"type": "make_puzzle", "topic": topic}) == {
        "type": "make_puzzle", "topic": topic, "idea": ""}
    assert misaki.validate_action({"type": "make_puzzle", "topic": topic, "idea": 7}) is None


@pytest.mark.parametrize("text,weak,topic", [
    ("make me a puzzle about articles", [], "variables"),
    ("write an exercise about cases", [], "conditions"),
    ("viết câu đố về động từ", [], "loops"),
    ("tạo bài tập", ["variables"], "variables"),
    ("make me a puzzle", [], "functions"),
])
def test_canned_chat_offers_requested_custom_puzzle(client, text, weak, topic):
    body = say(text) | {"context": {"weak_topics": weak}}
    reply = client.post(CHAT, json=body).json()
    assert reply["action"] == {"type": "make_puzzle", "topic": topic, "idea": text}


def _custom_review(made, *attempts):
    return say("Review my attempts") | {"context": {"puzzle_request": "review", "puzzle_review": {
        "set_id": made["id"], "attempts": list(attempts)}}}


def test_misaki_set_review_rechecks_and_ignores_forged_attempts(client, ai):
    made = custom.create_set(misaki.AUTHORED["loops"][0], "standard", "test", from_misaki=True)
    puzzle = next(p for p in custom.misaki_puzzles(made["id"]).values() if p["type"] == "predict_output")
    right = next(o for o in puzzle["data"]["options"] if o["correct"])
    wrong = next(o for o in puzzle["data"]["options"] if not o["correct"])
    other = custom.create_set(misaki.AUTHORED["variables"][0], "standard", "test", from_misaki=True)
    body = _custom_review(made,
        {"puzzle_id": puzzle["id"], "option_id": wrong["id"], "correct": True, "solution": "FORGED"},
        {"puzzle_id": other["puzzles"][0]["id"], "option_id": "a"},
        {"puzzle_id": puzzle["id"], "option_id": "missing"},
        {"puzzle_id": puzzle["id"], "option_id": right["id"], "reveal": True})
    ai.reply["misaki_chat"] = {"text": "You fixed the verb ending.", "mood": "happy", "action": None}
    assert client.post(CHAT, json=body, headers={"X-Lang": "en"}).json()["source"] == "ai"
    first, retry = ai.calls[-1]["context"]["puzzle_review"]
    assert not first["correct"] and retry["correct"]
    assert first["choice"] == wrong["text"] and first["solution"] is None
    assert retry["solution"] == puzzle["solution_code"] and retry["reference"]
    assert "FORGED" not in json.dumps(ai.calls[-1])
    assert first["expected_output"] is first["actual_output"] is None


def test_misaki_set_review_without_ai_and_learner_set_rejection(client):
    made = custom.create_set(misaki.AUTHORED["loops"][0], "standard", "test", from_misaki=True)
    puzzle = next(p for p in custom.misaki_puzzles(made["id"]).values() if p["type"] == "predict_output")
    options = sorted(puzzle["data"]["options"], key=lambda o: o["correct"])
    wrong, right = options[0], options[-1]
    reply = client.post(CHAT, json=_custom_review(made,
        {"puzzle_id": puzzle["id"], "option_id": wrong["id"], "reveal": True},
        {"puzzle_id": puzzle["id"], "option_id": right["id"]}), headers={"X-Lang": "en"}).json()
    assert reply["source"] == "canned" and "1 correct, 1 incorrect" in reply["text"]
    assert wrong["text"] in reply["text"] and puzzle["explanation_en"] in reply["text"]
    own = client.post("/api/custom/sets", json={"text": misaki.AUTHORED["loops"][0], "from_misaki": True}).json()
    response = client.post(CHAT, json=_custom_review(own,
        {"puzzle_id": own["puzzles"][0]["id"], "option_id": "a"}), headers={"X-Lang": "en"})
    assert response.status_code == 422
    assert response.json()["detail"] == "Misaki doesn't review custom puzzle sets."


def test_review_offers_a_checked_retry_on_the_same_rule_after_a_corrected_miss(client):
    made = custom.create_set("Ich fahre mit dem Bus.", "easy", "test", from_misaki=True)
    original = next(p for p in custom.misaki_puzzles(made["id"]).values() if p["type"] == "fill_blank")
    options = original["data"]["options"]
    wrong = next(o for o in options if not o["correct"])
    right = next(o for o in options if o["correct"])
    miss = {"puzzle_id": original["id"], "option_id": wrong["id"]}
    hit = {"puzzle_id": original["id"], "option_id": right["id"]}

    reply = client.post(CHAT, json=_custom_review(made, miss, hit)).json()
    assert reply["action"]["type"] == "retry_puzzle"
    public = reply["action"]["puzzle"]
    assert public["grammar"] == "dativ" and "Bus" not in public["code"]
    assert "solution_code" not in public and all("correct" not in option for option in public["options"])
    retry = bank.get_puzzle(public["id"])
    assert "mit dem" in retry["solution_code"] and "Bus" not in retry["solution_code"]
    answer = next(o for o in retry["data"]["options"] if o["correct"])
    result = client.post(f"/api/puzzle/{public['id']}/answer", json={"option_id": answer["id"]}).json()
    assert result["correct"] and result["explanation"]
    clean_review = client.post(CHAT, json=_custom_review(made, hit)).json()
    assert clean_review["action"] is None


@pytest.mark.parametrize(("language", "label"), [("vi", "Tặng cách sau mit"), ("en", "Dative after mit")])
def test_wort_rescue_review_and_delayed_check_use_distinct_sentences(client, language, label):
    original = bank.get_puzzle("kasus_fill__001")
    miss = next(o for o in original["data"]["options"] if not o["correct"] and
                bank.check_answer(original, option_id=o["id"]).get("review_focus", {}).get("prep") == "mit")
    submitted = {"puzzle_id": original["id"], "option_id": miss["id"]}
    headers = {"X-Lang": language}
    result = client.post(f"/api/puzzle/{original['id']}/answer", json=submitted, headers=headers).json()
    assert result["review_focus"] == {"grammar": "dativ", "prep": "mit"}
    body = say("Can you explain the answer I just gave?") | {
        "context": {"puzzle_request": "review", "puzzle_review": {"attempts": [submitted]}}}
    reply = client.post(CHAT, json=body, headers=headers).json()
    assert result["sentence"] in reply["text"] and original["solution_code"] not in reply["text"]
    retry = reply["action"]["puzzle"]
    delayed = client.post("/api/misaki/review-puzzle", headers=headers, json={
        "focus": result["review_focus"], "puzzle_id": original["id"], "exclude_ids": [retry["id"]],
    }).json()
    public = delayed["puzzle"]
    assert delayed["label"] == label and public["grammar"] == "dativ"
    assert "solution_code" not in public and all("correct" not in option for option in public["options"])
    solutions = [bank.get_puzzle(p["id"])["solution_code"] for p in (retry, public)]
    assert all("mit dem" in solution for solution in solutions)
    assert len({original["solution_code"], *solutions}) == 3


def test_satz_rows_review_rechecks_the_board_and_follows_the_fixed_verb(client):
    level_id = "d1"
    lv = rows.get_level(level_id)
    board = rows.canonical_rows(lv)
    board[0]["tokens"][3]["id"] = "t16"  # dem instead of den in warten auf den Bus
    headers = {"X-Lang": "en"}
    diagnosis = client.post(f"/api/rows/levels/{level_id}/run", json={"rows": board}, headers=headers).json()
    assert diagnosis["review_focus"] == {"grammar": "verb_praeposition", "verb": "warten", "prep": "auf"}
    body = say("Review this answer") | {"context": {"puzzle_request": "review", "rows_review": {
        "level_id": level_id, "rows": board, "correct": True, "sentence": ["forged"],
    }}}
    reply = client.post(CHAT, json=body, headers=headers).json()
    assert "Ich warte auf dem Bus." in reply["text"] and lv["sentences"][0]["target"] not in reply["text"]
    retry = bank.get_puzzle(reply["action"]["puzzle"]["id"])
    assert retry["data"]["goal"]["verb"] == "warten"
    assert retry["solution_code"] != lv["sentences"][0]["target"]
    delayed = client.post("/api/misaki/review-puzzle", headers=headers, json={
        "focus": diagnosis["review_focus"], "level_id": level_id, "row": diagnosis["row"], "exclude_ids": [retry["id"]],
    }).json()
    assert delayed["label"] == "warten auf"
    assert bank.get_puzzle(delayed["puzzle"]["id"])["solution_code"] != retry["solution_code"]


def test_misaki_review_rechecks_orders_and_limits_attempt_history(client, ai):
    made = custom.create_set(misaki.AUTHORED["functions"][0], "standard", "test", from_misaki=True)
    puzzle = next(p for p in custom.misaki_puzzles(made["id"]).values() if p["type"] == "parsons")
    wrong = [{"line_id": line["id"], "indent": 0} for line in puzzle["data"]["lines"]]
    body = _custom_review(made, {"puzzle_id": puzzle["id"], "order": wrong},
                          {"puzzle_id": puzzle["id"], "order": puzzle["data"]["solution"]})
    assert client.post(CHAT, json=body).status_code == 200
    first, retry = ai.calls[-1]["context"]["puzzle_review"]
    assert not first["correct"] and retry["correct"]
    body["context"]["puzzle_review"]["attempts"] *= 4
    assert client.post(CHAT, json=body).status_code == 200
    assert len(ai.calls[-1]["context"]["puzzle_review"]) == 2
    body["context"]["puzzle_review"]["attempts"].append({"puzzle_id": puzzle["id"]})
    assert client.post(CHAT, json=body).status_code == 422


def test_puzzle_voice_uses_note_translation_without_changing_german_sentences(client, ai):
    text = misaki.AUTHORED["loops"][0]
    ai.reply["misaki_puzzle"] = {"sentences": text, "note": "Watch the verb endings.",
                                "speech_text": "動詞の語尾に注目してください。"}
    reply = client.post(PUZZLE, json={"topic": "loops", "voice": True, "voice_language": "ja"},
                        headers={"X-Lang": "en"}).json()
    assert reply["note"] == "Watch the verb endings." and reply["set"]["text"] == text
    assert "speech_text" not in reply
    assert misaki_voice.read_ticket(reply["voice"]["ticket"]) == {
        "text": "動詞の語尾に注目してください。", "lang": "ja"}
    assert ai.calls[-1]["context"]["voice_language"] == "ja"


def test_puzzle_cannot_review_forged_set_ids_or_unscoped_custom_attempts(client, ai):
    made = custom.create_set(misaki.AUTHORED["loops"][0], "standard", "test", from_misaki=True)
    body = _custom_review(made, {"puzzle_id": made["puzzles"][0]["id"], "option_id": "a"})
    body["context"]["puzzle_review"].pop("set_id")
    assert client.post(CHAT, json=body).json()["source"] == "canned"
    body["context"]["puzzle_review"]["set_id"] = "aaaaaaaa"
    assert client.post(CHAT, json=body).json()["source"] == "canned"
    assert ai.calls == []


def test_chat_redacts_only_contact_details(client, ai):
    text = "Anna: anna@example.com, 0912 345 678, +84 912345678. 2026, 5 Sätze, 3 Äpfel"
    client.post(CHAT, json=say(text))
    sent = ai.calls[-1]["context"]["messages"][-1]["text"]
    assert sent.count("[đã ẩn]") == 3
    assert "Anna" in sent and "2026" in sent and "5 Sätze" in sent and "3 Äpfel" in sent


def test_crisis_phone_still_checked_first(client, ai):
    reply = client.post(CHAT, json=say("I want to kill myself, call 0912 345 678")).json()
    assert reply["source"] == "safety"
    assert not ai.calls


@pytest.mark.parametrize("lang, prompt", [
    ("vi", "Bạn là ai vậy?"),
    ("vi", "Tên Misaki nghĩa là gì?"),
    ("en", "Who are you?"),
    ("en", "What does MISAKI stand for?"),
])
def test_canned_who_are_you_introduces_misaki_acronym(client, lang, prompt):
    reply = client.post(CHAT, json=say(prompt), headers={"X-Lang": lang}).json()
    assert reply["source"] == "canned"
    assert reply["action"] is None
    assert "Meta-Inference System for Adaptive Knowledge Internalization" in reply["text"]
    assert "Multimodal Interactive Speaking And Knowledge Instructor" in reply["text"]
