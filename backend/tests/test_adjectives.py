"""Adjective morphology is checked on each case-assigned reading, before goal matching."""
import pytest

from app.checker import PRIORITY, _corrected_phrases, check_sentence, sentence_tokens
from app.lexicon import load_lexicon


def check(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


# Independent grammar oracle: nominative, accusative, dative, by gender/number.
ENDINGS = {
    "weak": {"m": ("e", "en", "en"), "f": ("e", "e", "en"),
             "n": ("e", "e", "en"), "pl": ("en", "en", "en")},
    "mixed": {"m": ("er", "en", "en"), "f": ("e", "e", "en"),
              "n": ("es", "es", "en"), "pl": ("en", "en", "en")},
    "strong": {"m": ("er", "en", "em"), "f": ("e", "e", "er"),
               "n": ("es", "es", "em"), "pl": ("e", "e", "en")},
}
ARTICLES = {
    "weak": {"m": ("der", "den", "dem"), "f": ("die", "die", "der"),
             "n": ("das", "das", "dem"), "pl": ("die", "die", "den")},
    "mixed": {"m": ("ein", "einen", "einem"), "f": ("eine", "eine", "einer"),
              "n": ("ein", "ein", "einem"), "pl": ("keine", "keine", "keinen")},
}


@pytest.mark.parametrize("valid", [True, False], ids=["pass", "fail"])
@pytest.mark.parametrize("declension", ENDINGS)
@pytest.mark.parametrize("case_index", range(3), ids=["nom", "akk", "dat"])
@pytest.mark.parametrize("gender", ["m", "f", "n", "pl"])
def test_complete_ending_table(declension, case_index, gender, valid):
    noun = ({"m": "Kaffee", "f": "Milch", "n": "Wasser", "pl": "Hunde"}
            if declension == "strong" else
            {"m": "Hund", "f": "Frau", "n": "Kind", "pl": "Hunde"})[gender]
    if case_index == 2 and gender == "pl":
        noun = "Hunden"
    article = "" if declension == "strong" else ARTICLES[declension][gender][case_index]
    adjective = "gut" + (ENDINGS[declension][gender][case_index] if valid else "")
    phrase = " ".join(w for w in (article, adjective, noun) if w)
    sentence = (f"{phrase} {'kommen' if gender == 'pl' else 'kommt'}" if case_index == 0 else
                f"Ich sehe {phrase}" if case_index == 1 else f"Ich spreche mit {phrase}")
    result = check(sentence)
    if valid:
        assert result.ok, (sentence, result.to_dict("en"))
    else:
        assert result.error_group == "adjective_ending", (sentence, result.to_dict("en"))
        assert result.expected == "gut" + ENDINGS[declension][gender][case_index]


@pytest.mark.parametrize("sentence", [
    "Ich sehe den großen alten Hund", "Der große alte Hund kommt",
    "Ich spreche mit dem großen alten Hund", "Ich sehe den kleinen Jungen",
    "Ich helfe dem kleinen Jungen", "Die kleinen Jungen kommen",
    "Ich sehe den hohen Berg", "Ich sehe die teure Tasche", "Ich sehe die dunkle Straße",
    "Ich sehe den größeren Hund", "Der schnellste Zug kommt", "Ich spreche mit dem besten Freund",
    "Ein besserer Zug kommt", "Meine kleinen Kinder kommen", "Ich sehe keinen kleinen Hund",
    "Ich sehe ihren kleinen Hund", "Ich spreche mit eurem kleinen Kind",
    "Ich spreche mit den kleineren Kindern", "Die meisten Kinder kommen",
    "Ich kaufe mehr Äpfel", "Ich trinke mehr Kaffee", "Ich habe viel Zeit", "Viele Kinder kommen",
    "Der Kaffee ist heiß", "Es wird kalt", "Die Kinder sind müde", "Die Frau ist leise",
    "Der Zug ist schneller als der Bus", "Der Zug ist so schnell wie der Bus",
    "Der Zug ist am schnellsten", "Der Kaffee ist besser als der Tee", "Der Kaffee ist am besten",
    "Ich trinke gern Kaffee", "Ich trinke lieber Kaffee", "Ich trinke am liebsten Kaffee",
    "Ich bin gern im Kino", "Ich bin früh im Kino", "Ich gehe früh",
    "Ich kaufe Äpfel", "Ich trinke Kaffee", "Guter Kaffee ist heiß", "Kaltes Wasser ist gut",
    "Den großen alten Hund sehe ich", "Mit dem besten Freund spreche ich",
    "Heiß ist der Kaffee", "So schnell wie der Bus ist der Zug", "Am schnellsten ist der Zug",
    "Schneller ist der Zug als der Bus", "Der Zug ist schneller heute als der Bus",
    "Heute ist der Zug schneller als der Bus", "Ich bleibe, weil der Kaffee heiß ist",
    "Ich möchte den großen Hund sehen", "Ich habe den großen Hund gesehen",
    "Ich stehe mit dem besten Freund auf", "Ich bin am großen Bahnhof",
])
def test_passes(sentence):
    result = check(sentence)
    assert result.ok, (sentence, result.to_dict("en"))


@pytest.mark.parametrize("sentence,group,expected", [
    ("Ich sehe den große Hund", "adjective_ending", "großen"),
    ("Ich sehe den großen alte Hund", "adjective_ending", "alten"),
    ("Ich sehe den hoche Berg", "adjective_ending", "hohen"),
    ("Ich sehe die teuere Tasche", "adjective_ending", "teure"),
    ("Ich sehe die dunkele Straße", "adjective_ending", "dunkle"),
    ("Ich sehe den größeres Hund", "adjective_ending", "größeren"),
    ("Ich spreche mit dem beste Freund", "adjective_ending", "besten"),
    ("Ich sehe den guteren Hund", "comparative_form", "besseren"),
    ("Ich kaufe mehre Äpfel", "comparative_form", "mehr"),
    ("Ich trinke mehren Kaffee", "comparative_form", "mehr"),
    ("Ein schnellster Zug kommt", "comparative_form", "der"),
    ("Schnellste Züge kommen", "comparative_form", "die schnellsten"),
    ("Der Kaffee ist heiße", "adjective_ending", "heiß"),
    ("Der Kaffee ist heißer", "adjective_ending", "heiß"),
    ("Der Kaffee wird heißen", "adjective_ending", "heiß"),
    ("Der Zug ist schneller wie der Bus", "comparison_word", "als"),
    ("Der Zug ist so schnell als der Bus", "comparison_word", "wie"),
    ("Der Kaffee ist guter als der Tee", "comparative_form", "besser"),
    ("Der Kaffee ist am gutsten", "comparative_form", "besten"),
    ("Der Kaffee ist am gutesten", "comparative_form", "besten"),
    ("Der Zug ist schnellsten", "comparative_form", "am schnellsten"),
    ("Der Zug ist so schneller wie der Bus", "comparative_form", "schnell"),
    ("Der Zug ist am schnellste", "comparative_form", "schnellsten"),
    ("Der Zug ist schneller als den Bus", "wrong_case", "der"),
    ("Der Zug ist so schnell wie dem Bus", "wrong_case", "der"),
    ("Ich sehe kleinen Hund", "missing_element", "den"),
    ("Ich sehe Hund", "missing_element", "den"),
    ("Der Kaffee trinkt heiß", "extra_word", None),
    ("Der Kaffee ist gern", "extra_word", None),
    ("Der Kaffee wird lieber", "extra_word", None),
    ("Ich sehe den gern Hund", "extra_word", None),
])
def test_errors(sentence, group, expected):
    result = check(sentence)
    assert (result.error_group, result.expected) == (group, expected), result.to_dict("en")


def test_article_precedes_ending_error_and_cheapest_reading_is_retained():
    result = check("Ich sehe die große Hund")
    assert [(i.group, i.expected) for i in result.issues] == [
        ("wrong_article", "den"), ("adjective_ending", "großen")]
    assert check("Ich sehe die großen Jungen").ok  # plural beats singular plus article error
    assert check("Ich sehe den kleinen Jungen").ok  # oblique singular beats a plural case error
    groups = list(PRIORITY)
    assert groups[groups.index("wrong_article") + 1:groups.index("wrong_article") + 3] == [
        "adjective_ending", "genitive_ending"]
    assert groups[groups.index("wrong_preposition") + 1:groups.index("wrong_preposition") + 3] == [
        "wrong_conjunction", "comparison_word"]


@pytest.mark.parametrize("sentence,expected,rule", [
    ("Ich sehe den große Hund", "großen", ("yếu", "weak")),
    ("Ich sehe den guteren Hund", "besseren", ("so sánh", "comparison")),
    ("Der Zug ist schneller wie der Bus", "als", ("so sánh", "comparison")),
    ("Ein schnellster Zug kommt", "der", ("so sánh", "comparison")),
])
def test_bilingual_reveal_and_rule_only(sentence, expected, rule):
    result = check(sentence)
    for index, lang in enumerate(("vi", "en")):
        assert expected in result.message(lang, reveal=True)
        message = result.message(lang, reveal=False)
        assert expected not in message
        assert rule[index] in message
        assert sentence_tokens(sentence)[result.tile] in message


@pytest.mark.parametrize("sentence,phrase", [
    ("Ich sehe den große Hund", "den großen Hund"),
    ("Der Zug ist schneller wie der Bus", "schneller als"),
    ("Ich sehe den guteren Hund", "den besseren Hund"),
    ("Der Kaffee ist heiße", "ist heiß"),
    ("Ein schnellster Zug kommt", "der schnellste Zug"),
])
def test_corrected_phrases(sentence, phrase):
    tokens = sentence_tokens(sentence)
    assert phrase in _corrected_phrases(tokens, check_sentence(tokens), {})


def test_word_orders_keep_the_same_goal():
    goal = {"subj": "ich", "verb": "sehen", "obj": {"noun": "Hund", "det": "def"}}
    for sentence in ("Ich sehe den großen Hund", "Den großen Hund sehe ich", "Heute sehe ich den großen Hund"):
        assert check(sentence, goal).ok


def test_every_adjective_has_derivable_forms():
    lex = load_lexicon()
    assert len(lex.adjectives) == 172
    for adjective in lex.adjectives.values():
        for degree in ("positive", "comparative", "superlative"):
            for ending in ("", "e", "en", "er", "es", "em"):
                assert (adjective, degree) in lex.adjective_forms[adjective.form(degree, ending).casefold()]
    assert lex.adjectives["hoch"].form(ending="e") == "hohe"
    assert lex.adjectives["teuer"].form(ending="e") == "teure"
    assert lex.adjectives["dunkel"].form(ending="e") == "dunkle"
    assert lex.adjectives["viel"].form("comparative", "en") == "mehr"


@pytest.mark.parametrize("sentence,expected", [
    ("Der Zug ist am schnellsten als der Bus", "schneller"),
    ("Der schnellste Zug ist schneller als der Bus", None),
    ("Der Zug ist schnellster als der Bus", "schneller"),
])
def test_superlative_comparison_regression(sentence, expected):
    result = check(sentence)
    if expected is None:
        assert result.ok
    else:
        assert result.error_group == "comparative_form"
        assert result.expected == expected


@pytest.mark.parametrize("sentence,goal,wrong", [
    ("Der Zug ist schneller als der Bus", {"verb": "sein", "adjective": "schnell"}, "Der Zug ist langsamer als der Bus"),
    ("Ich sehe den schnellen Zug", {"verb": "sehen", "obj": {"noun": "Zug", "adjective": "schnell"}}, "Ich sehe den langsamen Zug"),
    ("Ich sehe den schnellen Zug", {"verb": "sehen", "adjective": "schnell"}, "Ich sehe den langsamen Zug"),
])
def test_adjective_goal_regression(sentence, goal, wrong):
    assert check(sentence, goal).ok
    assert check(wrong, goal).error_group == "wrong_meaning"
    assert check(wrong, {k: v for k, v in goal.items() if k != "adjective" and k != "obj"}).ok


@pytest.mark.parametrize("connector", ["als", "wie"])
def test_attributive_superlative_cannot_take_comparison(connector):
    assert not check(f"Der schnellste Zug {connector} der Bus kommt").ok
