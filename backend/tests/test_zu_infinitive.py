"""Phase D: shared clause readings, goal checks and correction privacy."""
import pytest

from app import rows, tutor
from app.checker import (PRIORITY, _corrected_phrases, check_sentence,
                         gender_marks, sentence_tokens, tutor_evidence)


def check(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


@pytest.mark.parametrize('intro', ['um', 'ohne', 'statt', 'anstatt'])
@pytest.mark.parametrize('fronted', [False, True])
def test_introducers_both_orders(intro, fronted):
    sentence = (f'{intro} Brot zu kaufen, gehe ich zur Bank.' if fronted else
                f'Ich gehe zur Bank, {intro} Brot zu kaufen.')
    result = check(sentence)
    assert result.ok, result.to_dict('en')
    assert all(0 <= p.start < p.end <= len(sentence_tokens(sentence)) for p in result.phrases)
    assert check(sentence.replace(',', '')).error_group == 'missing_comma'
    if fronted:
        assert check(sentence.replace('gehe ich', 'ich gehe')).error_group == 'verb_position'


@pytest.mark.parametrize('main,inverted', [
    ('Ich versuche', 'versuche ich'), ('Ich vergesse', 'vergesse ich'),
    ('Ich fange an', 'fange ich an'), ('Ich höre auf', 'höre ich auf'),
    ('Ich hoffe', 'hoffe ich'), ('Ich habe Lust', 'habe ich Lust'),
    ('Ich habe Zeit', 'habe ich Zeit'),
])
@pytest.mark.parametrize('fronted', [False, True])
def test_licensed_verbs_both_orders(main, inverted, fronted):
    sentence = f'Brot zu kaufen, {inverted}.' if fronted else f'{main}, Brot zu kaufen.'
    result = check(sentence)
    assert result.ok, result.to_dict('en')
    assert check(sentence.replace(',', '')).error_group == 'missing_comma'
    assert check(sentence.replace('zu kaufen', 'kaufen')).error_group == 'zu_infinitive'


@pytest.mark.parametrize('verb', ['aufzustehen', 'einzukaufen'])
@pytest.mark.parametrize('intro', ['um', 'ohne', 'statt', 'anstatt', None])
@pytest.mark.parametrize('fronted', [False, True])
def test_separable_forms(verb, intro, fronted):
    clause = f'{intro + " " if intro else ""}früh {verb}'
    sentence = f'{clause}, versuche ich.' if fronted else f'Ich versuche, {clause}.'
    result = check(sentence)
    assert result.ok, result.to_dict('en')


@pytest.mark.parametrize('sentence,expected', [
    ('Ich lerne, damit ich arbeiten kann.', 'um … zu'),
    ('Damit ich arbeiten kann, lerne ich.', 'um … zu'),
])
def test_same_subject_requires_um(sentence, expected):
    result = check(sentence)
    assert (result.error_group, result.expected) == ('wrong_conjunction', expected)
    for lang in ['vi', 'en']:
        assert result.message(lang) and expected in result.message(lang)
        assert expected not in result.message(lang, reveal=False)


@pytest.mark.parametrize('sentence', ['Ich lerne, damit er arbeiten kann.',
                                     'Damit er arbeiten kann, lerne ich.'])
def test_different_subject_requires_damit(sentence):
    assert check(sentence).ok
    goal = {'subj': 'ich', 'verb': 'lernen', 'subordinate': {
        'conjunction': 'damit', 'subj': 'er', 'verb': 'arbeiten', 'modal': 'können'}}
    result = check('Ich lerne, um zu arbeiten.', goal)
    assert (result.error_group, result.expected) == ('wrong_conjunction', 'damit')


@pytest.mark.parametrize('sentence', [
    'Ich lerne, um er zu arbeiten.', 'Um er zu arbeiten, lerne ich.',
    'Ich lerne, um er arbeitet.', 'Um er arbeitet, lerne ich.',
    'Ich lerne, um er arbeiten kann.',
    'Ich lerne, um sie zu arbeiten.', 'Ich lerne, um sie arbeitet.',
    'Ich lerne, um das Kind zu arbeiten.', 'Ich lerne, um das Kind arbeitet.',
])
def test_explicit_different_subject(sentence):
    result = check(sentence)
    assert (result.error_group, result.expected) == ('wrong_conjunction', 'damit'), result.to_dict('en')


def test_no_explicit_same_subject_in_infinitive():
    assert not check('Ich lerne, um ich zu arbeiten.').ok
    assert not check('Ich versuche, damit er arbeitet.', {'infinitive': {'verb': 'arbeiten'}}).ok
    assert check('Ich komme, um sie zu sehen.').ok
    assert check('Ich komme, um die Frau zu sehen.').ok


@pytest.mark.parametrize('sentence,expected', [
    ('Ich versuche, Brot kaufen.', 'zu kaufen'),
    ('Ich versuche, Brot zu zu kaufen.', 'zu kaufen'),
    ('Ich versuche, zu Brot kaufen.', 'zu kaufen'),
    ('Ich versuche, zu früh kaufen.', 'zu kaufen'),
    ('Ich versuche, Brot kaufen zu.', 'zu kaufen'),
    ('Ich versuche, früh aufstehen.', 'aufzustehen'),
    ('Ich versuche, früh zu aufstehen.', 'aufzustehen'),
    ('Ich versuche, früh zu aufzustehen.', 'aufzustehen'),
    ('Ich versuche, früh zu einkaufen.', 'einzukaufen'),
    ('Ich versuche, früh auf zu stehen.', 'aufzustehen'),
    ('Ich versuche, ein zu kaufen.', 'einzukaufen'),
    ('Ich will Brot zu kaufen.', 'kaufen'),
])
def test_zu_errors(sentence, expected):
    result = check(sentence)
    assert (result.error_group, result.expected) == ('zu_infinitive', expected), result.to_dict('en')
    for lang in ['vi', 'en']:
        assert expected in result.message(lang)
        assert expected not in result.message(lang, reveal=False)
        assert result.message(lang, reveal=False)
    assert expected in _corrected_phrases(sentence_tokens(sentence), result, {})


@pytest.mark.parametrize('sentence', [
    'Ich versuche, zu kaufen Brot.', 'Ich versuche, aufzustehen früh.',
    'Um zu kaufen Brot, gehe ich zur Bank.',
])
def test_infinitive_not_last(sentence):
    result = check(sentence)
    assert result.error_group == 'verb_position', result.to_dict('en')


@pytest.mark.parametrize('intro', ['um', 'ohne', 'statt', 'anstatt', None])
def test_goal_keys_and_offsets(intro):
    goal = {'subj': 'ich', 'verb': 'versuchen', 'infinitive': {
        'introducer': intro, 'verb': 'kaufen', 'obj': {'noun': 'Brot'}, 'adverbs': ['heute']}}
    clause = f'{intro + " " if intro else ""}heute Brot zu kaufen'
    for sentence in [f'Ich versuche, {clause}.', f'{clause}, versuche ich.']:
        assert check(sentence, goal).ok
        assert check(sentence.replace('Brot', 'Milch'), goal).error_group == 'wrong_meaning'
        assert check(sentence.replace('heute ', ''), goal).error_group == 'missing_element'
    assert check('Ich versuche.', goal).error_group == 'missing_element'
    wrong = check(f'Ich versuche, {clause.replace("zu kaufen", "kaufen")}.', goal)
    assert wrong.tile == len(sentence_tokens(f'Ich versuche, {clause}.')) - 2


def test_complements_reflexives_and_prepositional_zu():
    goal = {'subj': 'du', 'verb': 'versuchen', 'infinitive': {'verb': 'freuen',
        'pps': [{'prep': 'auf', 'noun': 'Urlaub'}]}}
    assert check('Du versuchst, dich auf den Urlaub zu freuen.', goal).ok
    assert check('Ich versuche, zu der Schule zu gehen.').ok
    assert check('Ich versuche, zur Schule zu gehen.').ok
    assert check('Ich versuche, dem Kind ein Buch zu geben.', {'infinitive': {
        'verb': 'geben', 'obj': {'noun': 'Kind'}, 'obj2': {'noun': 'Buch'}}}).ok
    assert gender_marks('Ich versuche, den Hund zu sehen.', {'infinitive': {'verb': 'sehen'}}) == [
        {'word': 'Hund', 'gender': 'm'}]


def test_ordinary_prepositions_and_unlicensed_verbs():
    for sentence in ['Ich gehe ohne den Mann.', 'Ich gehe um den Tisch.',
                     'Ich komme statt des Mannes.', 'Ich gehe zu der Schule.']:
        assert check(sentence).ok
    assert not check('Ich habe, Brot zu kaufen.').ok
    assert not check('Ich lerne, Brot zu kaufen.').ok


def test_priority_and_tutor_guard():
    groups = list(PRIORITY)
    assert groups[groups.index('sub_verb_position') + 1] == 'zu_infinitive'
    sentence = 'Ich versuche, früh zu aufstehen.'
    tokens = sentence_tokens(sentence)
    goal = {'subj': 'ich', 'verb': 'versuchen', 'infinitive': {'verb': 'aufstehen'}}
    checked = check_sentence(tokens, goal)
    evidence = tutor_evidence(tokens, goal, checked)
    assert tutor._leaks_answer('Use aufzustehen.', [evidence['_tutor_guard']])
    assert tutor._leaks_answer('Früh aufzustehen, versuche ich.', [evidence['_tutor_guard']])
    assert not tutor._leaks_answer('Check where zu goes.', [evidence['_tutor_guard']])


@pytest.mark.parametrize('lang', ['vi', 'en'])
def test_rows_trace_and_rule_only_feedback(lang):
    tokens = sentence_tokens('Um Brot zu kaufen, versuche ich.')
    goal = {'subj': 'ich', 'verb': 'versuchen', 'infinitive': {
        'introducer': 'um', 'verb': 'kaufen', 'obj': {'noun': 'Brot'}}}
    ids = [str(i) for i in range(len(tokens))]
    level = {'rows': 1, 'sentences': [{'check': goal}],
             'tokens': [{'id': i, 'is_distractor': False} for i in ids]}
    line = rows.AsmLine(0, 0, ids, tokens)
    result = rows._run_satz(level, [line], True, None, lang)
    assert result['passed'] and result['trace']['steps']
    tokens.pop(2)
    ids.pop(2)
    result = rows._run_satz(level, [line], True, None, lang)
    assert result['error_group'] == 'zu_infinitive'
    assert result['grammar'] == 'zu_infinitiv'
    assert result['tile'] == '3'
    assert 'zu kaufen' not in result['message']


def test_um_without_zu_is_missing_zu_not_damit():
    # A bare noun after um is the object of a forgotten zu-infinitive, not a new subject.
    assert check('Ich kaufe Brot, um Kuchen backen.').error_group == 'zu_infinitive'
    assert check('Ich kaufe Brot, um mein Bruder Kuchen backt.').error_group == 'wrong_conjunction'
