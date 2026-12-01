"""Phase F: question order, interrogative case, frames and public integration."""
import pytest

from app import bank, rows, tutor
from app.checker import PRIORITY, check_sentence, sentence_text, sentence_tokens, tutor_evidence


def check(text, goal=None):
    return check_sentence(sentence_tokens(text), goal)


@pytest.mark.parametrize('text', [
    'Wer kommt?', 'Was kaufst du?', 'Wo wohnt er?', 'Wohin gehst du?', 'Woher kommt er?',
    'Wann kommst du?', 'Warum kommt er?', 'Wie geht es?', 'Wie alt ist er?',
    'Wie viel Brot kaufst du?', 'Welcher Mann kommt?', 'Welchen Mann siehst du?',
    'Welchem Mann hilfst du?', 'Welche Frau kommt?', 'Welches Kind kommt?',
    'Welche Kinder kommen?', 'Wen siehst du?', 'Wem hilfst du?', 'Kommst du?',
    'Welcher kommt?', 'Welchen siehst du?', 'Welchem hilfst du?',
    'Sind Anna und ich müde?', 'Warum kommen Anna und ich?', 'Ist er alt und gut?',
    'Kannst du kommen?', 'Bist du nach Hause gegangen?',
    'Ja, ich komme.', 'Nein, ich komme nicht.',
    'Ich weiß nicht, wo er wohnt.', 'Ich frage, wann er kommt.',
    'Ich sage, wohin er geht.', 'Ich verstehe, warum er kommt.',
    'Ich weiß, wem du hilfst.', 'Ich weiß, wie alt er ist.',
])
def test_questions(text):
    result = check(text)
    assert result.ok, result.to_dict('en')
    assert all(0 <= p.start < p.end <= len(sentence_tokens(text)) for p in result.phrases)


@pytest.mark.parametrize('text,group', [
    ('Du kommst?', 'verb_position'), ('Wo er wohnt?', 'verb_position'),
    ('Wen hilft er?', 'pronoun_case'), ('Wem siehst du?', 'pronoun_case'),
    ('Wen kommt?', 'pronoun_case'), ('Welcher Mann siehst du?', 'wrong_case'),
    ('Wo gehst du?', 'question_word'), ('Wohin wohnt er?', 'question_word'),
    ('Woher wohnt er?', 'question_word'), ('Ja ich komme.', 'missing_comma'),
    ('Nein ich komme nicht.', 'missing_comma'),
    ('Ich weiß nicht wo er wohnt.', 'missing_comma'),
    ('Ich weiß nicht wie er heißt.', 'missing_comma'),
    ('Ich weiß nicht, wo wohnt er.', 'sub_verb_position'),
    ('Ich esse, wo er wohnt.', 'clause_needs_verb'),
])
def test_question_errors(text, group):
    result = check(text)
    assert result.error_group == group, result.to_dict('en')
    for lang in ['vi', 'en']:
        assert result.message(lang) and result.message(lang, reveal=False)


def test_question_metadata_and_goals():
    goal = {'question': 'yesno', 'subj': 'du', 'verb': 'kommen'}
    assert check_sentence(['Kommst', 'du'], goal).ok
    assert check_sentence(['Du', 'kommst'], goal).error_group == 'verb_position'
    assert sentence_text(['Du', 'kommst'], goal) == 'Du kommst?'
    assert '?' not in sentence_tokens('Kommst du?')
    assert sentence_text(['Kommst', 'du'], goal) == 'Kommst du?'
    row = {'type': 'parsons', 'data': {'goal': goal, 'lines': [{'id': 'a', 'text': 'Kommst'}, {'id': 'b', 'text': 'du'}]}}
    assert bank.german_answer_sentence(row, order=[{'line_id': 'a'}, {'line_id': 'b'}]) == 'Kommst du?'
    wgoal = {'question': 'w', 'subj': 'er', 'verb': 'wohnen', 'adverbs': ['wo']}
    assert check('Wo wohnt er?', wgoal).ok
    assert check('Wann wohnt er?', wgoal).error_group == 'missing_element'


def test_priority_cards_and_hint_endpoint(client):
    groups = list(PRIORITY)
    assert groups[groups.index('wrong_preposition') + 1] == 'question_word'
    cards = {c['key'] for c in client.get('/api/grammar').json()}
    assert {'fragen', 'konjunktionen'} <= cards
    # The fragen bank also holds Ja,/Nein, answers and indirect questions, which carry no `question` flag.
    served = [client.post('/api/puzzle/next', json={'grammar': 'fragen', 'kind': 'rescue'}).json() for _ in range(25)]
    assert any(p.get('question') in ('w', 'yesno') for p in served)
    assert all(p.get('question') in (None, 'w', 'yesno') and 'goal' not in p for p in served)
    response = client.get('/api/rows/levels/d1/hint', params={'level': 1, 'error_group': 'question_word'})
    assert response.status_code == 200, response.text


def test_question_guard_and_private_goal():
    goal = {'question': 'w', 'subj': 'er', 'verb': 'wohnen', 'adverbs': ['wo']}
    tokens = sentence_tokens('Wohin wohnt er?')
    checked = check_sentence(tokens, goal)
    evidence = tutor_evidence(tokens, goal, checked)
    assert evidence['sentence'].endswith('?')
    assert 'wo wohnt er' in evidence['_tutor_guard']['phrases']
    guards = []
    public = tutor._provider_context(evidence, guards)
    assert '_tutor_guard' not in public and 'question' not in public['goal']
    assert tutor._leaks_answer('Try “wo wohnt er”.', guards)
    assert tutor._leaks_answer('Wo wohnt er?', guards)


def test_rows_question_rendering():
    lv = rows.get_level('d1')
    import copy
    lv = copy.deepcopy(lv)
    lv['sentences'][0]['check'] = {'question': 'yesno', 'subj': 'ich', 'verb': 'gehen'}
    public = rows.public_level(lv)
    assert public['sentence_questions'][0] == 'yesno' and 'check' not in public
    result = rows.run_level(lv, rows.canonical_rows(lv))
    assert result['code'].splitlines()[0].endswith('?')
    assert result['sentences'][0]['sentence'].endswith('?')
