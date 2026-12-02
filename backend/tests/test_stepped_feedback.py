import pytest
from app import bank, rows


def test_recent_mistakes_can_select_a_repair_in_practice(client, monkeypatch):
    puzzle = bank.get_puzzle("satzbau_transform__004")
    puzzle["solution_code"] = "Ich helfe dem Mädchen."
    correct = ("Ich", "helfe", "dem", "Mädchen")
    puzzle["data"] = {**puzzle["data"], "goal": {"subj": "ich", "verb": "helfen"},
                      "source": "Dem Mädchen helfe ich.",
                      "lines": [{"id": word, "text": word} for word in (*correct, "der")],
                      "solution": [{"line_id": word, "indent": 0} for word in correct]}
    monkeypatch.setattr(bank, "get_puzzle", lambda _: puzzle)
    endpoint = f"/api/puzzle/{puzzle['id']}/answer"
    order = [{"line_id": word, "indent": 0} for word in ("Ich", "helfe", "der", "Mädchen")]
    standard = client.post(endpoint, json={"order": order}).json()
    personal = client.post(endpoint, json={"order": order, "habit_groups": ["wrong_article"]}).json()
    ranked = client.post(endpoint, json={"order": order, "habit_groups": ["wrong_article"],
                                         "run_id": "test"}).json()
    assert standard["error_group"] == ranked["error_group"] == "wrong_case"
    assert personal["error_group"] == "wrong_article"
    assert not personal["correct"] and personal["solution_code"] is None


@pytest.mark.parametrize("lang,cue", [("en", "verb ending"), ("vi", "đuôi động từ")])
def test_berlin_transform_preserves_subject_and_gives_an_agreement_cue(client, lang, cue):
    puzzle = bank.get_puzzle("satzbau_transform__004")
    ids = {line["text"]: line["id"] for line in puzzle["data"]["lines"]}

    def submit(verb, subject, previous=0):
        order = [{"line_id": ids[text], "indent": 0} for text in (verb, subject, "in Berlin")]
        response = client.post(f"/api/puzzle/{puzzle['id']}/answer", headers={"X-Lang": lang},
                               json={"order": order, "mistake_counts": {"wrong_conjugation": previous}})
        assert response.status_code == 200
        return response.json()

    assert submit("wohnt", "sie")["correct"]
    assert submit("wohnen", "sie")["error_group"] == "wrong_meaning"
    first = submit("wohnen", "du")
    assert first["error_group"] == "wrong_conjugation"
    assert first["feedback"]["stage"] == "hint"
    assert cue in first["feedback"]["text"] and "du" in first["feedback"]["text"]
    assert "wohnst" not in first["feedback"]["text"] and first["solution_code"] is None
    again = submit("wohnen", "du", previous=1)
    assert again["feedback"]["stage"] == "rule"
    assert again["feedback"]["text"] == again["message"]


@pytest.fixture
def mistake(all_rows):
    puzzle = next(r for r in all_rows if r["type"] == "fill_blank")
    wrong = next(o for o in puzzle["data"]["options"] if not o["correct"])
    group = bank.check_answer(puzzle, option_id=wrong["id"])["error_group"]
    return puzzle, {"option_id":wrong["id"]}, group


@pytest.mark.parametrize("previous,stage", [(0,"hint"), (1,"rule"), (2,"offer_answer"), (9,"offer_answer")])
def test_steps(client, mistake, previous, stage):
    puzzle, payload, group = mistake
    result = client.post(f"/api/puzzle/{puzzle['id']}/answer", json={**payload,"mistake_counts":{group:previous}}).json()
    feedback = result["feedback"]
    assert feedback["stage"] == stage
    assert feedback["count"] == min(previous + 1, 3)
    assert feedback["show_answer"] == (previous >= 2)
    assert result["solution_code"] is None and result["explanation"] is None
    if previous:
        assert feedback["text"] == result["message"]
        assert feedback["grammar"] == result["grammar"]
    else:
        assert feedback["grammar"] is None
        assert feedback["text"] in (puzzle["hints"][0], puzzle["hints_en"][0])


def test_client_owns_reset_and_group_counts(client, mistake):
    puzzle, payload, group = mistake
    endpoint = f"/api/puzzle/{puzzle['id']}/answer"
    other = "negation" if group != "negation" else "word_order"
    result = client.post(endpoint,json={**payload,"mistake_counts":{other:20}}).json()
    assert result["feedback"]["count"] == 1
    client.post(endpoint,json={**payload,"mistake_counts":{group:2}})
    assert client.post(endpoint,json=payload).json()["feedback"]["count"] == 1
    correct = next(o["id"] for o in puzzle["data"]["options"] if o["correct"])
    assert client.post(endpoint,json={"option_id":correct}).json()["feedback"] is None


@pytest.mark.parametrize("scored", [
    {"run_id":"ranked"}, {"run_token":"invalid"},
    {"run_id":"race","run_token":"invalid"},
    {"match_id":"duel"}, {"match_token":"invalid"},
])
def test_scored_never_offers_or_reveals(client, mistake, scored):
    puzzle, payload, group = mistake
    result = client.post(f"/api/puzzle/{puzzle['id']}/answer", json={
        **payload, **scored, "reveal":True, "mistake_counts":{group:1000000}}).json()
    assert result["feedback"]["stage"] == "rule"
    assert not result["feedback"]["show_answer"]
    assert result["solution_code"] is None
    assert result["explanation"] is None
    assert "sentence_voice" not in result


@pytest.mark.parametrize("coach", [True, False])
def test_scored_explain_keeps_private_goal(client, mistake, monkeypatch, coach):
    from app import tutor
    puzzle, payload, group = mistake
    seen = []
    def feedback(task, context, fallback, **kwargs):
        seen.append((task,context))
        return {"text":fallback,"source":"canned"}
    monkeypatch.setattr(tutor, "feedback", feedback)
    response = client.post(f"/api/puzzle/{puzzle['id']}/explain?coach={str(coach).lower()}",
                           json={**payload,"run_id":"race","reveal":True})
    assert response.status_code == 200
    assert seen[0][0] == "coach"
    assert seen[0][1]["solution"] is None
    assert seen[0][1]["_tutor_guard"]


def test_explicit_solo_reveal(client, mistake):
    puzzle, payload, group = mistake
    result = client.post(f"/api/puzzle/{puzzle['id']}/answer",json={**payload,"reveal":True}).json()
    assert result["solution_code"] == puzzle["solution_code"]


def test_scenes_count_per_row_and_group(client):
    lv = rows.get_level("d1")
    payload = rows.canonical_rows(lv)
    for i in (0,1):
        payload[i]["tokens"] = []
    endpoint = "/api/rows/levels/d1/run"
    result = client.post(endpoint,json={"rows":payload}).json()
    assert result["row"] == 0
    group = result["error_group"]
    result = client.post(endpoint,json={"rows":payload,"mistake_counts":{"0":{group:1},"1":{group:2}}}).json()
    assert result["feedback"]["stage"] == "rule"
    payload[0] = rows.canonical_rows(lv)[0]
    result = client.post(endpoint,json={"rows":payload,"mistake_counts":{"0":{group:2}}}).json()
    assert result["row"] == 1
    assert result["feedback"]["count"] == 1
    result = client.post(endpoint,json={"rows":payload,"mistake_counts":{"1":{group:2}}}).json()
    assert result["feedback"]["show_answer"]
    assert all("_tutor_guard" not in s for s in result["sentences"])
    assert "solution_code" not in result
    assert "revealed_answer" not in result


def test_explicit_scene_row_reveal(client):
    lv = rows.get_level("d1")
    endpoint = "/api/rows/levels/d1/run"
    response = client.post(endpoint, json={"rows":[], "reveal_row":1})
    assert response.status_code == 200
    result = response.json()
    assert not result["passed"] and not result["rows_passed"]
    assert result["revealed_answer"] == {**rows.canonical_rows(lv)[1], "sentence":lv["sentences"][1]["target"]}
    assert client.post(endpoint, json={"rows":[], "reveal_row":lv["rows"]}).status_code == 422


@pytest.mark.parametrize("counts", [{"made_up":2},{"negation":-1},{"negation":True},{"negation":1000001}])
def test_invalid_counts(client, mistake, counts):
    puzzle, payload, group = mistake
    assert client.post(f"/api/puzzle/{puzzle['id']}/answer",json={**payload,"mistake_counts":counts}).status_code == 422


def test_listen_offer_preserves_explicit_reveal(client, all_rows):
    puzzle = next(r for r in all_rows if r["type"] == "listen")
    order = [dict(i) for i in reversed(puzzle["data"]["solution"])]
    checked = bank.check_answer(puzzle,order=order)
    assert not checked["correct"]
    group = checked["error_group"]
    endpoint = f"/api/puzzle/{puzzle['id']}/answer"
    result = client.post(endpoint,json={"order":order,"mistake_counts":{group:2}}).json()
    assert result["feedback"]["show_answer"]
    assert result["solution_code"] is None
    revealed = client.post(endpoint,json={"order":order,"reveal":True}).json()
    assert revealed["solution_code"] == revealed["listened_text"] == puzzle["solution_code"]
