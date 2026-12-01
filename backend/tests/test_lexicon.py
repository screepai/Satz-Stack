import shutil

import pytest
import yaml

from app.lexicon import DEFAULT_PATH, LexiconError, load_lexicon


def test_loads_and_caches_all_four_files():
    lex = load_lexicon()
    assert load_lexicon() is lex
    assert lex.nouns and lex.verbs and lex.prepositions and lex.adverbs and lex.adjectives
    assert all(noun.gender in ("m", "f", "n") for noun in lex.nouns.values())
    assert all(noun.plural is None or isinstance(noun.plural, str) for noun in lex.nouns.values())
    assert all(len(verb["present"]) == 6 for verb in lex.verbs.values())
    for verb in lex.verbs.values():
        for frame in verb["frames"]:
            for pp in frame.get("pps", []):
                if "prep" in pp:
                    assert pp["prep"] in lex.prepositions
    for contraction in lex.contractions.values():
        assert contraction["prep"] in lex.prepositions
        assert contraction["article"] in ("der", "die", "das", "den", "dem")
    source = yaml.safe_load((DEFAULT_PATH / "nouns.yaml").read_text(encoding="utf-8"))
    assert len(lex.nouns) == len(source["nouns"])


@pytest.mark.parametrize("lemma,expected", [("Kind", "Kindern"), ("Auto", "Autos"), ("Frau", "Frauen")])
def test_dative_plural(lemma, expected):
    noun = load_lexicon().nouns[lemma]
    assert noun.dative_plural == expected
    assert noun.form("dat", "pl") == expected


def test_weak_nouns_and_mass_nouns():
    lex = load_lexicon()
    assert lex.nouns["Junge"].form("nom") == "Junge"
    assert lex.nouns["Junge"].form("akk") == "Jungen"
    assert lex.nouns["Junge"].form("dat") == "Jungen"
    assert lex.nouns["Kaffee"].mass
    assert lex.nouns["Wasser"].dative_plural is None


@pytest.mark.parametrize("file,mutate,message", [
    ("adjectives", lambda d: d["adjectives"][0].update(vi=""), "vi"),
    ("adjectives", lambda d: d["adjectives"][0].update(en=None), "en"),
    ("adjectives", lambda d: d["adjectives"][0].update(level="B2"), "level"),
    ("adjectives", lambda d: d["adjectives"][0].update(stem=12), "stem"),
    ("adjectives", lambda d: d["adjectives"][0].update(comparative=None), "comparative"),
    ("adjectives", lambda d: d["adjectives"][0].update(superlative="two words"), "superlative"),
    ("adjectives", lambda d: d["adjectives"][0].update(adverb_only="yes"), "adverb_only"),
    ("adjectives", lambda d: d["adjectives"][0].update(uninflected_comparative=1), "uninflected_comparative"),
    ("adjectives", lambda d: d["adjectives"].append(d["adjectives"][0]), "duplicate"),
    ("verbs", lambda d: next(v for v in d["verbs"] if v["lemma"] == "haben").update(frames=[{"adjective": True}]), "requires sein or werden"),
    ("nouns", lambda d: d["nouns"][0].update(gender="x"), "gender"),
    ("nouns", lambda d: d["nouns"][0].update(plural=7), "plural"),
    ("nouns", lambda d: d["nouns"].append(d["nouns"][0]), "duplicate"),
    ("nouns", lambda d: d["nouns"][0].update(mass="yes"), "mass"),
    ("nouns", lambda d: d["nouns"][0].update(oblique=None), "oblique"),
    ("verbs", lambda d: d["verbs"][0].update(present=["bin"]), "six"),
    ("verbs", lambda d: d["verbs"][0].update(frames=[{"pps": [{"prep": "bogus", "case": "dat"}]}]), "known prep"),
    ("verbs", lambda d: d["verbs"][0].update(frames=[{"obj2": "akk"}]), "obj2"),
    ("verbs", lambda d: d["verbs"][0].update(frames=[{"pps": [{"role": []}]}]), "invalid pp role"),
    ("verbs", lambda d: d["verbs"][0].update(frames=[{"pps": [{"prep": "mit", "case": "akk"}]}]), "contradicts"),
    ("words", lambda d: d["contractions"][0].update(prep="bogus"), "unknown prep"),
    ("words", lambda d: d["contractions"][0].update(article="ein"), "definite article"),
    ("words", lambda d: d["roles"]["place"].update(also=["bogus"]), "unknown prep"),
    ("words", lambda d: d["phrases"][0].update(role=[]), "phrase role"),
])
def test_bad_schema(tmp_path, file, mutate, message):
    for source in DEFAULT_PATH.glob("*.yaml"):
        shutil.copyfile(source, tmp_path / source.name)
    target = tmp_path / f"{file}.yaml"
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    mutate(data)
    target.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(LexiconError, match=message):
        load_lexicon(tmp_path)


@pytest.mark.parametrize("contents", ["nouns: [", "[]", "nouns: null"])
def test_malformed_document(tmp_path, contents):
    for source in DEFAULT_PATH.glob("*.yaml"):
        shutil.copyfile(source, tmp_path / source.name)
    (tmp_path / "nouns.yaml").write_text(contents, encoding="utf-8")
    with pytest.raises(LexiconError, match="nouns.yaml"):
        load_lexicon(tmp_path)


def test_missing_file(tmp_path):
    with pytest.raises(LexiconError, match="nouns.yaml"):
        load_lexicon(tmp_path)
