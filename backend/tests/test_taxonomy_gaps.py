import pytest
from app.checker import check_sentence, sentence_tokens
from app.bank import public_puzzle


def check(text, goal=None):
    return check_sentence(sentence_tokens(text), goal)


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
