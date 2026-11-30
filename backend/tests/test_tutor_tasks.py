"""Tutor tasks `predict` (Satz Rows) and `debrief` (Wort Rescue run summary)."""
import json

import pytest

from app import tutor, tutor_prompts
from tests.test_rows import canon, swap

PREDICT = "/api/rows/levels/r3/explain-prediction"
DEBRIEF = "/api/rescue/debrief"


@pytest.fixture
def sent(monkeypatch):
    """Configure the tutor and capture every {task, context} the server sends."""
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test/hook")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_DAILY_LIMIT", raising=False)
    calls = []

    def ask(url, payload):
        calls.append(json.loads(payload))
        return "Giải thích của gia sư."

    monkeypatch.setattr(tutor, "_ask", ask)
    return calls


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)


def wrong_fill(all_rows, topic, n=0):
    """The n-th fill_blank puzzle of a topic, with one of its wrong options."""
    puzzles = [r for r in all_rows if r["type"] == "fill_blank" and r["topic"] == topic and not r["debug_only"]]
    puzzle = puzzles[n]
    option = next(o for o in puzzle["data"]["options"] if not o["correct"])
    return {"puzzle_id": puzzle["id"], "kind": "rescue", "option_id": option["id"]}, puzzle, option


def debrief(client, wrong, **extra):
    body = {"level": "intermediate", "mode": "rescue", "end_reason": "crash", "wrong": wrong, **extra}
    return client.post(DEBRIEF, json=body)


# ------------------------------------------------------------------ predict


# ------------------------------------------------------------------ debrief


def test_debrief_fallback_when_tutor_unconfigured(client, all_rows, unconfigured):
    a, _, _ = wrong_fill(all_rows, "loops", 0)
    b, _, _ = wrong_fill(all_rows, "loops", 1)
    r = debrief(client, [a, b])
    assert r.status_code == 200
    assert r.json() == {
        "text": "Ván này bạn sai nhiều nhất ở chủ đề Động từ (2 lần). "
                "Hãy chơi Luyện tập chủ đề này để quen lại quy tắc trước ván sau. "
                "Nhớ rằng hai câu trả lời sai sẽ kết thúc một ván Wort Rescue.",
        "source": "canned", "focus_topic": "loops"}
    r = debrief(client, [a, b], end_reason="nofit")
    assert "kết thúc một ván" not in r.json()["text"]


def test_debrief_context_comes_from_the_bank(client, all_rows, sent):
    a, puzzle, option = wrong_fill(all_rows, "conditions")
    r = debrief(client, [a], mode="practice", level="beginner")
    assert r.json() == {"text": "Giải thích của gia sư.", "source": "ai", "focus_topic": "conditions"}
    (call,) = sent
    assert call["task"] == "debrief"
    context=call["context"]
    assert context["level"] == "beginner" and context["mode"] == "practice" and context["lang"] == "de"
    assert context["topic_counts"] == {"conditions":1} and context["focus_topic"] == "conditions"
    mistake,=context["mistakes"]
    assert mistake["template_id"] == puzzle["template_id"] and mistake["prompt"] == puzzle["prompt"]
    assert mistake["diagnosis"] and mistake["sentence"] and mistake["phrases"]
    assert mistake["solution"] is None


def test_debrief_diagnosis_for_parsons_and_invalid_attempts(client, all_rows, sent):
    parsons = next(r for r in all_rows if r["type"] == "parsons" and not r["debug_only"])
    pid = parsons["id"]
    wrong_order = [dict(line_id=line["id"], indent=0) for line in parsons["data"]["lines"]]
    attempts = [
        {"puzzle_id": pid, "kind": "rescue", "order": wrong_order},                        # diagnosed
        {"puzzle_id": pid, "kind": "rescue", "option_id": "nope"},                         # invalid
        {"puzzle_id": pid, "kind": "rescue"},                                              # no attempt
        {"puzzle_id": pid, "kind": "rescue", "order": parsons["data"]["solution"]},        # actually correct
    ]
    assert debrief(client, attempts).status_code == 200
    diagnoses = [m["diagnosis"] for m in sent[0]["context"]["mistakes"]]
    assert diagnoses[0] and diagnoses[1:] == [None, None]


def test_debrief_counts_correct_attempts_and_picks_one_topic(client, all_rows, sent):
    wrong, _, _ = wrong_fill(all_rows, "conditions")
    wrong_loop, loop, _ = wrong_fill(all_rows, "loops")
    good = next(option for option in loop["data"]["options"] if option["correct"])
    right = {**wrong_loop, "option_id": good["id"]}
    assert debrief(client, [wrong], right=[right, wrong_loop]).json()["focus_topic"] == "conditions"
    assert sent[-1]["context"]["correct_topic_counts"] == {"loops": 1}
    assert debrief(client, [], right=[right], end_reason="nofit").json()["focus_topic"] == "loops"


def test_code_rescue_coach_hides_solution_until_result_and_supplies_checked_followup(client, all_rows, sent):
    puzzle = next(row for row in all_rows if row["topic"] == "loops" and row["type"] == "predict_output")
    root = f"/api/puzzle/{puzzle['id']}"
    assert client.get(root + "/hint?level=1&coach=true").status_code == 200
    assert sent[-1]["task"] == "coach" and sent[-1]["context"]["lang"] == "de"
    assert "solution" not in sent[-1]["context"] and "expected_output" not in sent[-1]["context"]
    wrong = next(o for o in puzzle["data"]["options"] if not o["correct"])
    answer = next(o for o in puzzle["data"]["options"] if o["correct"])
    review = root + "/explain?coach=true&level=beginner"
    assert "follow_up" not in client.post(review, json={"option_id": wrong["id"]}).json()
    assert sent[-1]["context"]["solution"] is None and sent[-1]["context"]["expected_output"] is None
    result = client.post(review, json={"option_id": answer["id"], "previous": {"option_id": wrong["id"]}}).json()
    assert sent[-1]["context"]["correct"] is True
    assert sent[-1]["context"]["previous_attempt"]["choice"] == wrong["text"]
    assert "follow_up" not in result
    assert sent[-1]["context"]["solution"] == puzzle["solution_code"]


def test_rows_coach_uses_current_board_and_checked_result(client,sent):
    from app import rows
    route="/api/rows/levels/d1/hint?level=1"
    lv=rows.get_level("d1")
    broken=rows.practice_rows(lv)
    assert client.post(route,json={"rows":broken,"preview":True}).status_code == 200
    assert sent[-1]["context"]["sentence"] and sent[-1]["context"]["phrases"]
    assert client.post(route,json={"rows":broken}).status_code == 200
    assert sent[-1]["task"] == "coach" and not sent[-1]["context"]["correct"]
    assert client.post(route,json={"rows":rows.canonical_rows(lv),"review":True,"previous_rows":broken}).status_code == 200
    context=sent[-1]["context"]
    assert sent[-1]["task"] == "explain" and context["correct"]
    assert context["next_step"] == "try another scene" and not context["previous_attempt"]["correct"]


def test_debrief_skips_unknown_ids_and_rejects_when_none_remain(client, all_rows, sent):
    a, _, _ = wrong_fill(all_rows, "variables")
    ghost = {"puzzle_id": "no_such_puzzle__999", "kind": "rescue"}
    assert debrief(client, [ghost, a]).status_code == 200
    assert len(sent[0]["context"]["mistakes"]) == 1
    r = debrief(client, [ghost])
    assert r.status_code == 422 and r.json()["detail"] == "Không có lỗi nào để tổng kết."
    assert len(sent) == 1


def test_debrief_limits_and_enums(client, all_rows, sent):
    a, _, _ = wrong_fill(all_rows, "loops")
    assert debrief(client, []).status_code == 422
    assert debrief(client, [a] * 13).status_code == 422
    assert debrief(client, [a] * 12).status_code == 200
    assert debrief(client, [a], end_reason="quit").status_code == 422
    assert debrief(client, [a], mode="x").status_code == 422
    assert debrief(client, [{**a, "puzzle_id": "x" * 81}]).status_code == 422
    assert debrief(client, [{**a, "kind": "other"}]).status_code == 422


def test_debrief_focus_topic_is_the_most_missed_with_first_seen_tie_break(client, all_rows, sent):
    v, _, _ = wrong_fill(all_rows, "variables")
    c, _, _ = wrong_fill(all_rows, "conditions")
    f, _, _ = wrong_fill(all_rows, "functions")
    assert debrief(client, [c, v]).json()["focus_topic"] == "conditions"      # tie: first seen
    assert debrief(client, [v, c, c]).json()["focus_topic"] == "conditions"   # clear majority
    assert debrief(client, [f, v, c, v, f, v]).json()["focus_topic"] == "variables"
    assert sent[-1]["context"]["topic_counts"] == {"functions": 2, "variables": 3, "conditions": 1}
    assert debrief(client, [f, v, v, f]).json()["focus_topic"] == "functions"  # 2-2 tie: first seen


def test_debrief_sends_no_client_text_only_ids(client, all_rows, sent):
    a, _, _ = wrong_fill(all_rows, "loops")
    r = client.post(DEBRIEF, json={"level": "advanced", "mode": "rescue", "end_reason": "nofit",
                                   "wrong": [{**a, "line_id": "SECRET", "extra": "SECRET"}],
                                   "note": "SECRET"})
    assert r.status_code == 200
    assert "SECRET" not in json.dumps(sent[0], ensure_ascii=False)


def test_debrief_counts_against_the_visitor_quota(client, all_rows, monkeypatch):
    a, _, _ = wrong_fill(all_rows, "loops")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test/hook")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_CLIENT_LIMIT", "1")
    monkeypatch.setattr(tutor, "request_tutor", lambda url, payload, *, timeout: {"text": "AI"})

    def post(mode, ip):
        body = {"level": "beginner", "mode": mode, "end_reason": "nofit", "wrong": [a]}
        return client.post(DEBRIEF, json=body, headers={"CF-Connecting-IP": ip}).json()["source"]

    assert post("rescue", "203.0.113.7") == "ai"
    assert post("practice", "203.0.113.7") == "canned"
    assert post("practice", "198.51.100.2") == "ai"


def test_misaki_puzzle_task_requests_and_parses_german_sentence_json():
    body = {"task": "misaki_puzzle", "lang": "en", "context": {
        "topic": "conditions", "idea": "Wo or Wohin", "level": "intermediate"}}
    request = tutor_prompts.build_request(body, tutor_prompts.DEFAULT_MODEL)
    assert request["systemInstruction"]["parts"][0]["text"] == tutor_prompts.MISAKI_PUZZLE + tutor_prompts.LANG_EN
    assert json.loads(request["contents"][0]["parts"][0]["text"]) == body
    config = request["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseSchema"] == tutor_prompts.PUZZLE_SCHEMA
    assert (config["maxOutputTokens"], config["temperature"]) == (1200, 0.5)
    reply = {"sentences": "Das Buch liegt auf dem Tisch.", "note": "Look for the dative."}

    def candidate(text, finish="STOP"):
        return {"candidates": [{"finishReason": finish, "content": {"parts": [
            {"thought": True, "text": "ignored"}, {"text": text}]}}]}

    assert tutor_prompts.parse_response(candidate(json.dumps(reply)), "misaki_puzzle") == reply
    for raw in ("not JSON", "[]", "null"):
        assert tutor_prompts.parse_response(candidate(raw), "misaki_puzzle") == {}
    assert tutor_prompts.parse_response(candidate(json.dumps(reply), "MAX_TOKENS"), "misaki_puzzle") == {}


def test_misaki_puzzle_schema_and_prompts_match_n8n():
    import re
    from pathlib import Path
    flow = json.loads((Path(__file__).resolve().parents[2] / "deploy/n8n-tutor.json").read_text(encoding="utf-8"))
    js = next(n for n in flow["nodes"] if n["name"] == "Build tutor request")["parameters"]["jsCode"]
    constants = {m.group(1): json.loads(m.group(2)) for m in re.finditer(r"^const (\w+) = (.*);$", js, re.M)
                 if m.group(1) in ("misakiPuzzle", "puzzleSchema", "puzzleSpeechTranslation")}
    assert constants == {"misakiPuzzle": tutor_prompts.MISAKI_PUZZLE,
                         "puzzleSchema": tutor_prompts.PUZZLE_SCHEMA,
                         "puzzleSpeechTranslation": tutor_prompts.PUZZLE_SPEECH_TRANSLATION}
