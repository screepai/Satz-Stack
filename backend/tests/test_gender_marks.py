"""Solved-answer noun marks from existing checker readings."""
import sqlite3

import pytest
from fastapi.testclient import TestClient
from app import bank
from app.checker import gender_marks
from app.main import app
from .test_misaki_de import puzzle, answer
from .ranked_bot import answer_body

@pytest.mark.parametrize("correct,reveal", [(True, False), (False, False), (False, True)])
def test_answer_marks_visibility(puzzle, correct, reveal):
    with TestClient(app) as client:
        response = client.post(f"/api/puzzle/{puzzle['id']}/answer", json=answer(puzzle, correct, reveal))
    assert response.status_code == 200
    result = response.json()
    if correct or reveal:
        assert result["gender_marks"] == [{"word": "Bus", "gender": "m"}]
    else:
        assert "gender_marks" not in result

@pytest.mark.parametrize("sentence,expected", [
    ("Die Kinder sehen den Bus.", [("Kinder", "pl"), ("Bus", "m")]),
    ("Ich helfe den Kindern.", [("Kindern", "pl")]),
    ("Ich helfe dem Nachbarn.", [("Nachbarn", "m")]),
    ("Ich sehe die Mutter.", [("Mutter", "f")]),
    ("Ich sehe das Kind.", [("Kind", "n")]),
    ("Die Kinder sehen die Kinder.", [("Kinder", "pl"), ("Kinder", "pl")]),
    ("Ich fahre nach Hause.", [("Hause", "n")]),
    ("Ich komme.", []),
])
def test_surface_forms(sentence, expected):
    assert gender_marks(sentence, {}) == [{"word": word, "gender": gender} for word, gender in expected]

def test_bank_inflected_solutions():
    with sqlite3.connect(bank.DB_PATH) as con:
        con.row_factory = sqlite3.Row
        de_rows = [bank._row_to_dict(row) for row in con.execute("SELECT * FROM puzzles")]
    found = set()
    for row in de_rows:
        for word, gender in (("Kindern", "pl"), ("Nachbarn", "m")):
            if word not in row["solution_code"].removesuffix(".").split():
                continue
            result = bank.check_answer(row, **answer_body(row, True))
            assert {"word": word, "gender": gender} in result["gender_marks"]
            found.add(word)
    assert found

