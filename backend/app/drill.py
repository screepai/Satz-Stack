"""Practice-only article samples from the validated noun lexicon."""
import random
from functools import lru_cache

import yaml

from . import lexicon
from .difficulty import EASY


@lru_cache(maxsize=None)
def _noun_levels(path):
    # Noun deliberately contains grammar/glosses only; levels remain authored YAML metadata.
    document = yaml.safe_load((path / "nouns.yaml").read_text(encoding="utf-8"))
    return {row["lemma"]: row.get("level") for row in document["nouns"]}


def articles(level: str, n: int) -> dict:
    levels = _noun_levels(lexicon.DEFAULT_PATH)
    allowed = {"A1"} if level == EASY else {"A1", "A2"}
    nouns = [noun for noun in lexicon.load_lexicon().nouns.values()
             if not noun.plural_only and levels.get(noun.lemma) in allowed and noun.vi and noun.vi.strip() and noun.en and noun.en.strip()]
    return {"nouns": [{"lemma": noun.lemma, "gender": noun.gender, "plural": noun.plural,
                       "vi": noun.vi, "en": noun.en}
                      for noun in random.sample(nouns, min(n, len(nouns)))]}
