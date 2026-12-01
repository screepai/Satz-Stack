import pytest

from app import bank, tutor
from app.checker import check_sentence, sentence_tokens, tutor_evidence
from app.grammar_cards import feedback_card
from app.lexicon import load_lexicon


@pytest.mark.parametrize("text", [
    "Ich habe keine Zeit.", "Ich habe kein Buch.", "Ich habe keine Bücher.",
    "Ich komme morgen nicht.", "Ich bin nicht müde.", "Ich fahre nicht nach Berlin.",
    "Ich stehe nicht auf.", "Ich kann nicht kommen.", "Ich bin nicht gekommen.",
    "Ich trinke den Kaffee nicht.", "Ich komme nicht morgen, sondern heute.",
    "Ich habe ein Buch nicht gelesen.",
    "Ich komme nicht morgen, sondern ich komme heute.",
    "Ich weiß, dass er nicht kommt.", "Ich weiß nicht, ob er kommt.",
    "Ich komme nie.", "Niemand kommt.", "Ich sehe niemanden.", "Ich habe nichts.",
    "Ich habe viel Zeit.", "Ich habe viele Bücher.", "Viele Kinder kommen.",
])
def test_valid(text):
    result = check_sentence(sentence_tokens(text))
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("text", [
    "Ich habe nicht Zeit.", "Ich habe nicht ein Buch.", "Ich habe keine Zeit nicht.",
    "Ich habe nicht keine Zeit.", "Ich nicht komme.", "Ich komme nicht morgen.",
    "Ich bin müde nicht.", "Ich fahre nach Berlin nicht.", "Ich stehe auf nicht.",
    "Ich kann kommen nicht.", "Ich bin gekommen nicht.",
    "Ich habe kein Buch und keinen Stift nicht.",
    "Ich bin kein müde.", "Ich komme kein.", "Ich habe Zeit nicht.", "Ich habe ein Buch nicht.",
])
def test_negation_errors(text):
    result = check_sentence(sentence_tokens(text))
    assert result.error_group == "negation", result.to_dict("en")
    assert feedback_card(result.error_group, result.issues[0]) == "negation"
    for lang in ("vi", "en"):
        assert result.message(lang) and result.message(lang, reveal=False)


@pytest.mark.parametrize("text", ["Ich habe kein Zeit.", "Ich habe keinen Bücher.", "Ich sehe kein Mann.",
                                 "Ich bleibe wegen keinem Mannes."])
def test_kein_endings_are_articles(text):
    assert check_sentence(sentence_tokens(text)).error_group == "wrong_article"


def test_vietnamese_comparison_and_missing_parts():
    assert "không" in check_sentence(sentence_tokens("Ich nicht komme.")).message("vi", reveal=False)
    for text in ("Ich Student.", "Er müde.", "Ich habe Buch."):
        result = check_sentence(sentence_tokens(text))
        assert result.error_group == "missing_element"
        assert "Tiếng Việt" in result.message("vi", reveal=False)


@pytest.mark.parametrize("text", ["Ich habe viel Bücher.", "Ich habe viele Zeit."])
def test_quantity(text):
    result = check_sentence(sentence_tokens(text))
    assert result.error_group == "adjective_ending"
    assert "mass nouns" in result.message("en", reveal=False)
    assert "viele" in load_lexicon().adjective_forms


def test_negated_goal_and_reply():
    goal = dict(subj="ich", verb="kommen", negated=True)
    result = check_sentence(sentence_tokens("Ich komme."), goal)
    assert result.error_group == "wrong_meaning"
    assert "negative" in result.message("en", reveal=False)
    assert feedback_card(result.error_group, result.issues[0]) == "negation"
    assert check_sentence(sentence_tokens("Ich komme nicht."), goal).ok
    assert check_sentence(sentence_tokens("Ich habe kein Buch und keinen Stift."),
                          dict(subj="ich", verb="haben", negated=True)).ok
    reply = dict(subj="ich", verb="kommen", reply="doch")
    assert check_sentence(sentence_tokens("Doch, ich komme."), reply).ok
    assert check_sentence(sentence_tokens("Ja, ich komme."), reply).error_group == "negation"
    assert check_sentence(sentence_tokens("Ich komme."), reply).error_group == "negation"
    assert check_sentence(sentence_tokens("Doch ich komme."), reply).error_group == "missing_comma"
    assert check_sentence(sentence_tokens("Ja, ich komme.")).ok


@pytest.mark.parametrize("wrong,goal,leak", [
    ("Ich habe nicht Zeit.", dict(subj="ich", verb="haben", obj={"noun":"Zeit"}, negated=True), "keine Zeit"),
    ("Ich bin müde nicht.", dict(subj="ich", verb="sein", adjective="müde", negated=True), "nicht müde"),
    ("Ich komme.", dict(subj="ich", verb="kommen", negated=True), "Ich komme nicht."),
    ("Ich bin kein müde.", dict(subj="ich", verb="sein", adjective="müde", negated=True), "nicht müde"),
    ("Ich habe Zeit.", dict(subj="ich", verb="haben", obj={"noun":"Zeit"}, negated=True), "keine Zeit"),
])
def test_guard_privacy(wrong, goal, leak):
    tokens = sentence_tokens(wrong)
    checked = check_sentence(tokens, goal)
    guards = []
    public = tutor._provider_context(tutor_evidence(tokens, goal, checked), guards)
    assert public["goal"] == {k:v for k,v in goal.items() if k in ("subj", "verb")} | ({"obj":{}} if "obj" in goal else {})
    assert "_tutor_guard" not in public
    assert tutor._leaks_answer(leak, guards)


def test_seeds_and_reply_diagnosis(client, all_rows):
    seeds = [r for r in all_rows if r["grammar"] == "negation" and r["type"] != "listen"]
    assert len(seeds) >= 3
    assert {"parsons", "transform", "reply"} <= {r["type"] for r in seeds}
    row = next(r for r in seeds if r["type"] == "reply")
    order = [dict(item) for item in row["data"]["solution"]]
    ja = next(l["id"] for l in row["data"]["lines"] if l["text"] == "ja")
    order[0]["line_id"] = ja
    result = client.post(f"/api/puzzle/{row['id']}/answer", json={"order":order}).json()
    assert result["error_group"] == "negation"
    assert result["grammar"] == "negation"
    assert result["solution_code"] is None
