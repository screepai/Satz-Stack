"""Keep a correct answer visible at every difficulty without changing stored option IDs."""
from collections.abc import Callable
from random import Random

from .difficulty import EASY

EASY_LIMIT = 3
STANDARD_LIMIT = 4


def _keep_answer(options: list[dict], limit: int, choose_slot: Callable[[int], int]) -> None:
    answer = next((index for index, option in enumerate(options) if option.get("correct")), None)
    if answer is not None and answer >= limit:
        slot = choose_slot(limit)
        options[slot], options[answer] = options[answer], options[slot]


def stored_order(options: list[dict], rng: Random, *, answer_slot: Callable[[int], int] = lambda _: 0) -> list[dict]:
    """Retain the historic seed and packing rules for authored and custom option IDs."""
    rng.shuffle(options)
    _keep_answer(options, EASY_LIMIT, answer_slot)
    return [dict(option, id=chr(97 + index)) for index, option in enumerate(options)]


def visible_options(options: list[dict], level: str, rng: Random) -> list[dict]:
    limit = EASY_LIMIT if level == EASY else STANDARD_LIMIT
    candidates = list(options)
    _keep_answer(candidates, limit, lambda _: limit - 1)
    view = candidates[:limit]
    rng.shuffle(view)
    return view
