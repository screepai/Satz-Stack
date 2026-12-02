import pytest
from app.checker import check_sentence, sentence_tokens
from app.lexicon import load_lexicon, LexiconError

PRON = ["ich", "du", "er", "wir", "ihr", "sie"]


@pytest.mark.parametrize("verb", ["können", "müssen", "wollen", "dürfen", "sollen"])
@pytest.mark.parametrize("person", range(6))
def test_every_past_modal_form(verb, person):
    form = load_lexicon().verbs[verb]["past"][person]
    target = dict(subj=PRON[person], verb="arbeiten", modal=verb, tense="past")
    result = check_sentence(sentence_tokens(f"{PRON[person]} {form} arbeiten."), target)
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("text,target,group", [
    ("Ich musstest arbeiten.", dict(subj="ich",verb="arbeiten",modal="müssen",tense="past"), "wrong_conjugation"),
    ("Ich musste arbeiten gestern.", dict(subj="ich",verb="arbeiten",modal="müssen",tense="past"), "verb_position"),
    ("Ich muss arbeiten.", dict(subj="ich",verb="arbeiten",modal="müssen",tense="past"), "wrong_meaning"),
    ("Es gibt einen Bus.", dict(subj="es",verb="geben",tense="past",obj={"noun":"Bus"}), "wrong_meaning"),
    ("Es gab ein Bus.", dict(subj="es",verb="geben",tense="past",obj={"noun":"Bus"}), "wrong_case"),
    ("Es gab einem Bus.", dict(subj="es",verb="geben",tense="past",obj={"noun":"Bus"}), "wrong_case"),
    ("Ich gab einen Bus.", dict(verb="geben",tense="past"), "wrong_meaning"),
])
def test_past_negatives(text,target,group):
    result = check_sentence(sentence_tokens(text),target)
    assert result.error_group == group, result.to_dict("en")
    assert result.message("vi",False) != result.message("en",False)
    if text in ("Ich muss arbeiten.", "Es gibt einen Bus."):
        assert result.issues[0]._template == "past_tense"
        assert "past" in result.message("en",False)


@pytest.mark.parametrize("text", ["Gestern musste ich arbeiten.","Es gab einen Bus.","Gab es einen Bus?","Ich war gestern hier.","Ich hatte einen Apfel."])
def test_past_examples(text):
    assert check_sentence(sentence_tokens(text)).ok


def test_supported_past_verbs_and_no_plusquamperfekt():
    lex=load_lexicon()
    assert {k for k,v in lex.verbs.items() if "past" in v} == {
        "sein", "haben", "können", "müssen", "wollen", "dürfen", "sollen", "kommen", "sagen",
    }
    with pytest.raises(LexiconError):
        check_sentence(sentence_tokens("Ich ging nach Hause."))
    assert not check_sentence(sentence_tokens("Ich hatte einen Apfel gegessen.")).ok


def test_past_seed_content(all_rows):
    assert sum(r["grammar"] == "praeteritum" and r["type"] == "parsons" for r in all_rows) >= 3
