"""Build German puzzles from checker phrases; publish only verified answers/options."""
from __future__ import annotations

import random
import re
from collections import Counter

from . import bank, rows
from .checker import (
    CLOCK_PATTERN, DATE_ARTICLES, DETERMINERS, MONTHS, PAST, PRONOUNS, check_sentence, number_value, sentence_text,
    sentence_tokens,
)
from .lexicon import LexiconError, load_lexicon

TWO_WAY_PREPOSITIONS = {"in", "an", "auf", "über", "unter", "vor", "hinter", "neben", "zwischen"}
CONTRACTION_PAIRS = {"im": "ins", "ins": "im", "am": "ans", "ans": "am"}


class InvalidSource(ValueError):
    def __init__(self, vi: str, en: str):
        super().__init__(vi)
        self.en = en


def _unsupported():
    return InvalidSource("Chưa thể tạo câu đố từ câu này.",
                         "Can't make puzzles from this sentence yet.")


_PUNCTUATION = ",;:\"'„“”‚‘’»«()"
_CUSTOM_SUBORDINATORS = {"weil", "dass", "wenn", "ob"}
_CLAUSE_ERROR = ("Hãy nhập một mệnh đề chính, có thể kèm một mệnh đề weil, dass, wenn hoặc ob sau dấu phẩy.",
                 "Enter a main clause, optionally followed by one weil, dass, wenn or ob clause after a comma.")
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
            or (commas and (len(commas) != 1 or commas[0] == 0 or commas[0] + 1 == len(tokens)
                            or tokens[commas[0] + 1].casefold() not in _CUSTOM_SUBORDINATORS))):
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


def _goal(phrases, tokens):
    conjunction = next((p for p in phrases if p.role == "conjunction"), None)
    if conjunction:
        goal = _goal([p for p in phrases if p.end <= conjunction.start], tokens)
        goal["subordinate"] = dict(_goal([p for p in phrases if p.start > conjunction.start], tokens),
                                   conjunction=conjunction.lemma)
        return goal
    lex = load_lexicon()
    waiting = any(p.lemma == "warten" and p.role in ("verb", "infinitive", "participle") for p in phrases)
    goal = {}
    for phrase in phrases:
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
            if quantity:
                spec["quantity"] = quantity
            if possessor:
                spec["gen"] = {"noun": possessor.lemma, "det": "any"}
            goal[{"subject": "subj", "object": "obj", "object2": "obj2"}[phrase.role]] = spec
        elif phrase.role == "verb":
            goal["verb"] = phrase.lemma
            finite = tokens[phrase.start].casefold()
            goal["tense"] = "past" if finite in PAST.get(phrase.lemma, ()) else "present"
            if finite in lex.verbs[phrase.lemma].get("polite", ()):
                goal["polite"] = True
        elif phrase.role == "pp":
            spec = {"noun" if phrase.lemma in lex.nouns else "phrase": phrase.lemma,
                    "prep": phrase.prep, "det": "any"}
            if waiting and phrase.prep == "auf":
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
        if goal["verb"] == "gehen":
            goal["activity"] = infinitive.lemma
        else:
            goal["modal"], goal["verb"] = goal["verb"], infinitive.lemma
    participle = next((p for p in phrases if p.role == "participle"), None)
    if participle:
        goal["tense"], goal["verb"] = "perfekt", participle.lemma
    return goal


def _replacements(tokens, index, finite=None):
    word = tokens[index]
    lower = word.casefold()
    if finite is not None and index == finite.start:
        lex = load_lexicon()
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
          and tokens[index + 1] in load_lexicon().noun_forms):
        stems = {reading[1] for reading in DETERMINERS[lower]}
        candidates = [form for form, readings in DETERMINERS.items()
                      if any(reading[1] in stems and (
                          index == 0 or tokens[index - 1].casefold() not in TWO_WAY_PREPOSITIONS
                          or reading[3] in ("dat", "akk")) for reading in readings)]
        if index > 0 and tokens[index - 1].casefold() in TWO_WAY_PREPOSITIONS:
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
        if len(options) == 4:
            break
    if not correct or len(options) < 2:
        return False
    rng.shuffle(options)
    answer = next(i for i, option in enumerate(options) if option["correct"])
    if answer >= 3:  # bank.public_puzzle shows only the first three to beginners.
        options[0], options[answer] = options[answer], options[0]
    row["data"]["options"] = [dict(option, id=chr(97 + i)) for i, option in enumerate(options)]
    return True


def make_rows_scene(tokens, phrases, goal, topic):
    sentence = sentence_text(tokens)
    finite = next(p for p in phrases if p.role == "verb")
    lex = load_lexicon()
    pronouns = {form.casefold() for p in PRONOUNS for form in p[4]}
    preps = TWO_WAY_PREPOSITIONS | {"mit", "für", "zu", "von", "aus", "bei", "nach", "ohne", "im", "ins", "am", "ans"}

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
    finite = next(p for p in phrases if p.role == "verb")
    subfinite = next((p for p in reversed(phrases) if p.role == "verb"), finite) if goal.get("subordinate") else None
    articles = [i for i in range(len(tokens)) if i != finite.start and _replacements(tokens, i)]
    prep_articles = [i for p in phrases if p.role == "pp" and p.prep in TWO_WAY_PREPOSITIONS
                     for i in range(p.start, p.end)
                     if i in articles and (tokens[i].casefold() in CONTRACTION_PAIRS
                                           or (i > p.start and tokens[i - 1].casefold() == p.prep))]
    blank = (subfinite.start if subfinite else finite.start if goal.get("tense") == "perfekt" else
             prep_articles[0] if prep_articles else articles[0] if articles else finite.start)
    topic = ("functions" if goal.get("subordinate") or goal.get("tense") == "perfekt" or goal.get("modal") or any(p.role == "particle" for p in phrases)
             else "conditions" if goal.get("pps") or "obj2" in goal
             else "variables" if articles else "loops")
    rng = random.Random(sentence)
    puzzles, skipped = [], []
    conjunction = goal.get("subordinate", {}).get("conjunction")
    rule_vi = (f"Động từ chia ở cuối mệnh đề {conjunction}, sau dấu phẩy." if subfinite else
               "Động từ chia đứng thứ hai; mạo từ hợp với danh từ và cách.")
    rule_en = (f"The finite verb goes last in the {conjunction} clause, after a comma." if subfinite else
               "The finite verb is second; articles match the noun and case.")

    def row(typ, vi, en, code=""):
        return dict(template_id="custom", topic=topic, type=typ, tier=1, debug_only=0,
                    prompt=vi, prompt_en=en, code=code, expected_output="", solution_code=sentence,
                    explanation=f"Câu đúng: {sentence} {rule_vi}",
                    explanation_en=f"Right sentence: {sentence} {rule_en}",
                    hints=["Tìm chủ ngữ và động từ chia của câu.",
                           rule_vi if subfinite else "Động từ chia đứng thứ hai. Kiểm tra mạo từ và cách của danh từ.",
                           f"Một câu đúng: {sentence}"],
                    hints_en=["Find the subject and the finite verb.",
                              rule_en if subfinite else "The finite verb is second. Check the articles and noun cases.",
                              f"One right sentence: {sentence}"],
                    data=dict(lang="de", goal=goal))

    def keep(puzzle, valid, vi, en):
        if valid:
            puzzles.append(puzzle)
        else:
            skipped.append(dict(type=puzzle["type"], reason=vi, reason_en=en))

    parsons = row("parsons", "Xếp các cụm từ thành câu đúng.", "Put the chunks into a correct sentence.")
    chunks = [" ".join(tokens[p.start:p.end]) for p in phrases]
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
    variants = [group[0] for group in mutations if group] + [sentence_text(wrong_order)]
    participle = next((p for p in phrases if p.role == "participle"), None)
    if participle:
        wrong_participle = list(tokens)
        wrong_participle.insert(1, wrong_participle.pop(participle.start))
        variants.insert(1, sentence_text(wrong_participle))
    variants += [variant for group in mutations for variant in group[1:]]
    if subfinite:
        comma = tokens.index(",")
        v2 = list(tokens)
        subject = next(p for p in phrases if p.role == "subject" and p.start > comma)
        v2.insert(subject.end, v2.pop(subfinite.start))
        missing_comma = list(tokens)
        missing_comma.pop(comma)
        variants = [sentence_text(v2), sentence_text(missing_comma)]
        verb = load_lexicon().verbs[subfinite.lemma]
        if verb.get("particle"):
            split = list(tokens)
            split[subfinite.start:subfinite.end] = [tokens[subfinite.start][len(verb["particle"]):], verb["particle"]]
            variants.append(sentence_text(split))
    predict = row("predict_output", "Chọn câu đúng ngữ pháp.",
                  "Pick the grammatically correct sentence.")
    candidates = [dict(text=sentence, correct=True),
                  *[dict(text=variant, correct=False) for variant in variants]]
    keep(predict, _verify_options(predict, candidates, rng), "Không có câu sai đã kiểm tra.",
         "No verified wrong sentences.")

    # Pick a single-word corruption with the same vocabulary used for the gap.
    bug = row("find_bug", "Tìm và sửa từ sai trong câu.", "Find and fix the wrong word.")
    valid = False
    if subfinite:
        # Insert the missing comma by replacing the conjunction tile, using the bank edit contract.
        comma = tokens.index(",")
        buggy = tokens[:comma] + tokens[comma + 1:]
        lines = [dict(id=f"l{i + 1}", text=word, indent=0) for i, word in enumerate(buggy)]
        bug_line = lines[comma]["id"]
        bug["code"] = sentence_text(buggy)
        bug["data"].update(lines=lines, bug_line=bug_line, bug_span=1)
        fix = ", " + buggy[comma]
        candidates = [dict(text=fix, line_id=bug_line, correct=True),
                      dict(text=buggy[comma], line_id=bug_line, correct=False)]
        for i, word in enumerate(buggy):
            for replacement in _replacements(buggy, i):
                candidates.append(dict(text=replacement, line_id=lines[i]["id"], correct=False))
        valid = _verify_options(bug, candidates, rng)
    for corruption in ([] if subfinite else replacements):
        buggy = list(tokens)
        buggy[blank] = corruption
        if check_sentence(buggy, goal).ok:
            continue
        bug["code"] = sentence_text(buggy)
        # Bank find_bug edits word lines, whereas checker tokens may contain a fixed phrase.
        words = bug["code"].removesuffix(".").split()
        position = len(" ".join(tokens[:blank]).split())
        lines = [dict(id=f"l{i + 1}", text=word, indent=0) for i, word in enumerate(words)]
        bug_line = lines[position]["id"]
        bug["data"].update(lines=lines, bug_line=bug_line, bug_span=1)
        fix = tokens[blank]
        candidates = [dict(text=fix, line_id=bug_line, correct=True)]
        wrong_fixes = [dict(text=word, line_id=bug_line, correct=False)
                       for word in replacements if word.casefold() != corruption.casefold()]
        decoys = []
        for index in range(len(tokens)):
            if index == blank:
                continue
            line_id = lines[len(" ".join(tokens[:index]).split())]["id"]
            replacements_here = _replacements(tokens, index, finite)
            if any(p.start == index and p.end == index + 1 and p.role == "subject"
                   and p.lemma not in load_lexicon().nouns for p in phrases):
                replacements_here += [p[4][0] for p in PRONOUNS
                                      if p[4][0].casefold() != tokens[index].casefold()]
            decoys.extend(dict(text=word, line_id=line_id, correct=False)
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
