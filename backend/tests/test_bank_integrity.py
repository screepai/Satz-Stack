import json
"""Recheck every German solution and distractor from the stored bank."""
from app import bank
from app.checker import check_sentence, sentence_tokens, sentence_text

TOPICS = set(bank.TOPICS)
TYPES = set(bank.TYPES)

def test_bank_shape(all_rows):
    primary = [r for r in all_rows if not r["debug_only"]]
    assert len(primary) >= 16 * 20
    assert {r["topic"] for r in primary} == TOPICS
    assert {r["type"] for r in primary} == TYPES
    assert len({r["template_id"] for r in primary}) == 16
    assert len({r["id"] for r in all_rows}) == len(all_rows)
    for t in {r["template_id"] for r in primary}:
        assert sum(r["template_id"] == t for r in primary) >= 20
    for topic in TOPICS:
        for tier in (1, 2, 3):
            assert sum(r["topic"] == topic and r["tier"] == tier for r in primary) >= 20

def test_every_puzzle_is_consistent(all_rows):
    for r in all_rows:
        d = r["data"]
        assert d["lang"] == "de"
        assert len(r["hints"]) == 3 and all(r["hints"]), r["id"]
        assert r["prompt"] and r["explanation"]
        assert "{" not in r["prompt"] + r["explanation"] + "".join(r["hints"])
        assert r["solution_code"] and bank.public_puzzle(r)["expected_output"] is None
        if "options" in d:
            opts = d["options"]
            assert [o["id"] for o in opts] == list("abcde"[:len(opts)])
            assert sum(o["correct"] for o in opts) == 1
            assert next(i for i,o in enumerate(opts) if o["correct"]) <= 2
            assert len({o["text"].casefold() for o in opts}) == len(opts)

def test_solutions_pass_and_distractors_fail(all_rows):
    for r in all_rows:
        d = r["data"]
        assert check_sentence(sentence_tokens(r["solution_code"]), d["goal"]).ok, r["id"]
        if r["type"] == "parsons":
            assert bank.check_answer(r, order=d["solution"])["correct"]
            assert not bank.check_answer(r, order=[dict(line_id=l["id"], indent=0) for l in d["lines"]])["correct"]
            for decoy in d["distractors"]:
                assert not check_sentence(sentence_tokens(decoy["sentence"]),d["goal"]).ok
        else:
            for opt in d["options"]:
                assert bank.check_answer(r, option_id=opt["id"])["correct"] == opt["correct"], (r["id"],opt)


def test_public_views_never_leak(all_rows):
    banned = {"correct", "solution", "solution_code", "is_correct", "answer", "bug_line", "group", "name",
              "note", "distractors", "actual_output", "explanation", "hints"}

    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield k
                yield from keys(v)
        elif isinstance(o, list):
            for v in o:
                yield from keys(v)

    for r in all_rows:
        for level in ("beginner", "intermediate", "advanced"):
            pub = bank.public_puzzle(r, level)
            assert not (banned & set(keys(pub))), r["id"]
            assert set(pub) == {"id", "template_id", "topic", "type", "tier", "prompt", "code",
                                "expected_output", "lines", "options", "lang", "grammar"}
            assert pub["lang"] == "de"
            if r["type"] == "predict_output":
                assert pub["expected_output"] is None
            if r["type"] == "parsons":
                assert not pub["code"] and pub["options"] is None
                assert all(set(l) == {"id", "text"} for l in pub["lines"])
            if pub["options"] is not None:
                assert len(pub["options"]) == min(len(r["data"]["options"]), 3 if level == "beginner" else 4)
            json.dumps(pub, ensure_ascii=False)

def test_find_bug_options_reference_words_for_every_level(all_rows):
    bugs=[r for r in all_rows if r["type"] == "find_bug"]
    assert bugs
    for row in bugs:
        ids={l["id"] for l in row["data"]["lines"]}
        for level in bank.LEVELS:
            pub=bank.public_puzzle(row,level)
            assert all(set(o) == {"id","line_id","text"} and o["line_id"] in ids for o in pub["options"])
            assert any(o["id"] == next(v["id"] for v in row["data"]["options"] if v["correct"]) for o in pub["options"])


def test_learner_text_has_no_doubled_full_stop(all_rows):
    # "Đáp án: {answer}." with an answer that already ends in "." must not show "Ich gehe.." to the learner.
    import re
    double = re.compile(r"(?<!\.)\.\.(?!\.)")
    for r in all_rows:
        for key in ("prompt", "prompt_en", "explanation", "explanation_en"):
            assert not double.search(r[key] or ""), (r["id"], key, r[key])
        for key in ("hints", "hints_en"):
            for hint in r[key] or []:
                assert not double.search(hint), (r["id"], key, hint)
