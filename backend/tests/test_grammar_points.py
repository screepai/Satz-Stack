import pytest
import yaml
from pathlib import Path
from app import bank
from app.grammar import KEYS
from app.checker import check_sentence, sentence_tokens


def test_template_grammar():
    for path in (Path(__file__).resolve().parents[1] / 'content/templates_de').glob('*.yaml'):
        for block in yaml.safe_load(path.read_text(encoding='utf-8'))['blocks']:
            assert block['grammar'] in KEYS


@pytest.mark.parametrize('sentence,ok,code', [
    ('Ich sehe ihn.', True, None), ('Ich sehe ihm.', False, 'pronoun_case'),
    ('Ich helfe ihm.', True, None), ('Ich helfe ihn.', False, 'pronoun_case'),
    ('Ich gebe es ihm.', True, None), ('Ich gebe ihm es.', False, 'pronoun_order'),
    ('Ich gebe dem Mann das Buch.', True, None),
    ('Ich gebe das Buch dem Mann.', False, 'word_order'),
    ('Ich gebe ihm das Buch.', True, None), ('Ich gebe das Buch ihm.', False, 'pronoun_order'),
    ('Ich gebe es dem Mann.', True, None), ('Ich gebe dem Mann es.', False, 'pronoun_order'),
    ('Ich spreche mit Ihnen.', True, None), ('Ich spreche mit Sie.', False, 'pronoun_case'),
])
def test_pronoun_rules(sentence, ok, code):
    result = check_sentence(sentence_tokens(sentence))
    assert result.ok is ok, result.to_dict('en')
    if code:
        assert code in [i.group for i in result.issues]


def test_grammar_api(client, all_rows):
    points = client.get('/api/grammar-points').json()
    assert {p['key'] for p in points} == KEYS
    for p in points:
        assert p['vi'] and p['en']
        assert p['count'] == sum(r['grammar'] == p['key'] and not r['debug_only'] for r in all_rows)
    body = dict(topic='conditions', tier=1, grammar='pronomen')
    assert client.post('/api/puzzle/next', json=body).json()['grammar'] == 'pronomen'
    for key in ['set_id', 'run_id', 'run_token', 'match_id', 'match_token', 'room', 'player_token']:
        assert client.post('/api/puzzle/next', json=dict(body, **{key:'x'})).status_code == 422
    assert client.post('/api/puzzle/next', json=dict(body, grammar='unknown')).status_code == 422


def test_grammar_fallback(all_rows):
    point = next(r for r in all_rows if not r['debug_only'] and r['grammar']=='possessiv')
    row = bank.select_puzzle(kind='rescue', topic=point['topic'], tier=1, level='intermediate', template_id=None, exclude_ids=[], exclude_templates=[], grammar='possessiv')
    assert row['grammar']=='possessiv'


def test_repair_excludes_the_source_even_when_seen_puzzles_are_recycled(client, all_rows):
    ids = [row['id'] for row in all_rows if row['grammar'] == 'dativ' and not row['debug_only']]
    source = ids[0]
    body = dict(grammar='dativ', tier=1, exclude_ids=ids, different_from=source, listen_disabled=True)
    result = client.post('/api/puzzle/next', json=body)
    assert result.status_code == 200, result.text
    assert result.json()['grammar'] == 'dativ' and result.json()['id'] != source
    assert client.post('/api/puzzle/next', json=dict(body, grammar=None)).status_code == 422


def test_pronoun_coverage(all_rows):
    for tier in (1,2,3):
        for typ in bank.BASE_TYPES:
            count = sum(r['grammar']=='pronomen' and r['tier']==tier and r['type']==typ and not r['debug_only'] for r in all_rows)
            low, high = {1: (12, 16), 2: (16, 20), 3: (20, 24)}[tier]
            assert low <= count <= high


@pytest.mark.parametrize('nom,akk,dat', [
    ('ich','mich','mir'), ('du','dich','dir'), ('er','ihn','ihm'),
    ('sie','sie','ihr'), ('es','es','ihm'), ('wir','uns','uns'),
    ('ihr','euch','euch'), ('sie','sie','ihnen'), ('Sie','Sie','Ihnen'),
])
def test_all_persons(nom, akk, dat):
    assert check_sentence(sentence_tokens(f'Der Lehrer sieht {akk}.'), {'subj':{'noun':'Lehrer'}, 'verb':'sehen', 'obj':akk}).ok
    assert check_sentence(sentence_tokens(f'Der Lehrer hilft {dat}.'), {'subj':{'noun':'Lehrer'}, 'verb':'helfen', 'obj':dat}).ok
    assert not check_sentence(sentence_tokens(f'Der Lehrer hilft {nom}.'), {'subj':{'noun':'Lehrer'}, 'verb':'helfen', 'obj':dat}).ok


def test_formal_capitalization():
    goal={'subj':'ich','verb':'helfen','obj':'Ihnen'}
    assert check_sentence(sentence_tokens('Ich helfe Ihnen.'),goal).ok
    assert not check_sentence(sentence_tokens('Ich helfe ihnen.'),goal).ok

@pytest.mark.parametrize('value', [None, 'unknown'])
@pytest.mark.slow
def test_generator_rejects_invalid_grammar(tmp_path, monkeypatch, value):
    from scripts import generate_bank_de as gen
    source = gen.load_templates()[0]
    if value is None:
        source['blocks'][0].pop('grammar')
    else:
        source['blocks'][0]['grammar'] = value
    (tmp_path / (source['id'] + '.yaml')).write_text(yaml.safe_dump(source, allow_unicode=True), encoding='utf-8')
    monkeypatch.setattr(gen, 'TEMPLATE_DIR', tmp_path)
    with pytest.raises(ValueError, match='grammar'):
        gen.load_templates()


def test_public_custom_grammar_null_and_attempt_context(all_rows):
    row = next(r for r in all_rows if r['grammar']=='pronomen' and r['type']=='fill_blank')
    custom = dict(row, id='c-example')
    custom.pop('grammar')
    assert bank.public_puzzle(custom)['grammar'] is None
    option = next(o for o in row['data']['options'] if o['correct'])
    result = bank.check_answer(row, option_id=option['id'])
    assert bank.attempt_context(row, result, option_id=option['id'])['grammar']=='pronomen'


def test_formal_prepositional_goal():
    goal={'subj':'ich','verb':'sprechen','pps':[{'prep':'mit','pronoun':'Ihnen'}]}
    assert check_sentence(sentence_tokens('Ich spreche mit Ihnen.'),goal).ok
    assert not check_sentence(sentence_tokens('Ich spreche mit ihnen.'),goal).ok


def test_pronoun_prompts_and_order_coverage(all_rows):
    prefixes = {'fill_blank': ('Điền ', 'Fill in '), 'predict_output': ('Chọn câu đúng:', 'Pick the correct sentence:'), 'parsons': ('Xếp câu:', 'Put the sentence in order:'), 'find_bug': ('Tìm và sửa lỗi trong câu.', 'Find and fix the mistake in the sentence.')}
    for typ in bank.BASE_TYPES:
        rows = [r for r in all_rows if r['grammar']=='pronomen' and r['type']==typ and not r['debug_only']]
        shapes = set()
        for row in rows:
            vi, en = prefixes[typ]
            assert row['prompt'].startswith(vi)
            assert row['prompt_en'].startswith(en)
            assert 'neutral object order' not in row['prompt_en']
            assert 'recipient is' not in row['prompt_en']
            if row['tier']==3:
                goal = row['data']['goal']
                shapes.add((isinstance(goal['obj'], dict), isinstance(goal['obj2'], dict)))
                assert 'Dativ trước Akkusativ' in row['explanation']
                assert 'Akkusativ (es) trước Dativ' in row['explanation']
                assert 'đại từ trước danh từ' in row['explanation']
        assert shapes == {(False, False), (False, True), (True, False), (True, True)}
        assert len({r['solution_code'].split()[0] for r in rows}) >= 5


def test_pronoun_templates_stay_compact():
    directory = Path(__file__).resolve().parents[1] / 'content/templates_de'
    for path in directory.glob('kasus_*.yaml'):
        if path.stem.endswith(('_transform', '_reply')):
            continue
        source = path.read_text(encoding='utf-8')
        start = source.index('  - tier: 1\n    grammar: pronomen')
        assert len(source[start:].splitlines()) < 400
