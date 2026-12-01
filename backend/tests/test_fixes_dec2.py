import pytest
from app.checker import check_sentence, sentence_tokens
from app.lexicon import load_lexicon


@pytest.mark.parametrize("pronoun", ["du", "Ihr", "ihr"])
def test_sie_imperative_requires_sie(pronoun):
    goal = dict(mood="imperative", person="Sie", verb="nehmen", obj={"noun":"Schlüssel"})
    result = check_sentence(sentence_tokens(f"Nehmen {pronoun} den Schlüssel!"), goal)
    assert result.error_group == "imperative_form", result.to_dict("en")
    assert check_sentence(sentence_tokens("Nehmen Sie den Schlüssel!"), goal).ok


def test_degree_changes_goal_meaning():
    goal = dict(mood="imperative", person="ihr", verb="sein", adjective="leise")
    assert check_sentence(sentence_tokens("Seid leise!"), goal).ok
    assert check_sentence(sentence_tokens("Seid zu leise!"), goal).error_group == "wrong_meaning"
    assert check_sentence(sentence_tokens("Seid zu leise!")).ok
    assert check_sentence(sentence_tokens("Seid zu leise!"), dict(goal, adverbs=["zu"])).ok
    assert not check_sentence(sentence_tokens("Seid leise!"), dict(goal, adverbs=["zu"])).ok
    assert check_sentence(sentence_tokens("Ich bin freundlich zu dem Kind."),
                          dict(subj="ich", verb="sein", adjective="freundlich")).ok


@pytest.mark.parametrize("text", ["Er wird Arzt.", "Sie wird Lehrerin.", "Er wird ein guter Arzt."])
def test_werden_predicate(text):
    result = check_sentence(sentence_tokens(text))
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("lemma,right,wrong,noun", [
    ("lesen", "Lies", "Les", "Buch"), ("sehen", "Sieh", "Seh", "Bild"),
])
def test_e_to_ie_imperatives(lemma, right, wrong, noun):
    goal = dict(mood="imperative", person="du", verb=lemma, obj={"noun":noun})
    lex = load_lexicon()
    assert lex.verbs[lemma]["imperative"]["du"] == [right.lower()]
    assert lemma in lex.verb_forms[wrong.lower()]
    assert check_sentence(sentence_tokens(f"{right} das {noun}!"), goal).ok
    result = check_sentence(sentence_tokens(f"{wrong} das {noun}!"), goal)
    assert result.error_group == "imperative_form"
