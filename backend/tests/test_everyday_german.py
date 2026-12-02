"""Beginner sentence pairs chosen independently of the puzzle bank."""

import pytest

from app.checker import check_sentence, sentence_tokens


def check(text, goal=None):
    return check_sentence(sentence_tokens(text), goal)


@pytest.mark.parametrize("text", [
    "Mir ist kalt.",
    "Dir war gestern warm.",
    "Dem Kind ist kalt.",
    "Es ist mir kalt.",
    "Ich bin kalt.",
    "Ich gehe heute einkaufen.",
    "Heute gehe ich einkaufen.",
    "Wir gehen morgen schwimmen.",
    "Ich gehe in die Stadt einkaufen.",
    "Ich bleibe nicht zu Hause, weil ich einkaufen gehe.",
    "Ich warte auf dem Bahnsteig.",
    "Ich warte auf den Zug.",
    "Ich warte auf dem Bahnsteig auf den Zug.",
    "Auf dem Bahnsteig warte ich auf den Zug.",
    "Ich komme am 5. Mai um 18.30 Uhr.",
    "Ich arbeite von fünf bis sechs Uhr.",
    "Von Montag bis Freitag arbeite ich.",
    "Wir bleiben bis morgen.",
    "Ich komme nächste Woche.",
    "Nächsten Monat fahre ich nach Berlin.",
    "Letztes Jahr war ich in Berlin.",
    "Ich bin letzten Montag angekommen.",
    "Ich habe nichts zu tun.",
    "Es gibt nichts zu tun.",
    "Ich weiß, dass er zu spät kam.",
    "Dann sagte sie nichts.",
    "Ich warte, dann komme ich.",
    "Ich kann dann noch arbeiten.",
    "Wie lange bleibst du?",
    "Wie lange hast du auf den Zug gewartet?",
    "Wie lang ist der Tisch?",
    "Ich weiß, ob Anna kommt.",
    "Heute ist Montag.",
    "Gestern war der dritte April.",
    "Heute ist der 5. Mai.",
    "Ich weiß, dass morgen Montag ist.",
    "Anna ist Montag in Berlin.",
    "Das ist Annas Rucksack.",
    "Karls neuer Rucksack ist teuer.",
    "Ich glaube, dass Annas Hund hier ist.",
    "Ich fahre mit Karls Auto.",
    "Ich helfe Max’ Bruder.",
    "Anna gibt Karl den Rucksack.",
    "Beide Kinder kommen heute.",
    "Die beiden kleinen Kinder kommen heute.",
    "Ich helfe beiden.",
    "Jeder neue Schüler kommt heute.",
    "Jeder kommt heute.",
    "Ich fahre mit jedem Kind.",
    "Ich spreche besonders gut Deutsch.",
    "Komm mal nach Hause!",
    "Wir spielen im Klub.",
])
def test_everyday_valid_sentences(text):
    result = check(text)
    assert result.ok, result.to_dict("en")


TRAIN = {"prep": "auf", "noun": "Zug", "case": "akk"}
PLATFORM = {"prep": "auf", "noun": "Bahnsteig", "case": "dat"}


@pytest.mark.parametrize("text,goal,group,expected,tile", [
    ("Mich ist kalt.", None, "pronoun_case", "mir", 0),
    ("Mir bin kalt.", None, "wrong_conjugation", "ist", 1),
    ("Mir ist kaltes.", None, "adjective_ending", "kalt", 2),
    ("Ich gehe heute schwimme.", None, "wrong_conjugation", "schwimmen", 3),
    ("Heute ich gehe schwimmen.", None, "verb_position", None, 2),
    ("Ich warte auf dem Zug.", {"pps": [TRAIN]}, "wrong_case", "den", 3),
    ("Ich warte auf dem Bahnsteig auf dem Zug.", {"pps": [PLATFORM, TRAIN]}, "wrong_case", "den", 6),
    ("Ich komme um 25.30 Uhr.", None, "wrong_meaning", None, 2),
    ("Ich arbeite von 25 bis 26 Uhr.", None, "wrong_meaning", None, 2),
    ("Nächster Woche komme ich.", None, "adjective_ending", "nächste", 0),
    ("Ich kaufe nichts zu tun.", None, "extra_word", None, 2),
    ("Er kamst zu spät.", None, "wrong_conjugation", "kam", 1),
    ("Ich warte, dann ich komme.", None, "verb_position", None, 5),
    ("Wie lange du bleibst?", None, "verb_position", None, 3),
    ("Wie lange ist der Tisch?", None, "adjective_ending", "lang", 1),
    ("Ich weiß, ob Anna kommt heute.", None, "sub_verb_position", None, 5),
    ("Heute sind Montag.", None, "wrong_conjugation", "ist", 1),
    ("Heute ist die 5. Mai.", None, "wrong_article", "der", 2),
    ("Heute ist der dritten April.", None, "adjective_ending", "dritte", 3),
    ("Heute ist der 31. Februar.", None, "wrong_meaning", None, 3),
    ("Das ist Anna Rucksack.", None, "genitive_ending", "Annas", 2),
    ("Ich fahre mit Karl Auto.", None, "genitive_ending", "Karls", 3),
    ("Ich helfe Maxs Bruder.", None, "genitive_ending", "Max'", 2),
    ("Ich kenne Annas.", None, "wrong_case", "Anna", 2),
    ("Ich helfe beide.", None, "pronoun_case", "beiden", 2),
    ("Ich fahre mit jedes Kind.", None, "wrong_case", "jedem", 3),
])
def test_everyday_learner_mistakes(text, goal, group, expected, tile):
    result = check(text, goal)
    assert not result.ok
    assert (result.error_group, result.expected, result.tile) == (group, expected, tile)


def test_everyday_exercise_goals_distinguish_the_intended_reading():
    activity = {"verb": "gehen", "activity": "einkaufen"}
    assert check("Ich gehe heute einkaufen.", activity).ok
    assert not check("Ich gehe heute schwimmen.", activity).ok
    place = {"verb": "warten", "pps": [PLATFORM]}
    assert check("Ich warte auf dem Bahnsteig.", place).ok
    assert not check("Ich warte auf den Bahnsteig.", place).ok


@pytest.mark.parametrize("text,message", [
    ("Ich lasse mein Auto reparieren.", "construction the checker can't assess yet"),
    ("Ich werde morgen kommen.", "construction the checker can't assess yet"),
    ("Mich ist kalt.", "dative"),
    ("Ich warte am Zedolink.", "doesn't know these words yet"),
])
def test_everyday_custom_input_distinguishes_unsupported_and_incorrect(client, text, message):
    response = client.post("/api/custom/sets", json={"text": text}, headers={"X-Lang": "en"})
    assert response.status_code == 422
    assert message in response.json()["detail"]


@pytest.mark.parametrize("text", [
    "Mir ist kalt.", "Ich gehe heute einkaufen.", "Ich warte auf dem Bahnsteig auf den Zug.",
    "Ich arbeite von fünf bis sechs Uhr.", "Nächsten Monat fahre ich nach Berlin.",
    "Ich habe nichts zu tun.", "Er kam zu spät.", "Ich weiß, ob Anna kommt.",
])
def test_custom_exercises_use_the_new_readings(text):
    from app import custom_gen, rows

    generated, _, topic, _ = custom_gen.make_puzzles(text)
    assert generated
    assert all(check(p["solution_code"], p["data"]["goal"]).ok for p in generated)
    scene = custom_gen.make_set_rows([text], topic)
    assert rows.run_level(scene, rows.canonical_rows(scene))["passed"]


def test_custom_exercises_preserve_dotted_dates_and_times_over_http(client):
    from app import custom, rows

    first = "Ich komme am 5. Mai um 18.30 Uhr."
    second = "Ich bleibe zu Hause, wenn es regnet."
    response = client.post("/api/custom/sets", json={"text": f"{first} {second}"})
    assert response.status_code == 200, response.text
    made = response.json()
    assert made["sentences"] == [first, second]
    assert {p["sentence"] for p in made["puzzles"]} == {1, 2}
    for public in made["puzzles"]:
        puzzle = custom.get_puzzle(public["id"])
        assert check(puzzle["solution_code"], puzzle["data"]["goal"]).ok
        if public["sentence"] == 2:
            assert "wenn clause" in puzzle["explanation_en"]
    scene = custom.get_rows_level(made["rows_level"])
    result = client.post(f"/api/rows/levels/{made['rows_level']}/run",
                         json={"rows": rows.canonical_rows(scene)})
    assert result.json()["passed"], result.text


def test_custom_dotted_date_keeps_the_calendar_error(client):
    response = client.post("/api/custom/sets", json={"text": "Ich komme am 31. Februar."},
                           headers={"X-Lang": "en"})
    assert response.status_code == 422
    assert "Check the date or time" in response.json()["detail"]


def test_custom_date_predicates_and_name_possessives_keep_their_goal(client):
    from app import custom, rows

    sentences = ["Heute ist der 5. Mai.", "Das ist Annas Rucksack.", "Ich helfe Max’ Bruder."]
    response = client.post("/api/custom/sets", json={"text": " ".join(sentences)})
    assert response.status_code == 200, response.text
    made = response.json()
    assert made["sentences"] == sentences
    scene = custom.get_rows_level(made["rows_level"])
    calendar, possessive, apostrophe = [target["check"] for target in scene["sentences"]]
    assert check("Heute ist der fünfte Mai.", calendar).ok
    assert not check("Heute ist der sechste Mai.", calendar).ok
    assert check("Das ist Annas Rucksack.", possessive).ok
    assert not check("Das ist Karls Rucksack.", possessive).ok
    assert not check("Das ist der Rucksack.", possessive).ok
    assert check("Ich helfe Max' Bruder.", apostrophe).ok
    for public in made["puzzles"]:
        puzzle = custom.get_puzzle(public["id"])
        assert check(puzzle["solution_code"], puzzle["data"]["goal"]).ok
    result = client.post(f"/api/rows/levels/{made['rows_level']}/run",
                         json={"rows": rows.canonical_rows(scene)})
    assert result.json()["passed"], result.text
