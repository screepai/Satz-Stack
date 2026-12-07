"""Graded A1-A2 German stories & dialogues for Hören & Lesen comprehension practice."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import grammar_cards, i18n, lexicon_api, listen_tts, misaki_voice

CONTENT_FILE = Path(__file__).resolve().parents[1] / "content" / "stories_de.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Bilingual(_Strict):
    vi: str = Field(min_length=1, max_length=240)
    en: str = Field(min_length=1, max_length=240)


class _Title(_Bilingual):
    de: str = Field(min_length=1, max_length=120)


class _Line(_Strict):
    speaker: str = Field(min_length=1, max_length=40)
    de: str = Field(min_length=1, max_length=240)
    vi: str = Field(min_length=1, max_length=240)
    en: str = Field(min_length=1, max_length=240)


class _Option(_Bilingual):
    id: Literal["a", "b", "c"]


class _Question(_Strict):
    id: str = Field(pattern=r"^q\d+$")
    skill: Literal["listen", "read"]
    prompt: _Bilingual
    options: list[_Option] = Field(min_length=3, max_length=3)
    answer: Literal["a", "b", "c"]
    evidence_line: int = Field(ge=0)
    explanation: _Bilingual


class StorySpec(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_]{3,40}$")
    level: Literal["A1", "A2"]
    kind: Literal["dialogue", "story"]
    estimated_min: int = Field(ge=1, le=10)
    title: _Title
    summary: _Bilingual
    grammar_focus: list[str] = Field(min_length=1, max_length=3)
    vocab: list[str] = Field(default_factory=list, max_length=8)
    lines: list[_Line] = Field(min_length=4, max_length=12)
    questions: list[_Question] = Field(min_length=2, max_length=5)

    @model_validator(mode="after")
    def _validate_refs(self) -> "StorySpec":
        for key in self.grammar_focus:
            if key not in grammar_cards.CARDS:
                raise ValueError(f"{self.id}: unknown grammar key {key!r}")
        seen_q: set[str] = set()
        for q in self.questions:
            if q.id in seen_q:
                raise ValueError(f"{self.id}: duplicate question id {q.id!r}")
            seen_q.add(q.id)
            opt_ids = {o.id for o in q.options}
            if len(opt_ids) != len(q.options) or q.answer not in opt_ids:
                raise ValueError(f"{self.id}.{q.id}: invalid options or answer")
            if q.evidence_line >= len(self.lines):
                raise ValueError(f"{self.id}.{q.id}: evidence_line {q.evidence_line} out of range")
        return self


@lru_cache(maxsize=1)
def _load_stories() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    raw = yaml.safe_load(CONTENT_FILE.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("stories_de.yaml must contain a non-empty list")
    items: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    for entry in raw:
        story = StorySpec.model_validate(entry).model_dump()
        if story["id"] in by_id:
            raise ValueError(f"Duplicate story id {story['id']!r}")
        items.append(story)
        by_id[story["id"]] = story
    return items, by_id


def story_ids() -> tuple[str, ...]:
    items, _ = _load_stories()
    return tuple(s["id"] for s in items)


def _vocab_cards(words: list[str]) -> list[dict[str, Any]]:
    """Resolve story vocabulary words against the authoritative lexicon catalog."""
    cat_items = lexicon_api.catalog()["items"]
    by_word: dict[str, dict[str, Any]] = {}
    for item in cat_items:
        by_word.setdefault(item["word"].casefold(), item)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for w in words:
        found = by_word.get(w.strip().casefold())
        if found and found["id"] not in seen:
            seen.add(found["id"])
            out.append(found)
    return out


def catalog(lang: Optional[str] = None) -> dict[str, Any]:
    """Public summary catalog of all graded stories (never includes quiz answers)."""
    resolved = i18n.resolve(lang)
    items, _ = _load_stories()
    return {
        "version": 1,
        "total": len(items),
        "items": [
            {
                "id": s["id"],
                "level": s["level"],
                "kind": s["kind"],
                "estimated_min": s["estimated_min"],
                "title_de": s["title"]["de"],
                "title": s["title"][resolved],
                "summary": s["summary"][resolved],
                "grammar_focus": list(s["grammar_focus"]),
                "line_count": len(s["lines"]),
                "question_count": len(s["questions"]),
            }
            for s in items
        ],
    }


def get_story(story_id: str, lang: Optional[str] = None) -> dict[str, Any]:
    """Return one graded story with lines, authoritative vocab cards, and unrevealed questions."""
    resolved = i18n.resolve(lang)
    _, by_id = _load_stories()
    s = by_id.get(story_id)
    if s is None:
        raise KeyError(story_id)
    return {
        "id": s["id"],
        "level": s["level"],
        "kind": s["kind"],
        "estimated_min": s["estimated_min"],
        "title_de": s["title"]["de"],
        "title": s["title"][resolved],
        "summary": s["summary"][resolved],
        "grammar_focus": list(s["grammar_focus"]),
        "lines": [
            {
                "index": idx,
                "speaker": ln["speaker"],
                "de": ln["de"],
                "translation": ln[resolved],
            }
            for idx, ln in enumerate(s["lines"])
        ],
        "vocab_cards": _vocab_cards(s["vocab"]),
        "questions": [
            {
                "id": q["id"],
                "skill": q["skill"],
                "prompt": q["prompt"][resolved],
                "options": [{"id": o["id"], "text": o[resolved]} for o in q["options"]],
            }
            for q in s["questions"]
        ],
    }


def check_answers(story_id: str, answers: dict[str, str], lang: Optional[str] = None) -> dict[str, Any]:
    """Deterministically verify comprehension answers and return per-question explanations + evidence lines."""
    resolved = i18n.resolve(lang)
    _, by_id = _load_stories()
    s = by_id.get(story_id)
    if s is None:
        raise KeyError(story_id)
    results = []
    score = 0
    for q in s["questions"]:
        picked = answers.get(q["id"])
        ok = picked == q["answer"]
        if ok:
            score += 1
        results.append({
            "id": q["id"],
            "ok": ok,
            "picked": picked if isinstance(picked, str) else None,
            "correct": q["answer"],
            "evidence_line": q["evidence_line"],
            "explanation": q["explanation"][resolved],
        })
    total = len(s["questions"])
    return {
        "story_id": s["id"],
        "score": score,
        "total": total,
        "passed": score * 2 >= total,
        "grammar_focus": list(s["grammar_focus"]),
        "results": results,
    }


def line_audio(story_id: str, line_index: int) -> dict[str, Any]:
    """Issue on-demand German audio for one story line (Misaki German PCM ticket and/or Piper WAV)."""
    _, by_id = _load_stories()
    s = by_id.get(story_id)
    if s is None:
        raise KeyError(story_id)
    if not 0 <= line_index < len(s["lines"]):
        raise IndexError(line_index)
    text = s["lines"][line_index]["de"]
    voice = misaki_voice.issue(text, "de")
    speech_audio = listen_tts.issue(text)
    return {
        "story_id": s["id"],
        "line_index": line_index,
        "text": text,
        **({"voice": voice} if voice else {}),
        **({"speech_audio": speech_audio} if speech_audio else {}),
    }
