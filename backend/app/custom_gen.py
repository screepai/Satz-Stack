"""Build German puzzles from checker phrases; publish only verified answers/options."""
from __future__ import annotations

import random
import re
from collections import Counter

from . import bank, rows
from .checker import (
    ADVERB_CONNECTORS, CLOCK_PATTERN, DATE_ARTICLES, DETERMINERS, INFINITIVE_INTRODUCERS, JOINERS,
    MONTHS, NEGATIVE_WORDS, PAST, PRONOUNS, check_sentence, number_value, sentence_text,
    sentence_tokens, takes_activity_infinitive, waiting_pp_kind,
)
from .lexicon import LexiconError, load_lexicon
from .option_policy import STANDARD_LIMIT, stored_order

CONTRACTION_PAIRS = {"im": "ins", "ins": "im", "am": "ans", "ans": "am"}


class InvalidSource(ValueError):
    def __init__(self, vi: str, en: str):
        super().__init__(vi)
        self.en = en


def _unsupported():
    return InvalidSource("Chưa thể tạo câu đố từ câu này.",
                         "Can't make puzzles from this sentence yet.")


_PUNCTUATION = ",;:\"'„“”‚‘’»«()"
_CLAUSE_ERROR = (
    "Hãy nhập một câu trần thuật tiếng Đức hợp lệ (dấu phẩy dùng cho mệnh đề phụ, mệnh đề quan hệ, cụm zu hoặc mệnh đề nối).",
    "Enter a valid German statement (commas are allowed for subordinate, relative, infinitive, or joined clauses).",
)
_UNSUPPORTED_CONSTRUCTION = ("Trò chơi chưa kiểm tra được cấu trúc của câu này.",
                             "This sentence uses a construction the checker can't assess yet.")
_INTERNAL_PERIOD = re.compile(
    rf"\b(?:am|{'|'.join(sorted(DATE_ARTICLES))})[^\S\r\n]+[0-9]{{1,2}}\.(?=[^\S\r\n]+(?:{'|'.join(MONTHS)})\b)"
    rf"|\b[0-9]{{1,2}}\.[0-9]{{2}}(?=[^\S\r\n]+Uhr\b)",
    re.IGNORECASE,
)


def _mask_internal_periods(text):
    # Keep offsets so the splitter can return the original punctuation.
    return _INTERNAL_PERIOD.sub(lambda m: m[0].replace(".", " "), text)


def _name_possessor(token, lex):
    return next((noun for noun, _ in lex.noun_forms.get(token, ())
                 if noun.personal_name and token in noun.genitive), None)


def _prepare(text):
    text = text.strip()
    if len(text) > 120:
        raise InvalidSource("Câu quá dài (tối đa 120 ký tự).",
                            "The sentence is too long (maximum 120 characters).")
    if any(c in _mask_internal_periods(text).removesuffix(".") for c in ".!?\n\r"):
        raise InvalidSource(*_CLAUSE_ERROR)
    tokens = sentence_tokens(text)
    lex = load_lexicon()
    unknown = []
    # Let the checker own vocabulary validation, including fixed multiword phrases. Punctuation stuck to a
    # word ("Kaffee,") is not part of the word, so it never makes a known word look unknown.
    for token in tokens:
        word = token.strip(_PUNCTUATION)
        if not word:
            continue
        try:
            check_sentence([word])
        except LexiconError:
            if word not in unknown:
                unknown.append(word)
    if unknown:
        words = ", ".join(unknown)
        raise InvalidSource(f"Trò chơi chưa biết các từ: {words}.",
                            f"The game doesn't know these words yet: {words}.")
    commas = [i for i, token in enumerate(tokens) if token == ","]
    if (any(c in _PUNCTUATION.replace(",", "") for token in tokens
            if not re.fullmatch(CLOCK_PATTERN, token) and _name_possessor(token, lex) is None for c in token)
            or (commas and (commas[0] == 0 or commas[-1] + 1 == len(tokens)
                            or any(b == a + 1 for a, b in zip(commas, commas[1:]))))):
        raise InvalidSource(*_CLAUSE_ERROR)
    if len(tokens) < 3:
        raise InvalidSource("Hãy nhập câu có ít nhất 3 mảnh từ.",
                            "Enter a sentence with at least 3 tokens.")
    checked = check_sentence(tokens)
    if not checked.ok:
        # A stranded infinitive may be part of a verb construction the grammar has not modeled.
        if all(issue.group == "extra_word" for issue in checked.issues) and any(
                issue.tile is not None and any(
                    lemma.casefold() == tokens[issue.tile].casefold()
                    for lemma in lex.verb_forms.get(tokens[issue.tile].casefold(), ()))
                for issue in checked.issues):
            raise InvalidSource(*_UNSUPPORTED_CONSTRUCTION)
        raise InvalidSource(checked.message("vi"), checked.message("en"))
    return tokens, checked.phrases


def _attach_relative(goal, antecedent, rel_goal):
    """Attach a relative-clause goal to the matching noun spec in ``goal``."""
    candidates = []
    for key in ("subj", "obj", "obj2"):
        val = goal.get(key)
        if isinstance(val, dict):
            candidates.append(val)
        elif isinstance(val, list):
            candidates.extend(item for item in val if isinstance(item, dict))
    candidates.extend(goal.get("pps", []))
    candidates.extend(spec["gen"] for spec in list(candidates) if isinstance(spec.get("gen"), dict))
    for spec in reversed(candidates):
        if spec.get("noun") == antecedent:
            spec["relative"] = rel_goal
            return True
    return False


def _clause_split(phrases, tokens):
    """Classify the outer clause shape matching checker._check_sentence precedence."""
    if not phrases:
        return {"kind": "simple", "main": []}
    lo = min(p.start for p in phrases)
    hi = max(p.end for p in phrases)
    if (lo == 0 and len(tokens) >= 3 and tokens[0].casefold() in ("ja", "nein", "doch")
            and tokens[1] == "," and any(p.start == 0 and p.end == 2 and p.role == "adverb" for p in phrases)):
        return {"kind": "reply", "word": tokens[0].casefold(),
                "inner": [p for p in phrases if p.start >= 2]}
    join_conj = next((p for p in phrases if p.role == "conjunction" and p.lemma in JOINERS), None)
    if join_conj is not None:
        return {"kind": "joining", "word": join_conj.lemma, "index": join_conj.start,
                "left": [p for p in phrases if p.end <= join_conj.start and p.role != "punctuation"],
                "right": [p for p in phrases if p.start >= join_conj.end and p.role != "punctuation"]}
    commas = [i for i in range(lo, hi) if tokens[i] == ","]
    for c in commas:
        if c + 1 < hi and tokens[c + 1].casefold() in ADVERB_CONNECTORS:
            left = [p for p in phrases if p.end <= c and p.role != "punctuation"]
            right = [p for p in phrases if p.start > c and p.role != "punctuation"]
            if any(p.role == "verb" for p in left) and any(p.role == "verb" for p in right):
                return {"kind": "joining", "word": tokens[c + 1].casefold(), "index": c + 1,
                        "comma": c, "adverb": True, "left": left, "right": right}
    sub_conj = next((p for p in phrases if p.role == "conjunction"
                     and p.lemma not in INFINITIVE_INTRODUCERS and p.lemma not in JOINERS), None)
    if sub_conj is not None:
        if sub_conj.start == lo:
            c = next((i for i in commas if i > lo), None)
            if c is not None:
                sub = [p for p in phrases if sub_conj.end <= p.start and p.end <= c and p.role != "punctuation"]
                main = [p for p in phrases if p.start > c and p.role != "punctuation"]
                return {"kind": "subordinate", "fronted": True, "word": sub_conj.lemma,
                        "index": lo, "comma": c, "main": main, "sub": sub}
        else:
            c = sub_conj.start - 1 if sub_conj.start > lo and tokens[sub_conj.start - 1] == "," else None
            main = [p for p in phrases if p.end <= sub_conj.start and p.role != "punctuation"]
            sub = [p for p in phrases if p.start >= sub_conj.end and p.role != "punctuation"]
            return {"kind": "subordinate", "fronted": False, "word": sub_conj.lemma,
                    "index": sub_conj.start, "comma": c, "main": main, "sub": sub}
    inf_conj = next((p for p in phrases if p.role == "conjunction" and p.lemma in INFINITIVE_INTRODUCERS), None)
    if inf_conj is not None:
        if inf_conj.start == lo:
            c = next((i for i in commas if i > lo), None)
            if c is not None:
                inf = [p for p in phrases if inf_conj.end <= p.start and p.end <= c and p.role != "punctuation"]
                main = [p for p in phrases if p.start > c and p.role != "punctuation"]
                return {"kind": "infinitive", "fronted": True, "introducer": inf_conj.lemma,
                        "index": lo, "comma": c, "main": main, "inf": inf}
        else:
            c = inf_conj.start - 1 if inf_conj.start > lo and tokens[inf_conj.start - 1] == "," else None
            main = [p for p in phrases if p.end <= inf_conj.start and p.role != "punctuation"]
            inf = [p for p in phrases if p.start >= inf_conj.end and p.role != "punctuation"]
            return {"kind": "infinitive", "fronted": False, "introducer": inf_conj.lemma,
                    "index": inf_conj.start, "comma": c, "main": main, "inf": inf}
    if len(commas) == 1:
        c = commas[0]
        left = [p for p in phrases if p.end <= c and p.role != "punctuation"]
        right = [p for p in phrases if p.start > c and p.role != "punctuation"]
        if any(p.role == "verb" for p in left) and any(p.role == "infinitive" for p in right) and not any(p.role == "verb" for p in right):
            return {"kind": "infinitive", "fronted": False, "introducer": None,
                    "comma": c, "main": left, "inf": right}
        if any(p.role == "infinitive" for p in left) and any(p.role == "verb" for p in right) and not any(p.role == "verb" for p in left):
            return {"kind": "infinitive", "fronted": True, "introducer": None,
                    "comma": c, "main": right, "inf": left}
    if 1 <= len(commas) <= 2:
        rel_start = commas[0] + 1
        rel_end = commas[1] if len(commas) == 2 else hi
        rel = [p for p in phrases if rel_start <= p.start and p.end <= rel_end and p.role != "punctuation"]
        main = [p for p in phrases if p.role != "punctuation"
                and (p.end <= commas[0] or (len(commas) == 2 and p.start > commas[1]))]
        if any(p.role == "verb" for p in rel) and any(p.role == "verb" for p in main):
            rel_head = next((p for p in rel if p.start == rel_start), None)
            if rel_head is not None:
                return {"kind": "relative", "embedded": len(commas) == 2, "commas": commas,
                        "antecedent": rel_head.lemma, "main": main, "rel": rel}
    return {"kind": "simple", "main": [p for p in phrases if p.role != "punctuation"]}


def _goal_clause(phrases, tokens, *, infinitive_clause=False):
    lex = load_lexicon()
    verbs = [p.lemma for p in phrases if p.role in ("verb", "infinitive", "participle")]
    goal = {}
    for phrase in phrases:
        if phrase.role in ("punctuation", "infinitive_marker"):
            continue
        possessor = (_name_possessor(tokens[phrase.start + bool(phrase.prep)], lex)
                     if phrase.lemma in lex.nouns and phrase.end - phrase.start > 1 + bool(phrase.prep) else None)
        quantity = next((t.casefold() for t in tokens[phrase.start:phrase.end - 1]
                         if t.casefold() != "ein" and number_value(t, lex) is not None), None) if phrase.lemma in lex.nouns else None
        if phrase.role in ("subject", "object", "object2"):
            spec = ({"noun": phrase.lemma, "det": "any"} if phrase.lemma in lex.nouns
                    else phrase.lemma)
            if phrase.start > 0 and tokens[phrase.start] in ("Sie", "Ihnen") and phrase.lemma in ("sie", "Sie"):
                spec = "Sie"
            elif phrase.lemma == "sie":
                spec = {"pronoun": "sie", "number": phrase.number}
            if quantity and isinstance(spec, dict):
                spec["quantity"] = quantity
            if possessor and isinstance(spec, dict):
                spec["gen"] = {"noun": possessor.lemma, "det": "any"}
            key = {"subject": "subj", "object": "obj", "object2": "obj2"}[phrase.role]
            if key in goal:
                goal[key] = [*goal[key], spec] if isinstance(goal[key], list) else [goal[key], spec]
            else:
                goal[key] = spec
        elif phrase.role == "verb":
            goal["verb"] = phrase.lemma
            finite = tokens[phrase.start].casefold()
            goal["tense"] = "past" if finite in PAST.get(phrase.lemma, ()) else "present"
            if finite in lex.verbs[phrase.lemma].get("polite", ()):
                goal["polite"] = True
        elif phrase.role == "pp":
            spec = {"noun" if phrase.lemma in lex.nouns else "phrase": phrase.lemma,
                    "prep": phrase.prep, "det": "any"}
            if any(waiting_pp_kind(verb, phrase.prep, (phrase.lemma,)) in ("place", "target") for verb in verbs):
                spec["case"] = phrase.case
            if quantity:
                spec["quantity"] = quantity
            if possessor:
                spec["gen"] = {"noun": possessor.lemma, "det": "any"}
            goal.setdefault("pps", []).append(spec)
        elif phrase.role == "adverb":
            goal.setdefault("adverbs", []).append(phrase.lemma)
    infinitive = next((p for p in phrases if p.role == "infinitive"), None)
    if infinitive:
        if infinitive_clause or "verb" not in goal:
            goal["verb"] = infinitive.lemma
        elif takes_activity_infinitive(goal["verb"]):
            goal["activity"] = infinitive.lemma
        else:
            goal["modal"], goal["verb"] = goal["verb"], infinitive.lemma
    participle = next((p for p in phrases if p.role == "participle"), None)
    if participle:
        goal["tense"], goal["verb"] = "perfekt", participle.lemma
    if any(tokens[i].casefold() in NEGATIVE_WORDS for p in phrases for i in range(p.start, p.end)):
        goal["negated"] = True
    return goal


def _goal(phrases, tokens):
    info = _clause_split(phrases, tokens)
    kind = info["kind"]
    if kind == "reply":
        goal = _goal(info["inner"], tokens)
        if info["word"] == "doch":
            goal["reply"] = "doch"
        return goal
    if kind == "joining":
        goal = _goal(info["left"], tokens)
        goal["joining"] = dict(_goal(info["right"], tokens), conjunction=info["word"])
        return goal
    if kind == "subordinate":
        goal = _goal(info["main"], tokens)
        goal["subordinate"] = dict(_goal(info["sub"], tokens), conjunction=info["word"])
        return goal
    if kind == "infinitive":
        goal = _goal(info["main"], tokens)
        inf_goal = _goal_clause(info["inf"], tokens, infinitive_clause=True)
        if info["introducer"] is not None:
            inf_goal["introducer"] = info["introducer"]
        goal["infinitive"] = inf_goal
        return goal
    if kind == "relative":
        goal = _goal(info["main"], tokens)
        rel_goal = _goal(info["rel"], tokens)
        _attach_relative(goal, info["antecedent"], rel_goal)
        return goal
    return _goal_clause(info["main"], tokens)


def _main_finite(phrases, tokens):
    """Return the main clause's finite verb phrase (never a fronted sub or embedded relative verb)."""
    info = _clause_split(phrases, tokens)
    kind = info["kind"]
    if kind == "reply":
        return _main_finite(info["inner"], tokens)
    if kind == "joining":
        return _main_finite(info["left"], tokens)
    if kind in ("subordinate", "infinitive", "relative"):
        return _main_finite(info["main"], tokens)
    return next(p for p in phrases if p.role == "verb")


def _parsons_chunks(phrases, tokens):
    """Build non-overlapping chunks covering every token (including commas and list joiners)."""
    ordered = sorted(phrases, key=lambda p: (p.start, -(p.end - p.start), p.role != "conjunction"))
    covered = []
    pos = 0
    for phrase in ordered:
        if phrase.start < pos or phrase.end <= phrase.start:
            continue
        while pos < phrase.start:
            covered.append(tokens[pos])
            pos += 1
        covered.append(" ".join(tokens[phrase.start:phrase.end]))
        pos = phrase.end
    while pos < len(tokens):
        covered.append(tokens[pos])
        pos += 1
    return covered


def _word_index(tokens, token_index):
    """Map a checker token index to its whitespace-word index in ``sentence_text(tokens)``."""
    return sum(len(t.split()) for t in tokens[:token_index] if t != ",")


def _replacements(tokens, index, finite=None):
    word = tokens[index]
    lower = word.casefold()
    lex = load_lexicon()
    if finite is not None and index == finite.start:
        candidates = lex.verbs[finite.lemma]["present"]
        if lower in PAST.get(finite.lemma, ()):
            candidates = [*PAST[finite.lemma], *candidates]
        particle = lex.verbs[finite.lemma].get("particle")
        if particle and lower in [particle + f for f in candidates]:
            candidates = [particle + f for f in candidates]
        if finite.lemma in ("haben", "sein") and any(
                v["participle"] in tokens for v in lex.verbs.values() if v["participle"]):
            other = lex.verbs["sein" if finite.lemma == "haben" else "haben"]["present"]
            candidates = [other[p] for p, form in enumerate(candidates) if form == lower] + candidates
    elif lower in CONTRACTION_PAIRS:
        candidates = [CONTRACTION_PAIRS[lower]]
    elif (lower in DETERMINERS and index + 1 < len(tokens)
          and tokens[index + 1] in lex.noun_forms):
        after_two_way = index > 0 and tokens[index - 1].casefold() in lex.two_way_prepositions
        stems = {reading[1] for reading in DETERMINERS[lower]}
        candidates = [form for form, readings in DETERMINERS.items()
                      if any(reading[1] in stems and (not after_two_way or reading[3] in ("dat", "akk"))
                             for reading in readings)]
        if after_two_way:
            genders = {reading[2] for reading in DETERMINERS[lower]}
            candidates.sort(key=lambda form: not any(
                reading[2] in genders for reading in DETERMINERS[form]))
    else:
        return []
    return list(dict.fromkeys(form[:1].upper() + form[1:] if word[:1].isupper() else form
                              for form in candidates if form.casefold() != lower))


def _diagnose(row, *, option_id=None, order=None):
    sentence = bank.german_answer_sentence(row, option_id=option_id, order=order)
    return sentence, check_sentence(sentence_tokens(sentence), row["data"]["goal"])


def _verify_options(row, candidates, rng):
    """Reconstruct exactly as answer checking does, dropping accepted/unknown distractors."""
    options = []
    seen = set()
    correct = False
    for candidate in candidates:
        key = (candidate.get("line_id"), candidate["text"].casefold())
        if key in seen:
            continue
        seen.add(key)
        option = dict(candidate, id="candidate", actual_output=None)
        row["data"]["options"] = [option]
        try:
            sentence, diag = _diagnose(row, option_id=option["id"])
        except LexiconError:
            if option["correct"]:
                raise _unsupported() from None
            continue
        if option["correct"]:
            if not diag.ok:
                raise _unsupported()
            correct = True
        elif diag.ok:
            continue
        else:
            option.update(sentence=sentence, note=diag.message("vi", reveal=True),
                          note_en=diag.message("en", reveal=True))
        options.append(option)
        if len(options) == STANDARD_LIMIT:
            break
    if not correct or len(options) < 2:
        return False
    row["data"]["options"] = stored_order(options, rng)
    return True


def make_rows_scene(tokens, phrases, goal, topic):
    sentence = sentence_text(tokens)
    finite = _main_finite(phrases, tokens)
    lex = load_lexicon()
    pronouns = {form.casefold() for p in PRONOUNS for form in p[4]}
    preps = lex.two_way_prepositions | {"mit", "für", "zu", "von", "aus", "bei", "nach", "ohne", "im", "ins", "am", "ans"}

    def tile(word, index, distractor=False):
        lower = word.casefold()
        color = ("loops" if any(
            p.start == index and p.role in ("verb", "infinitive", "participle") for p in phrases) else
            "variables" if word in lex.noun_forms or lower in pronouns else
            "conditions" if lower in preps else "syntax")
        return dict(id=f"t{index + 1}", text=word,
                    w=1 if len(word) <= 4 else 2 if len(word) <= 7 else 3,
                    topic=color, is_distractor=distractor)

    tiles = [tile(word, i) for i, word in enumerate(tokens)]
    scene = dict(id="custom", kind="satz", order=0, title="Câu của bạn", title_en="Your sentence",
                 concept=topic, rows=1, cols=max(10, sum(t["w"] for t in tiles)), tokens=tiles,
                 goal="Ghép các mảnh thành một câu tiếng Đức đúng. Có mảnh gây nhiễu: không phải mảnh nào cũng cần dùng.",
                 goal_en="Build one correct German sentence from the tiles. Some tiles are traps: you won't need every tile.",
                 sentences=[dict(goal="Ghép thành câu đúng.", goal_en="Build the correct sentence.",
                                 target=sentence, verb=tiles[finite.start]["id"], check=goal)],
                 solution=[dict(indent=0, tokens=[t["id"] for t in tiles])],
                 hints=["Tìm động từ chia: nó đã được ghim ở vị trí thứ hai.",
                        "Kiểm tra mạo từ theo giống và cách của danh từ.", sentence],
                 hints_en=["Find the finite verb: it is pinned in second position.",
                           "Check each article against the noun's gender and case.", sentence])
    seen = {word.casefold() for word in tokens}
    indices = sorted(range(len(tokens)), key=lambda i: tokens[i].casefold() not in DETERMINERS
                     and tokens[i].casefold() not in preps)
    for i in indices:
        word = tokens[i]
        lower = word.casefold()
        candidates = _replacements(tokens, i, finite if goal.get("tense") == "perfekt" else None)
        if lower in preps:
            candidates += sorted(preps - {lower})
        elif lower in pronouns:
            candidates += list(dict.fromkeys(form for p in PRONOUNS if lower in p[4]
                                              for form in p[4] if form != lower))
        for replacement in candidates:
            if word[:1].isupper():
                replacement = replacement[:1].upper() + replacement[1:]
            if replacement.casefold() in seen:
                continue
            changed = list(tokens)
            changed[i] = replacement
            if check_sentence(changed, goal).ok:
                continue
            trap = tile(replacement, i, True)
            trap["id"] = f"t{len(tiles) + 1}"
            trap["replace_index"] = i
            tiles.append(trap)
            seen.add(replacement.casefold())
            if ("practice" not in scene and (lower in DETERMINERS or lower in preps)
                    and trap["w"] <= tiles[i]["w"]):
                scene["practice"] = {"replace": f"t{i + 1}", "with": trap["id"]}
            if len(tiles) == len(tokens) + 2:
                break
        if len(tiles) == len(tokens) + 2:
            break
    rows._prepare(scene)
    if not rows.run_level(scene, rows.canonical_rows(scene))["passed"]:
        raise ValueError("Rows solution failed")
    return scene


def _make_sentence_puzzles(text: str) -> tuple[list[dict], list[dict], str, str]:
    tokens, phrases = _prepare(text)
    sentence = sentence_text(tokens)
    goal = _goal(phrases, tokens)
    if not check_sentence(tokens, goal).ok:
        raise _unsupported()
    info = _clause_split(phrases, tokens)
    kind = info["kind"]
    finite = _main_finite(phrases, tokens)
    subfinite = (next((p for p in info["sub"] if p.role == "verb"), None) if kind == "subordinate" else
                 next((p for p in info["rel"] if p.role == "verb"), None) if kind == "relative" else None)
    articles = [i for i in range(len(tokens)) if i != finite.start and _replacements(tokens, i)]
    two_way = load_lexicon().two_way_prepositions
    prep_articles = [i for p in phrases if p.role == "pp" and p.prep in two_way
                     for i in range(p.start, p.end)
                     if i in articles and (tokens[i].casefold() in CONTRACTION_PAIRS
                                           or (i > p.start and tokens[i - 1].casefold() == p.prep))]
    blank = (subfinite.start if subfinite else finite.start if goal.get("tense") == "perfekt" else
             prep_articles[0] if prep_articles else articles[0] if articles else finite.start)
    topic = ("functions" if kind in ("subordinate", "relative", "infinitive", "joining")
             or goal.get("tense") == "perfekt" or goal.get("modal") or any(p.role == "particle" for p in phrases)
             else "conditions" if goal.get("pps") or "obj2" in goal
             else "variables" if articles else "loops")
    rng = random.Random(sentence)
    puzzles, skipped = [], []
    conjunction = info.get("word") if kind == "subordinate" else None
    if kind == "subordinate":
        if info.get("fronted"):
            rule_vi = f"Động từ chia ở cuối mệnh đề {conjunction}; sau dấu phẩy là động từ chia của mệnh đề chính."
            rule_en = f"The finite verb goes last in the {conjunction} clause; the main finite verb follows the comma."
        else:
            rule_vi = f"Động từ chia ở cuối mệnh đề {conjunction}, sau dấu phẩy."
            rule_en = f"The finite verb goes last in the {conjunction} clause, after a comma."
    elif kind == "relative":
        rule_vi = "Động từ chia ở cuối mệnh đề quan hệ; đại từ quan hệ hợp giống với danh từ và hợp cách trong mệnh đề phụ."
        rule_en = "The finite verb goes last in the relative clause; the relative pronoun matches the noun's gender and its case."
    elif kind == "infinitive":
        rule_vi = "Cụm nguyên mẫu với zu đặt động từ nguyên mẫu ở cuối, tách bằng dấu phẩy."
        rule_en = "A zu-infinitive clause puts the infinitive at the end, separated by a comma."
    elif kind == "joining":
        rule_vi = "Từ nối giữ đúng vị trí động từ chia ở cả hai mệnh đề."
        rule_en = "The connector keeps the right finite verb position in both clauses."
    else:
        rule_vi = "Động từ chia đứng thứ hai; mạo từ hợp với danh từ và cách."
        rule_en = "The finite verb is second; articles match the noun and case."
    has_clause_rule = kind in ("subordinate", "relative", "infinitive", "joining")

    def row(typ, vi, en, code=""):
        return dict(template_id="custom", topic=topic, type=typ, tier=1, debug_only=0,
                    prompt=vi, prompt_en=en, code=code, expected_output="", solution_code=sentence,
                    explanation=f"Câu đúng: {sentence} {rule_vi}",
                    explanation_en=f"Right sentence: {sentence} {rule_en}",
                    hints=["Tìm chủ ngữ và động từ chia của câu.",
                           rule_vi if has_clause_rule else "Động từ chia đứng thứ hai. Kiểm tra mạo từ và cách của danh từ.",
                           f"Một câu đúng: {sentence}"],
                    hints_en=["Find the subject and the finite verb.",
                              rule_en if has_clause_rule else "The finite verb is second. Check the articles and noun cases.",
                              f"One right sentence: {sentence}"],
                    data=dict(lang="de", goal=goal))

    def keep(puzzle, valid, vi, en):
        if valid:
            puzzles.append(puzzle)
        else:
            skipped.append(dict(type=puzzle["type"], reason=vi, reason_en=en))

    parsons = row("parsons", "Xếp các cụm từ thành câu đúng.", "Put the chunks into a correct sentence.")
    chunks = _parsons_chunks(phrases, tokens)
    if chunks[0] != "Sie" and tokens[0] not in load_lexicon().noun_forms:
        chunks[0] = chunks[0][:1].lower() + chunks[0][1:]
    permutation = list(range(len(chunks)))
    valid = False
    if len(chunks) >= 3:
        for _ in range(80):
            rng.shuffle(permutation)
            data = parsons["data"]
            data["lines"] = [dict(id=f"l{j + 1}", text=chunks[i]) for j, i in enumerate(permutation)]
            ids = {i: f"l{j + 1}" for j, i in enumerate(permutation)}
            data["solution"] = [dict(line_id=ids[i], indent=0) for i in range(len(chunks))]
            initial = [dict(line_id=line["id"], indent=0) for line in data["lines"]]
            wrong, diag = _diagnose(parsons, order=initial)
            if not diag.ok:
                if not _diagnose(parsons, order=data["solution"])[1].ok:
                    raise _unsupported()
                data["distractors"] = [dict(sentence=wrong, text=wrong,
                                            note=diag.message("vi", reveal=True),
                                            note_en=diag.message("en", reveal=True))]
                valid = True
                break
    keep(parsons, valid, "Cần ít nhất 3 cụm từ và một thứ tự sai đã kiểm tra.",
         "Needs at least 3 chunks and a verified wrong order.")

    gap_tokens = list(tokens)
    gap_tokens[blank] = "___"
    fill = row("fill_blank", "Chọn từ đúng để điền vào chỗ trống.",
               "Choose the right word for the gap.", sentence_text(gap_tokens))
    if prep_articles and goal.get("tense") != "perfekt" and not subfinite:
        fill.update(prompt="Chọn mạo từ đúng sau giới từ: Wo? → Dativ, Wohin? → Akkusativ.",
                    prompt_en="Choose the right article after the preposition: Wo? → dative, Wohin? → accusative.")
    replacements = _replacements(tokens, blank, subfinite or finite)
    candidates = [dict(text=tokens[blank], correct=True),
                  *[dict(text=word, correct=False) for word in replacements]]
    keep(fill, _verify_options(fill, candidates, rng), "Không có lựa chọn sai đã kiểm tra cho chỗ trống.",
         "No verified wrong options for the gap.")

    # One wrong article, one wrong verb, and one wrong order before additional variants.
    mutations = []
    for index in [*articles[:1], finite.start]:
        variants = []
        for replacement in _replacements(tokens, index, finite):
            changed = list(tokens)
            changed[index] = replacement
            variants.append(sentence_text(changed))
        mutations.append(variants)
    wrong_order = list(tokens)
    wrong_order.append(wrong_order.pop(finite.start))
    if wrong_order[0] != "Sie" and wrong_order[0] not in load_lexicon().noun_forms:
        wrong_order[0] = wrong_order[0][:1].lower() + wrong_order[0][1:]
    base_variants = [group[0] for group in mutations if group] + [sentence_text(wrong_order)]
    participle = next((p for p in phrases if p.role == "participle"), None)
    if participle:
        wrong_participle = list(tokens)
        wrong_participle.insert(1, wrong_participle.pop(participle.start))
        base_variants.insert(1, sentence_text(wrong_participle))
    base_variants += [variant for group in mutations for variant in group[1:]]
    variants = list(base_variants)
    if subfinite:
        clause_variants = []
        clause_phrases = info["sub"] if kind == "subordinate" else info["rel"]
        comma = info["comma"] if kind == "subordinate" else info["commas"][0]
        subject = next((p for p in clause_phrases if p.role == "subject"), None)
        if subject is not None and subject.end < subfinite.start:
            v2 = list(tokens)
            v2.insert(subject.end, v2.pop(subfinite.start))
            clause_variants.append(sentence_text(v2))
        if comma is not None:
            missing_comma = list(tokens)
            missing_comma.pop(comma)
            clause_variants.append(sentence_text(missing_comma))
        if kind == "subordinate" and info.get("fronted") and finite.start + 1 < len(tokens):
            non_inv = list(tokens)
            non_inv[finite.start], non_inv[finite.start + 1] = non_inv[finite.start + 1], non_inv[finite.start]
            clause_variants.append(sentence_text(non_inv))
        verb = load_lexicon().verbs[subfinite.lemma]
        if verb.get("particle") and tokens[subfinite.start].casefold().startswith(verb["particle"]):
            split = list(tokens)
            split[subfinite.start:subfinite.end] = [tokens[subfinite.start][len(verb["particle"]):], verb["particle"]]
            clause_variants.append(sentence_text(split))
        variants = clause_variants + base_variants
    elif kind == "infinitive":
        clause_variants = []
        zu_idx = next((p.start for p in info["inf"] if p.role == "infinitive_marker"), None)
        if zu_idx is not None:
            no_zu = list(tokens)
            no_zu.pop(zu_idx)
            clause_variants.append(sentence_text(no_zu))
        if info.get("comma") is not None:
            missing_comma = list(tokens)
            missing_comma.pop(info["comma"])
            clause_variants.append(sentence_text(missing_comma))
        variants = clause_variants + base_variants
    elif kind == "joining":
        clause_variants = []
        right_verb = next((p for p in info["right"] if p.role == "verb"), None)
        if right_verb is not None and right_verb.start < len(tokens) - 1:
            v_end = list(tokens)
            v_end.append(v_end.pop(right_verb.start))
            clause_variants.append(sentence_text(v_end))
        if "," in tokens:
            missing_comma = list(tokens)
            missing_comma.pop(tokens.index(","))
            clause_variants.append(sentence_text(missing_comma))
        swap = {"aber": "sondern", "sondern": "aber", "denn": "weil"}.get(info["word"])
        if swap:
            swapped = list(tokens)
            swapped[info["index"]] = swap
            clause_variants.append(sentence_text(swapped))
        variants = clause_variants + base_variants
    predict = row("predict_output", "Chọn câu đúng ngữ pháp.",
                  "Pick the grammatically correct sentence.")
    candidates = [dict(text=sentence, correct=True),
                  *[dict(text=variant, correct=False) for variant in variants]]
    keep(predict, _verify_options(predict, candidates, rng), "Không có câu sai đã kiểm tra.",
         "No verified wrong sentences.")

    # Pick a single-word corruption with the same vocabulary used for the gap.
    bug = row("find_bug", "Tìm và sửa từ sai trong câu.", "Find and fix the wrong word.")
    valid = False
    comma_for_bug = (info.get("comma") if kind in ("subordinate", "infinitive") else
                     info["commas"][0] if kind == "relative" and len(info["commas"]) == 1 else
                     tokens.index(",") if kind == "joining" and "," in tokens else None)
    if comma_for_bug is not None and (subfinite or kind in ("infinitive", "joining")):
        # Insert the missing comma by replacing the word right after it, using the bank edit contract.
        buggy = tokens[:comma_for_bug] + tokens[comma_for_bug + 1:]
        if not check_sentence(buggy, goal).ok:
            lines = [dict(id=f"l{i + 1}", text=word, indent=0) for i, word in enumerate(buggy)]
            bug_line = lines[comma_for_bug]["id"]
            bug["code"] = sentence_text(buggy)
            bug["data"].update(lines=lines, bug_line=bug_line, bug_span=1)
            fix = ", " + buggy[comma_for_bug]
            candidates = [dict(text=fix, line_id=bug_line, correct=True),
                          dict(text=buggy[comma_for_bug], line_id=bug_line, correct=False)]
            for i, word in enumerate(buggy):
                for replacement in _replacements(buggy, i):
                    candidates.append(dict(text=replacement, line_id=lines[i]["id"], correct=False))
            valid = _verify_options(bug, candidates, rng)
    for corruption in ([] if valid else replacements):
        buggy = list(tokens)
        buggy[blank] = corruption
        if check_sentence(buggy, goal).ok:
            continue
        bug["code"] = sentence_text(buggy)
        # Bank find_bug edits word lines, whereas checker tokens may contain a fixed phrase or commas.
        words = bug["code"].removesuffix(".").split()
        position = _word_index(tokens, blank)
        lines = [dict(id=f"l{i + 1}", text=word, indent=0) for i, word in enumerate(words)]
        bug_line = lines[position]["id"]
        bug["data"].update(lines=lines, bug_line=bug_line, bug_span=1)
        suffix = "," if blank + 1 < len(tokens) and tokens[blank + 1] == "," else ""
        fix = tokens[blank] + suffix
        candidates = [dict(text=fix, line_id=bug_line, correct=True)]
        wrong_fixes = [dict(text=word + suffix, line_id=bug_line, correct=False)
                       for word in replacements if word.casefold() != corruption.casefold()]
        decoys = []
        for index in range(len(tokens)):
            if index == blank or tokens[index] == ",":
                continue
            line_id = lines[_word_index(tokens, index)]["id"]
            decoy_suffix = "," if index + 1 < len(tokens) and tokens[index + 1] == "," else ""
            replacements_here = _replacements(tokens, index, finite)
            if any(p.start == index and p.end == index + 1 and p.role == "subject"
                   and p.lemma not in load_lexicon().nouns for p in phrases):
                replacements_here += [p[4][0] for p in PRONOUNS
                                      if p[4][0].casefold() != tokens[index].casefold()]
            decoys.extend(dict(text=word + decoy_suffix, line_id=line_id, correct=False)
                          for word in replacements_here)
        # Reserve space for a decoy on a different line, as in the authored bank.
        candidates += wrong_fixes[:2] + decoys + wrong_fixes[2:]
        valid = _verify_options(bug, candidates, rng)
        if valid:
            break
    keep(bug, valid, "Không có lỗi một từ với lựa chọn sửa sai đã kiểm tra.",
         "No single-word mistake with verified wrong fixes.")
    return puzzles, skipped, topic, sentence


def split_sentences(text):
    if len(text) > 600:
        raise InvalidSource("Văn bản quá dài (tối đa 600 ký tự).",
                            "The text is too long (maximum 600 characters).")
    parts = [text[m.start():m.end()].strip() for m in re.finditer(r"[^.!?\r\n]+[.!?]*", _mask_internal_periods(text))
             if m.group().strip()]
    if len(parts) > 5:
        raise InvalidSource("Tối đa 5 câu.", "At most 5 sentences.")
    return parts or [text.strip()]


def make_puzzles(text: str) -> tuple[list[dict], list[dict], str, str]:
    parts = split_sentences(text)
    puzzles, skipped, sentences, topics = [], [], [], []
    seen = set()
    for n, part in enumerate(parts, 1):
        key = part.removesuffix(".").casefold()
        if key in seen:
            continue
        seen.add(key)
        try:
            generated, omissions, topic, sentence = _make_sentence_puzzles(part)
        except InvalidSource as exc:
            if len(parts) > 1:
                raise InvalidSource(f"Câu {n}: {exc}", f"Sentence {n}: {exc.en}") from None
            raise
        sentences.append(sentence)
        topics.append(topic)
        index = len(sentences)
        puzzles.extend(dict(p, sentence=index) for p in generated)
        skipped.extend(dict(p, sentence=index) for p in omissions)
    counts = Counter(topics)
    topic = max(topics, key=counts.get)
    return puzzles, skipped, topic, "\n".join(sentences)


def make_set_rows(sentences, topic):
    scenes = []
    for sentence in sentences:
        tokens, phrases = _prepare(sentence)
        scenes.append(make_rows_scene(tokens, phrases, _goal(phrases, tokens), topic))
    scene = scenes[0]
    if len(scenes) == 1:
        return scene
    real_texts = {t["text"].casefold() for s in scenes for t in s["tokens"]
                  if not t["is_distractor"]}
    tokens, targets, solution = [], [], []
    seen_traps = set()
    practice = None
    for index, source in enumerate(scenes, 1):
        mapping = {}
        traps = 0
        for tile in source["tokens"]:
            if tile["is_distractor"]:
                key = tile["text"].casefold()
                if traps == 2 or len(seen_traps) == 6 or key in real_texts or key in seen_traps:
                    continue
                traps += 1
                seen_traps.add(key)
            tid = f"t{len(tokens) + 1}"
            mapping[tile["id"]] = tid
            tokens.append(dict(tile, id=tid, sentence=index))
        target = source["sentences"][0]
        targets.append(dict(target, verb=mapping[target["verb"]],
                            goal=f"Câu {index}: ghép thành câu đúng.",
                            goal_en=f"Sentence {index}: build the correct sentence."))
        solution.append(dict(indent=0, tokens=[mapping[t] for t in source["solution"][0]["tokens"]]))
        candidate = source.get("practice")
        if practice is None and candidate and candidate["with"] in mapping:
            practice = {k: mapping[v] for k, v in candidate.items()}
    scene.update(tokens=tokens, sentences=targets, solution=solution, rows=len(scenes),
                 cols=max(s["cols"] for s in scenes),
                 goal="Ghép các mảnh thành các câu tiếng Đức đúng. Có mảnh gây nhiễu: không phải mảnh nào cũng cần dùng.",
                 goal_en="Build correct German sentences from the tiles. Some tiles are traps: you won't need every tile.")
    for key in ("hints", "hints_en"):
        scene[key][2] = "\n".join(sentences)
    scene.pop("practice", None)
    if practice:
        scene["practice"] = practice
    rows._prepare(scene)
    if not rows.run_level(scene, rows.canonical_rows(scene))["passed"]:
        raise ValueError("Rows solution failed")
    return scene
