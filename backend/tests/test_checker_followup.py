"""Preserve ordinary German while enforcing the requested beginner rules."""
import pytest

from app.checker import check_sentence, sentence_tokens
from app.lexicon import LexiconError, load_lexicon


@pytest.mark.parametrize("text", [
    "Ich bitte um Hilfe", "Störe ich ?", "Ich störe nicht",
    "Ich brauche und kaufe ein Buch", "Ich brauche oder kaufe ein Buch",
    "Ich kenne und besuche den Mann", "Ich brauche und kaufe zwei Bücher",
    "Ich brauche und der Mann kauft ein Buch", "Ich schlafe und kaufe ein Buch",
    "Ich setze auf dich", "Ich setze auf den Mann",
    "Ich gehöre zu dir", "Der Mann gehört zu mir", "Ich gehöre zur Familie",
    "Wir haben heute frei", "Heute haben wir frei", "Hast du morgen frei?",
    "Die zwei Kinder spielen", "Meine zwei Kinder spielen",
    "Ich spiele mit meinen zwei Kindern", "Mit meinen zwei Kindern spiele ich",
    "Die zwei kleinen Kinder spielen", "Meine zwei kleinen Kinder spielen",
    "Ich spiele mit meinen zwei kleinen Kindern",
    "Es ist zwei Uhr", "Um acht Uhr komme ich", "Ich komme um acht Uhr",
    "Ich komme gegen acht Uhr", "Es ist zwanzig Uhr",
    "Ich bin zwanzig", "Ich bin zwanzig Jahre alt", "Du bist zwei Jahre alt",
    "Ich habe zwei", "Ich kaufe zwei", "Ich sehe die zwei Uhren",
])
def test_everyday_german_remains_accepted(text):
    result = check_sentence(sentence_tokens(text))
    assert result.ok, (text, result.to_dict("en"))


@pytest.mark.parametrize("lemma", [
    "anklicken", "ankreuzen", "anmachen", "ausfüllen", "beenden", "begründen",
    "benutzen", "beschreiben", "besichtigen", "leihen", "stören", "untersuchen",
    "vergleichen", "verschieben", "austauschen",
])
def test_reviewed_absolute_verb_uses(lemma):
    verb = load_lexicon().verbs[lemma]
    words = ["Ich", verb["present"][0], "heute"]
    if verb.get("particle"):
        words.append(verb["particle"])
    result = check_sentence(words)
    assert result.ok, (lemma, result.to_dict("en"))


@pytest.mark.parametrize("text,template,expected", [
    ("Ich brauche und kaufe dem Mann", "object_case", "den"),
    ("Ich brauche und helfe dem Mann", "object_case", "den"),
    ("Ich brauche und kaufe", "object_required", None),
    ("Die zwei Kind spielen", "plural_form", "Kinder"),
    ("Mein zwei Kinder spielen", "wrong_article", "meine"),
    ("Ich spiele mit meinen zwei Kinder", "dat_plural_n", "Kindern"),
    ("Ich spiele mit meine zwei Kindern", "pp_case", "meinen"),
    ("Ich habe zwei kleinen Kinder", "adjective_ending", "kleine"),
    ("Ich spiele mit meinen zwei kleine Kindern", "adjective_ending", "kleinen"),
    ("Ich setze auf dir", "fixed_case", "dich"),
    ("Ich gehöre zu dich", "fixed_case", "dir"),
])
def test_numbers_and_coordination_keep_case_checks(text, template, expected):
    result = check_sentence(sentence_tokens(text))
    assert not result.ok
    assert any(i._template == template and i.expected == expected for i in result.issues), result.to_dict("en")


@pytest.mark.parametrize("text,template", [
    ("Ich könnte arbeiten", "polite_scope"),
    ("Ich hätte Zeit", "polite_scope"),
    ("Ich wäre müde", "polite_scope"),
    ("Ich gab einen Bus", "es_gab"),
])
@pytest.mark.parametrize("goal", [None, {}, {"polite": False}, {"tense": "present"}])
def test_head_scope_rules_do_not_require_a_goal(text, template, goal):
    result = check_sentence(sentence_tokens(text), goal)
    assert not result.ok
    assert any(i._template == template for i in result.issues), result.to_dict("en")


def test_unknown_currency_is_not_a_grammar_diagnosis():
    assert "Zloty" not in load_lexicon().nouns
    with pytest.raises(LexiconError, match="Zloty"):
        check_sentence(sentence_tokens("Ich habe hundert Zloty"))


def test_shared_later_object_also_satisfies_an_explicit_goal():
    goal = {"verb": "brauchen", "obj": {"noun": "Buch", "det": "indef"}}
    result = check_sentence(sentence_tokens("Ich brauche und kaufe ein Buch"), goal)
    assert result.ok, result.to_dict("en")
