from copy import deepcopy

import pytest

from app import hints, rows as R
from app.checker import MESSAGES, RULE_MESSAGES, check_sentence, sentence_text


LEVELS = [f"d{i}" for i in range(1, 20)]


def board(lv, replacement=None):
    """Pack from authored ids and widths, independently of canonical_rows."""
    result = []
    for i, solution in enumerate(lv["solution"]):
        col, tokens = 0, []
        for tid in solution["tokens"]:
            if replacement and tid == replacement[0]:
                tid = replacement[1]
            tokens.append({"id": tid, "col": col})
            col += lv["_tokens"][tid]["w"]
        result.append({"row": i, "tokens": tokens})
    return result


def run(client, lid, rows, **kwargs):
    return client.post(f"/api/rows/levels/{lid}/run", json={"rows": rows, **kwargs})


@pytest.mark.parametrize("lid", LEVELS)
def test_canonical_and_prediction(client, lid):
    lv = R.get_level(lid)
    payload = board(lv)
    assert R.canonical_rows(lv) == payload
    response = run(client, lid, payload, prediction="unused")
    assert response.status_code == 200
    result = response.json()
    assert result["passed"] and result["rows_passed"] == [0, 1, 2]
    assert result["unused_distractors"] == 3
    assert result["actual_output"] is result["expected_output"] is None
    assert result["prediction"] == {"correct": None}
    assert result["code"] == "\n".join(sentence_text([lv["_tokens"][t]["text"] for t in row["tokens"]],
                                                     lv["sentences"][i]["check"])
                                           for i, row in enumerate(lv["solution"]))


SWAPS = [(lid, i, tid, distractor["id"])
         for lid in LEVELS for i, row in enumerate(R.get_level(lid)["solution"])
         for tid in row["tokens"] if tid != R.get_level(lid)["sentences"][i]["verb"]
         for distractor in R.get_level(lid)["tokens"] if distractor["is_distractor"]]


@pytest.mark.parametrize("lid,row,old,new", SWAPS)
def test_every_distractor_swap(client, lid, row, old, new):
    response = run(client, lid, board(R.get_level(lid), (old, new)))
    if response.status_code == 422:
        return
    assert response.status_code == 200
    result = response.json()
    assert not result["passed"], (lid, row, old, new, result)
    assert result["row"] == row
    assert result["rows_passed"] == [i for i in range(3) if i != row]
    assert result["unused_distractors"] is None


@pytest.mark.parametrize("lid", LEVELS)
def test_practice(client, lid):
    lv = R.get_level(lid)
    response = client.get(f"/api/rows/levels/{lid}/practice")
    assert response.status_code == 200
    payload = response.json()["rows"]
    assert payload == R.practice_rows(lv)
    result = run(client, lid, payload).json()
    expected_row = next(i for i, row in enumerate(lv["solution"]) if lv["practice"]["replace"] in row["tokens"])
    assert not result["passed"] and result["row"] == expected_row
    if lid == "d1":
        assert result["tile"] == "t16"
        assert "dem" in result["message"] and "'den'" not in result["message"]


def test_listing_rejects_retired_levels(client):
    listing = client.get("/api/rows/levels").json()
    assert [lv["id"] for lv in listing] == LEVELS
    assert all(lv["kind"] == "satz" for lv in listing)
    response = client.get("/api/rows/levels/r3")
    assert response.status_code == 404


def assert_no_answers(value):
    if isinstance(value, dict):
        assert not {"solution", "target", "check", "is_distractor", "hints", "practice"} & value.keys()
        for child in value.values():
            assert_no_answers(child)
    elif isinstance(value, list):
        for child in value:
            assert_no_answers(child)


@pytest.mark.parametrize("lid", LEVELS)
@pytest.mark.parametrize("lang", ["vi", "en"])
def test_public_level(client, lid, lang):
    lv = R.get_level(lid)
    response = client.get(f"/api/rows/levels/{lid}", headers={"X-Lang": lang})
    assert response.status_code == 200
    public = response.json()
    assert_no_answers(public)
    suffix = "_en" if lang == "en" else ""
    assert public["goal"] == lv["goal" + suffix]
    assert public["sentence_goals"] == [s["goal" + suffix] for s in lv["sentences"]]
    assert len(public["sentence_goals"]) == public["rows"]
    assert public["indent_cols"] == public["cols"]
    assert public["expected_output"] is public["twist_output"] is None
    assert public["predictions"] == []
    pins = {s["verb"]: {"row": i, "col": sum(lv["_tokens"][tid]["w"] for tid in row["tokens"][:row["tokens"].index(s["verb"])])}
            for i, (s, row) in enumerate(zip(lv["sentences"], lv["solution"]))}
    for token in public["tokens"]:
        assert set(token) == {"id", "text", "w", "topic"} | ({"pinned"} if token["id"] in pins else set())
        if token["id"] in pins:
            assert token["pinned"] == pins[token["id"]]


def test_verb_row_and_free_start(client):
    response = run(client, "d1", [{"row": 1, "tokens": [{"id": "t2", "col": 0}]}])
    assert response.status_code == 422
    assert "warte" in response.json()["detail"]
    payload = board(R.get_level("d1"))
    for token in payload[0]["tokens"]:
        token["col"] += 3
    assert R.assemble(R.get_level("d1"), payload)[0].indent == 0
    assert run(client, "d1", payload).json()["passed"]


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_trace(client, lang):
    response = client.post("/api/rows/levels/d1/run", headers={"X-Lang": lang},
                           json={"rows": board(R.get_level("d1")), "trace": True})
    trace = response.json()["trace"]
    assert trace["truncated"] is False
    steps = [s for s in trace["steps"] if s["row"] == 0]
    assert [s["code"] for s in steps] == ["Ich", "warte", "auf den Bus"]
    assert all(s["scope"] is None and s["output"] == "" for s in trace["steps"])
    if lang == "en":
        assert steps[2]["bindings"] == {"role": "prepositional phrase", "case": "Akkusativ", "gender": "der", "number": "singular"}
        assert [s["bindings"]["role"] for s in steps[:2]] == ["subject", "verb"]
    else:
        assert steps[2]["bindings"] == {"vai trò": "cụm giới từ", "cách": "Akkusativ", "giống": "der", "số": "số ít"}
        assert [s["bindings"]["vai trò"] for s in steps[:2]] == ["chủ ngữ", "động từ"]
    assert [s["row"] for s in trace["steps"]] == sorted(s["row"] for s in trace["steps"])


def test_empty_and_first_failure(client):
    result = run(client, "d1", [], trace=True).json()
    assert result["row"] == 0 and result["tile"] is None and result["error_group"] == "empty"
    assert result["rows_passed"] == [] and result["code"] == "\n\n"
    assert result["trace"] == {"steps": [], "truncated": False}
    payload = board(R.get_level("d1"))[1:]
    result = run(client, "d1", payload, trace=True).json()
    assert result["row"] == 0 and result["rows_passed"] == [1, 2]
    assert result["trace"]["steps"]


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_removed_features_have_no_routes(client,lang):
    from app.main import app
    paths={route.path for route in app.routes if hasattr(route, "path")}
    assert not {"/api/rows/levels/{level_id}/twist","/api/rows/levels/{level_id}/teach-back","/api/rows/levels/{level_id}/explain-prediction"} & paths
    assert "/api/misaki/puzzle" in paths


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_hints_and_coach_use_diagnosis(client, monkeypatch, lang):
    from app import tutor
    calls = []

    def feedback(task, context, fallback, **kwargs):
        calls.append((task, context))
        return {"text": fallback, "source": "canned"}

    monkeypatch.setattr(tutor, "feedback", feedback)
    generic = hints.GENERIC_ROWS_HINTS_EN if lang == "en" else hints.GENERIC_ROWS_HINTS
    for group in ("missing_element", "verb_position", "extra_word", "wrong_preposition", "wrong_case",
                  "wrong_article", "wrong_conjugation", "wrong_meaning"):
        for level in (1, 2, 3):
            response = client.get(f"/api/rows/levels/d1/hint?level={level}&error_group={group}", headers={"X-Lang": lang})
            assert response.status_code == 200 and response.json()["text"] == generic[group][level - 1]
    response = client.post("/api/rows/levels/d1/hint?level=1", headers={"X-Lang": lang},
                           json={"rows": R.practice_rows(R.get_level("d1"))})
    assert response.status_code == 200 and response.json()["text"] == generic["wrong_case"][0]
    assert calls[0][0] == "coach"
    assert calls[0][1]["error_group"] == "wrong_case" and calls[0][1]["error_row"] == 0
    assert "'den'" not in calls[0][1]["diagnosis"]


RULE_EXAMPLES = [
    ("Ich kaufe heute es", None, "word_order_es"),
    ("Ich habe Fußball gespielt auch", None, "word_order_bracket_adverb"),
    ("Ich habe zwei Kind", None, "plural_form"),
    ("Ich sehe den Student", None, "weak_noun"),
    ("Ich spiele mit den Kinder", None, "dat_plural_n"),
    ("Ich besuche", None, "object_required"),
    ("Du kommst", {"subj": "Sie", "verb": "kommen"}, "address"),
    ("Ich habe ein Auto schon", None, "word_order_adverb"),
    ("Ich habe nicht Zeit", None, "negation"),
    ("Ich komme nicht morgen", None, "negation_position"),
    ("Ich nicht komme", None, "negation_vietnamese"),
    ("Ich habe keine Zeit nicht", None, "negation_double"),
    ("Ich komme", {"subj": "ich", "verb": "kommen", "negated": True}, "negation_goal"),
    ("Ja , ich komme", {"subj": "ich", "verb": "kommen", "reply": "doch"}, "negation_reply"),
    ("Ich fahre nach Berlin morgen", None, "word_order_time"),
    ("Ich spiele Fußball gern", None, "word_order_gern"),
    ("Ich gebe das Buch dem Mann", None, "word_order_nouns"),
    ("Ich Student", None, "missing_sein"),
    ("Ich habe viel Bücher", None, "quantity"),
    ("Kommst", {"mood": "imperative", "person": "du", "verb": "kommen"}, "imperative_form"),
    ("Heute komm", {"mood": "imperative", "person": "du", "verb": "kommen"}, "imperative_position"),
    ("Ich muss arbeiten", {"subj": "ich", "verb": "arbeiten", "modal": "müssen", "tense": "past"}, "past_tense"),
    ("Ich habe gern einen Kaffee", {"subj": "ich", "verb": "haben", "polite": True}, "polite_form"),
    ("Ich könnte arbeiten", None, "polite_scope"),
    ("Ich gab einen Bus", None, "es_gab"),
    ("Wohin wohnt er", None, "question_word"),
    ("Du kommst", {"question": "yesno"}, "question_position"),
    ("Ich komme , denn kommst du", None, "joining_position"),
    ("Ich komme aber du gehst", None, "joining_comma"),
    ("Ich komme , sondern du gehst", None, "joining_conjunction"),
    ("Ich versuche , früh zu aufstehen", None, "zu_infinitive"),
    ("Ich lerne , damit ich arbeiten kann", None, "wrong_conjunction_purpose"),
    ("Ich sehe das Auto des Vater", None, "genitive_ending"),
    ("Ich sehe das Auto dem Vaters", None, "genitive_case"),
    ("Ich bleibe wegen dem Wetter", None, "pp_genitive_case"),
    ("Ich sehe den große Hund", None, "adjective_ending"),
    ("Ich sehe den guteren Hund", None, "comparative_form"),
    ("Der Zug ist schneller wie der Bus", None, "comparison_word"),
    ("Ich gebe ihm es", None, "pronoun_order"),
    ("Ich gebe ihm es", None, "pronoun_order"),
    ("Ich lerne , weil ich habe keine Zeit", None, "sub_verb_position"),
    ("Ich lerne weil ich keine Zeit habe", None, "missing_comma"),
    ("Ich lerne , dass er arbeitet", None, "clause_needs_verb"),
    ("Ich lerne , weil ich früh stehe auf", None, "split_particle_in_sub"),
    ("Ich lerne , als ich Zeit habe", None, "wrong_conjunction"),
    ("Ich frage , dass er kommt", None, "wrong_conjunction_question"),
    ("Der Mann , die arbeitet , kommt", None, "relative_pronoun"),
    ("Ich habe nach Berlin gefahren", None, "wrong_auxiliary"),
    ("Ich habe gegessen Pizza", None, "participle_position"),
    ("Ich habe Pizza essen", None, "participle_form"),
    ("Ich warte den Bus", None, "preposition"),
    ("Ich lese Buch", None, "article"),
    ("Ich freue auf das Wochenende", None, "reflexive"),
    ("Ich rufe dich", {"verb": "anrufen"}, "particle"),
    ("Ich warte", {"pps": [{"prep": "auf", "noun": "Bus"}]}, "goal"),
    ("Ich warte an den Bus", None, "wrong_preposition"),
    ("Ich warte auf dem Bus", None, "fixed_case"),
    ("Ich bin in die Schule", None, "pp_case"),
    ("Ich helfe den Mann", None, "object_case"),
    ("Mich warte auf den Bus", None, "subject_case"),
    ("Mich ist kalt", None, "temperature_case"),
    ("Der Zeit ist gut", None, "subject_article"),
    ("Wohnen sie in Berlin", {"question": "yesno", "subj": {"pronoun": "sie", "number": "sg"}}, "sie_singular"),
    ("Wohnt sie in Berlin", {"question": "yesno", "subj": {"pronoun": "sie", "number": "pl"}}, "sie_plural"),
    ("Ich warte auf die Bus", None, "wrong_article"),
    ("Du wartet auf den Bus", None, "wrong_conjugation"),
    ("Ich möchte ins Kino gehe", None, "infinitive"),
    ("", None, "empty"),
    ("Warte auf den Bus", None, "subject"),
    ("Ich auf den Bus warte", None, "v2"),
    ("Ich rufe an dich", None, "end"),
    ("Ich warte auf den Zug", {"pps": [{"prep": "auf", "noun": "Bus"}]}, "wrong_meaning"),
    ("Ich weiß Anna", None, "know_person"),
    ("Die Karte kostet zehn Euro", {"obj": {"noun": "Euro", "quantity": "hundert"}}, "quantity_goal"),
    ("Ich komme um hundert Uhr", None, "clock_time"),
    ("Ich warte auf den den Bus", None, "extra_word"),
]


@pytest.mark.parametrize("lang", ["vi", "en"])
@pytest.mark.parametrize("sentence,goal,template", RULE_EXAMPLES)
def test_rule_messages(sentence, goal, template, lang):
    checked = check_sentence(sentence.split(), goal)
    issue = next(i for i in checked.issues if i._template == template)
    message = issue.message(lang, reveal=False)
    assert "{" not in message and "}" not in message
    assert issue.message(lang) == issue.message(lang, reveal=True)
    assert issue.to_dict(lang, reveal=False)["message"] == message
    serialized = checked.to_dict(lang, reveal=False)
    assert serialized["message"] == checked.message(lang, reveal=False)
    assert all("{" not in i["message"] for i in serialized["issues"])
    if template not in RULE_MESSAGES:
        assert message == issue.message(lang)
    elif issue.expected and issue.expected != issue._values.get("got"):
        assert f"'{issue.expected}'" not in message
    if template == "infinitive":
        assert "'gehe'" in message


def test_all_message_templates_covered():
    assert {example[2] for example in RULE_EXAMPLES} == set(MESSAGES) - {"unchanged_transform"}


@pytest.mark.parametrize("invalid", ["sentences", "solution", "unknown_verb", "wrong_verb_row", "width", "duplicate", "replace", "with", "missing_practice"])
def test_load_validation(invalid):
    lv = deepcopy(R.get_level("d1"))
    if invalid in ("sentences", "solution"):
        lv[invalid].pop()
    elif invalid == "unknown_verb":
        lv["sentences"][0]["verb"] = "missing"
    elif invalid == "wrong_verb_row":
        lv["sentences"][0]["verb"] = "t7"
    elif invalid == "width":
        lv["tokens"][0]["w"] = 4
    elif invalid == "duplicate":
        lv["tokens"].append(deepcopy(lv["tokens"][0]))
    elif invalid == "missing_practice":
        del lv["practice"]
        R._prepare(lv)
        with pytest.raises(R.RowsError):
            R.practice_rows(lv)
        return
    else:
        lv["practice"][invalid] = "missing"
    with pytest.raises(ValueError):
        R._prepare(lv)


def test_loading_rejects_non_sentence_levels():
    lv=deepcopy(R.get_level("d1"))
    del lv["kind"]
    with pytest.raises(ValueError,match="kind satz"):
        R._prepare(lv)
