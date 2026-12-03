"""Validated, cached vocabulary for the deterministic sentence checker."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path

import yaml


class LexiconError(ValueError):
    """Invalid authored vocabulary (including an unknown sentence tile)."""


@dataclass(frozen=True)
class Noun:
    lemma: str
    gender: str
    plural: str | None
    oblique: str | None = None
    mass: bool = False
    vi: str = ""
    en: str = ""
    genitive: tuple[str, ...] = ()
    plural_only: bool = False
    bare_after: tuple[str, ...] = ()
    dative_plural_form: str | None = None
    personal_name: bool = False

    @property
    def dative_plural(self) -> str | None:
        if self.plural is None:
            return None
        return self.dative_plural_form or (self.plural if self.plural.endswith(("n", "s")) else self.plural + "n")

    def form(self, case: str, number: str = "sg") -> str:
        if self.plural_only:
            number = "pl"
        if number == "pl":
            return self.dative_plural if case == "dat" else self.plural
        if case == "gen" and self.genitive:
            return self.genitive[0]
        return self.oblique if case != "nom" and self.oblique else self.lemma


@dataclass(frozen=True)
class Adjective:
    lemma: str
    vi: str
    en: str
    level: str
    stem: str | None
    comparative: str
    superlative: str
    adverb_only: bool = False
    uninflected_comparative: bool = False

    def form(self, degree: str = "positive", ending: str = "") -> str:
        if degree == "comparative":
            return self.comparative + ("" if self.uninflected_comparative else ending)
        if degree == "superlative":
            return self.superlative + ending
        # leise/müde retain their final e in the bare form, but never double it.
        return (self.stem or self.lemma).removesuffix("e") + ending if ending else self.lemma


@dataclass(frozen=True)
class Lexicon:
    nouns: dict[str, Noun]
    verbs: dict[str, dict]
    prepositions: dict[str, dict]
    roles: dict[str, dict]
    contractions: dict[str, dict]
    phrases: dict[str, dict]
    adverbs: dict[str, dict]
    conjunctions: dict[str, dict]
    noun_forms: dict[str, tuple[tuple[Noun, str], ...]]
    verb_forms: dict[str, tuple[str, ...]]
    adjectives: dict[str, Adjective]
    adjective_forms: dict[str, tuple[tuple[Adjective, str], ...]]
    numbers: dict[str, dict]

    @cached_property
    def two_way_prepositions(self) -> frozenset[str]:
        return frozenset(name for name, prep in self.prepositions.items() if prep["case"] == "wechsel")


DEFAULT_PATH = Path(__file__).resolve().parents[1] / "content" / "lexicon"


def _require(condition: bool, where: str, problem: str) -> None:
    if not condition:
        raise LexiconError(f"{where}: {problem}")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _entries(data: dict, key: str, where: str, field: str = "lemma") -> dict:
    rows = data.get(key)
    _require(isinstance(rows, list), where, f"{key} must be a list")
    result = {}
    for index, row in enumerate(rows):
        loc = f"{where}.{key}[{index}]"
        _require(isinstance(row, dict), loc, "entry must be a mapping")
        _require(_text(row.get(field)), loc, f"{field} must be a non-empty string")
        name = row[field]
        _require(name not in result, loc, f"duplicate {field} {name!r}")
        result[name] = row
    return result


@lru_cache(maxsize=None)
def load_lexicon(path: str | Path = DEFAULT_PATH) -> Lexicon:
    """Load each directory once; an explicit directory supports authoring tests."""
    path = Path(path)
    documents = {}
    for name in ("nouns", "verbs", "words", "adjectives", "nouns_genitive"):
        source = path / f"{name}.yaml"
        try:
            data = yaml.safe_load(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raise LexiconError(f"{source}: {exc}") from exc
        _require(isinstance(data, dict), str(source), "root must be a mapping")
        documents[name] = data

    raw_nouns = _entries(documents["nouns"], "nouns", "nouns.yaml")
    genitives = documents["nouns_genitive"].get("genitive")
    _require(isinstance(genitives, dict), "nouns_genitive.yaml", "genitive must be a mapping")
    for lemma, forms in genitives.items():
        loc = f"nouns_genitive.yaml: {lemma}"
        _require(lemma in raw_nouns, loc, "unknown noun")
        forms = [forms] if isinstance(forms, str) else forms
        _require(isinstance(forms, list) and bool(forms)
                 and all(_text(f) and f[0].isupper() and len(f.split()) == 1 for f in forms),
                 loc, "genitive must be a capitalised form or a non-empty list of forms")
        genitives[lemma] = tuple(forms)
    verbs = _entries(documents["verbs"], "verbs", "verbs.yaml")
    adjectives = {}
    for lemma, row in _entries(documents["adjectives"], "adjectives", "adjectives.yaml").items():
        loc = f"adjectives.yaml: {lemma}"
        _require(lemma == lemma.lower() and len(lemma.split()) == 1, loc,
                 "lemma must be a lowercase single word")
        for key in ("vi", "en", "comparative", "superlative"):
            _require(_text(row.get(key)), loc, f"{key} must be a non-empty string")
        _require(row.get("level") in ("A1", "A2"), loc, "level must be A1 or A2")
        _require("stem" in row and (row["stem"] is None or _text(row["stem"])), loc,
                 "stem must be a string or null")
        for key in ("stem", "comparative", "superlative"):
            value = row.get(key)
            _require(value is None or (value == value.lower() and len(value.split()) == 1),
                     loc, f"{key} must be a lowercase single word")
        for key in ("adverb_only", "uninflected_comparative"):
            _require(key not in row or type(row[key]) is bool, loc, f"{key} must be boolean")
        _require(not (row.keys() - Adjective.__dataclass_fields__.keys()), loc, "unknown adjective field")
        adjectives[lemma] = Adjective(**row)
    words = documents["words"]
    preps = _entries(words, "prepositions", "words.yaml")
    contractions = _entries(words, "contractions", "words.yaml", "form")
    phrases = _entries(words, "phrases", "words.yaml", "form")
    adverbs = _entries(words, "adverbs", "words.yaml")
    numbers = _entries(words, "numbers", "words.yaml")
    for lemma, row in numbers.items():
        _require(lemma == lemma.lower() and len(lemma.split()) == 1
                 and type(row.get("value")) is int and row["value"] >= 2
                 and all(_text(row.get(k)) for k in ("vi", "en")),
                 f"words.yaml.numbers: {lemma}", "number needs a lowercase lemma, value >= 2 and glosses")
    conjunctions = _entries(words, "conjunctions", "words.yaml")
    for lemma, row in conjunctions.items():
        loc = f"words.yaml.conjunctions: {lemma}"
        _require(lemma in ("weil", "dass", "wenn", "ob", "als", "obwohl", "damit", "bevor", "um", "ohne", "statt", "anstatt"), loc, "unsupported clause introducer")
        for gloss in ("vi", "en"):
            _require(_text(row.get(gloss)), loc, f"{gloss} must be a non-empty string")
    _require(set(conjunctions) == {"weil", "dass", "wenn", "ob", "als", "obwohl", "damit", "bevor", "um", "ohne", "statt", "anstatt"}, "words.yaml", "conjunctions must contain all finite and infinitive clause introducers")
    nouns = {}
    for lemma, row in raw_nouns.items():
        loc = f"nouns.yaml: {lemma}"
        _require(lemma[0].isupper(), loc, "noun lemma must be capitalised")
        _require(row.get("gender") in ("m", "f", "n"), loc, "gender must be m, f or n")
        _require("plural" in row and (row["plural"] is None or _text(row["plural"])),
                 loc, "plural must be a string or null")
        for field in ("plural", "oblique", "dative_plural_form"):
            if row.get(field) is not None:
                _require(_text(row[field]) and row[field][0].isupper(), loc,
                         f"{field} must be a capitalised string")
        _require("oblique" not in row or _text(row["oblique"]), loc, "oblique must be a string")
        _require("mass" not in row or type(row["mass"]) is bool, loc, "mass must be boolean")
        _require("personal_name" not in row or type(row["personal_name"]) is bool, loc, "personal_name must be boolean")
        _require(isinstance(row.get("bare_after", []), list) and all(_text(v) for v in row.get("bare_after", [])),
                 loc, "bare_after must be a list of verbs")
        _require("plural_only" not in row or type(row["plural_only"]) is bool, loc,
                 "plural_only must be boolean")
        _require(not row.get("plural_only") or row["plural"] == lemma, loc,
                 "plural-only noun must use its lemma as plural")
        _require(row["gender"] == "f" or lemma in genitives or row.get("mass"), loc,
                 "missing genitive singular")
        _require(not row.get("dative_plural_form") or row["plural"] is not None, loc,
                 "dative_plural_form requires a plural")
        nouns[lemma] = Noun(
            lemma, row["gender"], row["plural"], row.get("oblique"), row.get("mass", False),
            row.get("vi", ""), row.get("en", ""), genitives.get(lemma, ()), row.get("plural_only", False),
            tuple(row.get("bare_after", ())), row.get("dative_plural_form"), row.get("personal_name", False),
        )

    for lemma, row in preps.items():
        _require(row.get("case") in ("akk", "dat", "gen", "wechsel"), f"words.yaml: {lemma}",
                 "preposition case must be akk, dat, gen or wechsel")
    roles = words.get("roles")
    _require(isinstance(roles, dict), "words.yaml", "roles must be a mapping")
    for role, case in (("place", "dat"), ("direction", "akk")):
        row = roles.get(role)
        loc = f"words.yaml.roles.{role}"
        _require(isinstance(row, dict), loc, "role must be a mapping")
        _require(row.get("wechsel") == case, loc, f"wechsel must be {case}")
        _require(isinstance(row.get("also"), list), loc, "also must be a list")
        _require(all(_text(p) and p in preps for p in row["also"]), loc, "also refers to an unknown prep")
    for form, row in contractions.items():
        _require(_text(row.get("prep")) and row["prep"] in preps, f"words.yaml: {form}",
                 "contraction refers to an unknown prep")
        _require(row.get("article") in ("der", "die", "das", "den", "dem"), f"words.yaml: {form}",
                 "contraction must contain a definite article")
    for form, row in phrases.items():
        _require(_text(row.get("role")) and row["role"] in roles, f"words.yaml: {form}", "unknown phrase role")

    for lemma, row in verbs.items():
        loc = f"verbs.yaml: {lemma}"
        forms = row.get("present")
        _require(isinstance(forms, list) and len(forms) == 6 and all(_text(f) for f in forms),
                 loc, "present must contain exactly six non-empty forms")
        for field in ("past", "polite"):
            if field in row:
                _require(isinstance(row[field], list) and len(row[field]) == 6 and all(_text(f) for f in row[field]), loc, f"{field} needs six forms")
                if field == "polite":
                    _require(lemma in {"sein", "haben", "können", "werden"}, loc, "unsupported polite verb")
        if "impersonal_past" in row:
            _require(lemma == "geben" and row["impersonal_past"] == "gab", loc, "only es gab is supported")
        if "imperative_du" in row:
            for field in ("imperative_du", "imperative_ihr", "imperative_Sie"):
                if field in row:
                    _require(isinstance(row[field], list) and bool(row[field]) and all(_text(f) for f in row[field]), loc, f"{field} needs forms")
            row["imperative"] = {"du": row["imperative_du"], "ihr": row.get("imperative_ihr", [forms[4]]),
                                 "Sie": row.get("imperative_Sie", [forms[5]])}
        _require("imperative_e_to_i" not in row or (type(row["imperative_e_to_i"]) is bool and "imperative_du" in row), loc, "imperative_e_to_i requires imperative_du")
        for flag in ("modal", "motion"):
            _require(flag not in row or type(row[flag]) is bool, loc, f"{flag} must be boolean")
        _require("participle" in row and "aux" in row, loc, "participle and aux are required")
        if row.get("modal"):
            _require(row["participle"] is None and row["aux"] is None, loc,
                     "modal participle and aux must be null")
        else:
            _require(_text(row["participle"]) and len(row["participle"].split()) == 1, loc,
                     "participle must be a non-empty single word")
            _require(row["aux"] in ("haben", "sein"), loc, "aux must be haben or sein")
            _require(not row.get("reflexive") or row["aux"] == "haben", loc,
                     "reflexive aux must be haben")
        _require("particle" not in row or _text(row["particle"]), loc, "particle must be a string")
        _require("zu_infinitive" not in row or row["zu_infinitive"] is True or
                 (lemma == "haben" and isinstance(row["zu_infinitive"], list) and row["zu_infinitive"]
                  and all(n in ("Lust", "Zeit", "viel") for n in row["zu_infinitive"])),
                 loc, "zu_infinitive must be true or list supported complements for haben")
        _require("clause" not in row or (row["clause"] == "dass" and not row.get("modal")), loc,
                 "clause must be dass, and a modal verb cannot take it")
        _require("reflexive" not in row or row["reflexive"] in ("akk", "dat"), loc,
                 "reflexive must be akk or dat")
        _require(isinstance(row.get("frames"), list), loc, "frames must be a list")
        for index, frame in enumerate(row["frames"]):
            here = f"{loc}.frames[{index}]"
            _require(isinstance(frame, dict), here, "frame must be a mapping")
            _require(not (frame.keys() - {"obj", "obj2", "pps", "adjective"}), here, "unknown frame field")
            _require("adjective" not in frame or (frame["adjective"] is True and lemma in ("sein", "werden")),
                     here, "adjective complement requires sein or werden")
            if "obj" in frame:
                _require(frame["obj"] in ("akk", "dat"), here, "obj must be akk or dat")
            if "obj2" in frame:
                _require(frame["obj2"] == "akk" and frame.get("obj") == "dat", here,
                         "obj2 requires obj: dat and obj2: akk")
            _require(isinstance(frame.get("pps", []), list), here, "pps must be a list")
            for pp in frame.get("pps", []):
                _require(isinstance(pp, dict), here, "pp must be a mapping")
                if "role" in pp:
                    _require(set(pp) == {"role"} and _text(pp["role"]) and pp["role"] in roles,
                             here, "invalid pp role")
                else:
                    _require(set(pp) == {"prep", "case"} and _text(pp.get("prep"))
                             and pp["prep"] in preps and pp.get("case") in ("akk", "dat", "gen"),
                             here, "pp needs a known prep and case akk, dat or gen")
                    prep_case = preps[pp["prep"]]["case"]
                    _require(prep_case == "wechsel" or prep_case == pp["case"], here,
                             "pp case contradicts its preposition")

    noun_forms = {}
    for noun in nouns.values():
        for number in ("sg", "pl"):
            if number == "sg" and noun.plural_only:
                continue
            if number == "pl" and noun.plural is None:
                continue
            forms = [noun.form(case, number) for case in ("nom", "akk", "dat", "gen")]
            if number == "sg":
                forms += list(noun.genitive)
                # Regularised endings remain known tiles so weak/wrong endings are correctable.
                if noun.gender in ("m", "n") and noun.genitive:
                    forms += [noun.lemma + "s", noun.lemma + "es"]
            for form in forms:
                reading = (noun, number)
                bucket = noun_forms.setdefault(form, [])
                if reading not in bucket:
                    bucket.append(reading)
    verb_forms = {}
    for lemma, row in verbs.items():
        extra = [*row.get("past", []), *row.get("polite", []), *([row["impersonal_past"]] if "impersonal_past" in row else [])]
        extra += [f for fs in row.get("imperative", {}).values() for f in fs]
        if row.get("imperative_e_to_i"):
            extra.append(row["present"][0].removesuffix("e"))
        for form in dict.fromkeys([lemma, *row["present"], *extra]):
            verb_forms.setdefault(form.casefold(), []).append(lemma)
    adjective_forms = {}
    for adjective in adjectives.values():
        for degree in ("positive", "comparative", "superlative"):
            for ending in ("", "e", "en", "er", "es", "em"):
                forms = {adjective.form(degree, ending)}
                # Recognise regularised comparisons and uncontracted stems as correctable tiles.
                if degree == "positive" and ending:
                    forms.add(adjective.lemma.removesuffix("e") + ending)
                elif degree == "comparative":
                    forms.add(adjective.lemma.removesuffix("e") + "er" + ending)
                    forms.add(adjective.comparative + ending)
                elif degree == "superlative":
                    forms.add(adjective.lemma.removesuffix("e") + "st" + ending)
                    forms.add(adjective.lemma.removesuffix("e") + "est" + ending)
                for form in forms:
                    reading = (adjective, degree)
                    bucket = adjective_forms.setdefault(form.casefold(), [])
                    if reading not in bucket:
                        bucket.append(reading)
    return Lexicon(nouns, verbs, {k.casefold(): v for k, v in preps.items()}, roles, contractions,
                   {form.casefold(): row for form, row in phrases.items()},
                   {k.casefold(): v for k, v in adverbs.items()}, conjunctions,
                   {k: tuple(v) for k, v in noun_forms.items()},
                   {k: tuple(v) for k, v in verb_forms.items()}, adjectives,
                   {k: tuple(v) for k, v in adjective_forms.items()},
                   {k.casefold(): v for k, v in numbers.items()})
