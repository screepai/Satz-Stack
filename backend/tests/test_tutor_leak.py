import json

import pytest

from app import checker, rows, tutor

GOAL = {"subj": "ich", "verb": "warten", "pps": [{"prep": "auf", "noun": "Bus"}]}


@pytest.fixture(autouse=True)
def provider(monkeypatch):
    tutor.reset()
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    yield
    tutor.reset()


def evidence(sentence="Ich warte auf dem Bus.", reveal=False):
    tokens = checker.sentence_tokens(sentence)
    return checker.tutor_evidence(tokens, GOAL, checker.check_sentence(tokens, GOAL), reveal=reveal)


@pytest.mark.parametrize("reply,blocked", [
    ("Ich warte auf den Bus.", True),
    ("Auf den Bus warte ich.", True),
    ('Use “den Bus” here.', True),
    ('The accusative article is “den”; check the case.', False),
    ('Example: “ICH WARTE AUF DEN BUS!”', True),
])
def test_guard(monkeypatch, caplog, reply, blocked):
    calls = []
    def ask(url, payload):
        calls.append(json.loads(payload))
        return reply
    monkeypatch.setattr(tutor, "_ask", ask)
    with caplog.at_level("INFO", logger="app.tutor"):
        result = tutor.feedback("coach", evidence(), "Authored hint")
    assert result == {"text": "Authored hint" if blocked else reply,
                      "source": "canned" if blocked else "ai"}
    assert tutor.stats()["leak_today"] == int(blocked)
    assert tutor.stats()["calls_today"] == 1
    assert ("outcome=canned:leak" in caplog.text) == blocked
    assert calls[0]["context"]["goal"] == {"subj": "ich", "verb": "warten", "pps": [{}]}
    assert "_tutor_guard" not in json.dumps(calls)
    assert calls[0]["context"]["verb_frame"]
    tutor.feedback("coach", evidence(), "Authored hint")
    assert len(calls) == 1


@pytest.mark.parametrize("sentence,reveal", [("Ich warte auf dem Bus.", True), ("Ich warte auf den Bus.", False)])
def test_full_goal(monkeypatch, sentence, reveal):
    def ask(url, payload):
        assert json.loads(payload)["context"]["goal"] == GOAL
        return "Ich warte auf den Bus."
    monkeypatch.setattr(tutor, "_ask", ask)
    assert tutor.feedback("coach", evidence(sentence, reveal), "hint")["source"] == "ai"


def test_rows(monkeypatch):
    lv = rows.get_level("d1")
    result = rows.run_level(lv, rows.practice_rows(lv))
    context = rows.tutor_context(lv, result)
    target = lv["sentences"][0]["target"]
    monkeypatch.setattr(tutor, "_ask", lambda *_: target)
    assert tutor.feedback("coach", context, "hint") == {"text": "hint", "source": "canned"}


def test_chat(monkeypatch):
    monkeypatch.setattr(tutor, "_call", lambda *_: {"text": 'Try “den Bus”.', "mood": "thinking"})
    fallback = {"text": "hint", "mood": "thinking"}
    assert tutor.ask_json("misaki_chat", {"puzzle_review": [evidence()]}, fallback, lambda raw: raw) == {
        **fallback, "source": "canned"}


@pytest.mark.parametrize("sentence,goal,reply", [
    ("Ich sehe den große Hund.", {"subj": "ich", "verb": "sehen", "obj": {"noun": "Hund"}},
     "Use den großen Hund."),
    ("Ich habe gegangen.", {"subj": "ich", "verb": "gehen", "tense": "perfekt"}, "Use bin gegangen."),
    ("Ich bleibe, weil ich stehe auf.",
     {"subj": "ich", "verb": "bleiben", "sub": {"subj": "ich", "verb": "aufstehen", "conjunction": "weil"}},
     "Use aufstehe."),
])
def test_verb_phrases(monkeypatch, sentence, goal, reply):
    tokens = checker.sentence_tokens(sentence)
    checked = checker.check_sentence(tokens, goal)
    context = checker.tutor_evidence(tokens, goal, checked)
    monkeypatch.setattr(tutor, "_ask", lambda *_: reply)
    assert tutor.feedback("coach", context, "hint")["source"] == "canned"


def test_health_counts_block(client, monkeypatch):
    monkeypatch.setattr(tutor, "_ask", lambda *_: "Ich warte auf den Bus.")
    tutor.feedback("coach", evidence(), "hint")
    stats = client.get("/api/health").json()["tutor"]
    assert stats["leak_today"] == stats["fallback_today"] == stats["calls_today"] == 1
    assert stats["ai_today"] == 0


def test_other_unsolved_row(monkeypatch):
    lv = rows.get_level("d1")
    board = rows.practice_rows(lv)
    board[1]["tokens"] = [token for token in board[1]["tokens"] if token["id"] != "t9"]
    context = rows.tutor_context(lv, rows.run_level(lv, board))
    monkeypatch.setattr(tutor, "_ask", lambda *_: lv["sentences"][1]["target"])
    assert tutor.feedback("coach", context, "hint")["source"] == "canned"


@pytest.mark.parametrize("reply", ["Ich warte auf den Bus.", "Auf den Bus warte ich.",
                                  "Example: \u201cAUF DEN BUS WARTE ICH!\u201d", "Try 'Auf den Bus warte ich.'"])
def test_sentence_check_without_corrected_phrase(monkeypatch, reply):
    context = evidence("Ich auf den Bus warte.")
    assert context["_tutor_guard"]["phrases"] == []
    monkeypatch.setattr(tutor, "_ask", lambda *_: reply)
    assert tutor.feedback("coach", context, "hint")["source"] == "canned"


@pytest.mark.parametrize("cached", [False, True])
@pytest.mark.parametrize("operation", ["check_sentence", "sentence_tokens"])
def test_guard_failure_returns_fallback(monkeypatch, caplog, cached, operation):
    context = evidence()
    monkeypatch.setattr(tutor, "_ask", lambda *_: "Check the case.")
    if cached:
        assert tutor.feedback("coach", context, "hint")["source"] == "ai"
    def fail(*_):
        raise RuntimeError("private exception text")
    monkeypatch.setattr(checker, operation, fail)
    with caplog.at_level("INFO", logger="app.tutor"):
        assert tutor.feedback("coach", context, "hint") == {"text": "hint", "source": "canned"}
    warnings = [record for record in caplog.records if record.levelname == "WARNING"]
    assert len(warnings) == 1
    assert warnings[0].getMessage() == "Tutor leak check failed (RuntimeError)"
    assert "private exception text" not in caplog.text
    assert "outcome=canned:leak" in caplog.text


def test_public_responses_omit_guard(client, all_rows, monkeypatch):
    monkeypatch.setattr(tutor, "_ask", lambda *_: "Check the case.")
    def check(response):
        assert response.status_code == 200, response.text
        def walk(value):
            if isinstance(value, dict):
                assert "_tutor_guard" not in value
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)
        walk(response.json())
    board = {"rows": rows.practice_rows(rows.get_level("d1"))}
    response = client.post("/api/rows/levels/d1/run", json=board)
    check(response)
    assert response.json()["passed"] is False
    check(client.get("/api/rows/levels/d1/hint?level=1"))
    check(client.post("/api/rows/levels/d1/hint?level=1", json=board))
    check(client.post("/api/rows/levels/d1/hint?level=1", json={**board, "review": True}))
    for typ in ("fill_blank", "predict_output", "find_bug", "parsons"):
        puzzle = next(row for row in all_rows if row["type"] == typ and not row["debug_only"])
        data = puzzle["data"]
        body = ({"order": [{"line_id": line["id"], "indent": 0} for line in data["lines"]]}
                if typ == "parsons" else
                {"option_id": next(option["id"] for option in data["options"] if not option["correct"])})
        url = f"/api/puzzle/{puzzle['id']}"
        for reveal in (False, True):
            check(client.post(url + "/answer", json={**body, "reveal": reveal}))
            for coach in ("false", "true"):
                check(client.post(url + f"/explain?coach={coach}", json={**body, "reveal": reveal}))
        for coach in ("false", "true"):
            check(client.get(url + f"/hint?level=1&coach={coach}"))
