import pytest
from app import bank, rows, tutor
from app.checker import PRIORITY, check_sentence, sentence_text, sentence_tokens, tutor_evidence
from app.lexicon import load_lexicon


def goal(verb, person="du", **extra):
    return dict(mood="imperative", person=person, exclamation=True, verb=verb, **extra)


@pytest.mark.parametrize("text,target", [
    ("Komm!", goal("kommen")), ("Komme!", goal("kommen")),
    ("Kommt!", goal("kommen", "ihr")), ("Kommen Sie!", goal("kommen", "Sie")),
    ("Bitte komm heute!", goal("kommen", adverbs=["heute"])),
    ("Komm bitte heute!", goal("kommen", adverbs=["heute"])),
    ("Komm heute bitte!", goal("kommen", adverbs=["heute"])),
    ("Mach die Tür auf!", goal("aufmachen", obj={"noun":"Tür"})),
    ("Macht die Tür auf!", goal("aufmachen", "ihr", obj={"noun":"Tür"})),
    ("Machen Sie die Tür auf!", goal("aufmachen", "Sie", obj={"noun":"Tür"})),
    ("Sei leise!", goal("sein", adjective="leise")),
    ("Seid leise!", goal("sein", "ihr", adjective="leise")),
    ("Seien Sie leise!", goal("sein", "Sie", adjective="leise")),
    ("Nimm den Apfel!", goal("nehmen", obj={"noun":"Apfel"})),
    ("Iss den Apfel!", goal("essen", obj={"noun":"Apfel"})),
    ("Gib ihr das Buch!", goal("geben", obj="ihr", obj2={"noun":"Buch"})),
])
def test_commands(text, target):
    result = check_sentence(sentence_tokens(text), target)
    assert result.ok, result.to_dict("en")
    assert check_sentence(sentence_tokens(text)).ok


@pytest.mark.parametrize("text,target,group", [
    ("Kommst!", goal("kommen"), "imperative_form"),
    ("Komm!", goal("kommen", "ihr"), "imperative_form"),
    ("Komm du!", goal("kommen"), "imperative_form"),
    ("Du komm!", goal("kommen"), "imperative_form"),
    ("Ihr kommt!", goal("kommen", "ihr"), "imperative_form"),
    ("Ich komm!", goal("kommen"), "imperative_form"),
    ("Ihr helft!", goal("helfen", "ihr"), "imperative_form"),
    ("Kommt ihr!", goal("kommen", "ihr"), "imperative_form"),
    ("Nehm den Apfel!", goal("nehmen", obj={"noun":"Apfel"}), "imperative_form"),
    ("Nehme den Apfel!", goal("nehmen", obj={"noun":"Apfel"}), "imperative_form"),
    ("Esse den Apfel!", goal("essen", obj={"noun":"Apfel"}), "imperative_form"),
    ("Bist leise!", goal("sein", adjective="leise"), "imperative_form"),
    ("Kommen!", goal("kommen", "Sie"), "missing_element"),
    ("Heute komm!", goal("kommen", adverbs=["heute"]), "verb_position"),
    ("Mach auf die Tür!", goal("aufmachen", obj={"noun":"Tür"}), "verb_position"),
    ("Nimm dem Apfel!", goal("nehmen", obj={"noun":"Apfel"}), "wrong_case"),
])
def test_command_errors(text, target, group):
    result = check_sentence(sentence_tokens(text), target)
    assert result.error_group == group, result.to_dict("en")
    for lang in ("vi", "en"):
        assert result.message(lang) and result.message(lang, reveal=False)


def test_lexicon_priority_punctuation_and_guard():
    lex = load_lexicon()
    assert lex.verbs["nehmen"]["imperative_e_to_i"]
    assert lex.verbs["sein"]["imperative"] == {"du":["sei"], "ihr":["seid"], "Sie":["seien"]}
    assert PRIORITY["imperative_form"] == PRIORITY["wrong_conjugation"] + 1
    target = goal("nehmen", obj={"noun":"Apfel"})
    assert sentence_text(["nimm", "den Apfel"], target) == "Nimm den Apfel!"
    tokens = sentence_tokens("Nehm den Apfel!")
    checked = check_sentence(tokens, target)
    assert "'nimm'" not in checked.message("en", reveal=False)
    guards=[]
    tutor._provider_context(tutor_evidence(tokens, target, checked), guards)
    assert tutor._leaks_answer("Nimm den Apfel!", guards)


def test_seed_payload_and_level_flag(all_rows):
    seeds = [r for r in all_rows if r["grammar"] == "imperativ" and r["type"] == "parsons"]
    assert len(seeds) >= 3
    for row in seeds:
        assert bank.public_puzzle(row)["exclamation"] is True
        assert all("!" not in l["text"] for l in row["data"]["lines"])
    level = dict(rows.get_level("d1"))
    level["sentences"] = [dict(s, check=goal("kommen")) if i == 0 else s for i, s in enumerate(level["sentences"])]
    assert rows.public_level(level)["sentence_exclamations"] == [True, *[False] * (len(level["sentences"]) - 1)]
