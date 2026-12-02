import pytest
from app.checker import check_sentence, sentence_tokens
from app.bank import public_puzzle


def check(text, goal=None):
    return check_sentence(sentence_tokens(text), goal)


@pytest.mark.parametrize("number,correct,other", [
    ("sg", "Wohnt sie in Berlin?", "Wohnen sie in Berlin?"),
    ("pl", "Wohnen sie in Berlin?", "Wohnt sie in Berlin?"),
])
def test_sie_number_is_optional_in_pronoun_goals(number, correct, other):
    goal = {"subj": {"pronoun": "sie", "number": number}, "verb": "wohnen", "question": "yesno"}
    assert check(correct, goal).ok
    assert check(other, goal).error_group == "wrong_meaning"
    assert not check("Wohnen sie und er in Berlin?", goal).ok
    assert check(other, {**goal, "subj": "sie"}).ok
    assert check(other).ok


def test_object_roles_guide_repairs():
    goal = {"subj": "ich", "verb": "geben", "obj": "ihm", "obj2": {"noun": "Buch", "det": "def"}}
    result = check("Ich gebe ihn das Buch", goal)
    assert (result.error_group, result.tile, result.expected) == ("pronoun_case", 2, "ihm")
    assert check("Ich gebe ihm das Buch", goal).ok
    assert check("Sie liebt er", {"subj": "er", "obj": "sie"}).ok
    assert check("Sie liebt er", {"subj": "sie", "obj": "ihn"}).expected == "ihn"


@pytest.mark.parametrize("wrong,right,card,en,vi", [
    ("Ich helfe keinen Mann", "Ich helfe keinem Mann", "dativ", "dative", "Dativ"),
    ("Ich spiele mit kein Kind", "Ich spiele mit keinem Kind", "dativ", "dative", "Dativ"),
    ("Der Zeit ist gut", "Die Zeit ist gut", None, "feminine", "giống cái"),
])
def test_article_feedback_explains_the_ending(wrong, right, card, en, vi):
    from app.grammar_cards import feedback_card
    result = check(wrong)
    assert not result.ok and check(right).ok
    assert en in result.message("en", reveal=False) and vi in result.message("vi", reveal=False)
    if card:
        assert feedback_card(result.error_group, result.issues[0]) == card
    else:
        assert "subject" in result.message("en", reveal=False)
        assert "chủ ngữ" in result.message("vi", reveal=False)


@pytest.mark.parametrize("text", [
    "Ich habe ein bisschen Zeit", "Ich habe ein bisschen Wasser",
    "Ein bisschen Zeit ist gut", "Ein bisschen Wasser ist kalt",
    "Ich habe wenig Zeit", "Ich habe wenige Freunde",
    "Ich spiele auch Fußball", "Ich habe schon ein Auto",
    "Ich kenne den Mann schon", "Ich kenne ihn auch", "Ich komme auch",
    "Ich habe den Film schon gesehen", "Er hat weniger Zeit", "Er hat weniger Freunde",
])
def test_accepted(text):
    result = check(text)
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("text", ["Ich habe wenig Freunde", "Ich habe wenige Zeit"])
def test_quantity(text):
    result = check(text)
    assert result.error_group == "adjective_ending"
    assert result.issues[0]._template == "quantity"


@pytest.mark.parametrize("text", ["Ich spiele Fußball auch", "Ich habe ein Auto schon", "Ich wohne in Berlin schon"])
def test_adverb(text):
    result = check(text)
    assert result.error_group == "word_order"
    assert result.issues[0]._template == "word_order_adverb"


@pytest.mark.parametrize("subject,other,sentence", [
    ("du", "Sie", "Sie kommen"), ("Sie", "du", "Du kommst"),
    ("ihr", "du", "Du kommst"), ("du", "ihr", "Ihr kommt"),
])
def test_address(subject, other, sentence):
    result = check(sentence, {"subj": subject, "verb": "kommen"})
    assert result.error_group == "wrong_meaning"
    assert result.issues[0]._template == "address"
    assert subject in result.message("en")
    assert subject in result.message("vi")


def test_ordering():
    text = "Ich haben wenige Zeit"
    ordinary = check(text)
    focused = check(text, {"focus": ["wrong_conjugation"]})
    quiet = check(text, {"quiet": ["adjective_ending"]})
    assert ordinary.error_group == "adjective_ending"
    assert focused.error_group == quiet.error_group == "wrong_conjugation"
    assert {i.group for i in ordinary.issues} == {i.group for i in focused.issues}
    assert not check("Ich habe wenige Zeit", {"quiet": ["adjective_ending"]}).ok



@pytest.mark.parametrize("key", ["focus", "quiet"])
@pytest.mark.parametrize("groups", [["typo"], "wrong_case", [3]])
def test_invalid_groups(key, groups):
    with pytest.raises(ValueError):
        check("Ich komme", {key: groups})


def test_bank_reporting_preferences_are_private():
    import json
    import sqlite3
    from app import bank
    with sqlite3.connect(bank.DB_PATH) as con:
        con.row_factory = sqlite3.Row
        rows = [bank._row_to_dict(row) for row in con.execute("SELECT * FROM puzzles")]
    focused = [row for row in rows if row["data"].get("goal", {}).get("focus")]
    assert focused
    for row in focused:
        payload = public_puzzle(row)
        assert '"focus"' not in json.dumps(payload)
        assert '"quiet"' not in json.dumps(payload)


def test_she_is_not_formal_address():
    result = check("Sie kommt", {"subj": "du", "verb": "kommen"})
    assert result.issues[0]._template == "wrong_meaning"


@pytest.mark.parametrize("text", [
    "Ich bin ein bisschen müde", "Ich spreche ein bisschen Deutsch",
    "Ich habe ein bisschen", "Ich schlafe ein bisschen",
    "Ein bisschen schlafe ich", "Ich bin ein bisschen kalt",
    "Ich kaufe es heute", "Heute kaufe ich es", "Ich habe es heute gekauft",
    "Heute regnet es", "Gibt es einen Bus?", "Heute gibt es einen Bus",
    "Ich spiele mit zwei Kindern", "Ich habe zwei kleine Kinder",
    "Ich spiele mit zwei kleinen Kindern", "Zwei kleine Kinder spielen",
    "Ich habe zwei Wasser", "Ich habe viele Freunde", "Ich sehe den Studenten",
    "Ich spiele mit den Kindern", "Ich sehe den Mann", "Ich gehe ins Kino",
    "Ich esse", "Ich lese", "Ich höre", "Ich öffne", "Ich kaufe",
    "Wie viel kostet die Karte?", "Ich höre zu", "Ich räume auf",
    "Ich schließe ab", "Ich bestehe", "Ich rufe an",
    "Ich besuche meine Mutter", "Ich warte auf den Bus",
    "Ich kaufe Brot für meine Mutter", "Ich warte für meine Mutter",
    "Ich bleibe , weil ich lese", "Ich bleibe , weil ich besuche",
    "Ich versuche , zu besuchen",
    "Ich habe Deutsch schon gelernt", "Ich will Deutsch auch lernen",
    "Ich habe schon gegessen", "Ich habe Hausaufgaben schon gemacht",
    "Auch spiele ich Fußball", "Schon habe ich gegessen",
    "Ich bleibe , weil ich schon esse", "Ich bleibe , weil ich auch lerne",
])
def test_followup_accepted(text):
    result = check(text)
    assert result.ok, (text, result.to_dict("en"))


@pytest.mark.parametrize("text,group,template", [
    ("Ich habe ein bisschen Freunde", "extra_word", "extra_word"),
    ("Ich bin ein bisschen kaltes", "adjective_ending", "adjective_ending"),
    ("Ich kaufe heute es", "word_order", "word_order_es"),
    ("Ich habe heute es gekauft", "word_order", "word_order_es"),
    ("Ich habe zwei Kind", "wrong_case", "plural_form"),
    ("Ich habe zwei kleinen Kinder", "adjective_ending", "adjective_ending"),
    ("Ich spiele mit zwei kleine Kindern", "adjective_ending", "adjective_ending"),
    ("Ich sehe den Student", "wrong_case", "weak_noun"),
    ("Ich spiele mit den Kinder", "wrong_case", "dat_plural_n"),
    ("Ich habe viele Freund", "wrong_case", "plural_form"),
    ("Ich sehe dem Mann", "wrong_case", "object_case"),
    ("Gehe ins Kino", "missing_element", "subject"),
    ("Ich besuche", "missing_element", "object_required"),
    ("Ich brauche", "missing_element", "object_required"),
    ("Es gab ein Test", "wrong_case", "object_case"),
    ("Heute gab es ein Test", "wrong_case", "object_case"),
    ("Ich warte für den Bus", "wrong_preposition", "wrong_preposition"),
    ("Ich habe Fußball gespielt auch", "word_order", "word_order_bracket_adverb"),
    ("Ich will Deutsch lernen auch", "word_order", "word_order_bracket_adverb"),
    ("Ich habe Fußball gespielt schon", "word_order", "word_order_bracket_adverb"),
    ("Ich könnte arbeiten", "wrong_meaning", "polite_scope"),
    ("Ich hätte Zeit", "wrong_meaning", "polite_scope"),
    ("Ich wäre müde", "wrong_meaning", "polite_scope"),
    ("Der Mann gab es", "wrong_case", "object_case"),
    ("Gestern gab der Mann es", "wrong_case", "object_case"),
])
def test_followup_rejected(text, group, template):
    result = check(text)
    assert not result.ok
    assert (result.error_group, result.issues[0]._template) == (group, template), result.to_dict("en")
    for reveal in (True, False):
        assert result.message("vi", reveal) != result.message("en", reveal)
        assert "{" not in result.message("vi", reveal)
        assert "{" not in result.message("en", reveal)


@pytest.mark.parametrize("word", [
    "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn",
    "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn",
    "achtzehn", "neunzehn", "zwanzig", "dreißig", "vierzig", "fünfzig", "hundert",
])
def test_number_lexicon_and_plural(word):
    from app.lexicon import load_lexicon
    entry = load_lexicon().numbers[word.casefold()]
    assert entry["vi"] and entry["en"] and entry["value"] >= 2
    assert check(f"Ich habe {word} Kinder").ok
    assert check(f"Ich spiele mit {word} Kindern").ok
    result = check(f"Ich habe {word} Kind")
    assert result.issues[0]._template == "plural_form"


def test_missing_subject_message_and_imperative():
    result = check("Gehe ins Kino")
    assert "Vietnamese" in result.message("en") and "Tiếng Việt" in result.message("vi")
    assert check("Gehe ins Kino", {"mood": "imperative", "person": "du", "verb": "gehen"}).ok


def test_missing_object_goal_keeps_case_hint():
    assert check("Ich helfe", {"obj": {"noun": "Mann"}}).expected == "dem Mann"
    result = check("Ich besuche", {"verb": "besuchen", "obj": {"noun": "Mann"}})
    assert result.error_group == "missing_element" and result.expected == "den Mann"


@pytest.mark.parametrize("word", ["auch", "schon"])
def test_adverb_before_main_finite(word):
    result = check(f"Ich {word} spiele Fußball")
    assert not result.ok
    assert any(i._template == "word_order_bracket_adverb" for i in result.issues)


@pytest.mark.parametrize("text,goal,template", [
    ("Ich muss arbeiten", {"subj": "ich", "verb": "arbeiten", "modal": "müssen", "tense": "past"}, "past_tense"),
    ("Ich habe gern einen Kaffee", {"subj": "ich", "verb": "haben", "polite": True}, "polite_form"),
    ("Du kommst", {"subj": "Sie", "verb": "kommen"}, "address"),
])
def test_meaning_requires_named_goal(text, goal, template):
    assert check(text).ok
    assert check(text, goal).issues[0]._template == template


def test_authored_goal_audit():
    import random
    from pathlib import Path
    import yaml
    from scripts import generate_bank_de as gen
    for tpl in gen.load_templates():
        if tpl["type"] not in ("transform", "reply", "parsons"):
            continue
        for number, block in enumerate(tpl["blocks"], 1):
            for ctx in gen.contexts(block, random.Random(0)):
                goal = gen.render(block["goal"], ctx)
                goal.update(gen.render(block.get("goal_extra", {}), ctx))
                text = " ".join(gen.render(block.get(k, tpl.get(k, "")), ctx)
                                for k in ("prompt_en", "instruction_en"))
                _assert_named_goal(text, goal, (tpl["id"], number))
    for path in (Path(__file__).resolve().parents[1] / "content/levels").glob("*.yaml"):
        level = yaml.safe_load(path.read_text(encoding="utf8"))
        for sentence in level["sentences"]:
            _assert_named_goal(sentence["goal_en"] + " " + level["goal_en"], sentence["check"], path.name)


def _assert_named_goal(text, goal, location):
    import re
    if re.search(r"\b(yesterday|last night|last week|past|Perfekt)\b", text, re.I):
        assert goal.get("tense") in ("past", "perfekt"), (location, text, goal)
    if re.search(r"\bpolitely?\b", text, re.I) and goal.get("mood") != "imperative":
        assert goal.get("polite"), (location, text, goal)
    for person in ("du", "ihr", "Sie"):
        if f"({person})" in text:
            assert goal.get("person", goal.get("subj")) == person, (location, text, goal)


def test_kept_followup_content_and_private_preferences(bank_build):
    from scripts import generate_bank_de as gen
    puzzles, report, problems = bank_build
    assert not problems and len(gen.load_templates()) == 24
    assert next(r for r in report if r["template"] == "satzbau_parsons" and r["block"] == 38)["kept"] == 5
    assert next(r for r in report if r["template"] == "satzbau_parsons" and r["block"] == 44)["kept"] == 3
    assert next(r for r in report if r["template"] == "artikel_parsons" and r["block"] == 11)["kept"] == 4
    import json
    for puzzle in puzzles:
        goal = puzzle["data"]["goal"]
        if goal.get("focus") or goal.get("quiet"):
            public = json.dumps(public_puzzle(puzzle))
            assert '"focus"' not in public and '"quiet"' not in public
        assert all("{" not in h for key in ("hints", "hints_en") for h in puzzle[key])
        assert all("{" not in puzzle[key] for key in ("explanation", "explanation_en"))
