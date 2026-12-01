import pytest
from app.checker import PRIORITY, check_sentence, sentence_tokens


@pytest.mark.parametrize("text,rule", [
    ("Ich fahre nach Berlin morgen.", "time"),
    ("Ich bleibe zu Hause heute.", "time"),
    ("Ich spiele Fußball gern.", "Gern"),
    ("Ich gebe das Buch dem Mann.", "dative"),
])
def test_clear_errors(text, rule):
    result = check_sentence(sentence_tokens(text))
    assert result.error_group == "word_order", result.to_dict("en")
    assert rule in result.message("en", reveal=False)
    assert result.message("vi", reveal=False)


@pytest.mark.parametrize("text", [
    "Ich fahre morgen nach Berlin.", "Morgen fahre ich nach Berlin.",
    "Nach Berlin fahre ich morgen.", "Den Kaffee trinke ich morgen.",
    "Ich spiele gern Fußball.", "Heute spiele ich gern Fußball.",
    "Gern spiele ich Fußball.", "Ich spiele heute gern Fußball.",
    "Ich arbeite gern.", "Ich gebe dem Mann das Buch.",
    "Das Buch gebe ich dem Mann.", "Dem Mann gebe ich das Buch.",
    "Ich gebe es ihm.", "Ich gebe ihm das Buch.", "Ich gebe es dem Mann.",
    "Ich kaufe auch das Buch.", "Ich bin schon müde.",
    "Ich warte auf den Bus morgen.", "Ich denke an den Mann morgen.",
])
def test_valid_orders(text):
    result = check_sentence(sentence_tokens(text))
    assert result.ok, result.to_dict("en")


def test_priority_and_pronoun_rule():
    assert PRIORITY["word_order"] == PRIORITY["verb_position"] + 1
    assert PRIORITY["negation"] == PRIORITY["word_order"] + 1
    assert check_sentence(sentence_tokens("Ich gebe ihm es.")).error_group == "pronoun_order"
