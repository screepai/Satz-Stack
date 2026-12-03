"""Wort Rescue: German puzzle selection and checked sentence answers."""
from __future__ import annotations

import json
import os
import random
import sqlite3
from pathlib import Path
from typing import Optional

from .grammar_cards import feedback_card
from .grammar import POINTS, KEYS
from . import hints, i18n
from .i18n import tr
from .checker import gender_marks, check_sentence, sentence_text, sentence_tokens, tutor_evidence

DB_PATH = Path(os.environ.get("SYNTAX_STACK_DB", Path(__file__).resolve().parents[1] / "data" / "puzzles_de.sqlite"))

TOPICS = ("variables", "conditions", "loops", "functions")
BASE_TYPES = ("parsons", "fill_blank", "predict_output", "find_bug")
TYPES = (*BASE_TYPES, "transform", "listen", "reply")
TILE_TYPES = ("parsons", "transform", "listen", "reply")
LEVELS = ("beginner", "intermediate", "advanced")

# Selection weights per level (spec 4.2): advanced favours find_bug / predict_output.
TYPE_WEIGHTS = {
    "beginner": {"fill_blank": 3, "parsons": 3, "predict_output": 2, "find_bug": 1},
    "intermediate": {"fill_blank": 2, "parsons": 2, "predict_output": 2, "find_bug": 2},
    "advanced": {"fill_blank": 1, "parsons": 1, "predict_output": 3, "find_bug": 3},
}


class BankError(Exception):
    """Base for errors that map to HTTP statuses."""

    status = 400


class NotFound(BankError):
    status = 404


class Malformed(BankError):
    status = 422


# --------------------------------------------------------------------------- access


def _connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise NotFound(tr(f"Chưa có ngân hàng câu đố ({DB_PATH.name}). Chạy scripts/generate_bank_de.py trước.",
                          f"The puzzle bank ({DB_PATH.name}) is missing. Run scripts/generate_bank_de.py first."))
    con = sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _row_to_dict(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["hints"] = json.loads(d["hints"])
    d["data"] = json.loads(d["data"])
    if d["data"].get("lang") != "de":
        raise Malformed("The configured bank must contain German puzzles.")
    if d.get("hints_en"):
        d["hints_en"] = json.loads(d["hints_en"])
    return d


def count_puzzles() -> int:
    if not DB_PATH.exists():
        return 0
    con = _connect()
    try:
        return con.execute("SELECT COUNT(*) FROM puzzles WHERE debug_only = 0").fetchone()[0]
    finally:
        con.close()


def content_language() -> str:
    return "de"


def get_puzzle(puzzle_id: str) -> dict:
    con = _connect()
    try:
        r = con.execute("SELECT * FROM puzzles WHERE id = ?", (puzzle_id,)).fetchone()
    finally:
        con.close()
    if r is None:
        raise NotFound(tr(f"Không tìm thấy câu đố '{puzzle_id}'.", f"Puzzle '{puzzle_id}' was not found."))
    return _row_to_dict(r)


def review_focus(grammar: Optional[str], goal: dict, issue=None) -> Optional[dict]:
    """The checked grammar point, narrowed to its governing word where the rule depends on one."""
    if grammar not in KEYS:
        return None
    conjunction = (goal.get("subordinate") or {}).get("conjunction")
    if grammar == "nebensaetze" and conjunction in {"weil", "dass"}:
        grammar = "weil_dass"
    focus = {"grammar": grammar}
    if grammar in {"weil_dass", "nebensaetze"} and conjunction:
        focus["conjunction"] = conjunction
    if grammar in {"dativ", "akkusativ", "genitiv", "wechselpraepositionen"} and issue is not None:
        if prep := issue._values.get("prep"):
            focus["prep"] = prep
    if grammar == "verb_praeposition":
        preps = {pp["prep"] for pp in goal.get("pps", []) if pp.get("prep")}
        if len(preps) == 1:
            focus.update(verb=goal["verb"], prep=next(iter(preps)))
    return focus


def review_label(focus: dict) -> str:
    if verb := focus.get("verb"):
        return f"{verb} {focus['prep']}" if focus.get("prep") else verb
    if word := focus.get("conjunction"):
        return tr(f"Trật tự từ sau {word}", f"Word order after {word}")
    point = next(p for p in POINTS if p["key"] == focus["grammar"])
    title = tr(point["vi"], point["en"])
    if word := focus.get("prep"):
        return tr(f"{title} sau {word}", f"{title} after {word}")
    return title


def review_variant(original: dict, focus: dict, exclude_ids=()) -> Optional[dict]:
    """Find a new bank sentence that exercises the checked rule."""
    goal = original["data"]["goal"]
    conjunction = focus.get("conjunction")
    prep = focus.get("prep")
    prepositions = {pp["prep"]: pp.get("noun") for pp in goal.get("pps", []) if pp.get("prep")}
    con = _connect()
    try:
        rows = con.execute("SELECT * FROM puzzles WHERE grammar = ? AND debug_only = 0 "
                           "AND type IN ('fill_blank', 'parsons', 'predict_output', 'find_bug')", (focus["grammar"],)).fetchall()
        excluded = {tuple(word.casefold() for word in sentence_tokens(original["solution_code"]))}
        if exclude_ids:
            placeholders = ",".join("?" for _ in exclude_ids)
            for row in con.execute(f"SELECT solution_code FROM puzzles WHERE id IN ({placeholders})", tuple(exclude_ids)):
                excluded.add(tuple(word.casefold() for word in sentence_tokens(row["solution_code"])))
    finally:
        con.close()

    def preference(row):
        candidate = row["data"]["goal"]
        shared = [pp for pp in candidate.get("pps", []) if pp.get("prep") in prepositions]
        new_noun = any(pp.get("noun") and pp["noun"] != prepositions[pp["prep"]] for pp in shared)
        return bool(shared), row["type"] == "fill_blank", new_noun, row["type"] == original["type"]

    candidates = []
    for row in rows:
        if tuple(word.casefold() for word in sentence_tokens(row["solution_code"])) in excluded:
            continue
        candidate = _row_to_dict(row)
        target = candidate["data"]["goal"]
        if conjunction and (target.get("subordinate") or {}).get("conjunction") != conjunction:
            continue
        if prep and not any(pp.get("prep") == prep for pp in target.get("pps", [])):
            continue
        if focus.get("verb") and target.get("verb") != focus["verb"]:
            continue
        candidates.append(candidate)
    random.shuffle(candidates)
    return max(candidates, key=preference, default=None)


# --------------------------------------------------------------------------- public view


def _view_options(options: list[dict], puzzle_id: str, level: str) -> list[dict]:
    """The options a level sees, in display order.

    The bank stores the correct option within the first three so the beginner view always contains
    it. Showing that stored order as-is would mean the 4th option is never correct, so the view is
    re-ordered with a shuffle seeded by (puzzle id, level): deterministic per request, and ids are
    unchanged so answer checking does not depend on display order.
    """
    limit = 3 if level == "beginner" else 4
    view = list(options[:limit])
    random.Random(f"{puzzle_id}:{level}").shuffle(view)
    return view


def _public_options(options: list[dict], puzzle_id: str, level: str) -> list[dict]:
    return [{"id": o["id"], "text": o["text"]} for o in _view_options(options, puzzle_id, level)]


def public_puzzle(row: dict, level: str = "intermediate", lang: Optional[str] = None) -> dict:
    """The player-facing puzzle. Never contains the answer. ``lang`` (default: the request's) only picks the
    language of the prompt; the code, the options and their order are the same in both languages."""
    typ, data = row["type"], row["data"]
    out = {
        "id": row["id"], "template_id": row["template_id"], "topic": row["topic"], "type": typ,
        "tier": row["tier"], "prompt": i18n.pick(row, "prompt", lang), "code": row["code"],
        "expected_output": None,  # retained public response field
        "lines": None, "options": None,
        "lang": "de", "grammar": row.get("grammar"),
    }
    if "sentence" in row:
        out["sentence"] = row["sentence"]
    if typ in ("fill_blank", "predict_output"):
        out["options"] = _public_options(data["options"], row["id"], level)
    elif typ in TILE_TYPES:
        out["lines"] = [{"id": l["id"], "text": l["text"]} for l in data["lines"]]
    elif typ == "find_bug":
        out["lines"] = [{"id": l["id"], "text": l["text"], "indent": l["indent"]} for l in data["lines"]]
        out["options"] = [{"id": o["id"], "line_id": o["line_id"], "text": o["text"]}
                          for o in _view_options(data["options"], row["id"], level)]
    if typ == "transform":
        out["source"] = data["source"]
        out["instruction"] = i18n.pick(data, "instruction", lang)
    if typ == "reply":
        out["bubble"] = data["bubble"]
        out["bubble_translation"] = i18n.pick(data, "bubble_translation", lang)
        from . import listen_tts
        out["speech_audio"] = listen_tts.issue(data["bubble"])  # the bubble, never the answer
    if typ == "listen":
        from . import listen_tts
        out["speech_audio"] = listen_tts.issue(row["solution_code"])
        out["code"] = ""
        out["prompt"] = tr("Nghe và xếp câu.", "Listen and build the sentence.", lang)
    if data.get("goal", {}).get("exclamation") or data.get("goal", {}).get("mood") == "imperative":
        out["exclamation"] = True
    if data.get("goal", {}).get("question"):
        out["question"] = data["goal"]["question"]
    return out


# --------------------------------------------------------------------------- selection


def select_puzzle(*, kind: str, topic: Optional[str], tier: Optional[int], level: str,
                  template_id: Optional[str], exclude_ids: list[str],
                  exclude_templates: list[str], rng: Optional[random.Random] = None, grammar: Optional[str] = None,
                  met_grammar: Optional[list[str]] = None, exclude_types: tuple[str, ...] = ()) -> dict:
    """Pick one puzzle. With ``rng`` (ranked runs and races) the pick is reproducible: the candidates are
    put in a fixed order and every random choice comes from ``rng`` instead of the global generator."""
    if grammar is not None and grammar not in KEYS:
        raise Malformed("Unknown grammar point.")
    rand = rng if rng is not None else random
    if grammar and topic is None:
        topic = next(p["topic"] for p in POINTS if p["key"] == grammar)
    excl_ids = set(exclude_ids or [])
    excl_tpl = set(exclude_templates or [])
    con = _connect()
    try:
        if kind == "debug":
            if not template_id:
                raise Malformed(tr("kind 'debug' cần có template_id.", "kind 'debug' needs a template_id."))
            rows = con.execute("SELECT id, type, debug_only FROM puzzles WHERE template_id = ?",
                               (template_id,)).fetchall()
            if not rows and template_id in {f"{t}_bug" for t in TOPICS}:
                # PvP's incoming rows without a source template use the topic's default bug family.
                rows = con.execute("SELECT id, type, debug_only FROM puzzles "
                                   "WHERE topic = ? AND type = 'find_bug' AND debug_only = 0",
                                   (template_id.removesuffix("_bug"),)).fetchall()
            if not rows:
                raise NotFound(tr(f"Không tìm thấy mẫu câu đố '{template_id}'.",
                                  f"Puzzle template '{template_id}' was not found."))
            if grammar:
                allowed = {r[0] for r in con.execute("SELECT id FROM puzzles WHERE grammar = ?", (grammar,))}
                rows = [r for r in rows if r["id"] in allowed]
                if not rows and kind != "debug":
                    rows = con.execute("SELECT id, template_id, type FROM puzzles WHERE topic = ? AND grammar = ? AND debug_only = 0", (topic, grammar)).fetchall()
            rows = [r for r in rows if r["id"] not in excl_ids]
            if rng is not None:
                rows.sort(key=lambda r: r["id"])
            bug_rows = [r for r in rows if r["type"] == "find_bug"]
            pool = bug_rows or [r for r in rows if not r["debug_only"]]
            if not pool:
                raise NotFound(tr("Không còn biến thể nào của mẫu này để dùng cho câu đố Debug.",
                                  "There are no variants of this template left for a Debug puzzle."))
        else:
            if topic is None:
                topic = rand.choice(TOPICS)
            if tier is None:
                tier = 3
            rows = con.execute(
                "SELECT id, template_id, type FROM puzzles WHERE topic = ? AND tier = ? AND debug_only = 0",
                (topic, tier)).fetchall()
            if grammar:
                allowed = {r[0] for r in con.execute("SELECT id FROM puzzles WHERE grammar = ?", (grammar,))}
                rows = [r for r in rows if r["id"] in allowed]
                if not rows and kind != "debug":
                    rows = con.execute("SELECT id, template_id, type FROM puzzles WHERE topic = ? AND grammar = ? AND debug_only = 0", (topic, grammar)).fetchall()
            rows = [r for r in rows if r["id"] not in excl_ids]
            if rng is not None:
                rows.sort(key=lambda r: r["id"])
            if template_id:
                rows = [r for r in rows if r["template_id"] == template_id]
            if not rows:
                raise NotFound(tr("Không có câu đố nào khớp với bộ lọc.", "No puzzle matches the filter."))
            preferred = [r for r in rows if r["template_id"] not in excl_tpl]
            pool = preferred or rows  # exclude_templates is only a soft preference
        if kind != "debug":
            met = set(met_grammar or [])
            if excl_ids:
                marks = ",".join("?" for _ in excl_ids)
                met.update(r[0] for r in con.execute(f"SELECT grammar FROM puzzles WHERE id IN ({marks})", sorted(excl_ids)))
            if grammar:
                met.add(grammar)
            if template_id:
                met.update(r[0] for r in con.execute("SELECT DISTINCT grammar FROM puzzles WHERE template_id = ?", (template_id,)))
            allowed = {r[0] for r in con.execute("SELECT id FROM puzzles WHERE grammar IN (" +
                       (",".join("?" for _ in met) or "NULL") + ")", sorted(met))}
            pool = [r for r in pool if r["type"] not in exclude_types and
                    (r["type"] in BASE_TYPES or r["id"] in allowed)]
            if not pool:
                pool = [r for r in rows if r["type"] not in exclude_types and
                        (r["type"] in BASE_TYPES or r["id"] in allowed)]
        pool = [r for r in pool if r["type"] not in exclude_types]
        if not pool:
            raise NotFound("No puzzle matches the available types and met grammar.")
        if kind == "debug":
            chosen = rand.choice(pool)
        else:
            weights = TYPE_WEIGHTS.get(level, TYPE_WEIGHTS["intermediate"])
            # Pick a type first: bank volume must not distort the intended mix.
            types = sorted({r["type"] for r in pool})
            mix = {**{t: 0.5 * w / sum(weights.values()) for t, w in weights.items()},
                   "transform": 0.20, "listen": 0.15, "reply": 0.15}
            typ = rand.choices(types, weights=[mix[t] for t in types], k=1)[0]
            chosen = rand.choice([r for r in pool if r["type"] == typ])
        r = con.execute("SELECT * FROM puzzles WHERE id = ?", (chosen["id"],)).fetchone()
        return _row_to_dict(r)
    finally:
        con.close()


# --------------------------------------------------------------------------- answers


def _result(row: dict, correct: bool, reveal: bool, group: Optional[str], message: str,
            actual: Optional[str], note: Optional[str] = None, lang: Optional[str] = None, issue=None) -> dict:
    show = correct or reveal
    explanation = None
    if show:
        text = i18n.pick(row, "explanation", lang)
        explanation = text if correct or not note else f"{note} {text}"
    return {
        "correct": correct,
        "error_group": None if correct else group,
        "grammar": None if correct else feedback_card(group, issue),
        "message": message,
        "actual_output": actual,
        "solution_code": row["solution_code"] if show else None,
        "explanation": explanation,
    }


def _find_option(data: dict, option_id: Optional[str]) -> dict:
    if not option_id:
        raise Malformed(tr("Thiếu option_id.", "option_id is missing."))
    for o in data["options"]:
        if o["id"] == option_id:
            return o
    raise Malformed(tr(f"option_id '{option_id}' không thuộc câu đố này.",
                       f"option_id '{option_id}' does not belong to this puzzle."))


def attempt_context(row: dict, result: dict, *, option_id: Optional[str] = None,
                    order: Optional[list[dict]] = None) -> dict:
    """Tutor evidence for an already checked attempt, limited to the revealed answer."""
    sentence = german_answer_sentence(row, option_id=option_id, order=order)
    evidence = german_context(row, sentence, reveal=result["solution_code"] is not None)
    return {**evidence, "grammar": row.get("grammar"), "prompt": i18n.pick(row, "prompt"), "type": row["type"],
            "choice": sentence, "diagnosis": result["message"], "correct": result["correct"],
            "reference": result["explanation"], "solution": result["solution_code"],
            "actual_output": None, "expected_output": None}


def check_answer(row: dict, *, option_id: Optional[str] = None, order: Optional[list[dict]] = None,
                 line_id: Optional[str] = None, reveal: bool = False,
                 lang: Optional[str] = None, mistake_counts: dict[str, int] | None = None,
                 scored: bool = False, habit_groups=()) -> dict:
    """Only the server-owned German sentence checker decides correctness."""
    return _check_german(row, option_id, order, reveal and not scored, i18n.resolve(lang), mistake_counts, scored,
                         () if scored else habit_groups)


def german_edit_sentence(lines: list[dict], line_id: str, replacement: str,
                         bug_line: str, bug_span: int = 1, goal: dict | None = None) -> str:
    """Apply a word edit; authored multiword bug fragments occupy a contiguous span."""
    index = next(i for i, line in enumerate(lines) if line["id"] == line_id)
    span = bug_span if line_id == bug_line else 1
    words = [replacement if i == index else line["text"] for i, line in enumerate(lines)
             if not index < i < index + span]
    return sentence_text(words, goal)


def german_answer_sentence(row: dict, *, option_id: Optional[str] = None,
                           order: Optional[list[dict]] = None) -> str:
    """Reconstruct the learner's sentence using server-owned chunks/options only."""
    data = row["data"]
    if row["type"] in TILE_TYPES:
        texts = {line["id"]: line["text"] for line in data["lines"]}
        return sentence_text([texts[o["line_id"]] for o in order or []], data["goal"])
    opt = _find_option(data, option_id)
    if row["type"] == "fill_blank":
        return sentence_text(sentence_tokens(row["code"].replace("___", opt["text"])), data["goal"])
    if row["type"] == "predict_output":
        return sentence_text(sentence_tokens(opt["text"]), data["goal"])
    return german_edit_sentence(data["lines"], opt["line_id"], opt["text"],
                                data["bug_line"], data.get("bug_span", 1), data["goal"])


def german_context(row: dict, sentence: str, *, reveal: bool = False) -> dict:
    tokens = sentence_tokens(sentence.replace("___", ""))
    goal = row["data"]["goal"]
    if row["type"] == "listen" and not reveal:
        # No hidden nouns, forms, gloss or canonical order in provider evidence.
        return {"lang": "de", "sentence": "", "goal": {}, "phrases": [], "verb_frame": [],
                "_tutor_guard": {"goal": goal, "phrases": [row["solution_code"]], "hidden": True}}
    checked = check_sentence(tokens, goal)
    return {"lang": "de", **tutor_evidence(tokens, goal, checked, lang=i18n.cur(), reveal=reveal)}


def _check_german(row, option_id, order, reveal, lang, mistake_counts, scored, habit_groups):
    typ, data = row["type"], row["data"]
    note = None
    group = None
    if typ in TILE_TYPES:
        texts = {line["id"]: line["text"] for line in data["lines"]}
        ids = [o["line_id"] for o in order or []]
        valid = (sorted(ids) == sorted(texts) if typ == "parsons" else
                 bool(ids) and len(ids) == len(set(ids)) and set(ids) <= texts.keys())
        if not valid:
            raise Malformed(tr("'order' phải chứa mỗi mảnh đúng một lần.",
                               "'order' must contain every chunk exactly once.", lang))
        if any(o["indent"] != 0 for o in order):
            raise Malformed(tr("Câu tiếng Đức cần indent bằng 0.", "German sentences require indent 0.", lang))
        sentence = german_answer_sentence(row, order=order)
        for distractor in data.get("distractors", []):
            if sentence.casefold() == sentence_text([distractor["sentence"]]).casefold():
                note = i18n.pick_get(distractor, "note", lang)
                break
    else:
        opt = _find_option(data, option_id)
        note = i18n.pick_get(opt, "note", lang)
        if typ in ("fill_blank", "predict_output", "find_bug"):
            sentence = german_answer_sentence(row, option_id=option_id)
        if typ == "find_bug":
            group = "wrong_line" if opt["line_id"] != data["bug_line"] else "wrong_fix"
        elif typ not in ("fill_blank", "predict_output"):
            raise Malformed(tr("Loại câu đố không được hỗ trợ.", "This puzzle type is not supported.", lang))
    if typ in ("transform", "listen", "reply") and len(order) > len(data["solution"]):
        # Spare chunks are alternatives, never extra constituents. Reject before NP assignment.
        from .checker import _issue, _result as checker_result
        diag = checker_result([_issue("extra_word", got=" ".join(texts[o["line_id"]] for o in order))], [])
    else:
        diag = check_sentence(sentence_tokens(sentence), data["goal"], habit_groups=habit_groups)
    if (typ == "reply" and not diag.ok and diag.error_group != "negation"
            and not any(i._template == "negation_goal" for i in diag.issues)
            and check_sentence(sentence_tokens(sentence)).ok):
        from .checker import _issue, _result as checker_result
        diag = checker_result([_issue("wrong_meaning")], diag.phrases)
    if typ == "transform" and sentence_tokens(sentence.casefold()) == sentence_tokens(data["source"].casefold()):
        from .checker import _issue, _result as checker_result
        diag = checker_result([_issue("unchanged_transform")], [])
    message = (tr("Chính xác! Câu này đúng.", "Correct! The sentence is right.", lang)
               if diag.ok else diag.message(lang, reveal))
    if not diag.ok and group == "wrong_line":
        message = tr("Từ này không phải từ sai. ", "This is not the wrong word. ", lang) + message
    issue = diag.issues[0] if diag.issues else None
    result = _result(row, diag.ok, reveal, group or diag.error_group, message, None, note, lang, issue)
    if not diag.ok and not scored:
        grammar = result["grammar"] or (feedback_card(diag.error_group, issue) if group == "wrong_fix" else None)
        if focus := review_focus(grammar, data["goal"], issue):
            result["review_focus"] = focus
    if mistake_counts is not None:
        result["feedback"] = hints.puzzle_feedback(row, result, issue, mistake_counts, scored=scored, lang=lang)
    result["sentence"] = sentence
    if result["solution_code"] is not None:
        result["gender_marks"] = gender_marks(result["solution_code"], data["goal"])
    if typ == "listen":
        result["listened_text"] = row["solution_code"]
        result["gloss"] = i18n.pick(data, "gloss", lang)
    return result


def grammar_points():
    con = _connect()
    try:
        counts = dict(con.execute("SELECT grammar, COUNT(*) FROM puzzles WHERE debug_only = 0 GROUP BY grammar"))
        return [dict(p, count=counts.get(p["key"], 0)) for p in POINTS]
    finally:
        con.close()
