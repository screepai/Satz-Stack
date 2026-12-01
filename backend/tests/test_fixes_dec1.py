"""Regression tests for the 1 Dec fixes: bare nouns, zu + schließen, sprechen + language,
Lust/Zeit questions, list joining default, question verb_position hint, scene range, grammar audio."""
import re
from pathlib import Path

import pytest

from app import hints, listen_tts, rows, tutor_prompts
from app.checker import check_sentence, sentence_tokens
from app.grammar_cards import CARDS
from app.lexicon import load_lexicon

CONTENT = Path(__file__).resolve().parents[1] / "content"


def ok(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


def group(sentence, goal=None):
    return ok(sentence, goal).error_group


# 1. job and role nouns stand bare after sein / werden
@pytest.mark.parametrize("sentence", [
    "Ich bin Student.", "Sie ist Studentin.", "Sie ist Ärztin.", "Er ist Arzt.", "Ich bin Lehrer.",
    "Sie ist Lehrerin.", "Er ist Verkäufer.", "Sie ist Kellnerin.", "Er ist Polizist.", "Er ist Fahrer.",
])
def test_job_nouns_are_bare_after_sein(sentence):
    assert ok(sentence).ok, sentence


def test_bare_role_noun_is_only_licensed_after_sein():
    assert group("Ich sehe Student.") == "missing_element"
    assert group("Student ist müde.") == "missing_element"
    assert ok("Ich bin der Student.").ok


def test_every_job_noun_carries_the_flag():
    nouns = load_lexicon().nouns
    for lemma in ("Student", "Studentin", "Arzt", "Ärztin", "Lehrer", "Lehrerin", "Verkäufer", "Kellner",
                  "Kellnerin", "Polizist", "Chef", "Chefin", "Fahrer", "Kollege", "Schüler", "Tourist"):
        assert nouns[lemma].bare_after == ("sein", "werden"), lemma


# 2. games and instruments after spielen
@pytest.mark.parametrize("sentence", [
    "Er spielt Fußball.", "Er spielt Tennis.", "Wir spielen Basketball.", "Sie spielt Volleyball.",
    "Er spielt Klavier.", "Er spielt das Klavier.", "Sie spielt Gitarre.", "Sie spielt die Gitarre.",
])
def test_games_and_instruments_after_spielen(sentence):
    assert ok(sentence).ok, sentence


def test_fussball_still_needs_an_article_elsewhere():
    assert group("Ich sehe Fußball.") == "missing_element"
    assert ok("Ich sehe den Fußball.").ok


# 3. zu + schließen (ß is casefolded to ss)
@pytest.mark.parametrize("sentence", [
    "Ich versuche, die Tür zu schließen.", "Ich habe Lust, das Fenster zu schließen.",
    "Um die Tür zu schließen, gehe ich.",
])
def test_zu_infinitive_with_schliessen(sentence):
    assert ok(sentence).ok, sentence


def test_zu_infinitive_still_rejects_a_missing_zu():
    assert group("Ich versuche, die Tür schließen.") == "zu_infinitive"


# 4. sprechen + language as accusative object
@pytest.mark.parametrize("sentence", [
    "Ich spreche Deutsch.", "Sprichst du Deutsch?", "Sie spricht Englisch.", "Wir sprechen Vietnamesisch.",
    "Ich spreche mit der Lehrerin.",
])
def test_sprechen_takes_a_language(sentence):
    assert ok(sentence).ok, sentence


# 5. Lust / Zeit haben + zu in questions
@pytest.mark.parametrize("sentence", [
    "Hast du Lust, ein Eis zu essen?", "Hast du Zeit, ein Eis zu essen?", "Habt ihr Lust, ein Eis zu essen?",
    "Wann hast du Zeit, ein Eis zu essen?", "Ich habe Lust, ein Eis zu essen.", "Hast du Zeit?",
])
def test_lust_zeit_zu_infinitive_in_questions(sentence):
    assert ok(sentence).ok, sentence


def test_lust_zeit_question_still_checks_the_infinitive():
    assert group("Hast du Lust, ein Eis essen?") == "zu_infinitive"
    assert group("Hast du Zeit ein Eis zu essen?") == "missing_comma"


# 6. a list goal means und unless the goal says otherwise
LIST = {"subj": "er", "verb": "kaufen", "obj": [{"noun": "Brot"}, {"noun": "Käse"}, {"noun": "Salz"}]}


def test_list_goal_defaults_to_und():
    assert ok("Er kauft Brot, Käse und Salz.", LIST).ok
    result = ok("Er kauft Brot, Käse oder Salz.", LIST)
    assert (result.error_group, result.expected) == ("wrong_conjunction", "und")


def test_list_goal_may_ask_for_oder():
    goal = {**LIST, "joining": {"conjunction": "oder"}}
    assert ok("Er kauft Brot, Käse oder Salz.", goal).ok
    assert group("Er kauft Brot, Käse und Salz.", goal) == "wrong_conjunction"


def test_goal_without_a_list_is_unchanged():
    goal = {"subj": "er", "verb": "kaufen", "obj": {"noun": "Brot"}}
    assert group("Er kauft Brot oder Käse.", goal) != "wrong_conjunction"


# 7. question-specific verb_position hint
def test_question_verb_position_hint_en():
    level = {"hints": ["a", "b", "c"], "hints_en": ["a", "b", "c"]}
    question = hints.rows_hint(level, 1, "verb_position", "en", question=True)
    assert question["text"] == "In a question, the verb goes first (yes/no) or right after the question word."
    assert question["text"] != hints.rows_hint(level, 1, "verb_position", "en")["text"]


def test_question_verb_position_hint_vi_and_all_levels():
    level = {"hints": ["a", "b", "c"]}
    statement = hints.rows_hint(level, 1, "verb_position", "vi")
    for step in (1, 2, 3):
        for lang in ("vi", "en"):
            assert hints.rows_hint(level, step, "verb_position", lang, question=True)["text"]
    assert hints.rows_hint(level, 1, "verb_position", "vi", question=True)["text"] != statement["text"]
    assert hints.rows_hint(level, 1, "wrong_case", "vi", question=True) == hints.rows_hint(level, 1, "wrong_case", "vi")


def test_authored_level_hint_beats_the_generic_question_hint():
    level = {"hints": ["a", "b", "c"], "group_hints": {"verb_position": ["x", "y", "z"]}}
    assert hints.rows_hint(level, 1, "verb_position", "vi", question=True)["text"] == "x"


def test_rows_hint_endpoint_keeps_statement_levels_on_the_statement_hint(client):
    got = client.get("/api/rows/levels/d9/hint", params={"level": 1, "error_group": "verb_position"}).json()
    assert got["text"] == hints.rows_hint(rows.get_level("d9"), 1, "verb_position")["text"]


# 8. the scene range in the Misaki rows tool matches the levels folder
def test_rows_tool_names_the_existing_scenes():
    numbers = sorted(int(m[1]) for p in (CONTENT / "levels").glob("d*.yaml") if (m := re.fullmatch(r"d(\d+)", p.stem)))
    assert numbers == list(range(1, len(numbers) + 1))
    tool = next(t for t in tutor_prompts.CHAT_TOOLS if t["name"] == "rows")
    assert f"(d1–d{numbers[-1]})" in tool["description"]


# 9. grammar-example audio
@pytest.fixture
def tts(monkeypatch):
    monkeypatch.setattr(listen_tts, "available", lambda: True)
    monkeypatch.setattr(listen_tts, "_tickets", {})


def ticket_text(url):
    return listen_tts.read_token(url.rsplit("/", 1)[1][:-4])


def test_grammar_audio_returns_a_ticket_for_the_example(client, tts):
    response = client.get("/api/grammar/dativ/audio/1")
    assert response.status_code == 200
    url = response.json()["speech_audio"]
    assert re.fullmatch(r"/api/listen/[0-9a-f]{64}\.wav", url)
    assert ticket_text(url) == CARDS["dativ"]["examples"][1]["de"]


def test_grammar_audio_alt_text(client, tts):
    key, index = next((k, i) for k, c in CARDS.items() for i, e in enumerate(c["examples"]) if "alt" in e)
    url = client.get(f"/api/grammar/{key}/audio/{index}", params={"alt": 1}).json()["speech_audio"]
    assert ticket_text(url) == CARDS[key]["examples"][index]["alt"]
    assert client.get("/api/grammar/dativ/audio/0", params={"alt": 1}).status_code == 404


@pytest.mark.parametrize("path", ["/api/grammar/nope/audio/0", "/api/grammar/dativ/audio/99", "/api/grammar/dativ/audio/-1"])
def test_grammar_audio_unknown_is_404(client, tts, path):
    assert client.get(path).status_code == 404


def test_grammar_audio_503_without_tts(client, monkeypatch):
    monkeypatch.setattr(listen_tts, "available", lambda: False)
    assert client.get("/api/grammar/dativ/audio/0").status_code == 503
