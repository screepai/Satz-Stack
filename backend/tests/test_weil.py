"""Verb-final clauses through checker, bank, pasted sets and Satz Rows."""
import shutil
from collections import Counter

import pytest
import yaml

from app import bank, custom, custom_gen, rows
from app.checker import check_sentence, sentence_text, sentence_tokens
from app.lexicon import DEFAULT_PATH, LexiconError, load_lexicon
from scripts import generate_bank_de as gen
from .ranked_bot import answer_body


def check(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


@pytest.mark.parametrize('sentence', [
    'Ich lerne heute, weil ich keine Zeit habe.',
    'Ich weiß, dass er sich freut.',
    'Ich lerne heute, weil ich früh aufstehe.',
    'Ich lerne heute, weil ich arbeiten muss.',
    'Er sagt, dass wir heute einkaufen können.',
    'Ich lerne heute, weil ich nach Berlin gefahren bin.',
    'Sie glaubt, dass er sich heute gefreut hat.',
    'Er hat gesagt, dass wir arbeiten müssen.',
    'Ich muss sagen, dass er arbeitet.',
    'Ich weiß, dass er in Berlin wohnt.',
    'Heute bin ich nach Berlin gefahren, weil ich arbeiten muss.',
    'Ich muss heute arbeiten, weil ich keine Zeit habe.',
    'Ich kaufe heute ein, weil ich keine Zeit habe.',
    'Ich lerne, weil der Mann dem Kind ein Buch gibt.',
    'Ich lerne, weil ich das Buch auf den Tisch lege.',
])
def test_valid_subordinate(sentence):
    checked = check(sentence)
    assert checked.ok, checked.to_dict('en')
    assert sentence_text(sentence_tokens(sentence)) == sentence
    assert sentence_tokens(sentence).count(',') == 1


@pytest.mark.parametrize('sentence,code', [
    ('Ich lerne, weil ich habe keine Zeit.', 'sub_verb_position'),
    ('Ich weiß, dass er freut sich.', 'sub_verb_position'),
    ('Ich lerne, weil ich muss heute arbeiten.', 'sub_verb_position'),
    ('Ich lerne, weil ich bin nach Berlin gefahren.', 'sub_verb_position'),
    ('Ich lerne weil ich keine Zeit habe.', 'missing_comma'),
    ('Ich weiß dass er sich freut.', 'missing_comma'),
    ('Ich lerne, weil ich früh stehe auf.', 'split_particle_in_sub'),
    ('Wir hoffen, dass wir heute kaufen ein.', 'split_particle_in_sub'),
    ('Ich lerne, weil ich früh aufstehst.', 'wrong_conjugation'),
    ('Ich lerne, weil ich nach Berlin gefahren habe.', 'wrong_auxiliary'),
    ('Ich lerne, weil ich gefahren nach Berlin bin.', 'participle_position'),
    ('Ich lerne, weil ich heute gefreut habe.', 'missing_element'),
    ('Ich heute lerne, weil ich arbeite.', 'verb_position'),
])
def test_subordinate_errors(sentence, code):
    checked = check(sentence)
    assert not checked.ok and checked.error_group == code, checked.to_dict('en')
    for issue in checked.issues:
        for lang in ('vi', 'en'):
            assert issue.message(lang) and issue.message(lang, reveal=False)


@pytest.mark.parametrize('sentence', [
    'Ich lerne, weil ich arbeite, dass er lernt.',
    'Ich lerne, weil heute ich arbeite.',
    'Ich lerne, weil arbeite ich.',
    'Ich, lerne weil ich arbeite.',
    'Ich lerne, weil ich.',
    'Ich lerne, weil.',
    'Ich lerne, weil ich arbeiten heute muss.',
    'Ich lerne, weil ich auf stehe.',
])
def test_unsupported_clause_shapes_do_not_pass(sentence):
    assert not check(sentence).ok


def test_subordinate_goal_and_evidence_offsets():
    goal = dict(verb='lernen', subj='ich', subordinate=dict(conjunction='weil', subj='er', verb='freuen'))
    sentence = 'Ich lerne, weil er sich freut.'
    checked = check(sentence, goal)
    assert checked.ok
    assert check('Ich weiß, dass er sich freut.', goal).error_group == 'wrong_meaning'
    assert check('Ich lerne, weil ich arbeite.', goal).error_group == 'wrong_meaning'
    assert check('Ich lerne.', goal).error_group == 'missing_element'
    assert [(p.start, p.end) for p in checked.phrases if p.role == 'verb'] == [(1, 2), (6, 7)]
    bad = check('Ich lerne, weil er freut sich.', goal)
    assert bad.tile == 5
    assert check('Ich lerne.').ok


@pytest.mark.parametrize('change', ['missing', 'unknown', 'duplicate', 'vi', 'en'])
def test_conjunction_loader_validation(tmp_path, change):
    for path in DEFAULT_PATH.glob('*.yaml'):
        shutil.copyfile(path, tmp_path / path.name)
    path = tmp_path / 'words.yaml'
    data = yaml.safe_load(path.read_text(encoding='utf8'))
    if change == 'missing':
        data['conjunctions'].pop()
    elif change == 'unknown':
        data['conjunctions'][0]['lemma'] = 'obwohl'
    elif change == 'duplicate':
        data['conjunctions'].append(data['conjunctions'][0])
    else:
        data['conjunctions'][0][change] = ''
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding='utf8')
    with pytest.raises(LexiconError, match='conjunction|duplicate|non-empty'):
        load_lexicon(tmp_path)


@pytest.mark.slow
def test_subordinate_bank_blocks_and_all_reconstructed_answers(bank_build):
    puzzles, report, problems = bank_build
    assert problems == []
    added = [p for p in puzzles if p['grammar'] == 'weil_dass' and p['data']['goal'].get('subordinate') and p['type'] in bank.BASE_TYPES]
    primary = [p for p in added if not p['debug_only']]
    cells = Counter((p['type'], p['tier'], p['data']['goal']['subordinate']['conjunction']) for p in primary)
    assert set(cells) == {(typ, tier, c) for typ in bank.BASE_TYPES for tier in (1, 2, 3) for c in ('weil', 'dass')}
    for tpl in gen.load_templates():
        if tpl["type"] not in bank.BASE_TYPES:
            continue
        for index, block in enumerate(tpl['blocks'], 1):
            if not isinstance(block['goal'], dict) or not block['goal'].get('subordinate'):
                continue
            result = next(r for r in report if r['template'] == tpl['id'] and r['block'] == index)
            assert result['kept'] == block['count'] and result['drops'] == []
            assert '{V.vi}' in block['prompt'] and '{V.en}' in block['prompt_en']
    for row in added:
        assert check(row['solution_code'], row['data']['goal']).ok
        assert bank.check_answer(row, **answer_body(row, True))['correct']
        if row['type'] == 'parsons':
            assert sum(l['text'] == ',' for l in bank.public_puzzle(row)['lines']) == 1
            for d in row['data']['distractors']:
                assert not check(d['sentence'], row['data']['goal']).ok
        else:
            for option in row['data']['options']:
                sentence = bank.german_answer_sentence(row, option_id=option['id'])
                assert check(sentence, row['data']['goal']).ok == option['correct']


@pytest.mark.parametrize('sentence', [
    'Ich lerne heute, weil ich keine Zeit habe.',
    'Ich lerne heute, weil ich früh aufstehe.',
    'Ich weiß, dass er in Berlin wohnt.',
    'Ich lerne heute, weil ich arbeiten muss.',
    'Ich lerne heute, weil ich nach Berlin gefahren bin.',
])
def test_custom_subordinate_set_and_rows(client, tmp_path, monkeypatch, sentence):
    monkeypatch.setattr(custom, 'DB_PATH', tmp_path / 'custom.sqlite')
    custom.reset_rate_limits()
    try:
        response = client.post('/api/custom/sets', json={'text': sentence})
        assert response.status_code == 200, response.text
        made = response.json()
        assert made['skipped'] == [] and made['topic'] == 'functions'
        assert len(made['puzzles']) == 4
        for public in made['puzzles']:
            row = custom.get_puzzle(public['id'])
            assert row['data']['goal']['subordinate']
            assert bank.check_answer(row, **answer_body(row, True))['correct']
            if row['type'] == 'parsons':
                assert any(l['text'] == ',' for l in public['lines'])
            else:
                for option in row['data']['options']:
                    reconstructed = bank.german_answer_sentence(row, option_id=option['id'])
                    assert check(reconstructed, row['data']['goal']).ok == option['correct']
            if row['type'] == 'predict_output':
                codes = {i.group for o in row['data']['options'] if not o['correct']
                         for i in check(o['text'], row['data']['goal']).issues}
                assert {'sub_verb_position', 'missing_comma'} <= codes
                if 'aufstehe' in sentence:
                    assert 'split_particle_in_sub' in codes
            if row['type'] == 'find_bug':
                assert check(row['code'], row['data']['goal']).error_group == 'missing_comma'
        scene = custom.get_rows_level(made['rows_level'])
        result = rows.run_level(scene, rows.canonical_rows(scene), include_trace=True)
        assert result['passed'] and any(t['text'] == ',' for t in scene['tokens'])
        assert result['trace']['steps']
    finally:
        custom.reset_rate_limits()


@pytest.mark.parametrize('sentence', ['Ich lerne, heute.', 'Ich, lerne heute.',
                                      'Ich lerne, weil ich arbeite, heute.', 'Ich lerne; heute.'])
def test_custom_comma_elsewhere_keeps_punctuation_error(sentence):
    with pytest.raises(custom_gen.InvalidSource) as error:
        custom_gen.make_puzzles(sentence)
    if ';' in sentence:
        assert error.value.en == custom_gen._CLAUSE_ERROR[1]
    else:
        assert error.value.en == check(sentence).message('en')


DASS_VERBS = ['wissen', 'sagen', 'glauben', 'denken', 'hoffen', 'meinen', 'finden']


def test_only_the_marked_verbs_take_a_dass_clause():
    lex = load_lexicon()
    assert sorted(v for v, row in lex.verbs.items() if row.get('clause') == 'dass') == sorted(DASS_VERBS)
    for verb in DASS_VERBS:
        form = lex.verbs[verb]['present'][0]
        checked = check(f'Ich {form}, dass er in Berlin wohnt.')
        assert checked.ok, (verb, checked.to_dict('en'))


@pytest.mark.parametrize('sentence', [
    'Ich lerne heute, dass ich arbeite.',
    'Ich kaufe Brot, dass er arbeitet.',
    'Wir gehen nach Hause, dass er kommt.',
    'Er hat gelernt, dass wir arbeiten.',
    'Ich muss lernen, dass er arbeitet.',
])
def test_dass_after_an_unlicensed_verb_is_rejected(sentence):
    checked = check(sentence)
    assert not checked.ok and checked.error_group == 'clause_needs_verb', checked.to_dict('en')
    issue = next(i for i in checked.issues if i.group == 'clause_needs_verb')
    assert sentence_tokens(sentence)[issue.tile].casefold() == 'dass'
    for lang in ('vi', 'en'):
        assert issue.message(lang) and issue.message(lang, reveal=False)
    assert 'wissen' in issue.message('en') and 'wissen' not in issue.message('en', reveal=False)
    # The same main clause is fine with weil.
    assert check(sentence.replace('dass', 'weil')).ok


def test_weil_stays_allowed_after_any_complete_main_clause():
    lex = load_lexicon()
    for verb in ('lernen', 'kaufen', 'gehen', 'sein', 'wissen', 'sagen'):
        form = lex.verbs[verb]['present'][3]
        assert check(f'Wir {form}, weil ich arbeite.').ok, verb


def test_dass_clause_fills_the_object_slot():
    assert check('Ich weiß, dass er arbeitet.', dict(subj='ich', verb='wissen')).ok


@pytest.mark.parametrize('value', ['weil', 1, ''])
def test_loader_rejects_invalid_clause_marker(tmp_path, value):
    for path in DEFAULT_PATH.glob('*.yaml'):
        shutil.copyfile(path, tmp_path / path.name)
    path = tmp_path / 'verbs.yaml'
    data = yaml.safe_load(path.read_text(encoding='utf8'))
    next(v for v in data['verbs'] if v['lemma'] == 'wissen')['clause'] = value
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding='utf8')
    with pytest.raises(LexiconError, match='clause'):
        load_lexicon(tmp_path)


def test_loader_rejects_a_modal_with_a_clause_marker(tmp_path):
    for path in DEFAULT_PATH.glob('*.yaml'):
        shutil.copyfile(path, tmp_path / path.name)
    path = tmp_path / 'verbs.yaml'
    data = yaml.safe_load(path.read_text(encoding='utf8'))
    next(v for v in data['verbs'] if v['lemma'] == 'müssen')['clause'] = 'dass'
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding='utf8')
    with pytest.raises(LexiconError, match='clause'):
        load_lexicon(tmp_path)


def test_custom_set_rejects_dass_after_an_unlicensed_verb():
    with pytest.raises(custom_gen.InvalidSource) as error:
        custom_gen.make_puzzles('Ich lerne heute, dass ich arbeite.')
    assert 'lernen' in error.value.en and 'dass' in error.value.en
    assert 'dass' in str(error.value)
    with pytest.raises(custom_gen.InvalidSource):
        custom_gen.make_puzzles('Ich kaufe Brot, dass er arbeitet.')
    assert custom_gen.make_puzzles('Ich weiß, dass er in Berlin wohnt.')
    assert custom_gen.make_puzzles('Ich lerne heute, weil ich arbeite.')


def _subordinate_blocks():
    for tpl in gen.load_templates():
        if tpl["type"] not in bank.BASE_TYPES:
            continue
        for index, block in enumerate(tpl['blocks'], 1):
            if isinstance(block['goal'], dict) and block['goal'].get('subordinate'):
                yield tpl, index, block


def test_subordinate_blocks_are_authored_pairs():
    lex = load_lexicon()
    seen = 0
    for tpl, index, block in _subordinate_blocks():
        seen += 1
        pairs = block['params']['X']
        assert len(pairs) >= 8 and block['count'] <= len(pairs), (tpl['id'], index)
        texts = [(p['m'], p['c'], p['s'], p['v'], p['r']) for p in pairs]
        assert len(set(texts)) == len(texts)
        # No near-duplicates: neither the whole sentence nor main clause + clause verb repeats.
        assert len({(p['m'], p['v']) for p in pairs}) == len(pairs)
        assert len({p['m'] for p in pairs if p['c'] == 'weil'}) >= 4
        assert {p['c'] for p in pairs} == {'weil', 'dass'}
        assert len({p['mv'] for p in pairs}) >= 5
        for p in pairs:
            if p['c'] == 'dass':
                assert lex.verbs[p['mv']].get('clause') == 'dass', (tpl['id'], p['m'])
    assert seen == 4 * 4 + 1


def test_subordinate_prompts_fit_the_puzzle_type():
    for tpl, index, block in _subordinate_blocks():
        for key in ('prompt', 'prompt_en'):
            assert 'Put the finite verb last' not in block[key] and 'Đặt động từ chia ở cuối' not in block[key]
        en = block['prompt_en']
        if tpl['type'] == 'fill_blank':
            assert en.startswith('Fill in the verb at the end of the {C} clause')
        elif tpl['type'] == 'parsons':
            assert en.startswith('Put the pieces in order')
        elif tpl['type'] == 'predict_output':
            assert en.startswith('Pick the correct sentence')
        else:
            assert en.startswith('One part of the sentence is wrong; find it and fix it.')
            for word in ('verb', 'comma', 'last', 'position', 'weil', 'dass', 'order'):
                assert word not in en.lower().replace('{v.lemma}', ''), (tpl['id'], en)


@pytest.mark.slow
def test_generated_subordinate_sentences_are_coherent_pairs(bank_build):
    puzzles, _, problems = bank_build
    assert problems == []
    sentences = {p['solution_code'] for p in puzzles
                 if not p['debug_only'] and p['data']['goal'].get('subordinate')}
    # Every main clause is not the old filler, and no clause repeats a time word.
    assert len(sentences) >= 56
    for sentence in sentences:
        assert not sentence.startswith('Ich lerne heute,')
        main, clause = sentence.split(', ', 1)
        words = clause.removesuffix('.').split()
        assert words.count('heute') <= 1 and (not ('heute' in main.split() and 'heute' in words))
    assert len({s.split(',')[0] for s in sentences}) >= 30
