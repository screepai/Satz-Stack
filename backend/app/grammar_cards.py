"""Validated, public grammar cards; missing drafts are checked by tests."""
from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .grammar import KEYS
from .lexicon import load_lexicon

CONTENT = Path(__file__).resolve().parents[1] / "content"

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class Bilingual(StrictModel):
    vi: str = Field(min_length=1)
    en: str = Field(min_length=1)

class Example(Bilingual):
    de: str = Field(min_length=1)
    alt: str | None = Field(default=None, min_length=1)

class Mistake(StrictModel):
    wrong: str = Field(min_length=1)
    right: str = Field(min_length=1)
    note: Bilingual

class Card(StrictModel):
    key: str
    title: Bilingual
    rule: Bilingual
    pattern: str = Field(min_length=1, max_length=60)
    examples: list[Example] = Field(min_length=2, max_length=4)
    mistake: Mistake
    compare_vi: Bilingual | None = None
    related: list[str] = Field(max_length=3)

    @field_validator("key")
    @classmethod
    def known_key(cls, value):
        if value not in KEYS:
            raise ValueError("unknown grammar point")
        return value


def validate_card(data, filename):
    card = Card.model_validate(data)
    if card.key != filename:
        raise ValueError("card key must equal filename")
    for text, limit in ((card.title, 40), (card.rule, 160), (card.mistake.note, 120), (card.compare_vi, 140)):
        if text and any(len(s) > limit for s in (text.vi, text.en)):
            raise ValueError(f"bilingual text exceeds {limit} characters")
    if any(key not in KEYS or key == card.key for key in card.related):
        raise ValueError("invalid related grammar key")
    return card.model_dump(exclude_none=True)


def load_cards(directory=CONTENT / "grammar"):
    return {p.stem: validate_card(yaml.safe_load(p.read_text(encoding="utf-8")), p.stem)
            for p in sorted(directory.glob("*.yaml"))}


CARDS = load_cards()
GROUP_CARDS = {key.removesuffix("_grammar"): value
               for key, value in yaml.safe_load((CONTENT / "mistake_labels.yaml").read_text(encoding="utf-8")).items()
               if key.endswith("_grammar")}
if any(value not in KEYS for value in GROUP_CARDS.values()):
    raise ValueError("unknown grammar point in mistake labels")


def feedback_card(group, issue=None):
    """Prefer the diagnosed case and its governing rule to the group fallback."""
    if group == "wrong_meaning" and issue is not None:
        if issue._template == "negation_goal":
            return "negation"
        if issue._template == "polite_form":
            return "hoeflichkeit"
        if issue._template == "past_tense":
            return "praeteritum"
    if group in ("wrong_meaning", "empty", "extra_word"):
        return None
    if group in ("wrong_case", "wrong_article") and issue is not None:
        if issue._template == "fixed_case":
            return "verb_praeposition"
        prep = issue._values.get("prep")
        if load_lexicon().prepositions.get(prep, {}).get("case") == "wechsel":
            return "wechselpraepositionen"
        case_card = {"akk": "akkusativ", "dat": "dativ", "gen": "genitiv"}.get(issue._values.get("case"))
        if case_card:
            return case_card
    return GROUP_CARDS.get(group)


def summaries(context, lang):
    """Find grammar points and checker groups in server-built tutor evidence."""
    keys = set()
    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in GROUP_CARDS:
                    keys.add(GROUP_CARDS[key])
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, str):
            if value in CARDS:
                keys.add(value)
            if value in GROUP_CARDS:
                keys.add(GROUP_CARDS[value])
    visit(context)
    return [{"key": key, "title": CARDS[key]["title"][lang], "rule": CARDS[key]["rule"][lang]}
            for key in sorted(keys) if key in CARDS]
