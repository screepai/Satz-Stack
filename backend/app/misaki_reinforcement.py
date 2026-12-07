"""Verifier-gated recursive reinforcement models and summaries for Misaki (Levels 1 & 2).

Level 1 (Per-Learner Pedagogical Strategy Bandit):
  Misaki tags her teaching move with a bounded strategy enum (`contrast_pair`, `hint_first`,
  `step_by_step`, `vi_analogy`, `inline_drill`, `word_anchor`). The browser scores that move
  strictly against subsequent deterministic checker outcomes (Sentence Clinic check pass,
  inline/bank/rows answer correct)—never by Misaki grading her own prose.

Level 2 (Recursive Mastery & Cross-Mode Transfer Graph):
  Instead of marking a grammar rule "recovered" after 3 easy multiple-choice passes, the client
  tracks outcomes per surface mode (`MODES`) with time decay and flags `transfer_due` (needs
  productive proof) or `regressed` (failed after prior mastery).

This module is the single source of the vocabulary shared with the browser: `js_vocabulary_module()`
generates frontend/js/misaki-reinforcement-vocab.js (scripts/gen_misaki_vocab.py), and a test fails if it is stale.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .grammar import KEYS

STRATEGIES: tuple[str, ...] = (
    "contrast_pair",
    "hint_first",
    "step_by_step",
    "vi_analogy",
    "inline_drill",
    "word_anchor",
)
STRATEGY_SET = frozenset(STRATEGIES)

MODES: tuple[str, ...] = ("puzzle", "rows", "clinic", "roleplay", "speaking")
PRODUCTIVE_MODES = frozenset(("clinic", "roleplay", "speaking"))

TRANSFER_STAGES: tuple[str, ...] = ("fragile", "practicing", "transfer_due", "mastered", "regressed")
# Which stage the tutor should act on first (lower = sooner): slipped rules, then rules waiting for productive proof.
STAGE_PRIORITY: dict[str, int] = {"regressed": 0, "transfer_due": 1, "fragile": 2, "practicing": 3, "mastered": 4}
# Size of the device-reported snapshot (ReinforcementSnapshot); strategy_stats is half overall, half per grammar.
SNAPSHOT_LIMITS: dict[str, int] = {"preferred_strategies": 3, "avoid_strategies": 3, "strategy_stats": 12, "transfer_skills": 16}

# Deterministic mapping from checker.py error_group -> authored grammar key (grammar.KEYS).
ERROR_GROUP_TO_GRAMMAR: dict[str, str] = {
    "wrong_article": "genus",
    "wrong_case": "akkusativ",
    "wrong_preposition": "wechselpraepositionen",
    "wrong_conjugation": "konjugation",
    "verb_position": "v2",
    "word_order": "v2",
    "split_particle_in_sub": "trennbare_verben",
    "sub_verb_position": "nebensaetze",
    "clause_needs_verb": "weil_dass",
    "wrong_conjunction": "konjunktionen",
    "missing_comma": "nebensaetze",
    "zu_infinitive": "zu_infinitiv",
    "negation": "negation",
    "wrong_auxiliary": "perfekt",
    "participle_position": "perfekt",
    "participle_form": "perfekt",
    "question_word": "fragen",
    "comparison_word": "komparation",
    "comparative_form": "komparation",
    "pronoun_case": "pronomen",
    "pronoun_order": "pronomen",
    "relative_pronoun": "relativsaetze",
    "adjective_ending": "adjektivendungen",
    "genitive_ending": "genitiv",
    "imperative_form": "imperativ",
}


StrategyName = Literal[
    "contrast_pair",
    "hint_first",
    "step_by_step",
    "vi_analogy",
    "inline_drill",
    "word_anchor",
]
TransferStage = Literal["fragile", "practicing", "transfer_due", "mastered", "regressed"]
SurfaceMode = Literal["puzzle", "rows", "clinic", "roleplay", "speaking"]
OutcomeMode = Literal["puzzle", "rows", "clinic", "roleplay", "chat", "teach_back", "lesson", "speaking", "exam"]


class StrategyStat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy: StrategyName
    wins: float = Field(ge=0.0, le=500.0)
    tries: float = Field(ge=0.0, le=500.0)
    grammar: Optional[str] = None

    @field_validator("grammar")
    @classmethod
    def _known_grammar(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in KEYS:
            raise ValueError("unknown grammar key")
        return value


class TransferSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grammar: str
    stage: TransferStage
    confidence: float = Field(ge=0.0, le=1.0)
    modes: list[SurfaceMode] = Field(default_factory=list, max_length=5)
    regressions: int = Field(default=0, ge=0, le=99)

    @field_validator("grammar")
    @classmethod
    def _known_grammar(cls, value: str) -> str:
        if value not in KEYS:
            raise ValueError("unknown grammar key")
        return value


class ReinforcementSnapshot(BaseModel):
    """Bounded, device-reported reinforcement summary sent inside MisakiContext."""
    model_config = ConfigDict(extra="forbid")
    preferred_strategies: list[StrategyName] = Field(default_factory=list, max_length=SNAPSHOT_LIMITS["preferred_strategies"])
    avoid_strategies: list[StrategyName] = Field(default_factory=list, max_length=SNAPSHOT_LIMITS["avoid_strategies"])
    explore_strategy: Optional[StrategyName] = None
    strategy_stats: list[StrategyStat] = Field(default_factory=list, max_length=SNAPSHOT_LIMITS["strategy_stats"])
    transfer_skills: list[TransferSkill] = Field(default_factory=list, max_length=SNAPSHOT_LIMITS["transfer_skills"])


def error_group_to_grammar(error_group: Optional[str]) -> Optional[str]:
    if not isinstance(error_group, str):
        return None
    key = ERROR_GROUP_TO_GRAMMAR.get(error_group.strip())
    return key if key in KEYS else None


def sanitize_strategy(value: Any) -> Optional[str]:
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in STRATEGY_SET:
            return cleaned
    return None


def sanitize_focus_grammar(value: Any) -> Optional[str]:
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in KEYS:
            return cleaned
    return None


def infer_strategy(
    explicit: Any,
    *,
    action: Optional[dict] = None,
    word_cards: Optional[list[dict]] = None,
    sentence_checks: Optional[list[dict]] = None,
) -> Optional[str]:
    """Return validated explicit strategy, or infer a deterministic fallback from structured reply artifacts."""
    found = sanitize_strategy(explicit)
    if found:
        return found
    if isinstance(action, dict) and action.get("type") == "inline_puzzle":
        return "inline_drill"
    if word_cards:
        return "word_anchor"
    if sentence_checks and any(c.get("checked") and not c.get("ok") for c in sentence_checks):
        return "contrast_pair"
    return None


def infer_focus_grammar(
    explicit: Any,
    *,
    action: Optional[dict] = None,
    activity: Optional[dict] = None,
    sentence_checks: Optional[list[dict]] = None,
    review: Optional[list[dict]] = None,
) -> Optional[str]:
    """Return validated focus grammar key, or infer deterministically from checked cards / actions / activity."""
    found = sanitize_focus_grammar(explicit)
    if found:
        return found
    if isinstance(action, dict):
        if action.get("type") == "open_grammar_card":
            if key := sanitize_focus_grammar(action.get("key")):
                return key
        if action.get("type") == "inline_puzzle" and isinstance(action.get("puzzle"), dict):
            if key := sanitize_focus_grammar(action["puzzle"].get("grammar")):
                return key
    if isinstance(activity, dict):
        for field in ("grammar_key", "focus_grammar"):
            if key := sanitize_focus_grammar(activity.get(field)):
                return key
        if isinstance(activity.get("card"), dict):
            if key := sanitize_focus_grammar(activity["card"].get("key")):
                return key
    if sentence_checks:
        for check in sentence_checks:
            if check.get("checked") and not check.get("ok"):
                if key := sanitize_focus_grammar(check.get("grammar_key")):
                    return key
                if key := error_group_to_grammar(check.get("error_group")):
                    return key
    if review:
        for attempt in reversed(review):
            rf = attempt.get("review_focus")
            if isinstance(rf, dict) and (key := sanitize_focus_grammar(rf.get("grammar"))):
                return key
            if key := error_group_to_grammar(attempt.get("error_group")):
                return key
    return None


JS_VOCAB_PATH = "frontend/js/misaki-reinforcement-vocab.js"


def js_vocabulary_module() -> str:
    """The browser's copy of this module's vocabulary, generated so the two languages cannot drift.

    Write it with ``python scripts/gen_misaki_vocab.py``; tests fail when the committed file is stale."""
    import json

    def arr(values) -> str:
        return "Object.freeze(" + json.dumps(list(values), ensure_ascii=False) + ")"

    lines = [
        "// GENERATED by backend/scripts/gen_misaki_vocab.py from backend/app/misaki_reinforcement.py. Do not edit;",
        "// change the Python source and run: backend/.venv/Scripts/python.exe backend/scripts/gen_misaki_vocab.py",
        f"export const STRATEGIES = {arr(STRATEGIES)};",
        f"export const MODES = {arr(MODES)};",
        f"export const PRODUCTIVE_MODES = {arr(m for m in MODES if m in PRODUCTIVE_MODES)};",
        f"export const TRANSFER_STAGES = {arr(TRANSFER_STAGES)};",
        f"export const STAGE_PRIORITY = Object.freeze({json.dumps(STAGE_PRIORITY)});",
        f"export const SNAPSHOT_LIMITS = Object.freeze({json.dumps(SNAPSHOT_LIMITS)});",
        f"export const GRAMMAR_KEYS = {arr(sorted(KEYS))};",
        f"export const ERROR_GROUP_TO_GRAMMAR = Object.freeze({json.dumps(ERROR_GROUP_TO_GRAMMAR, indent=2)});",
        "",
    ]
    return "\n".join(lines)


def summarize_for_agent(raw: Optional[dict]) -> Optional[dict]:
    """Produce a compact, strictly sanitized reinforcement brief for the LLM agent & diagnose_habits()."""
    if not isinstance(raw, dict):
        return None
    preferred = [s for s in (raw.get("preferred_strategies") or []) if s in STRATEGY_SET][:SNAPSHOT_LIMITS["preferred_strategies"]]
    avoid = [s for s in (raw.get("avoid_strategies") or []) if s in STRATEGY_SET and s not in preferred][:SNAPSHOT_LIMITS["avoid_strategies"]]
    explore = sanitize_strategy(raw.get("explore_strategy"))

    regressed: list[dict] = []
    transfer_due: list[dict] = []
    fragile: list[dict] = []
    mastered: list[str] = []
    for item in raw.get("transfer_skills") or []:
        if not isinstance(item, dict):
            continue
        key = sanitize_focus_grammar(item.get("grammar"))
        stage = item.get("stage")
        if not key or stage not in TRANSFER_STAGES:
            continue
        conf = round(max(0.0, min(1.0, float(item.get("confidence") or 0.0))), 2)
        modes = [m for m in (item.get("modes") or []) if m in MODES][:5]
        regressions = int(item.get("regressions") or 0)
        entry = {"grammar": key, "confidence": conf, "modes": modes}
        if regressions > 0:
            entry["regressions"] = regressions
        if stage == "regressed":
            regressed.append(entry)
        elif stage == "transfer_due":
            transfer_due.append(entry)
        elif stage == "fragile":
            fragile.append(entry)
        elif stage == "mastered":
            mastered.append(key)

    regressed.sort(key=lambda x: (-x.get("regressions", 0), x["confidence"], x["grammar"]))
    transfer_due.sort(key=lambda x: (x["confidence"], x["grammar"]))
    fragile.sort(key=lambda x: (x["confidence"], x["grammar"]))

    by_grammar_best: dict[str, tuple[float, str]] = {}
    for stat in raw.get("strategy_stats") or []:
        if not isinstance(stat, dict):
            continue
        gkey = sanitize_focus_grammar(stat.get("grammar"))
        strat = sanitize_strategy(stat.get("strategy"))
        tries = float(stat.get("tries") or 0.0)
        wins = float(stat.get("wins") or 0.0)
        if not gkey or not strat or tries < 2.0:
            continue
        posterior = (wins + 2.0) / (tries + 4.0)
        if posterior >= 0.58 and (gkey not in by_grammar_best or posterior > by_grammar_best[gkey][0]):
            by_grammar_best[gkey] = (posterior, strat)

    out: dict[str, Any] = {}
    if preferred:
        out["preferred_strategies"] = preferred
    if avoid:
        out["avoid_strategies"] = avoid
    if explore:
        out["explore_strategy"] = explore
    if by_grammar_best:
        out["grammar_preferred_strategies"] = {
            g: strat for g, (_, strat) in sorted(by_grammar_best.items())[:6]
        }
    if regressed:
        out["regressed_skills"] = regressed[:4]
    if transfer_due:
        out["transfer_due_skills"] = transfer_due[:4]
    if fragile:
        out["fragile_skills"] = fragile[:4]
    if mastered:
        out["mastered_skills"] = sorted(set(mastered))[:8]
    return out or None
