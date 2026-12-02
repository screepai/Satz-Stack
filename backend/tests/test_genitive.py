"""Genitive morphology participates in grammatical readings before goal matching."""
import shutil

import pytest
import yaml

from app.checker import (
    PRIORITY, _corrected_phrases, _hint, check_sentence, gender_marks, sentence_tokens,
    tutor_evidence,
)
from app.lexicon import DEFAULT_PATH, LexiconError, load_lexicon


def check(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


# Independent genitive oracle, including all possessive stems and kein.
DETERMINERS = {
    "def": ("des", "der", "des", "der"),
    "indef": ("eines", "einer", "eines", None),
    "neg": ("keines", "keiner", "keines", "keiner"),
    "mein": ("meines", "meiner", "meines", "meiner"),
    "dein": ("deines", "deiner", "deines", "deiner"),
    "sein": ("seines", "seiner", "seines", "seiner"),
    "ihr": ("ihres", "ihrer", "ihres", "ihrer"),
    "unser": ("unseres", "unserer", "unseres", "unserer"),
    "euer": ("eures", "eurer", "eures", "eurer"),
}


@pytest.mark.parametrize("valid", [True, False], ids=["pass", "fail"])
@pytest.mark.parametrize("kind,index", [
    (kind, index) for kind, forms in DETERMINERS.items()
    for index, form in enumerate(forms) if form is not None
])
def test_every_determiner_gender_cell(kind, index, valid):
    article = DETERMINERS[kind][index]
    noun = ("Mannes", "Frau", "Kindes", "Kinder")[index]
    # Wrong case for the same gender; feminine/plural nouns have no genitive suffix.
    wrong = (("dem", "die", "dem", "den") if kind == "def" else
             ("einem", "eine", "einem", None) if kind == "indef" else
             tuple(stem + ending for stem, ending in zip(
                 ["kein" if kind == "neg" else "eur" if kind == "euer" else kind] * 4,
                 ("em", "e", "em", "en"))))[index]
    sentence = f"Ich bleibe wegen {article if valid else wrong} {noun}"
    result = check(sentence)
    if valid:
        assert result.ok, (sentence, result.to_dict("en"))
    else:
        group = "wrong_article" if kind == "neg" else "wrong_case"
        assert (result.error_group, result.expected) == (group, article), result.to_dict("en")


@pytest.mark.parametrize("lemma,forms,wrong", [
    ("Tisch", ("Tisches", "Tischs"), "Tisch"),
    ("Mann", ("Mannes", "Manns"), "Mann"),
    ("Haus", ("Hauses",), "Hauss"),
    ("Student", ("Studenten",), "Students"),
    ("Herr", ("Herrn", "Herren"), "Herr"),
    ("Junge", ("Jungen",), "Junges"),
    ("Nachbar", ("Nachbarn", "Nachbars"), "Nachbar"),
])
def test_noun_endings_and_variants(lemma, forms, wrong):
    for form in forms:
        assert check(f"Ich bleibe trotz des {form}").ok
    result = check(f"Ich bleibe trotz des {wrong}")
    assert (result.error_group, result.expected) == ("genitive_ending", forms[0])
    assert load_lexicon().nouns[lemma].form("gen") == forms[0]


@pytest.mark.parametrize("prep", ["wegen", "trotz", "während", "statt"])
def test_prepositions_and_spoken_dative(prep):
    assert load_lexicon().prepositions[prep]["case"] == "gen"
    assert check(f"Ich bleibe {prep} des Wetters").ok
    result = check(f"Ich bleibe {prep} dem Wetter")
    assert result.error_group == "wrong_case"
    for lang, note in (("vi", "văn nói"), ("en", "speech")):
        for reveal in (False, True):
            assert note in result.message(lang, reveal)
    # Feminine dative and genitive are syncretic.
    assert check(f"Ich bleibe {prep} der Arbeit").ok
    assert check(f"Ich bleibe {prep} den Kindern").error_group == "wrong_case"
    assert check(f"Ich bleibe {prep} der Kindern").error_group == "wrong_case"


@pytest.mark.parametrize("sentence", [
    "Ich sehe das Auto meines Vaters", "Das Auto meines Vaters kommt",
    "Die Farbe des Hauses ist gut", "Die Farbe der Häuser ist gut",
    "Ich spreche mit dem Vater des Kindes", "Mit dem Vater des Kindes spreche ich",
    "Das Auto meines alten Vaters ist gut", "Ich sehe das rote Auto meines alten Vaters",
    "Ich sehe das Auto meines Vaters heute", "Ich möchte das Auto meines Vaters sehen",
    "Ich habe das Auto meines Vaters gesehen", "Ich bleibe, weil das Auto meines Vaters kommt",
    "Ich bleibe wegen des Autos meines Vaters",
    "Ich schenke das Buch der Frau", "Ich schenke der Frau das Buch",
    "Ich schenke dem Kind das Buch meines Vaters",
])
def test_attribute_readings_and_surrounding_grammar(sentence):
    assert check(sentence).ok, check(sentence).to_dict("en")


@pytest.mark.parametrize("sentence", [
    "Ich sehe das Auto des Vaters des Mannes",  # nested attribute
    "Ich sehe meines Vaters das Auto",  # only postnominal attributes
])
def test_out_of_scope_attribute_orders_do_not_pass(sentence):
    assert not check(sentence).ok


def test_unknown_names_are_unknown_tiles():
    with pytest.raises(LexiconError, match="Zedolinks"):
        check("Ich sehe Zedolinks Auto")


@pytest.mark.parametrize("article,adjective,noun", [
    ("des", "roten", "Autos"), ("eines", "alten", "Mannes"),
    ("meines", "kleinen", "Kindes"), ("der", "alten", "Frau"),
    ("der", "kleinen", "Kinder"), ("keiner", "kleinen", "Kinder"),
    ("", "schlechten", "Wetters"), ("", "kalten", "Windes"),
    ("", "kalter", "Milch"), ("", "kleiner", "Kinder"),
])
def test_genitive_adjective_endings(article, adjective, noun):
    assert check(f"Ich bleibe trotz {article} {adjective} {noun}").ok
    result = check(f"Ich bleibe trotz {article} gut {noun}")
    expected = "guter" if not article and noun in ("Milch", "Kinder") else "guten"
    assert (result.error_group, result.expected) == ("adjective_ending", expected)


def test_goal_requires_the_attribute_and_its_determiner():
    goal = {"subj": "ich", "verb": "sehen", "obj": {
        "noun": "Auto", "gen": {"noun": "Vater", "det": "poss", "adjective": "alt"}}}
    for sentence in ("Ich sehe das Auto meines alten Vaters", "Das Auto meines alten Vaters sehe ich"):
        assert check(sentence, goal).ok
        assert check(sentence, {"adjective": "alt"}).ok
    for phrase in ("das Auto", "das Auto des alten Vaters", "das Auto meines alten Bruders",
                   "das Auto meines kleinen Vaters"):
        assert check(f"Ich sehe {phrase}", goal).error_group == "wrong_meaning"
    assert _hint({"noun": "Auto", "gen": {"noun": "Tisch", "det": "def"}},
                 "akk", load_lexicon()) == "das Auto des Tisches"
    assert "meines Vaters" in check("Ich sehe", {"obj": {
        "noun": "Auto", "gen": {"noun": "Vater", "det": "poss"}}}).expected


def test_attribute_goals_on_subject_second_object_and_pp():
    for sentence, goal in [
        ("Das Auto meines Vaters kommt", {"subj": {"noun": "Auto", "gen": {"noun": "Vater"}}}),
        ("Ich schenke dem Kind das Auto meines Vaters", {"obj2": {"noun": "Auto", "gen": {"noun": "Vater"}}}),
        ("Ich spreche mit dem Vater des Kindes", {"pps": [{"prep": "mit", "noun": "Vater", "gen": {"noun": "Kind"}}]}),
    ]:
        assert check(sentence, goal).ok
        assert check(sentence.replace("Vaters", "Bruders").replace("Kindes", "Mannes"), goal).error_group == "wrong_meaning"


def test_priority_and_cheapest_reading():
    order = list(PRIORITY)
    start = order.index("wrong_article")
    assert order[start:start + 4] == ["wrong_article", "adjective_ending", "genitive_ending", "comparative_form"]
    result = check("Ich bleibe wegen des alte Mann")
    assert [i.group for i in result.issues] == ["adjective_ending", "genitive_ending"]
    assert check("Ich bleibe wegen dem alte Mann").error_group == "wrong_case"
    result = check("Die Farbe der Häuser ist gut")
    assert result.ok
    assert next(p for p in result.phrases if p.role == "genitive").number == "pl"


@pytest.mark.parametrize("lang,rule", [("vi", "sở hữu cách"), ("en", "genitive")])
def test_reveal_rule_messages_and_leak_guard(lang, rule):
    tokens = sentence_tokens("Ich sehe das Auto meines Vater")
    result = check_sentence(tokens)
    assert result.error_group == "genitive_ending"
    assert "Vaters" in result.message(lang, reveal=True)
    assert "Vaters" not in result.message(lang, reveal=False)
    assert rule in result.message(lang, reveal=False)
    phrases = _corrected_phrases(tokens, result, {})
    assert "meines Vaters" in phrases
    evidence = tutor_evidence(tokens, {}, result, lang=lang)
    assert "meines Vaters" in evidence["_tutor_guard"]["phrases"]


@pytest.mark.parametrize("lang,label", [("vi", "không có mạo từ"), ("en", "no article")])
@pytest.mark.parametrize("reveal", [False, True])
@pytest.mark.parametrize("sentence", ["Ich trinke kalt Wasser", "Ich bleibe trotz schlecht Wetters"])
def test_no_article_message(lang, label, reveal, sentence):
    result = check(sentence)
    message = result.message(lang, reveal)
    assert result.error_group == "adjective_ending"
    assert label in message
    assert f"'{label}'" not in message and "∅" not in message


def test_genitive_forms_are_indexed_with_first_form_canonical():
    lex = load_lexicon()
    source = yaml.safe_load((DEFAULT_PATH / "nouns_genitive.yaml").read_text(encoding="utf-8"))["genitive"]
    assert len(source) == 407
    for lemma, forms in source.items():
        forms = [forms] if isinstance(forms, str) else forms
        assert lex.nouns[lemma].form("gen") == forms[0]
        for form in forms:
            assert (lex.nouns[lemma], "sg") in lex.noun_forms[form]
    assert lex.nouns["Frau"].form("gen") == "Frau"
    assert lex.nouns["Kind"].form("gen", "pl") == "Kinder"


@pytest.mark.parametrize("value", [None, [], ["tisches"], [12], "two words"])
def test_genitive_lexicon_validation(tmp_path, value):
    for source in DEFAULT_PATH.glob("*.yaml"):
        shutil.copyfile(source, tmp_path / source.name)
    target = tmp_path / "nouns_genitive.yaml"
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    data["genitive"]["Tisch"] = value
    target.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(LexiconError, match="genitive"):
        load_lexicon(tmp_path)


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_attribute_trace_and_gender_marks(lang):
    from app.rows import AsmLine, _run_satz

    tokens = sentence_tokens("Ich sehe das Auto meines Vaters")
    line = AsmLine(0, 0, [str(i) for i in range(len(tokens))], tokens)
    result = _run_satz({"rows": 1, "sentences": [{"check": {}}], "tokens": []},
                       [line], True, None, lang)
    assert result["passed"]
    assert any("Genitiv" in step["bindings"].values() for step in result["trace"]["steps"])
    assert gender_marks("Ich sehe das Auto meines Vaters", {}) == [
        {"word": "Auto", "gender": "n"}, {"word": "Vaters", "gender": "m"}]
