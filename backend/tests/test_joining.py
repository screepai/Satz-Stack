"""Phase E: coordination keeps the case/agreement/evidence owners shared."""
import pytest

from app import tutor
from app.checker import check_sentence, sentence_tokens, tutor_evidence


def check(text, goal=None):
    return check_sentence(sentence_tokens(text), goal)


@pytest.mark.parametrize('word,comma', [('und', ''), ('oder', ''), ('aber', ','), ('denn', ','), ('sondern', ',')])
def test_two_main_clauses(word, comma):
    result = check(f'Ich komme nicht{comma} {word} du kommst.')
    assert result.ok, result.to_dict('en')


@pytest.mark.parametrize('word', ['und', 'oder', 'aber'])
def test_subject_elision(word):
    comma = ',' if word == 'aber' else ''
    assert check(f'Ich gehe nach Hause{comma} {word} esse.').ok
    assert check(f'Ich gehe nach Hause{comma} {word} isst.').error_group == 'wrong_conjugation'


@pytest.mark.parametrize('text', [
    'Anna und ich gehen.', 'Du und ich gehen.', 'Der Mann und die Frau kommen.',
    'Ich sehe ihn und sie.', 'Ich kaufe Brot und Milch.', 'Ich kaufe Brot, Milch und Käse.',
    'Ich kaufe ein großes und schönes Haus.', 'Ich kaufe ein großes, schönes und altes Haus.',
    'Er ist alt und gut.', 'Er ist alt, gut und klein.', 'Er ist alt, aber gut.',
    'Er hat gekocht und gegessen.', 'Ich kann kochen und essen.',
    'Ich wohne im Haus und in der Stadt.', 'Ich komme und du gehst, weil er müde ist.',
    'Ich komme, weil er müde ist, und du gehst.', 'Ich komme, und du gehst.',
    'Weil ich müde bin, gehe ich nach Hause und esse.',
    'Ich gehe nach Hause und esse, weil ich müde bin.',
    'Ich komme, weil du müde bist, und esse.', 'Er hat gekocht und ist gegangen.',
    'Er ist alt und geht.', 'Er ist nicht alt, sondern gut.',
    'Ich trinke keinen Kaffee, sondern Tee.',
    'Ich komme und Anna und ich gehen.', 'Ich komme und du isst Brot und Milch.',
    'Er hat gekocht und gegessen, und ich habe gearbeitet und gelernt.',
    'Ich komme, sondern ich gehe nicht.',
])
def test_same_kind_joins(text):
    if text.startswith('Ich komme, sondern'):
        assert check(text).error_group == 'wrong_conjunction'
    else:
        result = check(text)
        assert result.ok, result.to_dict('en')


@pytest.mark.parametrize('text,group', [
    ('Anna und ich gehe.', 'wrong_conjugation'),
    ('Ich komme, denn esse.', 'missing_element'),
    ('Ich komme aber du gehst.', 'missing_comma'),
    ('Ich komme denn du gehst.', 'missing_comma'),
    ('Ich komme nicht sondern du gehst.', 'missing_comma'),
    ('Ich komme, sondern du gehst.', 'wrong_conjunction'),
    ('Ich komme, denn gehst du.', 'verb_position'),
    ('Ich komme, denn du müde bist.', 'wrong_conjunction'),
    ('Ich komme und heute du gehst.', 'verb_position'),
    ('Ich komme, weil du gehst nach Hause.', 'sub_verb_position'),
    ('Ich kaufe Brot, und Milch.', 'extra_word'),
    ('Ich kaufe Brot Milch und Käse.', 'missing_comma'),
    ('Ich kaufe Brot, Milch, Käse und Wasser.', 'extra_word'),
    ('Ich komme und du gehst und er isst.', 'extra_word'),
    ('Er hat gekocht und gegessen und getrunken.', 'extra_word'),
    ('Er hat gekocht, und gegessen.', 'extra_word'),
    ('Ich wohne im Haus und zur Schule.', 'extra_word'),
    ('Ich kaufe ein großes und schöne Haus.', 'adjective_ending'),
    ('Ich kaufe ein großes schönes und altes Haus.', 'missing_comma'),
])
def test_joining_errors(text, group):
    result = check(text)
    assert result.error_group == group, result.to_dict('en')
    for lang in ['vi', 'en']:
        assert result.message(lang) and result.message(lang, reveal=False)


@pytest.mark.parametrize('text', [
    'Er ist alt und Brot.', 'Er hat gekocht und essen.',
    'Ich kann kochen und gegessen.', 'Er ist alt und nach Hause.',
    'Ich komme, weil er müde ist und du gehst, weil ich müde bin.',
])
def test_mixed_kinds_and_clause_limits(text):
    assert not check(text).ok


GOAL = {'subj': 'ich', 'verb': 'kommen', 'joining': {'conjunction': 'denn', 'subj': 'du', 'verb': 'warten'}}


def test_required_join_and_goal():
    assert check('Ich komme, denn du wartest.', GOAL).ok
    assert check('Ich komme.', GOAL).error_group == 'missing_element'
    assert check('Ich komme, aber du wartest.', GOAL).error_group == 'wrong_conjunction'
    assert check('Ich komme, weil du wartest.', GOAL).error_group == 'wrong_conjunction'
    assert check('Ich komme, denn du isst.', GOAL).error_group == 'wrong_meaning'
    goal = {'subj': ['Anna', 'ich'], 'verb': 'gehen'}
    assert check('Anna und ich gehen.', goal).ok
    assert check('Anna und ich kommen.', goal).error_group == 'wrong_meaning'


def test_joining_message_and_guard():
    result = check('Ich komme, denn wartest du.', GOAL)
    assert 'joining word' in result.message('en')
    tokens = sentence_tokens('Ich komme, aber du wartest.')
    checked = check_sentence(tokens, GOAL)
    evidence = tutor_evidence(tokens, GOAL, checked)
    assert 'denn du wartest' in evidence['_tutor_guard']['phrases']
    guards = []
    public = tutor._provider_context(evidence, guards)
    assert '_tutor_guard' not in public and 'joining' not in public['goal']
    assert tutor._leaks_answer('Try “denn du wartest”.', guards)
    assert tutor._leaks_answer('Ich komme, denn du wartest.', guards)
