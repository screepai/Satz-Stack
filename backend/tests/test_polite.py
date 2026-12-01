import pytest
from app.checker import check_sentence, sentence_tokens
from app.grammar_cards import feedback_card
from app.lexicon import load_lexicon


@pytest.mark.parametrize("text,target", [
    ("Ich hätte gern einen Kaffee.",dict(subj="ich",verb="haben",polite=True)),
    ("Ich würde gern Deutsch lernen.",dict(subj="ich",verb="lernen",modal="werden",polite=True)),
    ("Könnten Sie mir helfen?",dict(subj="Sie",verb="helfen",modal="können",polite=True,question="yesno")),
    ("Das wäre schön.",dict(subj="das",verb="sein",adjective="schön",polite=True)),
])
def test_polite_examples(text,target):
    result=check_sentence(sentence_tokens(text),target)
    assert result.ok, result.to_dict("en")
    assert check_sentence(sentence_tokens(text)).ok


@pytest.mark.parametrize("text,target,group", [
    ("Ich habe gern einen Kaffee.",dict(subj="ich",verb="haben",polite=True),"wrong_meaning"),
    ("Ich will einen Kaffee.",dict(subj="ich",verb="haben",polite=True),"wrong_meaning"),
    ("Ich hättest gern einen Kaffee.",dict(subj="ich",verb="haben",polite=True),"wrong_conjugation"),
    ("Ich würde gern lernen Deutsch.",dict(subj="ich",verb="lernen",modal="werden",polite=True),"verb_position"),
    ("Ich würde gern Deutsch.",dict(subj="ich",verb="lernen",modal="werden",polite=True),"verb_position"),
    ("Können Sie mir helfen?",dict(subj="Sie",verb="helfen",modal="können",polite=True,question="yesno"),"wrong_meaning"),
    ("Das ist schön.",dict(subj="das",verb="sein",polite=True),"wrong_meaning"),
])
def test_polite_negatives(text,target,group):
    result=check_sentence(sentence_tokens(text),target)
    assert result.error_group == group, result.to_dict("en")
    if group == "wrong_meaning":
        assert result.issues[0]._template == "polite_form"
        assert "polite" in result.message("en",False)
        assert feedback_card(group,result.issues[0]) == "hoeflichkeit"
    assert result.message("vi",False) != result.message("en",False)


@pytest.mark.parametrize("lemma", ["haben","sein","können","werden"])
@pytest.mark.parametrize("person", range(6))
def test_polite_conjugations(lemma,person):
    pron=["ich","du","er","wir","ihr","sie"][person]
    form=load_lexicon().verbs[lemma]["polite"][person]
    text=(f"{form} {pron} mir helfen?" if lemma=="können" else
          f"{pron} {form} gern Deutsch lernen." if lemma=="werden" else
          f"{pron} {form} gern einen Kaffee." if lemma=="haben" else f"Das {form} schön.")
    if lemma=="sein" and person not in (0,2):
        return  # Fixed phrases support das/es, not general hypothetical predicates.
    result=check_sentence(sentence_tokens(text))
    assert result.ok, result.to_dict("en")


def test_polite_seed_content(all_rows):
    assert sum(r["grammar"] == "hoeflichkeit" and r["type"] == "parsons" for r in all_rows) >= 3
