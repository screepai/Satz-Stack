"""Satz Rows: sentence scene loading, board assembly and diagnosis."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from .grammar_cards import feedback_card
from .bank import review_focus
from . import i18n
from .checker import check_sentence, sentence_text, tutor_evidence
from .i18n import tr

LEVELS_DIR = Path(os.environ.get("SYNTAX_STACK_LEVELS", Path(__file__).resolve().parents[1] / "content" / "levels"))


class RowsError(ValueError):
    """Bad board payload (HTTP 422)."""


class LevelNotFound(KeyError):
    """Unknown level id (HTTP 404)."""


@dataclass
class AsmLine:
    row: int
    indent: int
    token_ids: list[str]
    texts: list[str]

    @property
    def text(self) -> str:
        return " ".join(self.texts)


# --------------------------------------------------------------------------- loading

_cache: Optional[dict[str, dict]] = None


def _prepare(level: dict) -> dict:
    if level.get("kind") != "satz":
        raise ValueError(f"{level.get('id')}: only kind satz is supported")
    tokens = {t["id"]: t for t in level["tokens"]}
    if len(tokens) != len(level["tokens"]):
        raise ValueError(f"{level['id']}: duplicate token ids")
    for t in tokens.values():
        if not 1 <= t["w"] <= 3:
            raise ValueError(f"{level['id']}: token {t['id']} width out of range")
    if len(level["sentences"]) != level["rows"] or len(level["solution"]) != level["rows"]:
        raise ValueError(f"{level['id']}: sentence, row and solution counts must match")
    for sentence, row in zip(level["sentences"], level["solution"]):
        if sentence["verb"] not in tokens or sentence["verb"] not in row["tokens"]:
            raise ValueError(f"{level['id']}: sentence verb must be a token in its solution row")
    for key in (("replace", "with") if level.get("practice") else ()):
        if level.get("practice", {}).get(key) not in tokens:
            raise ValueError(f"{level['id']}: practice {key} must be a token id")
    level["_tokens"] = tokens
    return level


def load_levels(force: bool = False) -> dict[str, dict]:
    global _cache
    if _cache is not None and not force:
        return _cache
    levels: dict[str, dict] = {}
    for f in sorted(LEVELS_DIR.glob("*.yaml")):
        lv = _prepare(yaml.safe_load(f.read_text(encoding="utf-8")))
        levels[lv["id"]] = lv
    _cache = levels
    return levels


def get_level(level_id: str) -> dict:
    lv = load_levels().get(level_id)
    if lv is None:
        raise LevelNotFound(tr(f"Không tìm thấy màn '{level_id}'.", f"Level '{level_id}' was not found."))
    return lv


def list_levels(lang: Optional[str] = None) -> list[dict]:
    return [{"id": lv["id"], "order": lv["order"], "kind": "satz",
             "title": i18n.pick(lv, "title", lang), "concept": lv["concept"],
             "rows": lv["rows"], "cols": lv["cols"]}
            for lv in sorted(load_levels().values(), key=lambda lv: lv["order"])]


def public_level(lv: dict, lang: Optional[str] = None) -> dict:
    """Player-facing sentence scene, without answers."""
    pins = {}
    for i, row in enumerate(lv["solution"]):
        col = 0
        for tid in row["tokens"]:
            if tid == lv["sentences"][i]["verb"]:
                pins[tid] = {"row": i, "col": col}
            col += lv["_tokens"][tid]["w"]
    return {
        "id": lv["id"], "order": lv["order"], "kind": "satz",
        "title": i18n.pick(lv, "title", lang), "concept": lv["concept"],
        "goal": i18n.pick(lv, "goal", lang),
        "sentence_goals": [i18n.pick(s, "goal", lang) for s in lv["sentences"]],
        **({"sentence_exclamations": [bool(s["check"].get("exclamation") or s["check"].get("mood") == "imperative") for s in lv["sentences"]]}
           if any(s["check"].get("exclamation") or s["check"].get("mood") == "imperative" for s in lv["sentences"]) else {}),
        **({"sentence_questions": [s["check"].get("question") for s in lv["sentences"]]}
           if any(s["check"].get("question") for s in lv["sentences"]) else {}),
        "expected_output": None, "twist_output": None, "predictions": [],
        "rows": lv["rows"], "cols": lv["cols"], "indent_cols": lv["cols"],
        "tokens": [{**{key: t[key] for key in ("id", "text", "w", "topic")},
                    **({"pinned": pins[t["id"]]} if t["id"] in pins else {})} for t in lv["tokens"]],
    }


# --------------------------------------------------------------------------- assembly


def assemble(lv: dict, rows: list[dict]) -> list[AsmLine]:
    """Turn the board payload into sentence rows. Raises RowsError on structural violations."""
    tokens = lv["_tokens"]
    verb_rows = {s["verb"]: i for i, s in enumerate(lv["sentences"])}
    cols = lv["cols"]
    used: set[str] = set()
    seen_rows: set[int] = set()
    lines: list[AsmLine] = []
    for r in sorted(rows, key=lambda r: r["row"]):
        ridx = r["row"]
        if not 0 <= ridx < lv["rows"]:
            raise RowsError(tr(f"Hàng {ridx} nằm ngoài bàn chơi (0 đến {lv['rows'] - 1}).",
                               f"Row {ridx} is outside the board (0 to {lv['rows'] - 1})."))
        if ridx in seen_rows:
            raise RowsError(tr(f"Hàng {ridx} xuất hiện nhiều lần.", f"Row {ridx} appears more than once."))
        seen_rows.add(ridx)
        placed = r["tokens"]
        if not placed:
            continue
        placed = sorted(placed, key=lambda p: p["col"])
        prev_end = 0
        for p in placed:
            tid = p["id"]
            if tid not in tokens:
                raise RowsError(tr(f"Mảnh '{tid}' không thuộc màn này.", f"Tile '{tid}' does not belong to this level."))
            if tid in used:
                raise RowsError(tr(f"Mảnh '{tid}' được dùng nhiều hơn một lần.", f"Tile '{tid}' is used more than once."))
            if tid in verb_rows and ridx != verb_rows[tid]:
                text, row = tokens[tid]["text"], verb_rows[tid] + 1
                raise RowsError(tr(f"Động từ '{text}' phải nằm ở hàng {row}.",
                                   f"The verb '{text}' must stay in row {row}."))
            used.add(tid)
            col, w = p["col"], tokens[tid]["w"]
            if col < 0 or col + w > cols:
                raise RowsError(tr(f"Mảnh '{tid}' vượt ra ngoài bàn chơi (cột {col}, rộng {w}, tối đa {cols} cột).",
                                   f"Tile '{tid}' goes outside the board (column {col}, width {w}, at most {cols} columns)."))
            if col < prev_end:
                raise RowsError(tr(f"Mảnh '{tid}' chồng lên mảnh khác ở hàng {ridx}.",
                                   f"Tile '{tid}' overlaps another tile in row {ridx}."))
            prev_end = col + w
        lines.append(AsmLine(ridx, 0, [p["id"] for p in placed],
                             [tokens[p["id"]]["text"] for p in placed]))
    return lines


# --------------------------------------------------------------------------- judging


PHRASE_ROLES = {
    "genitive": ("cụm sở hữu cách", "genitive attribute"),
    "subject": ("chủ ngữ", "subject"), "verb": ("động từ", "verb"),
    "object": ("tân ngữ", "object"), "object2": ("tân ngữ thứ hai", "second object"),
    "reflexive": ("đại từ phản thân", "reflexive pronoun"), "pp": ("cụm giới từ", "prepositional phrase"),
    "adverb": ("trạng từ", "adverb"), "particle": ("phần tách", "separable part"),
    "infinitive": ("động từ nguyên mẫu", "infinitive"),
    "infinitive_marker": ("dấu hiệu nguyên mẫu zu", "infinitive marker zu"),
    "participle": ("phân từ II", "past participle"),
    "conjunction": ("liên từ", "conjunction"),
    "punctuation": ("dấu câu", "punctuation"),
    "adjective": ("tính từ", "adjective"), "comparison": ("cụm so sánh", "comparison"),
}


def _run_satz(lv: dict, lines: list[AsmLine], include_trace: bool,
              prediction: Optional[str], lang: str, habit_groups=()) -> dict:
    by_row = {line.row: line for line in lines}
    result = {"passed": True, "grammar": None, "rows_passed": [], "error_group": None, "row": None, "tile": None,
              "message": "", "code": "\n".join(sentence_text(by_row[i].texts, lv["sentences"][i]["check"]) if i in by_row else "" for i in range(lv["rows"])),
              "actual_output": None, "expected_output": None, "unused_distractors": None, "sentences": []}
    if prediction is not None:
        result["prediction"] = {"correct": None}
    if include_trace:
        result["trace"] = {"steps": [], "truncated": False}
    for i, sentence in enumerate(lv["sentences"]):
        line = by_row.get(i, AsmLine(i, 0, [], []))
        checked = check_sentence(line.texts, sentence["check"], habit_groups=habit_groups)
        result["sentences"].append({"row": i, **tutor_evidence(line.texts, sentence["check"], checked, lang=lang)})
        if checked.ok:
            result["rows_passed"].append(i)
        elif result["passed"]:
            result.update(passed=False, grammar=feedback_card(checked.error_group, checked.issues[0]), error_group=checked.error_group, row=i,
                          tile=line.token_ids[checked.tile] if checked.tile is not None else None,
                          message=checked.message(lang, reveal=False))
            if focus := review_focus(result["grammar"], sentence["check"], checked.issues[0]):
                result["review_focus"] = focus
        if include_trace:
            for phrase in checked.phrases:
                bindings = {tr("vai trò", "role", lang): tr(*PHRASE_ROLES[phrase.role], lang)}
                if phrase.case:
                    bindings[tr("cách", "case", lang)] = {"nom": "Nominativ", "akk": "Akkusativ", "dat": "Dativ", "gen": "Genitiv"}[phrase.case]
                if phrase.gender:
                    bindings[tr("giống", "gender", lang)] = {"m": "der", "f": "die", "n": "das", "pl": "die"}[phrase.gender]
                if phrase.number:
                    bindings[tr("số", "number", lang)] = tr("số ít", "singular", lang) if phrase.number == "sg" else tr("số nhiều", "plural", lang)
                result["trace"]["steps"].append({"row": i, "code": " ".join(line.texts[phrase.start:phrase.end]),
                                                  "scope": None, "bindings": bindings, "output": ""})
    if result["passed"]:
        used = {tid for line in lines for tid in line.token_ids}
        result.update(message=checked.message(lang, reveal=False),
                      unused_distractors=sum(t["is_distractor"] and t["id"] not in used for t in lv["tokens"]))
    return result


def review_source(lv: dict, row: int) -> dict:
    if not 0 <= row < len(lv["sentences"]):
        raise RowsError("Unknown row.")
    sentence = lv["sentences"][row]
    return {"type": "rows", "solution_code": sentence["target"], "data": {"goal": sentence["check"]}}


def tutor_context(lv: dict, result: dict) -> dict:
    """Sentence evidence for Misaki."""
    sentences = result["sentences"]
    primary = sentences[result["row"] if result["row"] is not None else 0]
    return {**primary, "lang": "de", "scene_goal": i18n.pick(lv, "goal"),
            "sentences": sentences, "correct": result["passed"],
            "diagnosis": result["message"], "error_row": result["row"]}


def run_level(lv: dict, rows: list[dict], *, include_trace: bool = False,
              prediction: Optional[str] = None, lang: Optional[str] = None, habit_groups=()) -> dict:
    return _run_satz(lv, assemble(lv, rows), include_trace, prediction, i18n.resolve(lang), habit_groups)


def canonical_rows(lv: dict) -> list[dict]:
    """The canonical solution as a board payload (used by tests)."""
    out = []
    for ridx, row in enumerate(lv["solution"]):
        col, toks = 0, []
        for tid in row["tokens"]:
            toks.append({"id": tid, "col": col})
            col += lv["_tokens"][tid]["w"]
        out.append({"row": ridx, "tokens": toks})
    return out


def row_answer(lv: dict, row: int) -> dict:
    """Explicit solo reveal of one row; never reveals its unsolved neighbours."""
    if not 0 <= row < lv["rows"]:
        raise RowsError(tr("Hàng không thuộc màn này.", "Row is outside this level."))
    return {**canonical_rows(lv)[row], "sentence": lv["sentences"][row]["target"]}


def practice_rows(lv: dict) -> list[dict]:
    """Start with a sentence board which exhibits the authored mistake."""
    rows = canonical_rows(lv)
    change = lv.get("practice")
    if not change:
        raise RowsError(tr("Màn này chưa có bài luyện.", "This level has no practice exercise yet."))
    token = next(t for row in rows for t in row["tokens"] if t["id"] == change["replace"])
    token["id"] = change["with"]
    return rows
