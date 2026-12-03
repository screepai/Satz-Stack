"""Vocabulary support uses the same readings as sentence validation and drills."""
import re
from pathlib import Path

import pytest
import yaml

from app import drill
from app.checker import check_sentence, gender_marks, sentence_tokens
from app.lexicon import load_lexicon


def check(text):
    return check_sentence(sentence_tokens(text))


def test_plural_only_readings_and_drills():
    lex = load_lexicon()
    nouns = [n for n in lex.nouns.values() if n.plural_only]
    assert len(nouns) == 12
    for noun in nouns:
        assert all(number == 'pl' for n, number in lex.noun_forms[noun.lemma] if n == noun)
        assert noun.form('nom') == noun.plural
    assert check('Die Eltern ist alt.').error_group == 'wrong_conjugation'
    assert check('Die Eltern sind alt.').ok
    assert check('Eine Eltern sind alt.').error_group == 'wrong_article'
    assert gender_marks('Die Eltern sind alt.', {}) == [{'word': 'Eltern', 'gender': 'pl'}]
    assert not {n.lemma for n in nouns} & {n['lemma'] for n in drill.articles('standard', 10000)['nouns']}


@pytest.mark.parametrize('text', [
    'Er steht draußen.', 'Außerdem kommt er.', 'Ich komme außer dir.',
    'Ich wohne außerhalb des Hauses.', 'Ich komme außer dem Mann.',
])
def test_sharp_s_lookups(text):
    assert check(text).ok


def test_sharp_s_prepositions_in_goals_and_messages():
    goal = {'verb': 'wohnen', 'subj': 'ich', 'pps': [{'prep': 'außerhalb', 'noun': 'Haus'}]}
    assert check_sentence(sentence_tokens('Ich wohne außerhalb des Hauses.'), goal).ok
    result = check_sentence(sentence_tokens('Ich wohne.'), goal)
    assert result.error_group == 'missing_element' and 'außerhalb' in result.expected


@pytest.mark.parametrize('modifier', ['sehr', 'ziemlich', 'zu', 'so', 'ganz', 'wirklich'])
@pytest.mark.parametrize('pattern', ['Er kommt {} spät.', 'Ich kaufe ein {} großes Haus.', 'Das ist {} teuer.'])
def test_intensifiers(modifier, pattern):
    result = check(pattern.format(modifier))
    assert result.ok, result.to_dict('en')


@pytest.mark.parametrize('text', [
    'Er fährt langsam.', 'Sie singt gut.', 'Er kommt plötzlich.',
    'Er arbeitet genau.', 'Er fährt schnell.', 'Er kommt sehr schnell.',
    'Sehr schnell fährt er.', 'Der Kaffee trinkt heiß.',
    'So oft kommt er.',
])
def test_adjectives_as_adverbs(text):
    result = check(text)
    assert result.ok, result.to_dict('en')


@pytest.mark.parametrize('text,group', [
    ('Er fährt langsame.', 'adjective_ending'),
    ('Ich kaufe ein sehr große Haus.', 'adjective_ending'),
    ('Das ist sehr teure.', 'adjective_ending'),
    ('Ich sehr komme.', 'verb_position'),
])
def test_modifiers_keep_endings_and_attachment(text, group):
    assert check(text).error_group == group


@pytest.mark.parametrize('language', ['Deutsch', 'Englisch', 'Vietnamesisch'])
def test_bare_language_nouns(language):
    assert check(f'Ich lerne {language}.').ok


def test_draft_applied_verbatim():
    content = Path(__file__).resolve().parents[1]
    draft_path = content / 'data/review/lexicon_draft.yaml'
    if not draft_path.is_file():
        pytest.skip('Optional, untracked review draft is not present in this worktree')
    draft = draft_path.read_text(encoding='utf-8')
    blocks = re.split(r'# === TARGET:.*?===\n', draft)[1:]
    for name, section, block, count in zip(
        ['words', 'words', 'verbs', 'nouns', 'nouns_genitive'],
        ['adverbs', 'prepositions', 'verbs', 'nouns', 'genitive'], blocks, [72, 2, 2, 13, 13]
    ):
        entries = yaml.safe_load(section + ':\n' + block)[section]
        assert len(entries) == count
        actual = yaml.safe_load((content / 'content/lexicon' / (name + '.yaml')).read_text(encoding='utf-8'))[section]
        if isinstance(entries, dict):
            assert all(actual[key] == value for key, value in entries.items())
        elif section == 'verbs':
            # Grammar fixes may add frames; every drafted field and frame must survive.
            by_lemma = {entry['lemma']: entry for entry in actual}
            for entry in entries:
                expected_entry = dict(entry)
                actual_entry = dict(by_lemma[entry['lemma']])
                expected_frames = expected_entry.pop('frames')
                actual_frames = actual_entry.pop('frames')
                assert actual_entry == expected_entry
                assert all(frame in actual_frames for frame in expected_frames)
        else:
            assert all(entry in actual for entry in entries)
    assert load_lexicon()
