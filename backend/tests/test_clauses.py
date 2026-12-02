"""Phase C: clause readings, evidence, and learner-facing rendering."""
import pytest

from app import bank, rows, tutor
from app.checker import (PRIORITY, _corrected_phrases, check_sentence, gender_marks, sentence_text,
                         sentence_tokens, tutor_evidence)


def check(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


CLAUSES = [
    ("weil", "Er geht zur Bank", "er Geld wechseln will", "geht er zur Bank"),
    ("dass", "Ich weiß", "er heute kommt", "weiß ich"),
    ("wenn", "Ich lerne", "ich Zeit habe", "lerne ich"),
    ("ob", "Ich frage", "er heute kommt", "frage ich"),
    ("als", "Ich habe gelernt", "ich ein Kind war", "habe ich gelernt"),
    ("obwohl", "Ich lerne", "ich keine Zeit habe", "lerne ich"),
    ("damit", "Ich lerne", "er arbeiten kann", "lerne ich"),
    ("bevor", "Ich lerne", "ich arbeiten muss", "lerne ich"),
]


@pytest.mark.parametrize("conjunction,main,sub,inverted", CLAUSES)
@pytest.mark.parametrize("fronted", [False, True])
def test_every_conjunction_in_both_orders(conjunction, main, sub, inverted, fronted):
    sentence = (f"{conjunction.capitalize()} {sub}, {inverted}." if fronted
                else f"{main}, {conjunction} {sub}.")
    result = check(sentence)
    assert result.ok, result.to_dict("en")
    assert all(0 <= p.start < p.end <= len(sentence_tokens(sentence)) for p in result.phrases)


@pytest.mark.parametrize("conjunction,main,sub,inverted", CLAUSES)
def test_fronted_clause_requires_inversion_and_comma(conjunction, main, sub, inverted):
    assert check(f"{conjunction} {sub}, {main}.").error_group == "verb_position"
    assert check(f"{conjunction} {sub} {inverted}.").error_group == "missing_comma"
    assert check(f"{main} {conjunction} {sub}.").error_group == "missing_comma"


@pytest.mark.parametrize("conjunction,main,sub,inverted", CLAUSES)
@pytest.mark.parametrize("fronted", [False, True])
def test_every_conjunction_requires_subordinate_verb_last(conjunction, main, sub, inverted, fronted):
    subject, *rest, finite = sub.split()
    wrong = " ".join([subject, finite, *rest])
    sentence = f"{conjunction} {wrong}, {inverted}." if fronted else f"{main}, {conjunction} {wrong}."
    assert check(sentence).error_group == "sub_verb_position"


@pytest.mark.parametrize("sentence,expected", [
    ("Ich lerne, als ich Zeit habe.", "wenn"),
    ("Als ich Zeit habe, lerne ich.", "wenn"),
    ("Ich lerne, wenn ich ein Kind war.", "als"),
    ("Wenn ich ein Kind war, lerne ich.", "als"),
    ("Ich lerne, wenn ich Zeit hatte.", "als"),
    ("Ich lerne, wenn ich nach Berlin gefahren bin.", "als"),
    ("Ich lerne, als ich immer Zeit hatte.", "wenn"),
    ("Ich frage, dass er kommt.", "ob"),
    ("Dass er kommt, frage ich.", "ob"),
    ("Ich glaube, ob er kommt.", "dass"),
])
def test_wrong_conjunction(sentence, expected):
    result = check(sentence)
    assert (result.error_group, result.expected) == ("wrong_conjunction", expected), result.to_dict("en")


@pytest.mark.parametrize("sentence", [
    "Ich lerne, als ich Zeit hatte.",
    "Als ich nach Berlin gefahren bin, lerne ich.",
    "Ich lerne, wenn ich immer Zeit hatte.",
    "Ich lerne, wenn ich oft nach Berlin gefahren bin.",
    "Ob er kommt, weiß ich nicht.",
    "Ich weiß, ob er kommt.",
    "Ich weiß nicht, dass er kommt.",
    "Ich habe gefragt, ob er kommt.",
    "Er ist größer als ich.",  # comparison remains a main-clause constituent
])
def test_conjunction_context(sentence):
    result = check(sentence)
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("sentence,required", [
    ("Ich weiß, ob er kommt.", "dass"),
    ("Ich weiß nicht, dass er kommt.", "ob"),
])
def test_wissen_goals_distinguish_a_statement_from_a_question(sentence, required):
    result = check(sentence, {"verb": "wissen", "subordinate": {"conjunction": required}})
    assert (result.error_group, result.expected) == ("wrong_conjunction", required)


@pytest.mark.parametrize("conjunction", ["dass", "ob"])
@pytest.mark.parametrize("fronted", [False, True])
def test_clause_needs_a_licensed_main_verb(conjunction, fronted):
    sentence = f"{conjunction} er kommt, lerne ich." if fronted else f"Ich lerne, {conjunction} er kommt."
    result = check(sentence)
    assert result.error_group == "clause_needs_verb"
    for lang in ("vi", "en"):
        assert result.message(lang) and result.message(lang, reveal=False)


def test_subordinate_goal_offsets_and_private_corrections():
    goal = {"subj": "er", "verb": "gehen", "pps": [{"prep": "zu", "noun": "Bank"}],
            "subordinate": {"conjunction": "weil", "subj": "er", "verb": "wechseln",
                            "obj": {"noun": "Geld"}, "modal": "wollen"}}
    assert check("Weil er Geld wechseln will, geht er zur Bank.", goal).ok
    assert check("Er geht zur Bank, weil er Geld wechseln will.", goal).ok
    assert check("Weil er Geld wechseln will, geht er zur Schule.", goal).error_group == "wrong_meaning"
    assert check("Er geht zur Bank.", goal).error_group == "missing_element"
    result = check("Weil er Geld wechseln willst, geht er zur Bank.", goal)
    assert (result.error_group, result.tile, result.expected) == ("wrong_conjugation", 4, "will")


# Each form, including agreement in number and both relative-pronoun roles.
RELATIVES = [
    ("der Mann", "der arbeitet"),
    ("die Frau", "die arbeitet"),
    ("das Kind", "das arbeitet"),
    ("der Mann", "den ich kenne"),
    ("der Mann", "dem ich helfe"),
    ("die Kinder", "denen ich helfe"),
    ("der Mann", "mit dem ich spreche"),
    ("die Frau", "mit der ich spreche"),
    ("das Kind", "mit dem ich spreche"),
    ("die Kinder", "mit denen ich spreche"),
    ("die Kinder", "die arbeiten"),
    ("der Mann", "der mir das Buch gibt"),
    ("der Mann", "dem ich das Buch gebe"),
    ("der Mann", "auf den ich warte"),
]


@pytest.mark.parametrize("antecedent,relative", RELATIVES)
@pytest.mark.parametrize("embedded", [False, True])
def test_relative_forms_at_end_and_embedded(antecedent, relative, embedded):
    sentence = (f"{antecedent}, {relative}, kommt." if embedded
                else f"Hier {'sind' if 'Kinder' in antecedent else 'ist'} {antecedent}, {relative}.")
    if antecedent == "die Kinder" and embedded:
        sentence = sentence.replace("kommt", "kommen")
    result = check(sentence)
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("sentence,expected", [
    ("Ich sehe den Mann, die arbeitet.", "der"),
    ("Ich sehe die Frau, der arbeitet.", "die"),
    ("Ich sehe das Kind, der arbeitet.", "das"),
    ("Ich sehe den Mann, der ich kenne.", "den"),
    ("Ich sehe den Mann, den ich helfe.", "dem"),
    ("Ich sehe die Kinder, dem ich helfe.", "denen"),
    ("Der Mann, mit den ich spreche, kommt.", "dem"),
    ("Die Kinder, der arbeiten, kommen.", "die"),
])
def test_relative_pronoun_errors(sentence, expected):
    result = check(sentence)
    assert (result.error_group, result.expected) == ("relative_pronoun", expected), result.to_dict("en")


@pytest.mark.parametrize("sentence,group", [
    ("Der Mann der arbeitet, kommt.", "missing_comma"),
    ("Der Mann, der arbeitet kommt.", "missing_comma"),
    ("Ich sehe den Mann der arbeitet.", "missing_comma"),
    ("Ich sehe den Mann, der heute arbeitet dort.", "sub_verb_position"),
    ("Der Mann, der heute arbeitet dort, kommt.", "sub_verb_position"),
    ("Ich sehe die Kinder, die arbeitet.", "wrong_conjugation"),
])
def test_relative_clause_punctuation_and_verb(sentence, group):
    result = check(sentence)
    assert result.error_group == group, result.to_dict("en")


def test_relative_goals_and_evidence():
    goal = {"subj": "ich", "verb": "sehen", "obj": {"noun": "Mann",
            "relative": {"subj": "ich", "verb": "kennen"}}}
    assert check("Ich sehe den Mann, den ich kenne.", goal).ok
    assert check("Den Mann, den ich kenne, sehe ich.", goal).ok
    assert check("Ich sehe den Mann, dem ich helfe.", goal).error_group == "wrong_meaning"
    assert check("Ich sehe den Mann.", goal).error_group == "missing_element"
    assert check("Ich sehe den Mann, weil ich Zeit habe.", goal).error_group == "missing_element"
    result = check("Den Mann, die ich kenne, sehe ich.", goal)
    assert (result.error_group, result.tile, result.expected) == ("relative_pronoun", 3, "den")
    assert [(p.start, p.end) for p in result.phrases if p.role == "verb"] == [(5, 6), (7, 8)]
    assert check("Ich spreche mit dem Mann, der arbeitet.", {"pps": [
        {"prep": "mit", "noun": "Mann", "relative": {"verb": "arbeiten"}}]}).ok
    assert check("Der Mann, der arbeitet, kommt.", {"subj": {
        "noun": "Mann", "relative": {"verb": "arbeiten"}}}).ok


@pytest.mark.parametrize("sentence", [
    "Ich habe den Mann gesehen, den ich kenne.",
    "Ich will den Mann sehen, den ich kenne.",
    "Ich rufe den Mann an, den ich kenne.",
])
def test_final_relative_after_closing_verb_or_particle(sentence):
    goal = {"obj": {"noun": "Mann", "relative": {"subj": "ich", "verb": "kennen"}}}
    result = check(sentence, goal)
    assert result.ok, result.to_dict("en")
    assert gender_marks(sentence, goal) == [{"word": "Mann", "gender": "m"}]
    assert check(sentence.replace(",", ""), goal).error_group == "missing_comma"


def test_relative_pronouns_are_not_noun_gender_marks():
    assert gender_marks("Die Kinder, mit denen ich spreche, kommen.", {}) == [
        {"word": "Kinder", "gender": "pl"}]


@pytest.mark.parametrize("sentence", [
    "Größer als ich ist er.",
    "Ich lerne, weil er größer als ich ist.",
    "Weil er größer als ich ist, lerne ich.",
    "Der Mann, der größer als ich ist, kommt.",
])
def test_comparison_als_is_not_a_second_clause(sentence):
    result = check(sentence)
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("sentence", [
    "Weil er kommt, lerne ich, weil ich Zeit habe.",
    "Ich sehe den Mann, der arbeitet, weil ich Zeit habe.",
    "Der Mann, der arbeitet, kommt, der arbeitet.",
])
def test_one_subordinate_clause_limit(sentence):
    assert not check(sentence).ok


@pytest.mark.parametrize("sentence,correction", [
    ("Ich lerne, als ich Zeit habe.", "wenn ich Zeit habe"),
    ("Der Mann, die arbeitet, kommt.", "der arbeitet"),
    ("Der Mann, mit den ich spreche, kommt.", "mit dem"),
])
@pytest.mark.parametrize("lang", ["vi", "en"])
def test_rule_only_reveal_and_leak_guard(monkeypatch, sentence, correction, lang):
    tokens = sentence_tokens(sentence)
    result = check_sentence(tokens)
    assert result.expected in result.message(lang, reveal=True)
    assert f"'{result.expected}'" not in result.message(lang, reveal=False)
    assert correction in _corrected_phrases(tokens, result, {})
    tutor.reset()
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_URL", "http://n8n.test")
    monkeypatch.setenv("SYNTAX_STACK_TUTOR_TOKEN", "test")
    monkeypatch.setattr(tutor, "_ask", lambda *_: f"Try {correction}.")
    evidence = tutor_evidence(tokens, {}, result, lang=lang)
    assert tutor.feedback("coach", evidence, "hint")["source"] == "canned"
    assert tutor_evidence(tokens, {}, result, reveal=True)["_tutor_guard"] is None
    tutor.reset()


@pytest.mark.parametrize("sentence", ["Das ist ein Auto.", "Dies ist ein Auto.",
                                      "Das sind Autos.", "Dies sind Autos."])
def test_demonstrative_subject_with_sein(sentence):
    assert check(sentence).ok
    assert check(sentence, {"subj": sentence.split()[0].lower(), "verb": "sein"}).ok
    assert check("Ich sehe das.").ok is False


@pytest.mark.parametrize("sentence,expected", [
    ("Das ist Autos.", "sind"),
    ("Das sind ein Auto.", "ist"),
    ("Dies ist Autos.", "sind"),
    ("Dies sind ein Auto.", "ist"),
])
def test_demonstrative_copula_agrees_with_predicate_noun(sentence, expected):
    result = check(sentence)
    assert (result.error_group, result.expected) == ("wrong_conjugation", expected)


def test_dative_attribute_is_a_case_error():
    result = check("Ich sehe das Auto meinem Vater.")
    assert (result.error_group, result.expected) == ("wrong_case", "meines"), result.to_dict("en")
    assert any(p.role == "genitive" and p.lemma == "Vater" for p in result.phrases)
    assert any(i.expected == "Vaters" for i in result.issues)


def test_sentence_rendering_and_rows_response():
    tiles = ["Weil", "Er", "Geld", "wechseln", "will", ",", "geht", "er", "zur", "Bank"]
    expected = "Weil er Geld wechseln will, geht er zur Bank."
    assert sentence_text(tiles) == expected
    assert sentence_text(["Heute", "lerne", "Ich", "Früh"]) == "Heute lerne ich früh."
    assert sentence_text(["Ich", "sehe", "Sie"]) == "Ich sehe Sie."
    assert sentence_text(["Weil", "Ich", "Heute", "Arbeite"]) == "Weil ich heute arbeite."
    assert sentence_text(["Ich", "muss", "arbeiten"]) == "Ich muss arbeiten."
    lv = {"rows": 1, "tokens": [], "sentences": [{"check": {}}]}
    result = rows._run_satz(lv, [rows.AsmLine(0, 0, list(map(str, range(len(tiles)))), tiles)],
                            True, None, "en")
    assert result["passed"]
    assert result["code"] == result["sentences"][0]["sentence"] == expected


def test_puzzle_result_sentence_for_diffs():
    tiles = ["Weil", "Er", "Geld", "wechseln", "will", ",", "geht", "er", "zur", "Bank"]
    row = {"type": "parsons", "solution_code": "Weil er Geld wechseln will, geht er zur Bank.",
           "explanation": "ok", "explanation_en": "ok", "data": {"goal": {}, "lines": [
               {"id": str(i), "text": t} for i, t in enumerate(tiles)]}}
    order = [{"line_id": str(i), "indent": 0} for i in range(len(tiles))]
    result = bank.check_answer(row, order=order)
    assert result["correct"] and result["sentence"] == row["solution_code"]


def test_phase_c_priority():
    groups = list(PRIORITY)
    assert groups[groups.index("wrong_preposition") + 1] == "question_word"
    assert groups[groups.index("question_word") + 1] == "wrong_conjunction"
    assert groups[groups.index("pronoun_case") + 1] == "relative_pronoun"
    assert "clause_needs_verb" in groups and "dass_needs_verb" not in groups


def test_sentence_text_keeps_polite_forms_and_hause():
    assert sentence_text(["Die", "Ärztin", "zeigt", "Ihnen", "das", "Foto"]) == "Die Ärztin zeigt Ihnen das Foto."
    assert sentence_text(["Ich", "gehe", "nach Hause"]) == "Ich gehe nach Hause."
    assert sentence_text(["Ich", "bin", "zu Hause"]) == "Ich bin zu Hause."
    assert sentence_text(["Er", "bleibt", "zu", "hause"]) == "Er bleibt zu Hause."


def test_wrong_conjunction_message_names_only_its_own_rule():
    asked = check("Ich frage, dass er kommt.").to_dict("en")["message"]
    timed = check("Als ich Zeit habe, lerne ich.").to_dict("en")["message"]
    assert "indirect yes/no question" in asked and "als" not in asked
    assert "past" in timed and "indirect" not in timed


def test_every_weil_dass_puzzle_accepts_the_clause_first_order(de_rows):
    """Every solution, including fill/bug/debug forms and ambiguous 'kauft ihr Wein'."""
    checked = 0
    for row in de_rows:
        if row["grammar"] != "weil_dass":
            continue
        tokens = sentence_tokens(row["solution_code"])
        assert tokens.count(",") == 1
        comma = tokens.index(",")
        main, sub = tokens[:comma], tokens[comma + 1:]
        finite = next(p for p in check_sentence(main).phrases if p.role == "verb")
        fronted = sentence_tokens(sentence_text([
            *sub, ",", main[finite.start], *main[:finite.start], *main[finite.end:]]))
        result = check_sentence(fronted, row["data"]["goal"])
        assert result.ok, (row["id"], " ".join(fronted), result.to_dict("en"))
        checked += 1
    assert checked == sum(r["grammar"] == "weil_dass" for r in de_rows) >= 240
    trigger = next(r for r in de_rows if r["solution_code"] == "Er geht zur Bank, weil er Geld wechseln will.")
    assert check_sentence(sentence_tokens("Weil er Geld wechseln will, geht er zur Bank."),
                          trigger["data"]["goal"]).ok


CONJUNCTIONS = {"weil", "dass", "wenn", "ob", "als", "obwohl", "damit", "bevor"}


def test_every_nebensaetze_puzzle_accepts_the_other_clause_order(de_rows):
    """Clause-first and clause-second are both taught; each solution's goal accepts the other order too."""
    seen = {"first": 0, "second": 0}
    conjunctions = set()
    for row in de_rows:
        if row["grammar"] != "nebensaetze":
            continue
        tokens = sentence_tokens(row["solution_code"])
        assert tokens.count(",") == 1
        comma = tokens.index(",")
        if tokens[0].casefold() in CONJUNCTIONS:
            seen["first"] += 1
            conjunctions.add(tokens[0].casefold())
            sub, main = tokens[1:comma], tokens[comma + 1:]
            other = [main[1], main[0], *main[2:], ",", tokens[0], *sub]
        else:
            seen["second"] += 1
            main, sub = tokens[:comma], tokens[comma + 2:]
            conjunctions.add(tokens[comma + 1].casefold())
            finite = next(p for p in check_sentence(main).phrases if p.role == "verb")
            other = [tokens[comma + 1], *sub, ",", main[finite.start], *main[:finite.start], *main[finite.end:]]
        result = check_sentence(sentence_tokens(sentence_text(other)), row["data"]["goal"])
        assert result.ok, (row["id"], sentence_text(other), result.to_dict("en"))
    assert min(seen.values()) >= 10
    assert conjunctions == CONJUNCTIONS


def test_phase_c_grammar_points_have_enough_puzzles(de_rows):
    for key in ("nebensaetze", "relativsaetze"):
        visible = [r for r in de_rows if r["grammar"] == key and not r["debug_only"]]
        assert len(visible) >= 25
        assert {r["type"] for r in visible} == {"fill_blank", "find_bug", "predict_output", "parsons", "listen"}
        assert {r["tier"] for r in visible} == {1, 2, 3}
    ends = [r for r in de_rows if r["grammar"] == "relativsaetze" and not r["debug_only"]
            and r["solution_code"].count(",") == 2]
    assert len(ends) >= 8  # embedded relative clauses


@pytest.mark.parametrize("main,conjunction,modal,singular", [
    ("Wir üben", "damit", "können", "kann"),
    ("Wir lernen", "weil", "wollen", "will"),
])
def test_plural_modal_v2_in_subordinate(main, conjunction, modal, singular):
    result = check(f"{main}, {conjunction} wir {modal} die Prüfung bestehen.")
    reference = check(f"{main}, {conjunction} ich {singular} die Prüfung bestehen.")
    assert result.error_group == reference.error_group == "sub_verb_position"
    for lang in ("vi", "en"):
        assert result.message(lang) == reference.message(lang).replace(singular, modal)


@pytest.mark.parametrize("pronoun", ["ihn", "er", "es", "sie", "dich"])
@pytest.mark.parametrize("lang", ["vi", "en"])
@pytest.mark.parametrize("reveal", [False, True])
def test_personal_pronoun_in_relative_slot(pronoun, lang, reveal):
    result = check(f"Das ist der Mann, {pronoun} ich kenne.")
    reference = check("Das ist der Mann, der ich kenne.")
    assert (result.error_group, result.expected) == ("relative_pronoun", "den")
    assert result.message(lang, reveal=reveal) == reference.message(lang, reveal=reveal).replace("'der'", f"'{pronoun}'")


@pytest.mark.parametrize("group", list(PRIORITY))
@pytest.mark.parametrize("level_id", ["d9", "d10"])
def test_get_rows_hint_accepts_checker_groups(client, group, level_id):
    response = client.get(f"/api/rows/levels/{level_id}/hint", params={"level": 1, "error_group": group})
    assert response.status_code == 200
    from app import hints
    assert response.json() == hints.rows_hint(rows.get_level(level_id), 1, group)


def test_get_rows_hint_rejects_unknown_group(client):
    assert client.get("/api/rows/levels/d9/hint", params={"level": 1, "error_group": "unknown"}).status_code == 422
