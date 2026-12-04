"""Explicit learner preferences and bounded, device-reported practice patterns."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator
from .grammar import KEYS


class LearnerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    goal: Literal["foundations", "conversation", "travel", "a2"] = "foundations"
    practice: Literal["balanced", "grammar", "speaking"] = "balanced"
    feedback: Literal["hint_first", "concise", "step_by_step"] = "hint_first"
    focus_grammar: str | None = None

    @field_validator("focus_grammar")
    @classmethod
    def known_grammar(cls, value):
        if value is not None and value not in KEYS:
            raise ValueError("unknown grammar focus")
        return value


def patterns(history):
    result = []
    for point in history:
        if point["key"] not in KEYS:
            continue
        recent = point["recent"][-10:]
        misses = recent.count(0)
        recovered = len(recent) >= 3 and all(recent[-3:])
        if misses >= 2 and not recovered:
            result.append({"grammar": point["key"], "misses": misses, "attempts": len(recent)})
    return sorted(result, key=lambda point: (-point["misses"], point["grammar"]))[:5]
