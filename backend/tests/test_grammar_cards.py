"""Grammar authoring contract and public backend integration."""
import re
import sqlite3
import pytest
import yaml
from app.grammar import KEYS
from app.grammar_cards import CARDS, CONTENT, GROUP_CARDS, validate_card, summaries
from app.checker import PRIORITY, check_sentence, sentence_tokens
from app import misaki, tutor_prompts

@pytest.fixture
def card():
    return dict(key="weil_dass", title=dict(vi="Title", en="Title"),
                rule=dict(vi="Rule", en="Rule"), pattern="Main, weil ... verb",
                examples=[dict(de="Ich lerne.", vi="A", en="A"), dict(de="Du lernst.", vi="B", en="B")],
                mistake=dict(wrong="Ich lernen.", right="Ich lerne.", note=dict(vi="Note", en="Note")), related=[])

def test_valid_fixture(card):
    assert validate_card(card, card["key"]) == card

@pytest.mark.parametrize("field,limit", [("title",40),("rule",160),("compare_vi",140)])
def test_bilingual_limits(card, field, limit):
    card[field] = dict(vi="x"*(limit+1), en="ok")
    with pytest.raises(ValueError): validate_card(card, card["key"])

@pytest.mark.parametrize("change", [
    {"key":"unknown"}, {"pattern":"x"*61}, {"examples":[]},
    {"related":["weil_dass"]}, {"related":["unknown"]}, {"extra":True}])
def test_invalid_schema(card, change):
    card.update(change)
    with pytest.raises(ValueError): validate_card(card, "weil_dass")

def test_note_limit_and_filename(card):
    card["mistake"]["note"]["en"] = "x"*121
    with pytest.raises(ValueError): validate_card(card, "weil_dass")
    with pytest.raises(ValueError): validate_card(card, "v2")

def test_complete():
    assert set(CARDS) == KEYS, f"Missing card drafts: {sorted(KEYS-set(CARDS))}"

def test_group_mapping():
    assert set(GROUP_CARDS) == set(PRIORITY)-{"empty"}
    assert set(GROUP_CARDS.values()) <= set(CARDS), "Mapped card drafts are missing"

@pytest.mark.parametrize("key", sorted(CARDS))
def test_checker_examples(key):
    card = CARDS[key]
    correct = [e[k] for e in card["examples"] for k in ("de","alt") if k in e]
    for sentence in correct + [card["mistake"]["right"]]:
        result = check_sentence(sentence_tokens(sentence))
        assert result.ok, (key, sentence, result.to_dict("en"))
    assert not check_sentence(sentence_tokens(card["mistake"]["wrong"])).ok

def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))

def test_no_solution_overlap():
    with sqlite3.connect(CONTENT.parent / "data/puzzles_de.sqlite") as con:
        columns = {r[1] for r in con.execute("pragma table_info(puzzles)")}
        fields = [f for f in ("solution_code","expected_output") if f in columns]
        solutions = {normalize(s) for row in con.execute("select "+",".join(fields)+" from puzzles") for s in row if s}
    for path in (CONTENT / "levels").glob("*.yaml"):
        level = yaml.safe_load(path.read_text(encoding="utf-8"))
        solutions.update(normalize(s["target"]) for s in level.get("sentences",[]) if "target" in s)
    overlaps = []
    for card in CARDS.values():
        for example in card["examples"]:
            for field in ("de","alt"):
                if field in example:
                    if normalize(example[field]) in solutions:
                        overlaps.append((card["key"], field, example[field]))
    assert not overlaps, f"Card examples repeat bank/scene solutions: {overlaps}"

def test_endpoint(client):
    response = client.get("/api/grammar")
    assert response.status_code == 200
    assert response.json() == list(CARDS.values())
    assert response.headers["cache-control"] == "public, max-age=86400"

def test_tool_and_summary():
    tool = next(t for t in tutor_prompts.CHAT_TOOLS if t["name"] == "open_grammar_card")
    assert set(tool["parameters"]["properties"]["key"]["enum"]) == KEYS
    assert misaki.validate_action({"type":"open_grammar_card","key":"unknown"}) is None
    for key, card in CARDS.items():
        assert misaki.validate_action({"type":"open_grammar_card","key":key}) == {"type":"open_grammar_card","key":key}
        assert summaries({"grammar":key}, "en") == [dict(key=key,title=card["title"]["en"],rule=card["rule"]["en"])]

def test_feedback_mapping(all_rows):
    from app import bank
    row = next(r for r in all_rows if r["type"] == "fill_blank")
    wrong = next(o for o in row["data"]["options"] if not o["correct"])
    result = bank.check_answer(row, option_id=wrong["id"], reveal=False)
    assert result["grammar"] == GROUP_CARDS[result["error_group"]]
    assert result["solution_code"] is None


def test_rows_feedback_mapping(client):
    from app import rows
    level = rows.get_level("d1")
    payload = rows.canonical_rows(level)
    # Leave only the given verb: the row is incomplete, without exposing a solution.
    payload[0]["tokens"] = [t for t in payload[0]["tokens"] if t["id"] == level["sentences"][0]["verb"]]
    response = client.post("/api/rows/levels/d1/run", json={"rows":payload})
    assert response.status_code == 200
    result = response.json()
    assert not result["passed"]
    assert result["grammar"] == GROUP_CARDS[result["error_group"]]


def test_fixture_summary_and_action(card, monkeypatch):
    monkeypatch.setitem(CARDS, card["key"], card)
    assert summaries({"mistakes":[{"error_group":"clause_needs_verb"}]}, "en") == [
        dict(key=card["key"], title="Title", rule="Rule")]
    assert misaki.validate_action({"type":"open_grammar_card","key":card["key"]}) == {
        "type":"open_grammar_card", "key":card["key"]}
