#!/usr/bin/env python
"""Expand the authored German templates; publish only checker-verified puzzles.

    python scripts/generate_bank_de.py [--out data/puzzles_de.sqlite] [--seed N]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
from pathlib import Path
import random
import re
import sys
import sqlite3
from collections import Counter
from types import SimpleNamespace

import yaml

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DEFAULT_SEED = 20260516
MAX_DISTRACTORS = 4
MIN_CELL_VARIANTS = 20
MIN_TEMPLATE_VARIANTS = 20
TOPICS = ["variables", "conditions", "loops", "functions"]
TYPES = ["parsons", "fill_blank", "predict_output", "find_bug"]


class Drop(Exception):
    """A variant rejected by a verification rule."""


SCHEMA = """
CREATE TABLE puzzles (
    id TEXT PRIMARY KEY,
    template_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    type TEXT NOT NULL,
    tier INTEGER NOT NULL,
    grammar TEXT NOT NULL,
    debug_only INTEGER NOT NULL DEFAULT 0,
    prompt TEXT NOT NULL,
    code TEXT,
    expected_output TEXT NOT NULL,
    solution_code TEXT NOT NULL,
    explanation TEXT NOT NULL,
    hints TEXT NOT NULL,
    data TEXT NOT NULL,
    prompt_en TEXT NOT NULL,
    explanation_en TEXT NOT NULL,
    hints_en TEXT NOT NULL
);
CREATE INDEX idx_puzzles_select ON puzzles (topic, tier, debug_only);
CREATE INDEX idx_puzzles_template ON puzzles (template_id);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def write_db(path: Path, puzzles: list[dict], seed: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        con.executemany(
            "INSERT INTO puzzles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(p["id"], p["template_id"], p["topic"], p["type"], p["tier"], p["grammar"], p["debug_only"], p["prompt"],
              p["code"], p["expected_output"], p["solution_code"], p["explanation"],
              json.dumps(p["hints"], ensure_ascii=False), json.dumps(p["data"], ensure_ascii=False),
              p["prompt_en"], p["explanation_en"], json.dumps(p["hints_en"], ensure_ascii=False))
             for p in puzzles])
        con.execute("INSERT INTO meta VALUES ('seed', ?)", (str(seed),))
        con.commit()
    finally:
        con.close()


from app.checker import (  # noqa: E402
    CASES, DEFINITE, DETERMINERS, EIN_ENDINGS, GENDERS, PRONOUNS, REFLEXIVES,
    check_sentence, sentence_text, sentence_tokens,
)
from app.lexicon import LexiconError, load_lexicon  # noqa: E402
from app.bank import german_edit_sentence as edit_sentence  # noqa: E402

TEMPLATE_DIR = BACKEND / "content" / "templates_de"
DEFAULT_OUT = BACKEND / "data" / "puzzles_de.sqlite"
EXPR = re.compile(r"\{([^{}]+)\}")
PRON = ("ich", "du", "er", "wir", "ihr", "sie")
PRON_VI = ("tôi", "bạn", "anh ấy", "chúng tôi", "các bạn", "họ")
PRON_EN = ("I", "you", "he", "we", "you all", "they")


class Param(dict):
    """Maps keep their JSON shape while supporting the template's X.v syntax."""
    def __getattr__(self, key):
        return self[key]


def param(value):
    if isinstance(value, dict):
        return Param({k: param(v) for k, v in value.items()})
    if isinstance(value, list):
        return [param(v) for v in value]
    return value


def noun(lemma):
    return load_lexicon().nouns[lemma]


def verb(lemma):
    return SimpleNamespace(**({"particle": "", "reflexive": False, "modal": False}
                              | load_lexicon().verbs[lemma]))


def art(kind, n, case, num="sg"):
    if n.plural_only:
        num = "pl"
    gender = "pl" if num == "pl" else n.gender
    index = list(CASES).index(case)
    if kind == "def":
        return DEFINITE[gender][index]
    stem = {"indef": "ein", "neg": "kein"}.get(kind, kind)
    if kind == "indef" and num == "pl":
        return ""
    ending = EIN_ENDINGS[gender][index]
    return ("eur" if stem == "euer" and ending else stem) + ending


def contr(prep, article):
    return next((form for form, row in load_lexicon().contractions.items()
                 if row["prep"] == prep and row["article"] == article), f"{prep} {article}")


HELPERS = dict(
    len=len, str=str, min=min, max=max, noun=noun, verb=verb, art=art, contr=contr,
    nf=lambda n, case, num="sg": n.form(case, num), pres=lambda v, p: v.present[p],
    aux=lambda v, p: verb(v.aux).present[p],
    PRON=PRON, PRON_GOAL=(*PRON[:-1], {"pronoun": "sie", "number": "pl"}),
    PRON_VI=PRON_VI, PRON_EN=PRON_EN, refl=lambda p: REFLEXIVES["akk"][p],
    cap=lambda s: s[:1].upper() + s[1:],
    gname=lambda n: GENDERS["pl" if n.plural_only else n.gender][0],
    gname_en=lambda n: GENDERS["pl" if n.plural_only else n.gender][1],
)


def ev(expr, ctx):
    return eval(expr, {"__builtins__": {}, **HELPERS, **ctx})  # trusted repository templates


_DOUBLE_STOP = re.compile(r"(?<!\.)\.\.(?!\.)")


def _one_stop(value):
    """Learner-facing text: a rendered sentence that already ends in '.' followed by the template's own '.'
    becomes one full stop ("Đáp án: {answer}." with answer "Ich gehe."). Ellipses ('...') are left alone."""
    if isinstance(value, str):
        return _DOUBLE_STOP.sub(".", value)
    if isinstance(value, list):
        return [_one_stop(v) for v in value]
    return value


def render(value, ctx):
    if isinstance(value, dict):
        return {k: render(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, ctx) for v in value]
    if not isinstance(value, str):
        return value
    match = EXPR.fullmatch(value)
    if match:
        return ev(match[1], ctx)
    return EXPR.sub(lambda m: str(ev(m[1], ctx)), value)


def contexts(block, rng):
    params = block.get("params", {})
    combos = list(itertools.product(*params.values()))
    rng.shuffle(combos)
    for combo in combos:
        ctx = {k: param(v) for k, v in zip(params, combo)}
        for key in block.get("nouns", []):
            ctx[key] = noun(ctx[key])
        for key in block.get("verbs", []):
            ctx[key] = verb(ctx[key])
        for key, expr in block.get("derived", {}).items():
            ctx[key] = ev(expr, ctx)
        if all(ev(expr, ctx) for expr in block.get("where", [])):
            yield ctx


def check(sentence, goal):
    return check_sentence(sentence_tokens(sentence), goal)


def note(name, mistakes):
    return {"name": name, "note": mistakes.get(name), "note_en": mistakes.get(name + "_en")}


def options(correct, distractors, rng):
    # Keep the answer in the first three, as required by bank._view_options for beginners.
    opts = [dict(correct, correct=True), *[dict(d, correct=False) for d in distractors]]
    rng.shuffle(opts)
    index = next(i for i, opt in enumerate(opts) if opt["correct"])
    if index >= 3:
        slot = rng.randrange(3)
        opts[index], opts[slot] = opts[slot], opts[index]
    return [dict(opt, id=chr(97 + i), actual_output=None) for i, opt in enumerate(opts)]


def _quoted_meaning(prompt):
    """The quoted meaning inside a Parsons prompt ('Xếp câu: "Tôi đi."' -> 'Tôi đi.'), or None."""
    found = re.search(r'["“](.+?)["”]', prompt or "")
    if not found:
        return None
    text = found.group(1).strip()
    return text[:1].upper() + text[1:]


def decoy_replacements(word, next_word=""):
    lex = load_lexicon()
    lower = word.casefold()
    if lower in lex.adverbs or lower in lex.phrases:
        return []
    if lower in DETERMINERS and (lower not in {"ihr"} or next_word in lex.noun_forms):
        stems = {reading[1] for reading in DETERMINERS[lower]}
        candidates = [form for form, readings in DETERMINERS.items()
                      if any(reading[1] in stems for reading in readings)]
    elif any(lower == form.casefold() for row in PRONOUNS for form in row[4]):
        cases = {i for row in PRONOUNS for i, form in enumerate(row[4])
                 if lower == form.casefold()}
        candidates = [row[4][i] for row in PRONOUNS for i in sorted(cases)]
    elif lower in lex.verb_forms:
        candidates = [form for lemma in lex.verb_forms[lower]
                      for form in [*lex.verbs[lemma]["present"], lemma]]
    elif lower in lex.prepositions or lower in lex.contractions:
        candidates = [*lex.prepositions, *lex.contractions]
    elif word in lex.noun_forms:
        candidates = [n.form(case, number) for n, _ in lex.noun_forms[word]
                      for number in ("sg", "pl") for case in CASES
                      if number == "sg" or n.plural]
    else:
        return []
    return list(dict.fromkeys(form[:1].upper() + form[1:] if word[:1].isupper() else form
                              for form in candidates if form.casefold() != lower))


def bug_data(marked, fix, goal, distractors, mistake, mistakes, rng):
    match = re.search(r"\[([^\[\]]+)\]", marked)
    if not match or marked.count("[") != 1:
        raise ValueError(f"Expected one marked bug: {marked}")
    before, wrong, after = marked[:match.start()], match[1], marked[match.end():]
    buggy = before + wrong + after
    solution = before + fix + after
    diag = check(buggy, goal)
    if diag.ok:
        raise Drop(f"bug sentence passed: {buggy}")
    words = buggy.strip().removesuffix(".").split()
    index, span = len(before.split()), len(wrong.split())
    lines = [{"id": f"l{i + 1}", "text": word, "indent": 0} for i, word in enumerate(words)]
    bug_line = lines[index]["id"]
    wrong_fixes = [dict(d, line_id=bug_line) for d in distractors
                   if d["text"].casefold() != wrong.casefold()]
    seen = {fix.casefold()}
    unique_fixes = []
    for distractor in wrong_fixes:
        key = distractor["text"].casefold()
        if key not in seen:
            seen.add(key)
            unique_fixes.append(distractor)
    wrong_fixes = unique_fixes
    decoys = []
    phrase_indices = set()
    for phrase in load_lexicon().phrases:
        parts = phrase.split()
        for start in range(len(words) - len(parts) + 1):
            if [w.casefold() for w in words[start:start + len(parts)]] == parts:
                phrase_indices.update(range(start, start + len(parts)))
    for position, line in enumerate(lines):
        if index <= int(line["id"][1:]) - 1 < index + span:
            continue
        if position in phrase_indices:
            continue
        for replacement in decoy_replacements(line["text"], words[position + 1] if position + 1 < len(words) else ""):
            if replacement.casefold() in seen:
                continue
            sentence = edit_sentence(lines, line["id"], replacement, bug_line, span)
            try:
                accepted = check(sentence, goal).ok
            except LexiconError:
                continue
            if not accepted:
                seen.add(replacement.casefold())
                decoys.append(dict(note(mistake, mistakes), text=replacement, line_id=line["id"], sentence=sentence))
                break
        if len(decoys) == 2:
            break
    ds = [*wrong_fixes, *decoys][:MAX_DISTRACTORS]
    if not ds:
        raise Drop("no plausible wrong options remain for find_bug")
    return solution, buggy, dict(
        lang="de", goal=goal, lines=lines, bug_line=bug_line, bug_span=span,
        options=options(dict(text=fix, line_id=bug_line), ds, rng),
    )


def make_variant(tpl, block, ctx, mistakes, rng):
    typ = tpl["type"]
    goal = render(block["goal"], ctx)
    extra = render(block.get("goal_extra", {}), ctx)
    for key, value in extra.items():
        goal[key] = goal.get(key, []) + value if isinstance(value, list) else value
    skeleton = render(block.get("sentence", ""), ctx)
    if typ == "fill_blank":
        if skeleton.count("___") != 1:
            raise ValueError("fill_blank needs exactly one gap")
        answer = str(render(block["answer"], ctx))
        solution = skeleton.replace("___", answer)
        complete = lambda text: skeleton.replace("___", text)
        field = "frag"
    elif typ in ("parsons", "transform", "reply"):
        chunks = [s.strip() for s in render(block["chunks"], ctx).split(" | ")]
        answer = solution = sentence_text(chunks, goal)
        complete = lambda text: sentence_text([text], goal)
        field = "sentence"
    elif typ == "find_bug":
        answer = str(render(block["fix"], ctx))
        complete = lambda text: re.sub(r"\[[^\[\]]+\]", lambda _: text, skeleton)
        solution = complete(answer)
        field = "rep"
    else:
        answer = solution = skeleton
        complete = lambda text: text
        field = "sentence"
    try:
        diag = check(solution, goal)
    except LexiconError as exc:
        raise Drop(f"answer failed: {solution} — {exc}") from exc
    if not diag.ok:
        raise Drop(f"answer failed: {solution} — {diag.error_group}: {diag.message('en')}")
    if typ in ("transform", "reply"):
        # New types author spare chunks, rather than complete wrong sentences.
        authored_tiles = render(block["distractors"], ctx)
        if not 2 <= len(authored_tiles) <= 3:
            raise ValueError("tile puzzles require 2?3 distractor chunks")
        for tile in authored_tiles:
            check(tile, goal)  # validates vocabulary; fragments need not be grammatical
    ds, seen = [], {answer.casefold()}
    for authored in (block.get("distractors", []) if typ not in ("transform", "reply") else []):
        text = str(render(authored[field], ctx))
        if text.casefold() in seen:
            continue
        seen.add(text.casefold())
        sentence = complete(text)
        try:
            diag = check(sentence, goal)
        except LexiconError:
            continue  # Non-words are not learner options (template contract).
        name = str(render(authored["name"], ctx))
        if diag.ok:
            raise Drop(f"distractor passed ({name}): {sentence}")
        ds.append(dict(note(name, mistakes), text=text, sentence=sentence))
        if len(ds) == MAX_DISTRACTORS:
            break
    if not ds and typ in ("fill_blank", "predict_output"):
        raise Drop("no distractors remain after dedupe/unknown-word filtering")
    data = dict(lang="de", goal=goal)
    debug = None
    if typ in ("fill_blank", "predict_output"):
        data["options"] = options(dict(text=answer), ds, rng)
        code = skeleton if typ == "fill_blank" else ""
        if typ == "fill_blank":
            marked = skeleton.replace("___", "[" + ds[0]["text"] + "]")
            fixed, buggy, debug_data = bug_data(marked, answer, goal, ds[1:], ds[0]["name"], mistakes, rng)
            debug = dict(type="find_bug", code=buggy, solution_code=fixed, data=debug_data,
                         prompt="Tìm và sửa phần sai trong câu.", prompt_en="Find and fix the mistake in the sentence.")
    elif typ in ("parsons", "transform", "reply"):
        # Assign opaque ids after shuffling: ids must not disclose the authored order.
        perm = list(range(len(chunks)))
        for _ in range(80):
            rng.shuffle(perm)
            if not check(sentence_text([chunks[i] for i in perm]), goal).ok:
                break
        else:
            raise Drop("no wrong initial chunk shuffle")
        data["lines"] = [{"id": f"l{j + 1}", "text": chunks[i]} for j, i in enumerate(perm)]
        if typ in ("transform", "reply"):
            all_chunks = [*chunks, *authored_tiles]
            rng.shuffle(all_chunks)
            data["lines"] = [{"id": f"l{j + 1}", "text": text} for j, text in enumerate(all_chunks)]
            unused = list(data["lines"])
            solution_ids = []
            for chunk in chunks:
                line = next(l for l in unused if l["text"] == chunk)
                solution_ids.append(line["id"])
                unused.remove(line)
        ids = {i: f"l{j + 1}" for j, i in enumerate(perm)}
        data["solution"] = [{"line_id": ids[i], "indent": 0} for i in range(len(chunks))]
        if typ in ("transform", "reply"):
            data["solution"] = [{"line_id": key, "indent": 0} for key in solution_ids]
            fields = ("source", "instruction", "instruction_en") if typ == "transform" else ("bubble", "bubble_translation", "bubble_translation_en")
            data.update({key: render(block[key], ctx) for key in fields})
        data["distractors"] = ds
        code = ""
    else:
        solution, code, data = bug_data(skeleton, answer, goal, ds, str(render(block["mistake"], ctx)), mistakes, rng)
    texts = dict(ctx, answer=answer)
    common = {key: _one_stop(render(block.get(key, tpl.get(key)), texts))
              for key in ("prompt", "prompt_en", "hints", "hints_en", "explanation", "explanation_en")}
    common.update(grammar=block["grammar"], template_id=tpl["id"], topic=tpl["topic"], tier=block["tier"], expected_output="")
    primary = dict(common, type=typ, code=code, solution_code=solution, data=data)
    if debug:
        debug = dict(common, **debug)
    return primary, debug


def load_templates():
    templates = []
    for path in sorted(TEMPLATE_DIR.glob("*.yaml")):
        tpl = yaml.safe_load(path.read_text(encoding="utf-8"))
        if tpl["id"] != path.stem or tpl["lang"] != "de":
            raise ValueError(f"{path}: invalid id/lang")
        if any(len(tpl[key]) != 3 for key in ("hints", "hints_en")):
            raise ValueError(f"{path}: needs three hints in both languages")
        from app.grammar import KEYS
        for block in tpl["blocks"]:
            if block.get("grammar") not in KEYS:
                raise ValueError(f"{path}: missing or unknown grammar: {block.get('grammar')}")
        templates.append(tpl)
    return templates


def build(seed=DEFAULT_SEED):
    mistakes = yaml.safe_load((BACKEND / "content" / "mistakes_de.yaml").read_text(encoding="utf-8"))
    templates = load_templates()
    puzzles, report, problems = [], [], []
    combos = Counter((t["topic"], t["type"]) for t in templates)
    if combos != Counter({(topic, typ): 1 for topic in TOPICS for typ in [*TYPES, "transform", "reply"]}):
        problems.append("Expected exactly one template per topic/type (24 authored templates)")
    for tpl in templates:
        rng = random.Random(f"{seed}:{tpl['id']}")
        primaries, debugs, seen = [], [], set()
        for number, block in enumerate(tpl["blocks"], 1):
            drops, kept = [], 0
            for ctx in contexts(block, rng):
                if kept >= block["count"]:
                    break
                try:
                    primary, debug = make_variant(tpl, block, ctx, mistakes, rng)
                    key = (primary["code"], primary["solution_code"])
                    if key in seen:
                        raise Drop("duplicate visible variant")
                except (Drop, LexiconError) as exc:
                    label = {k: getattr(v, "lemma", v) if not isinstance(v, dict) else v
                             for k, v in ctx.items()}
                    drops.append(f"{json.dumps(label, ensure_ascii=False, default=str)}: {exc}")
                    continue
                seen.add(key)
                primaries.append(primary)
                kept += 1
                if debug:
                    debugs.append(debug)
            report.append(dict(template=tpl["id"], block=number, tier=block["tier"],
                               target=block["count"], kept=kept, drops=drops))
        for rows, prefix, debug_only in ((primaries, "", 0), (debugs, "d", 1)):
            for i, row in enumerate(rows, 1):
                row.update(id=f"{tpl['id']}__{prefix}{i:03d}", debug_only=debug_only)
                puzzles.append(row)
        if tpl["type"] in ("transform", "reply") and not primaries:
            problems.append(f"{tpl['id']}: no seed variants survived")
        if tpl["type"] in TYPES and len(primaries) < MIN_TEMPLATE_VARIANTS:
            problems.append(f"{tpl['id']}: {len(primaries)} variants < {MIN_TEMPLATE_VARIANTS}")
    # Listening reuses verified Parsons sentences without separate authoring.
    for source in list(puzzles):
        if source["type"] != "parsons" or source["debug_only"]:
            continue
        row = json.loads(json.dumps(source, ensure_ascii=False))
        row.update(id=source["id"].replace("_parsons__", "_listen__"),
                   template_id=source["template_id"].replace("_parsons", "_listen"), type="listen",
                   prompt="Nghe và xếp câu.", prompt_en="Listen and build the sentence.")
        # The gloss is only the quoted meaning, never the Parsons instruction; no quote means no gloss.
        row["data"].update(gloss=_quoted_meaning(source["prompt"]), gloss_en=_quoted_meaning(source["prompt_en"]))
        # Keep tile play consistent across all three new types.
        texts = {line["id"]: line["text"] for line in row["data"]["lines"]}
        chunks = [texts[item["line_id"]] for item in row["data"]["solution"]]
        decoys = []
        for i, chunk in enumerate(chunks):
            words = chunk.split()
            for j, word in enumerate(words):
                for replacement in decoy_replacements(word):
                    tile = " ".join([*words[:j], replacement, *words[j + 1:]])
                    if tile.casefold() in {t.casefold() for t in [*chunks, *decoys]}:
                        continue
                    try:
                        if check(sentence_text([*chunks[:i], tile, *chunks[i + 1:]], row["data"]["goal"]), row["data"]["goal"]).ok:
                            continue
                    except LexiconError:
                        continue
                    decoys.append(tile)
                    if len(decoys) == 2:
                        break
                if len(decoys) == 2:
                    break
            if len(decoys) == 2:
                break
        if len(decoys) != 2:
            problems.append(f"{row['id']}: cannot generate two listening distractors")
        for j, tile in enumerate(decoys, len(row["data"]["lines"]) + 1):
            row["data"]["lines"].append({"id": f"l{j}", "text": tile})
        random.Random(row["id"]).shuffle(row["data"]["lines"])
        puzzles.append(row)
    cells = Counter((p["topic"], p["tier"]) for p in puzzles if not p["debug_only"])
    for topic in TOPICS:
        for tier in (1, 2, 3):
            if cells[topic, tier] < MIN_CELL_VARIANTS:
                problems.append(f"{topic} tier {tier}: {cells[topic, tier]} variants < {MIN_CELL_VARIANTS}")
    return puzzles, report, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    puzzles, report, problems = build(args.seed)
    print(f"Seed {args.seed} -> {args.out}")
    for block in report:
        print(f"{block['template']} block {block['block']} tier {block['tier']}: "
              f"kept {block['kept']} (max {block['target']}), dropped {len(block['drops'])}")
        for reason in block["drops"]:
            print(f"  DROP {reason}")
    for tpl in sorted({r["template"] for r in report}):
        blocks = [r for r in report if r["template"] == tpl]
        print(f"TEMPLATE {tpl}: kept {sum(r['kept'] for r in blocks)}, "
              f"dropped {sum(len(r['drops']) for r in blocks)}")
    for topic in TOPICS:
        print(f"CELL {topic}: " + ", ".join(
            f"tier {tier}={sum(p['topic'] == topic and p['tier'] == tier and not p['debug_only'] for p in puzzles)}"
            for tier in (1, 2, 3)))
    for key, count in sorted(Counter(p["grammar"] for p in puzzles if not p["debug_only"]).items()):
        print(f"GRAMMAR {key}: {count}")
    print(f"Total: {sum(not p['debug_only'] for p in puzzles)} puzzles + "
          f"{sum(p['debug_only'] for p in puzzles)} debug-only forms")
    if problems:
        for problem in problems:
            print(f"PROBLEM: {problem}")
        print("Existing bank left untouched.")
        return 1
    tmp = args.out.with_name(f".{args.out.name}.{os.getpid()}.tmp")
    try:
        write_db(tmp, puzzles, args.seed)
        os.replace(tmp, args.out)
    finally:
        tmp.unlink(missing_ok=True)
    print("Coverage OK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
