"""Regression coverage for grammar links on wrong bank and Rows answers."""
import pytest

from app import bank, rows
from app.checker import sentence_tokens


@pytest.mark.parametrize("surface,goal,group,card", [
    ("Ich sehe dem Mann.", {}, "wrong_case", "akkusativ"),
    ("Ich helfe den Mann.", {}, "wrong_case", "dativ"),
    ("Ich spiele wegen dem Mann.", {}, "wrong_case", "genitiv"),
    ("Ich bin in den Park.", {}, "wrong_case", "wechselpraepositionen"),
    ("Ich gehe im Park.", {}, "wrong_case", "wechselpraepositionen"),
    ("Ich warte auf dem Bus.", {}, "wrong_case", "verb_praeposition"),
    ("Sie liebt ihr Mann.", {"subj": "sie", "verb": "lieben", "obj": {"noun": "Mann", "det": "poss"}},
     "wrong_case", "akkusativ"),
    ("Ich warte für den Bus.", {"subj": "ich", "verb": "warten", "pps": [{"prep": "auf", "noun": "Bus"}]},
     "wrong_preposition", "verb_praeposition"),
    ("Ich sehe die Mann.", {}, "wrong_article", "genus"),
    ("Ich sehe den Mann.", {"obj": {"noun": "Hund"}}, "wrong_meaning", None),
    ("", {}, "empty", None),
    ("Ich gehe ins die Schule.", {}, "extra_word", None),
])
@pytest.mark.parametrize("mode", ["bank", "rows"])
def test_wrong_answer_card(surface, goal, group, card, mode):
    if mode == "bank":
        row = {"type": "predict_output", "solution_code": "unused",
               "data": {"goal": goal, "options": [{"id": "answer", "text": surface}]}}
        result = bank.check_answer(row, option_id="answer", reveal=False)
        assert not result["correct"]
        assert result["solution_code"] is None
    else:
        tokens = {str(i): {"text": text, "w": 1}
                  for i, text in enumerate(sentence_tokens(surface))}
        level = {"rows": 1, "cols": 20, "_tokens": tokens,
                 "sentences": [{"verb": "unused", "check": goal}]}
        payload = [{"row": 0, "tokens": [{"id": tid, "col": i}
                                          for i, tid in enumerate(tokens)]}]
        result = rows.run_level(level, payload)
        assert not result["passed"]
    assert result["error_group"] == group
    assert result["grammar"] == card


def test_card_falls_back_to_static_group_mapping():
    from app.checker import Issue
    from app.grammar_cards import feedback_card, GROUP_CARDS

    assert feedback_card("wrong_case") == GROUP_CARDS["wrong_case"]
    assert feedback_card("wrong_case", Issue("wrong_case", 0)) == GROUP_CARDS["wrong_case"]
