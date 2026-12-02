"""Deterministic A1–A2 clause analysis; vocabulary errors belong to authors."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import re

from .i18n import resolve, tr
from .lexicon import Lexicon, LexiconError, Noun, load_lexicon


class SentenceTokens(list):
    """Punctuation metadata without introducing a question-mark tile."""
    question = False
    exclamation = False


def sentence_tokens(sentence: str) -> list[str]:
    """Split bank sentences, preserving authored lexicon phrases as single tiles."""
    words = sentence.strip().rstrip(".?!").replace(",", " , ").split()
    phrases = sorted(load_lexicon().phrases, key=lambda p: len(p.split()), reverse=True)
    tokens = SentenceTokens()
    tokens.question = sentence.strip().endswith("?")
    tokens.exclamation = sentence.strip().endswith("!")
    i = 0
    while i < len(words):
        for phrase in phrases:
            size = len(phrase.split())
            if " ".join(words[i:i + size]).casefold() == phrase:
                tokens.append(" ".join(words[i:i + size]))
                i += size
                break
        else:
            tokens.append(words[i])
            i += 1
    return tokens


def sentence_text(chunks: list[str], goal: dict | None = None) -> str:
    """Render tiles as a sentence: first word capitalised; nouns and the polite Sie/Ihnen keep their capital
    as typed; every other word is lower-case (Hause stays capital in zu/nach Hause)."""
    lex = load_lexicon()
    source = " ".join(chunks).strip()
    words = source.rstrip(".?!").replace(",", " , ").split()
    question = bool((goal or {}).get("question")) or source.endswith("?") or _is_w_start(words, lex)
    capitalised = {w.casefold(): w for entry in lex.phrases.values() for w in entry["form"].split()
                   if w[:1].isupper()}
    words = [word if word in ("Sie", "Ihnen") or word in lex.noun_forms
             else word.capitalize() if word.casefold() in WEEKDAYS or word.casefold() in MONTHS
             else capitalised.get(word.casefold(), word.lower()) for word in words]
    text = " ".join(words).replace(" ,", ",")
    if not text:
        return ""
    return text[:1].upper() + text[1:] + ("!" if (goal or {}).get("mood") == "imperative" or (goal or {}).get("exclamation") or source.endswith("!") else "?" if question else ".")


CASES = {
    "nom": ("Nominativ (cách 1)", "nominative"),
    "akk": ("Akkusativ (cách 4)", "accusative"),
    "dat": ("Dativ (cách 3)", "dative"),
    "gen": ("Genitiv (sở hữu cách)", "genitive"),
}
GENDERS = {
    "m": ("giống đực (der)", "masculine (der)"),
    "f": ("giống cái (die)", "feminine (die)"),
    "n": ("giống trung (das)", "neuter (das)"),
    "pl": ("số nhiều (die)", "plural (die)"),
}
PRIORITY = {group: i for i, group in enumerate((
    "empty", "missing_comma", "clause_needs_verb", "split_particle_in_sub", "sub_verb_position",
    "zu_infinitive", "missing_element", "verb_position", "word_order", "negation", "wrong_auxiliary", "participle_position",
    "participle_form", "extra_word", "wrong_preposition", "question_word", "wrong_conjunction", "comparison_word", "wrong_case",
    "pronoun_case", "relative_pronoun", "pronoun_order", "wrong_article", "adjective_ending", "genitive_ending", "comparative_form",
    "wrong_conjugation", "imperative_form", "wrong_meaning", "unchanged_transform",
), 1)}
DEFINITE = {"m": ("der", "den", "dem", "des"), "f": ("die", "die", "der", "der"),
            "n": ("das", "das", "dem", "des"), "pl": ("die", "die", "den", "der")}
EIN_ENDINGS = {"m": ("", "en", "em", "es"), "f": ("e", "e", "er", "er"),
               "n": ("", "", "em", "es"), "pl": ("e", "e", "en", "er")}
ADJECTIVE_ENDINGS = {
    "weak": {"m": ("e", "en", "en", "en"), "f": ("e", "e", "en", "en"),
             "n": ("e", "e", "en", "en"), "pl": ("en", "en", "en", "en")},
    "mixed": {"m": ("er", "en", "en", "en"), "f": ("e", "e", "en", "en"),
              "n": ("es", "es", "en", "en"), "pl": ("en", "en", "en", "en")},
    "strong": {"m": ("er", "en", "em", "en"), "f": ("e", "e", "er", "er"),
               "n": ("es", "es", "em", "en"), "pl": ("e", "e", "en", "er")},
}
DECLENSIONS = {"weak": ("yếu", "weak"), "mixed": ("hỗn hợp", "mixed"),
               "strong": ("mạnh", "strong"), "predicative": ("vị ngữ không có đuôi", "uninflected predicative")}
DETERMINERS = {}  # surface -> (kind, stem, gender/number, case) readings
for _stem, _kind in (("der", "def"), ("ein", "indef"), ("kein", "neg"),
                     *((s, "poss") for s in ("mein", "dein", "sein", "ihr", "unser", "euer"))):
    for _gender in DEFINITE:
        if _stem == "ein" and _gender == "pl":
            continue
        for _i, _case in enumerate(CASES):
            _ending = EIN_ENDINGS[_gender][_i]
            _form = DEFINITE[_gender][_i] if _kind == "def" else (
                ("eur" if _stem == "euer" and _ending else _stem) + _ending)
            DETERMINERS.setdefault(_form, []).append((_kind, _stem, _gender, _case))

NEGATIVE_DETERMINERS = {word for word, readings in DETERMINERS.items() if any(r[0] == "neg" for r in readings)}
NEGATIVE_WORDS = NEGATIVE_DETERMINERS | {"nicht", "nichts", "nie", "niemand", "niemanden", "niemandem"}

# lemma, person key, gender, number, nominative/accusative/dative
PRONOUNS = (
    ("ich", 0, None, "sg", ("ich", "mich", "mir")),
    ("du", 1, None, "sg", ("du", "dich", "dir")),
    ("er", 2, "m", "sg", ("er", "ihn", "ihm")),
    ("sie", 2, "f", "sg", ("sie", "sie", "ihr")),
    ("es", 2, "n", "sg", ("es", "es", "ihm")),
    ("wir", 3, None, "pl", ("wir", "uns", "uns")),
    ("ihr", 4, None, "pl", ("ihr", "euch", "euch")),
    ("sie", 5, None, "pl", ("sie", "sie", "ihnen")),
    ("Sie", 5, None, "pl", ("Sie", "Sie", "Ihnen")),
)
REFLEXIVES = {"akk": ("mich", "dich", "sich", "uns", "euch", "sich"),
              "dat": ("mir", "dir", "sich", "uns", "euch", "sich")}
PAST = {lemma: tuple(v.get("past", [v["impersonal_past"]] * 6 if "impersonal_past" in v else []))
        for lemma, v in load_lexicon().verbs.items() if "past" in v or "impersonal_past" in v}
JOINERS = {"und", "aber", "oder", "denn", "sondern"}
ADVERB_CONNECTORS = {"deshalb", "deswegen", "darum", "trotzdem", "dann"}
PREP_REFERENCES = {
    prefix + ("r" if prep[0] in "aeiouü" else "") + prep: prep
    for prefix, preps in (("wo", ("auf", "an", "bei", "für", "mit", "nach", "über", "um", "von", "zu")),
                          ("da", ("auf", "an", "für", "über", "von", "zu")))
    for prep in preps
}
QUESTION_WORDS = ({"wer", "wen", "wem", "was", "wo", "wohin", "woher", "wann", "warum", "wie", "wie viel"}
                  | {word for word in PREP_REFERENCES if word.startswith("wo")})
INTENSIFIERS = {"sehr", "ziemlich", "zu", "so", "ganz", "wirklich", "besonders"}
for _gender, _endings in {"m": ("er", "en", "em", "es"), "f": ("e", "e", "er", "er"),
                         "n": ("es", "es", "em", "es"), "pl": ("e", "e", "en", "er")}.items():
    for _case, _ending in zip(CASES, _endings):
        for _kind, _stem in (("question", "welch"), ("demonstrative", "dies")):
            DETERMINERS.setdefault(_stem + _ending, []).append((_kind, _stem, _gender, _case))
        if _gender == "pl":
            for _kind, _stem in (("all", "all"), ("some", "einig"), ("both", "beid")):
                DETERMINERS.setdefault(_stem + _ending, []).append((_kind, _stem, _gender, _case))
        else:
            DETERMINERS.setdefault("jed" + _ending, []).append(("each", "jed", _gender, _case))
INDEFINITE_PRONOUNS = {
    "man": ("man", "einen", "einem"),
    "jemand": ("jemand", "jemanden", "jemandem"),
    "niemand": ("niemand", "niemanden", "niemandem"),
    "etwas": ("etwas",) * 3,
    "nichts": ("nichts",) * 3,
    "alles": ("alles", "alles", "allem"),
}
PLURAL_PRONOUNS = {"alle": ("alle", "alle", "allen"), "einige": ("einige", "einige", "einigen"),
                   "viele": ("viele", "viele", "vielen"), "beide": ("beide", "beide", "beiden")}


def _is_w_start(tokens, lex, index=0):
    if index >= len(tokens):
        return False
    word = tokens[index].casefold()
    return (word in QUESTION_WORDS or word.startswith("welch")
            or (word in lex.prepositions and index + 1 < len(tokens)
                and tokens[index + 1].casefold() in ("wer", "wen", "wem", "was"))
            or word in ("um", "gegen")
            and [t.casefold() for t in tokens[index + 1:index + 4]] == ["wie", "viel", "uhr"])


MESSAGES = {
    "temperature_case": ("Trong cấu trúc này, người cảm thấy lạnh, ấm hoặc nóng dùng Dativ: '{expected}'.",
                         "In this construction, the person feeling cold, warm or hot is in the dative: '{expected}'."),
    "know_person": ("Khi nói quen một người, dùng kennen. Wissen dùng cho thông tin hoặc sự việc.",
                    "Use kennen for being acquainted with someone. Wissen is for facts or information."),
    "clock_time": ("Hãy kiểm tra ngày hoặc giờ trong cụm này.", "Check the date or time in this phrase."),
    "quantity_goal": ("Xem lại số lượng. Câu cần giữ đúng số lượng trong yêu cầu.",
                      "Check the quantity. Use the amount asked for in the task."),
    "word_order_es": ("Đại từ tân ngữ es không nhấn mạnh đứng trước trạng từ thời gian trong phần giữa câu.", "Put the unstressed object pronoun es before a time adverb in the middle field."),
    "word_order_bracket_adverb": ("Auch/schon đứng sau động từ chia và trước phần động từ đóng câu.", "Put auch/schon after the finite verb and before the closing verb part."),
    "plural_form": ("Sau từ chỉ số lượng này cần danh từ số nhiều: '{expected}', không phải '{got}'.", "This quantity requires a plural noun: '{expected}', not '{got}'."),
    "weak_noun": ("Danh từ yếu ngoài Nominativ số ít cần -n/-en: '{expected}', không phải '{got}'.", "A weak noun outside the nominative singular needs -n/-en: '{expected}', not '{got}'."),
    "dat_plural_n": ("Danh từ Dativ số nhiều thường thêm -n: '{expected}', không phải '{got}'.", "A dative plural noun usually adds -n: '{expected}', not '{got}'."),
    "object_required": ("Động từ '{verb}' cần tân ngữ; hãy nói rõ ai hoặc cái gì.", "The verb '{verb}' needs an object; say who or what."),
    "address": ("Câu này nói với {person}; hãy dùng cách xưng hô đó (du thân mật, Sie lịch sự).", "This is addressed to {person}; use that form (du is informal, Sie is polite)."),
    "sie_singular": ("Trong yêu cầu này, ‘sie’ là ‘cô ấy’. Hãy kiểm tra dạng động từ số ít.",
                     "Here ‘sie’ means ‘she’. Check the singular verb form."),
    "sie_plural": ("Trong yêu cầu này, ‘sie’ là ‘họ’. Hãy kiểm tra dạng động từ số nhiều.",
                   "Here ‘sie’ means ‘they’. Check the plural verb form."),
    "word_order_adverb": ("Auch/schon đứng trước tân ngữ có ein hoặc không có mạo từ; schon đứng trước nơi chốn.", "Put auch/schon before an indefinite or bare object, and schon before a place phrase."),
    "negation": ("Dùng kein với danh từ có ein hoặc không có mạo từ; dùng nicht cho phần còn lại.", "Use kein for a noun with an indefinite or zero article; use nicht for the rest."),
    "negation_position": ("Nicht thường đứng cuối câu, trước tính từ vị ngữ, cụm giới từ hoặc phần động từ ở cuối.", "Nicht usually goes at the end, before a predicate adjective, prepositional phrase or closing verb part."),
    "negation_vietnamese": ("Tiếng Việt đặt 'không' trước động từ; tiếng Đức không đặt nicht trước động từ chia.", "Vietnamese puts 'không' before the verb; German does not put nicht before the finite verb."),
    "negation_double": ("Không dùng nicht và kein cùng phủ định một mệnh đề.", "Do not combine nicht and kein to negate one clause."),
    "negation_goal": ("Ý cần nói có phủ định; hãy dùng nicht hoặc kein.", "The goal is negative; use negation with nicht or kein."),
    "negation_reply": ("Để bác lại câu hỏi phủ định, dùng Doch, … thay vì Ja, …", "Use Doch, … rather than Ja, … to contradict a negative question."),
    "word_order_time": ("Trong phần giữa câu, thời gian đứng trước nơi chốn (thời gian → lý do → cách thức → nơi chốn).", "In the middle field, time comes before place (time → reason → manner → place)."),
    "word_order_gern": ("Gern đứng ngay sau động từ chia và chủ ngữ đại từ, trước tân ngữ.", "Gern goes just after the finite verb and pronoun subject, before the object."),
    "word_order_nouns": ("Khi cả hai tân ngữ là danh từ, Dativ đứng trước Akkusativ.", "When both objects are nouns, dative comes before accusative."),
    "missing_sein": ("Tiếng Việt nói 'Tôi là sinh viên' hoặc lược 'là'; tiếng Đức cần động từ sein đã chia, và danh từ thường cần mạo từ.", "German needs a finite sein even where Vietnamese omits 'là'; a noun usually also needs an article."),
    "quantity": ("Viel/wenig dùng với danh từ không đếm được số ít; viele/wenige dùng với danh từ đếm được số nhiều.", "Use viel/wenig with singular mass nouns and inflect viele/wenige with plural count nouns."),
    "imperative_form": ("Với mệnh lệnh cho {person}, dùng '{expected}'; không thêm chủ ngữ du/ihr.", "For an imperative addressed to {person}, use '{expected}'; do not add du/ihr as a subject."),
    "imperative_position": ("Trong câu mệnh lệnh, động từ đứng đầu; phần tách đứng cuối.", "In an imperative, the verb goes first and the separable particle goes last."),
    "past_tense": ("Câu này cần dạng quá khứ.", "Use a past-tense form for this goal."),
    "polite_form": ("Hãy dùng dạng lịch sự để nói ý này.", "Use a polite form for this goal."),
    "polite_scope": ("Dùng hätte gern, würde gern với nguyên mẫu, könnte trong câu hỏi hoặc wäre trong cụm cố định.", "Use hätte gern, würde gern with an infinitive, könnte in a question, or wäre in a fixed phrase."),
    "es_gab": ("Trong mẫu quá khứ này, dùng es gab với Akkusativ.", "This past pattern uses es gab with an accusative object."),
    "unchanged_transform": ("Bạn chưa thay đổi câu.", "You haven't changed it yet."),
    "question_word": ("Động từ '{verb}' hỏi về {role_vi}: dùng '{expected}', không phải '{got}'.",
                      "The verb '{verb}' asks about {role_en}: use '{expected}', not '{got}'."),
    "question_position": ("Câu hỏi có/không bắt đầu bằng động từ; câu hỏi W đặt động từ ngay sau cụm từ hỏi.",
                          "A yes/no question starts with the verb; a W-question puts the verb immediately after the question phrase."),
    "joining_position": ("Từ nối '{join}' đứng ngoài mệnh đề: động từ chia vẫn ở vị trí thứ hai.",
                         "The joining word '{join}' stands outside the clause: the finite verb stays second."),
    "joining_comma": ("Cần dấu phẩy trước aber, denn, sondern và sau Ja/Nein; danh sách có dấu phẩy giữa các mục đầu.",
                      "Use a comma before aber, denn, sondern and after Ja/Nein; separate the first list items with a comma."),
    "joining_conjunction": ("Xem từ nối '{got}': ở đây dùng '{expected}'. Sondern cần nicht/kein ở phần trước.",
                            "Check the joining word '{got}': here use '{expected}'. Sondern requires nicht/kein in the preceding part."),
    "zu_infinitive": ("Xem có cần zu không và vị trí của zu: ngay trước động từ nguyên mẫu hoặc sau tiền tố tách. Dùng '{expected}'.",
                      "Check whether zu is needed and where it belongs: before the infinitive or after a separable prefix. Use '{expected}'."),
    "wrong_conjunction_purpose": ("Cùng chủ ngữ dùng um … zu; khác chủ ngữ dùng damit. Ở đây cần '{expected}'.",
                                  "Use um … zu for the same subject and damit for different subjects. Here use '{expected}'."),
    "adjective_ending": ("Với {det_label}, '{noun}' ({gender_vi}, {case_vi}) dùng dạng tính từ {declension_vi}: '{expected}'.",
                         "With {det_label}, '{noun}' ({gender_en}, {case_en}) takes the {declension_en} adjective form: '{expected}'."),
    "genitive_ending": ("Ở sở hữu cách, '{noun}' dùng dạng '{expected}', không phải '{got}'.",
                        "In the genitive, '{noun}' takes the form '{expected}', not '{got}'."),
    "comparative_form": ("Xem dạng so sánh của '{got}': dùng '{expected}'.",
                         "Check the comparison form of '{got}': use '{expected}'."),
    "comparison_word": ("Với '{got}', cấu trúc so sánh này dùng '{expected}'.",
                        "With '{got}', this comparison uses '{expected}'."),
    "pronoun_order": ("Hai đại từ: Akkusativ trước Dativ; đại từ trước danh từ; hai danh từ: Dativ trước Akkusativ.", "Two pronouns: accusative before dative; pronoun before noun; two nouns: dative before accusative."),
    "sub_verb_position": ("Trong mệnh đề phụ, động từ chia '{got}' phải đứng cuối.",
                          "In a subordinate clause, the finite verb '{got}' must go last."),
    "missing_comma": ("Cần dấu phẩy ngăn mệnh đề phụ với mệnh đề chính.",
                      "Separate the subordinate and main clauses with a comma."),
    "clause_needs_verb": ("Mệnh đề {conjunction} cần động từ phù hợp. Với '{verb}', hãy xem lại ý của câu. Dùng dass sau wissen, sagen, glauben, denken, hoffen, meinen, finden. Dùng ob với câu hỏi có/không sau fragen hoặc wissen.",
                          "A {conjunction} clause needs a verb that takes it. Check the meaning with '{verb}'. Use dass after wissen, sagen, glauben, denken, hoffen, meinen or finden. Use ob for yes/no questions after fragen or wissen."),
    "wrong_conjunction": ("Ở đây dùng liên từ '{expected}', không phải '{got}': als cho một lần trong quá khứ, wenn cho việc lặp lại hoặc ở hiện tại/tương lai.",
                          "Use '{expected}', not '{got}': als for one event in the past, wenn for repeated events or the present/future."),
    "wrong_conjunction_question": ("Ở đây dùng liên từ '{expected}'. Dùng ob cho câu hỏi có/không gián tiếp và dass cho nội dung của lời khẳng định.",
                                   "Use '{expected}' here. Use ob for an indirect yes/no question and dass to report a statement."),
    "relative_pronoun": ("Đại từ quan hệ theo giống/số của danh từ và cách trong mệnh đề phụ: dùng '{expected}', không phải '{got}'.",
                         "The relative pronoun takes the noun's gender/number and its case inside the relative clause: use '{expected}', not '{got}'."),
    "split_particle_in_sub": ("Trong mệnh đề phụ, viết liền động từ tách: '{expected}'.",
                             "In a subordinate clause, join the separable verb: '{expected}'."),
    "wrong_auxiliary": ("Perfekt của '{verb}' dùng trợ động từ '{expected}', không phải '{got}'.",
                        "The Perfekt of '{verb}' uses the auxiliary '{expected}', not '{got}'."),
    "participle_position": ("Partizip II '{got}' phải đứng ở cuối câu Perfekt.",
                            "The past participle '{got}' must go at the end of the Perfekt sentence."),
    "participle_form": ("Trong Perfekt, dùng Partizip II '{expected}', không phải '{got}'.",
                        "In the Perfekt, use the past participle '{expected}', not '{got}'."),
    "empty": ("Hàng này còn trống. Hãy kéo các mảnh từ lên.", "This row is empty. Drag word tiles onto it."),
    "preposition": ("'{verb}' cần giới từ '{prep}': {verb} {prep} + {case_vi}.",
                    "'{verb}' needs the preposition '{prep}': {verb} {prep} + {case_en}."),
    "subject": ("Tiếng Việt có thể lược chủ ngữ; câu trần thuật tiếng Đức cần chủ ngữ (ai làm việc này?).", "Vietnamese may omit the subject; a German statement needs a subject (who is doing this?)."),
    "article": ("Tiếng Việt thường không cần mạo từ; trong tiếng Đức, '{noun}' thường cần mạo từ, ví dụ '{expected}'.",
                "Vietnamese often omits articles; in German, '{noun}' needs an article in front of it, such as '{expected}'."),
    "reflexive": ("'sich {verb}' cần đại từ phản thân, ví dụ '{expected}'.",
                  "'sich {verb}' needs a reflexive pronoun, such as '{expected}'."),
    "particle": ("'{verb}' là động từ tách: '{particle}' phải đứng cuối câu.",
                 "'{verb}' is a separable verb: '{particle}' goes at the end of the sentence."),
    "goal": ("Câu chưa nói đủ ý: còn thiếu '{expected}'.",
             "The sentence doesn't say everything yet: '{expected}' is missing."),
    "v2": ("Động từ chia '{got}' phải đứng ở vị trí thứ hai trong câu.",
           "The conjugated verb '{got}' must be in second position."),
    "end": ("'{got}' phải đứng ở cuối câu.", "'{got}' must go at the end of the sentence."),
    "extra_word": ("'{got}' không có chỗ trong câu này. Hãy bỏ mảnh này ra.",
                   "'{got}' has no place in this sentence. Take this tile out."),
    "wrong_preposition": ("'{verb}' đi với '{expected}', không phải '{got}'.",
                          "'{verb}' goes with '{expected}', not '{got}'."),
    "fixed_case": ("'{verb} {prep}' + {case_vi}: dùng '{expected}', không phải '{got}'.",
                   "'{verb} {prep}' takes the {case_en}: use '{expected}', not '{got}'."),
    "pp_case": ("Sau '{prep}' dùng {case_vi}: '{expected}', không phải '{got}'.",
                "After '{prep}' use the {case_en}: '{expected}', not '{got}'."),
    "pp_genitive_case": ("Sau '{prep}' dùng {case_vi}: '{expected}', không phải '{got}'. Dativ thường gặp trong văn nói; bài này dùng sở hữu cách.",
                         "After '{prep}' use the {case_en}: '{expected}', not '{got}'. The dative is common in speech; this exercise uses the genitive."),
    "object_case": ("'{verb}' cần {case_vi}: '{expected}', không phải '{got}'.",
                    "'{verb}' takes the {case_en}: '{expected}', not '{got}'."),
    "subject_case": ("Chủ ngữ ở {case_vi}: '{expected}', không phải '{got}'.",
                     "The subject is in the {case_en}: '{expected}', not '{got}'."),
    "subject_article": ("'{noun}' là {gender_vi} và làm chủ ngữ ở {case_vi}. Hãy dùng '{expected}'.",
                        "'{noun}' is {gender_en} and is the subject. Use its {case_en} article '{expected}'."),
    "genitive_case": ("Cụm bổ nghĩa sở hữu dùng {case_vi}: '{expected}', không phải '{got}'.",
                      "A genitive attribute takes the {case_en}: '{expected}', not '{got}'."),
    "wrong_article": ("'{noun}' là {gender_vi}, nên dùng '{expected}', không phải '{got}'.",
                      "'{noun}' is {gender_en}, so use '{expected}', not '{got}'."),
    "wrong_conjugation": ("Với '{subj}', động từ chia là '{expected}', không phải '{got}'.",
                          "With '{subj}', the verb form is '{expected}', not '{got}'."),
    "infinitive": ("Sau động từ khuyết thiếu, động từ chính ở dạng nguyên mẫu: '{expected}'.",
                   "After a modal verb, the main verb stays in the infinitive: '{expected}'."),
    "wrong_meaning": ("Câu đúng ngữ pháp nhưng chưa đúng ý cần nói.",
                      "The sentence is grammatical, but it doesn't say what the goal asks."),
}


RULE_MESSAGES = {
    "temperature_case": ("Trong cấu trúc này, hãy dùng Dativ cho người cảm thấy lạnh, ấm hoặc nóng.",
                         "In this construction, use the dative for the person feeling cold, warm or hot."),
    "plural_form": ("Từ chỉ số lượng này cần danh từ số nhiều; kiểm tra '{got}'.", "This quantity needs a plural noun; check '{got}'."),
    "weak_noun": ("Danh từ yếu ngoài Nominativ số ít cần -n/-en; kiểm tra '{got}'.", "A weak noun outside the nominative singular needs -n/-en; check '{got}'."),
    "dat_plural_n": ("Danh từ Dativ số nhiều thường thêm -n; kiểm tra '{got}'.", "A dative plural noun usually adds -n; check '{got}'."),
    **{key: MESSAGES[key] for key in ("negation", "negation_position", "negation_vietnamese", "negation_double", "negation_goal", "negation_reply", "word_order_time", "word_order_gern", "word_order_nouns", "missing_sein", "quantity")},
    "imperative_form": ("Kiểm tra dạng mệnh lệnh '{got}' cho {person}; không thêm chủ ngữ du/ihr.", "Check the imperative form '{got}' for {person}; do not add du/ihr as a subject."),
    "question_word": ("Xem từ hỏi '{got}': nơi chốn, hướng đi hay nguồn gốc?",
                      "Check '{got}': a place, a destination or an origin?"),
    "joining_conjunction": ("Xem từ nối '{got}': nguyên nhân, tương phản hay sửa lại ý đã phủ định?",
                            "Check '{got}': a reason, a contrast or a correction after negation?"),
    "zu_infinitive": ("Xem có cần zu không: động từ khuyết thiếu không dùng zu; nếu cần, zu đứng trước động từ nguyên mẫu hoặc sau tiền tố tách.",
                      "Check whether zu is needed: modals take no zu; otherwise put it before the infinitive or after a separable prefix."),
    "wrong_conjunction_purpose": ("Xem chủ ngữ của hai mệnh đề: cùng hay khác người thực hiện?",
                                  "Check the subjects of both clauses: is the person doing the action the same or different?"),
    "adjective_ending": ("Với {det_label}, '{noun}' ({gender_vi}, {case_vi}): xem lại dạng tính từ {declension_vi} ở mảnh '{got}'.",
                         "With {det_label}, '{noun}' ({gender_en}, {case_en}): check the {declension_en} adjective rule at tile '{got}'."),
    "genitive_ending": ("Ở sở hữu cách, danh từ giống đực/trung thường thêm -s/-es; danh từ yếu dùng dạng biến cách. Hãy xem lại '{got}'.",
                        "In the genitive, masculine/neuter nouns usually add -s/-es; weak nouns use their oblique form. Check '{got}' again."),
    "comparative_form": ("Xem quy tắc dạng so sánh và mảnh '{got}'; so sánh nhất cần mạo từ xác định hoặc cấu trúc với am.",
                         "Check the comparison form rule and tile '{got}'; a superlative needs a definite determiner or the am construction."),
    "comparison_word": ("Xem quy tắc từ nối so sánh bằng và so sánh hơn ở mảnh '{got}'.",
                        "Check the connector rule for equal and unequal comparisons at tile '{got}'."),
    "clause_needs_verb": ("Động từ chính '{verb}' không đi với mệnh đề {conjunction}. Hãy xem lại động từ chính.",
                          "The main verb '{verb}' can't take a {conjunction} clause. Check the main verb."),
    "wrong_conjunction": ("Xem liên từ '{got}': một lần trong quá khứ, hay lặp lại/hiện tại/tương lai?",
                          "Check the conjunction '{got}': one past event, or repeated/present/future?"),
    "wrong_conjunction_question": ("Xem liên từ '{got}': câu hỏi gián tiếp hay lời khẳng định?",
                                   "Check the conjunction '{got}': an indirect question or a statement?"),
    "relative_pronoun": ("Xem giống/số của danh từ và vai trò của đại từ quan hệ trong mệnh đề phụ ở '{got}'.",
                         "Check the noun's gender/number and the relative pronoun's role inside its clause at '{got}'."),
    "split_particle_in_sub": ("Trong mệnh đề phụ, hãy viết liền động từ tách ở cuối mệnh đề.",
                             "In a subordinate clause, keep the separable verb joined at the end."),
    "wrong_auxiliary": ("Xem lại trợ động từ của '{verb}': Perfekt dùng haben hay sein?",
                        "Check the auxiliary of '{verb}': does its Perfekt use haben or sein?"),
    "participle_form": ("Trong Perfekt, động từ chính phải ở dạng Partizip II: hãy xem lại '{got}'.",
                        "In the Perfekt, the main verb must be a past participle: check '{got}' again."),
    "preposition": ("'{verb}' cần một giới từ đi kèm. Giới từ nào?",
                    "'{verb}' needs a preposition. Which one?"),
    "article": ("Tiếng Việt thường không cần mạo từ; tiếng Đức cần mạo từ trước '{noun}'.", "Vietnamese often omits articles; '{noun}' needs an article in front of it in German."),
    "reflexive": ("'sich {verb}' cần một đại từ phản thân.", "'sich {verb}' needs a reflexive pronoun."),
    "particle": ("'{verb}' là động từ tách: còn thiếu một phần ở cuối câu.",
                 "'{verb}' is a separable verb: a part is missing at the end of the sentence."),
    "goal": ("Câu chưa nói đủ ý của hàng này.", "The sentence doesn't say everything this row asks for yet."),
    "wrong_preposition": ("'{verb}' không đi với '{got}'.", "'{verb}' doesn't go with '{got}'."),
    "fixed_case": ("'{verb} {prep}' đi với {case_vi}: hãy xem lại '{got}'.",
                   "'{verb} {prep}' takes the {case_en}: check '{got}' again."),
    "pp_case": ("Sau '{prep}' ở đây cần {case_vi}: hãy xem lại '{got}'.",
                "After '{prep}' here you need the {case_en}: check '{got}' again."),
    "pp_genitive_case": ("Sau '{prep}' ở đây cần {case_vi}: hãy xem lại '{got}'. Dativ thường gặp trong văn nói; bài này dùng sở hữu cách.",
                         "After '{prep}' here you need the {case_en}: check '{got}' again. The dative is common in speech; this exercise uses the genitive."),
    "object_case": ("'{verb}' cần {case_vi}: hãy xem lại '{got}'.",
                    "'{verb}' takes the {case_en}: check '{got}' again."),
    "subject_case": ("Chủ ngữ phải ở {case_vi}: hãy xem lại '{got}'.",
                     "The subject must be in the {case_en}: check '{got}' again."),
    "subject_article": ("'{noun}' là {gender_name_vi} và làm chủ ngữ. Hãy kiểm tra đuôi mạo từ ở {case_vi}.",
                        "'{noun}' is {gender_name_en} and is the subject. Check the {case_en} article ending."),
    "genitive_case": ("Cụm bổ nghĩa sở hữu cần {case_vi}: hãy xem lại '{got}'.",
                      "A genitive attribute needs the {case_en}: check '{got}' again."),
    "wrong_article": ("'{noun}' là {gender_vi}: hãy xem lại '{got}'.",
                      "'{noun}' is {gender_en}: check '{got}' again."),
    "wrong_conjugation": ("Động từ chưa hợp với chủ ngữ '{subj}': hãy xem lại '{got}'.",
                          "The verb doesn't match the subject '{subj}': check '{got}' again."),
    "infinitive": ("Sau động từ khuyết thiếu, động từ chính ở dạng nguyên mẫu: hãy xem lại '{got}'.",
                   "After a modal verb, the main verb stays in the infinitive: check '{got}' again."),
}


@dataclass(frozen=True)
class Issue:
    group: str
    tile: int | None
    expected: str | None = None
    _template: str = field(default="wrong_meaning", repr=False)
    _values: dict = field(default_factory=dict, repr=False)

    def message(self, lang: str = "vi", reveal: bool = True) -> str:
        values = dict(self._values, expected=self.expected)
        if "det" in values:
            values["det_label"] = (f"'{values['det']}'" if values["det"] else
                                   tr("không có mạo từ", "no article", resolve(lang)))
        if "case" in values:
            values["case_vi"], values["case_en"] = CASES[values["case"]]
        if "gender" in values:
            values["gender_vi"], values["gender_en"] = GENDERS[values["gender"]]
            values["gender_name_vi"] = values["gender_vi"].split(" (")[0]
            values["gender_name_en"] = values["gender_en"].split(" (")[0]
        if "declension" in values:
            values["declension_vi"], values["declension_en"] = DECLENSIONS[values["declension"]]
        vi, en = (RULE_MESSAGES.get(self._template, MESSAGES[self._template])
                  if not reveal else MESSAGES[self._template])
        return tr(vi, en, resolve(lang)).format(**values)

    def to_dict(self, lang: str = "vi", reveal: bool = True) -> dict:
        return {"group": self.group, "tile": self.tile, "expected": self.expected,
                "message": self.message(lang, reveal)}


@dataclass(frozen=True)
class Phrase:
    start: int
    end: int
    role: str
    lemma: str
    case: str | None = None
    gender: str | None = None
    number: str | None = None
    prep: str | None = None


@dataclass
class CheckResult:
    ok: bool
    error_group: str | None
    tile: int | None
    expected: str | None
    issues: list[Issue]
    phrases: list[Phrase]
    main_verb: str | None = field(default=None, repr=False)

    def message(self, lang: str = "vi", reveal: bool = True) -> str:
        if self.issues:
            return self.issues[0].message(lang, reveal)
        return tr("Chính xác! Câu đúng ngữ pháp và đúng ý.",
                  "Correct! The sentence is grammatical and says the right thing.", resolve(lang))

    def to_dict(self, lang: str = "vi", reveal: bool = True) -> dict:
        return {"passed": self.ok, "error_group": self.error_group, "tile": self.tile,
                "expected": self.expected, "message": self.message(lang, reveal),
                "issues": [issue.to_dict(lang, reveal) for issue in self.issues],
                "phrases": [asdict(phrase) for phrase in self.phrases]}


def gender_marks(sentence: str, goal: dict) -> list[dict[str, str]]:
    """Noun occurrences from the checker's selected readings, in solution order."""
    tokens = sentence_tokens(sentence)
    checked = check_sentence(tokens, goal)
    lex = load_lexicon()
    marks = []
    for phrase in checked.phrases:
        if phrase.lemma in lex.nouns and tokens[phrase.end - 1] in lex.noun_forms:
            marks.append({"word": tokens[phrase.end - 1],
                          "gender": "pl" if phrase.number == "pl" else phrase.gender})
        elif phrase.lemma.casefold() in lex.phrases:
            fixed = lex.phrases[phrase.lemma.casefold()]
            if "noun" in fixed:
                marks.append({"word": tokens[phrase.start].split()[-1],
                              "gender": lex.nouns[fixed["noun"]].gender})
    return marks


def tutor_evidence(tokens: list[str], goal: dict, checked: CheckResult, *,
                   lang: str = "vi", reveal: bool = False) -> dict:
    """Checker evidence plus private guard data, removed at the provider boundary."""
    verb = load_lexicon().verbs.get(goal.get("verb"), {})
    return {"sentence": sentence_text(tokens, goal) if tokens else "", "goal": goal,
            "_tutor_guard": None if reveal or checked.ok else {
                "goal": goal, "phrases": _corrected_phrases(tokens, checked, verb)},
            "passed": checked.ok, "error_group": checked.error_group,
            "message": checked.message(lang, reveal),
            "phrases": [asdict(phrase) for phrase in checked.phrases],
            "verb_frame": verb.get("frames", [])}


def _corrected_phrases(tokens: list[str], checked: CheckResult, verb: dict) -> list[str]:
    phrases = []
    for issue in checked.issues:
        if (issue.group == "negation" and (issue._template == "negation_position" or issue.expected == "nicht")
                or issue._template == "negation_goal"):
            phrases.extend("nicht " + " ".join(tokens[p.start:p.end]) for p in checked.phrases
                           if p.role in ("adjective", "pp", "particle", "infinitive", "participle")
                           and "nicht" not in [t.casefold() for t in tokens[p.start:p.end]])
        if issue._template == "negation_goal":
            lex = load_lexicon()
            for p in checked.phrases:
                if p.role not in ("object", "object2") or p.lemma not in lex.nouns:
                    continue
                determiner = tokens[p.start].casefold()
                if determiner in DETERMINERS and not any(k == "indef" for k, *_ in DETERMINERS[determiner]):
                    continue
                article = _det_form("kein", "neg", "pl" if p.number == "pl" else p.gender, p.case)
                phrases.append(f"{article} {lex.nouns[p.lemma].form(p.case, p.number)}")
        if not issue.expected:
            continue
        expected = issue.expected
        if issue._values.get("noun") and issue.group != "genitive_ending":
            phrases.append(f"{expected} {issue._values['noun']}")
        if len(expected.split()) > 1:
            phrases.append(expected)
        for phrase in checked.phrases:
            if issue.tile is not None and phrase.start <= issue.tile < phrase.end:
                words = tokens[phrase.start:phrase.end]
                words[issue.tile - phrase.start] = expected
                adjective_tile = issue._values.get("adjective_tile")
                if adjective_tile is not None and phrase.start <= adjective_tile < phrase.end:
                    words[adjective_tile - phrase.start] = issue._values["adjective_form"]
                if len(" ".join(words).split()) > 1:
                    phrases.append(" ".join(words))
                    if phrase.lemma in load_lexicon().nouns and issue.group != "genitive_ending":
                        phrases.append(f"{expected} {words[-1]}")
        if issue.group == "wrong_auxiliary" and verb.get("participle"):
            # The issue stores the auxiliary lemma; the reply uses its inflected form.
            aux = load_lexicon().verbs.get(expected, {})
            phrases.extend(f"{form} {verb['participle']}" for form in aux.get("present", []))
        elif issue.group == "participle_form":
            phrases.extend(f"{token} {expected}" for token in tokens
                           if token.casefold() in load_lexicon().verb_forms)
        elif issue.group in ("split_particle_in_sub", "zu_infinitive"):
            phrases.append(expected)
        elif issue.group == "comparison_word" and issue.tile is not None and issue.tile > 0:
            phrases.append(f"{tokens[issue.tile - 1]} {expected}")
        elif issue.group in ("wrong_conjunction", "relative_pronoun", "question_word") and issue.tile is not None:
            end = next((i for i in range(issue.tile + 1, len(tokens)) if tokens[i] == ","), len(tokens))
            phrases.append(" ".join([expected, *tokens[issue.tile + 1:end]]))
        elif issue.group in ("adjective_ending", "comparative_form") and issue.tile is not None:
            if any(p.role == "adjective" and p.start <= issue.tile < p.end for p in checked.phrases):
                phrases.extend(f"{tokens[p.start]} {expected}" for p in checked.phrases
                               if p.role == "verb")
    return phrases


def _issue(group, tile=None, expected=None, template=None, **values):
    return Issue(group, tile, expected, template or group, values)


def _ordered(issues, goal=None):
    focus, quiet = ((goal or {}).get(key, []) for key in ("focus", "quiet"))
    return sorted(issues, key=lambda i: (0 if i.group in focus else 2 if i.group in quiet else 1,
                                       PRIORITY[i.group], i.tile if i.tile is not None else -1))


def _score(issues):
    # Compare the worst issues first, then use leftmost primary issues for stable ties.
    return (len(issues), tuple(sorted((PRIORITY[i.group] for i in issues), reverse=True)),
            tuple((PRIORITY[i.group], i.tile if i.tile is not None else -1) for i in _ordered(issues)))


@dataclass(frozen=True)
class _Reading:
    lemma: str
    gender: str | None
    number: str
    person: int
    noun: Noun | None = None
    forms: tuple[str, ...] = ()
    relative: bool = False


@dataclass
class _Node:
    start: int
    end: int
    kind: str
    readings: tuple[_Reading, ...] = ()
    det: str | None = None
    det_tile: int | None = None
    head_tile: int | None = None
    prep: str | None = None
    contraction: str | None = None
    lemma: str = ""
    fixed_role: str | None = None
    adjective_tiles: tuple[int, ...] = ()
    marker: str | None = None
    comparison: _Node | None = None
    gen: _Node | None = None
    joined: tuple[_Node, ...] = ()
    join_issues: tuple[Issue, ...] = ()
    number_tile: int | None = None
    definite_both: bool = False


@dataclass
class _Choice:
    phrase: Phrase
    issues: list[Issue]
    person: int = 2
    det_kind: str | None = None
    adjectives: tuple[str, ...] = ()
    gen: _Choice | None = None
    joined: tuple[_Choice, ...] = ()
    quantity: str | None = None


def _pronouns(surface):
    word = surface.casefold()
    for lemma, forms in INDEFINITE_PRONOUNS.items():
        if word == lemma or lemma != "man" and word in forms:
            return (_Reading(lemma, None, "sg", 2, forms=forms),)
    for lemma, forms in PLURAL_PRONOUNS.items():
        if word in forms:
            return (_Reading(lemma, None, "pl", 5, forms=forms),)
    if word in DETERMINERS and word.startswith(("welch", "dies")):
        kind, stem = ("question", "welch") if word.startswith("welch") else ("demonstrative", "dies")
        return tuple(_Reading(stem + "er", gender if gender != "pl" else None,
                              "pl" if gender == "pl" else "sg", 5 if gender == "pl" else 2,
                              forms=tuple(_det_form(stem, kind, gender, case) for case in ("nom", "akk", "dat")))
                     for gender in DEFINITE)
    if any(kind == "each" for kind, *_ in DETERMINERS.get(word, ())):
        return tuple(_Reading("jeder", gender, "sg", 2,
                              forms=tuple(_det_form("jed", "each", gender, case)
                                          for case in ("nom", "akk", "dat")))
                     for gender in ("m", "f", "n"))
    if surface.casefold() in ("wer", "wen", "wem", "was"):
        return (_Reading("was" if surface.casefold() == "was" else "wer", None, "sg", 2,
                         forms=("was",) * 3 if surface.casefold() == "was" else ("wer", "wen", "wem")),)
    if surface.casefold() in ("das", "dies"):
        return tuple(_Reading(surface.casefold(), "n", number, person,
                              forms=(surface.casefold(),) * 3)
                     for number, person in (("sg", 2), ("pl", 5)))
    return tuple(_Reading(lemma, gender, number, person, forms=forms)
                 for lemma, person, gender, number, forms in PRONOUNS
                 if surface.casefold() in [f.casefold() for f in forms]
                 and not (surface == "Ihnen" and lemma != "Sie")
                 and not (surface == "ihnen" and lemma == "Sie")
                 and not (lemma == "Sie" and surface.casefold() == "sie" and not surface[0].isupper()))


def _readings(surface, lex):
    amount = _quantity_value(surface, lex)
    if amount is not None:
        return (_Reading(surface.casefold(), None, "sg" if amount == 1 else "pl",
                         2 if amount == 1 else 5, forms=(surface.casefold(),) * 4),)
    return tuple(_Reading(n.lemma, n.gender, num, 5 if num == "pl" else 2, noun=n)
                 for n, num in lex.noun_forms.get(surface, ())) + _pronouns(surface)


def _list_issues(tokens, separators, count, kind):
    issues = []
    words = [tokens[i].casefold() for i in separators]
    if count == 3 and len(separators) == 1:
        issues.append(_issue("missing_comma", separators[0], ",", "joining_comma"))
    if count > (2 if kind == "pp" else 3) or words[-1] not in JOINERS or any(w != "," for w in words[:-1]):
        issues.append(_issue("extra_word", separators[0], got=tokens[separators[0]]))
    for i in separators:
        word = tokens[i].casefold()
        if word == "denn":
            issues.append(_issue("extra_word", i, got=tokens[i]))
        elif word == "sondern" and not any(t.casefold() == "nicht" or t.casefold().startswith("kein") for t in tokens[:i]):
            issues.append(_issue("wrong_conjunction", i, "aber", "joining_conjunction", got=word))
        if word in ("aber", "sondern") and (i == 0 or tokens[i - 1] != ","):
            issues.append(_issue("missing_comma", i, ",", "joining_comma"))
    return issues


def _adjective_head(tokens, index, removed, lex, *, after_determiner=False):
    """Look ahead within one contiguous noun phrase, never across a verb tile."""
    if after_determiner and index < len(tokens) and index not in removed:
        word = tokens[index].casefold()
        prior = tokens[index - 1].casefold() if index else ""
        if (_quantity_value(word, lex) is not None or word in ("beide", "beiden")
                and any(k == "def" for k, *_ in DETERMINERS.get(prior, ()))):
            index += 1
    while index < len(tokens) and index not in removed:
        if tokens[index] in lex.noun_forms:
            return index
        word = tokens[index].casefold()
        if (word in INTENSIFIERS and index + 1 < len(tokens)
                and tokens[index + 1].casefold() in lex.adjective_forms):
            index += 1
            continue
        if (word in ("und", "oder", "aber", "sondern", ",") and index > 0
                and tokens[index - 1].casefold() in lex.adjective_forms
                and index + 1 < len(tokens) and tokens[index + 1].casefold() in lex.adjective_forms):
            index += 1
            continue
        if tokens[index].casefold() not in lex.adjective_forms:
            break
        if not after_determiner and all(a.adverb_only for a, _ in lex.adjective_forms[tokens[index].casefold()]):
            break
        index += 1
    return None


def number_value(word, lex):
    word = word.casefold()
    if word in lex.numbers:
        return lex.numbers[word]["value"]
    if word in ("ein", "eins", "null", "einhundert"):
        return {"ein": 1, "eins": 1, "null": 0, "einhundert": 100}[word]
    if 1 <= len(word) <= 4 and word.isascii() and word.isdecimal():
        return int(word)
    unit, separator, ten = word.partition("und")
    if separator and ten in lex.numbers:
        tens = lex.numbers[ten]["value"]
        units = 1 if unit == "ein" else lex.numbers.get(unit, {}).get("value", 0)
        if 20 <= tens <= 90 and tens % 10 == 0 and 1 <= units <= 9:
            return tens + units
    return None


def _quantity_value(word, lex):
    # The uninflected article ein has its own noun-phrase reading.
    return None if word.casefold() == "ein" else number_value(word, lex)


def _clock(tokens, start, removed, lex, split_clock_at=None):
    clock = start + int(tokens[start].casefold() in ("um", "gegen"))

    def word(i):
        return tokens[i].casefold() if i < len(tokens) and i not in removed else ""

    first, second = word(clock), word(clock + 1)
    if clock > start and (first, second, word(clock + 2)) == ("wie", "viel", "uhr"):
        return clock + 3, True
    written = (":" in first or "." in first) and re.fullmatch(CLOCK_PATTERN, first)
    if written:
        hour, minute = map(int, written.groups())
        return clock + 1 + (second == "uhr"), hour <= 24 and minute < 60 and (hour < 24 or minute == 0)
    hour = number_value(first, lex) if second in ("uhr", "vor", "nach") else None
    if hour is not None and second == "uhr":
        minute = None if clock + 2 == split_clock_at else number_value(word(clock + 2), lex)
        if minute is not None and _adjective_head(tokens, clock + 3, removed, lex) is not None:
            minute = None
        valid = first != "eins" and hour <= 24 and (minute is None or minute < 60 and (hour < 24 or minute == 0))
        return clock + 2 + (minute is not None), valid
    if first == "halb" or first == "viertel" and second in ("vor", "nach"):
        hour_index = clock + (1 if first == "halb" else 2)
        hour_word = word(hour_index)
        hour = number_value(hour_word, lex)
        if hour is not None:
            return hour_index + 1, hour_word != "ein" and 1 <= hour <= 12
    if hour is not None and second in ("vor", "nach"):
        next_hour = number_value(word(clock + 2), lex)
        if next_hour is not None:
            return clock + 3, 1 <= hour < 60 and 1 <= next_hour <= 12
    return None


CLOCK_PATTERN = r"([0-9]{1,2})[:.]([0-9]{2})"
WEEKDAYS = {"montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"}
MONTHS = dict(zip(("januar", "februar", "märz", "april", "mai", "juni", "juli", "august",
                   "september", "oktober", "november", "dezember"),
                  (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)))
ORDINAL_DAYS = {(stem + "ten").casefold(): i for i, stem in enumerate(
    ("ers", "zwei", "drit", "vier", "fünf", "sechs", "sieb", "ach", "neun", "zehn",
     "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn",
     "achtzehn", "neunzehn"), 1)}
ORDINAL_DAYS.update({(stem + "sten").casefold(): i for i, stem in enumerate(
    ("zwanzig", "einundzwanzig", "zweiundzwanzig", "dreiundzwanzig", "vierundzwanzig",
     "fünfundzwanzig", "sechsundzwanzig", "siebenundzwanzig", "achtundzwanzig",
     "neunundzwanzig", "dreißig", "einunddreißig"), 20)})
NOMINATIVE_DAYS = {word[:-1]: day for word, day in ORDINAL_DAYS.items()}
DATE_ARTICLES = {"der", "den", "dem", "die", "das"}
DATE_REFERENCE = {"heute", "morgen", "gestern"}
CALENDAR_UNITS = {"Tag", "Woche", "Monat", "Jahr", "Wochenende"}
CALENDAR_MODIFIERS = {stem + ending: stem for stem in ("nächst", "letzt")
                      for ending in ("", "e", "en", "er", "es", "em")}
WORK_PHRASES = {"viel zu tun", "nichts zu tun"}


def _day_number(word, forms):
    return int(word[:-1]) if re.fullmatch(r"[0-9]{1,2}\.", word) else forms.get(word)


def _calendar(tokens, start, removed):
    word = tokens[start].casefold()
    if word in WEEKDAYS:
        return start + 1, True
    available = len(tokens) - start
    if available < 2 or start + 1 in removed:
        return None
    second = tokens[start + 1].casefold()
    if word == "am" and second in WEEKDAYS or word == "im" and second in MONTHS:
        return start + 2, True
    if word == "am" and available >= 3 and start + 2 not in removed:
        month = tokens[start + 2].casefold()
        day = _day_number(second, ORDINAL_DAYS)
        if day is not None and month in MONTHS:
            return start + 3, 1 <= day <= MONTHS[month]
    return None


def _calendar_predicate(tokens, start, removed):
    if start + 2 >= len(tokens) or removed.intersection((start + 1, start + 2)):
        return None
    article, ordinal, month = (word.casefold() for word in tokens[start:start + 3])
    if month not in MONTHS:
        return None
    day = _day_number(ordinal, NOMINATIVE_DAYS)
    if day is None and ordinal in ORDINAL_DAYS:
        day = ORDINAL_DAYS[ordinal]
    if day is None:
        return None
    issues = []
    if article != "der":
        issues.append(_issue("wrong_article", start, "der", noun=tokens[start + 2], gender="m", got=tokens[start]))
    if ordinal in ORDINAL_DAYS:
        issues.append(_issue("adjective_ending", start + 1, ordinal[:-1], got=tokens[start + 1],
                             noun=tokens[start + 2], gender="m", case="nom", det="der", declension="weak"))
    if not 1 <= day <= MONTHS[month]:
        issues.append(_issue("wrong_meaning", start + 1, template="clock_time"))
    return _Node(start, start + 3, "calendar", lemma=f"der {day}. {month.capitalize()}", join_issues=tuple(issues))


def _time_range(tokens, start, removed, lex):
    first = tokens[start].casefold()
    if first not in ("von", "bis"):
        return None

    def endpoint(index):
        if index >= len(tokens) or index in removed:
            return None
        if tokens[index].casefold() in ("heute", "morgen", "gestern", "bald", "jetzt"):
            return index + 1, True
        return _calendar(tokens, index, removed) or _clock(tokens, index, removed, lex)

    if first == "bis":
        return endpoint(start + 1)
    left = endpoint(start + 1)
    hour = None
    if left is None and start + 1 < len(tokens) and start + 1 not in removed:
        hour = number_value(tokens[start + 1], lex)
        if hour is not None:
            left = start + 2, 0 <= hour <= 24
    if left is None or left[0] >= len(tokens) or left[0] in removed or tokens[left[0]].casefold() != "bis":
        return None
    right = endpoint(left[0] + 1)
    if right is None or hour is not None and tokens[right[0] - 1].casefold() != "uhr":
        return None
    return right[0], left[1] and right[1]


def _parse(tokens, removed, lex, relative=None, *, split_clock_at=None):
    """Segment contiguous tiles; removed verb/particle tiles never join an NP."""
    nodes = []
    i = 0
    while i < len(tokens):
        if i in removed:
            i += 1
            continue
        start, word = i, tokens[i].casefold()
        if word in DATE_ARTICLES:
            date = _calendar_predicate(tokens, i, removed)
            if date is not None:
                nodes.append(date)
                i = date.end
                continue
        unit = tokens[i + 1] if word in CALENDAR_MODIFIERS and i + 1 < len(tokens) and i + 1 not in removed else ""
        if unit in CALENDAR_UNITS or unit.casefold() in WEEKDAYS:
            gender = lex.nouns[unit].gender if unit in CALENDAR_UNITS else "m"
            expected = CALENDAR_MODIFIERS[word] + ADJECTIVE_ENDINGS["strong"][gender][1]
            issues = () if word == expected else (_issue(
                "adjective_ending", i, expected, got=tokens[i], noun=unit, gender=gender,
                case="akk", det=None, declension="strong"),)
            nodes.append(_Node(start, i + 2, "adverb", lemma=f"{expected} {unit.casefold()}", join_issues=issues))
            i += 2
            continue
        time = _time_range(tokens, i, removed, lex) or _calendar(tokens, i, removed)
        if time is not None and time[0] < len(tokens) and time[0] not in removed:
            following = _clock(tokens, time[0], removed, lex, split_clock_at)
            if following is not None:
                time = (following[0], time[1] and following[1])
        if time is None:
            time = _clock(tokens, i, removed, lex, split_clock_at)
        if time is not None:
            end, valid = time
            issues = () if valid else (_issue("wrong_meaning", i, template="clock_time"),)
            nodes.append(_Node(start, end, "adverb", lemma=" ".join(tokens[start:end]).casefold(), join_issues=issues))
            i = end
            continue
        if word in ("viel", "nichts") and i + 2 < len(tokens) and not removed.intersection((i + 1, i + 2)) and (
                work := " ".join(tokens[i:i + 3]).casefold()) in WORK_PHRASES:
            reading = _Reading(work, "n", "sg", 2, forms=(word,) * 3)
            nodes.append(_Node(i, i + 3, "np", (reading,), head_tile=i))
            i += 3
            continue
        if word in ("viele", "vielen") and _adjective_head(tokens, i + 1, removed, lex) is None:
            nodes.append(_Node(i, i + 1, "np", _pronouns(tokens[i]), head_tile=i))
            i += 1
            continue
        if (word == "mehr" and (i + 1 == len(tokens) or tokens[i + 1].casefold() not in ("als", "wie"))
                and _adjective_head(tokens, i + 1, removed, lex) is None):
            nodes.append(_Node(i, i + 1, "adverb", lemma=word))
            i += 1
            continue
        if (word in lex.numbers and i + 2 < len(tokens) and not {i + 1, i + 2} & removed
                and tokens[i + 1:i + 3] == ["Jahre", "alt"]):
            nodes.append(_Node(i, i + 3, "adjective", adjective_tiles=(i + 2,)))
            i += 3
            continue
        if (word == "ein" and i + 1 < len(tokens) and i + 1 not in removed
                and tokens[i + 1].casefold() == "bisschen"):
            following = _readings(tokens[i + 2], lex) if i + 2 < len(tokens) and i + 2 not in removed else ()
            if not any(r.noun for r in following):
                if (i + 2 < len(tokens) and i + 2 not in removed
                        and tokens[i + 2].casefold() in lex.adjective_forms
                        and _adjective_head(tokens, i + 2, removed, lex) is None):
                    nodes.append(_Node(i, i + 3, "adjective", adjective_tiles=(i + 2,)))
                    i += 3
                else:
                    nodes.append(_Node(i, i + 2, "adverb", lemma="ein bisschen"))
                    i += 2
                continue
        if word in PREP_REFERENCES:
            nodes.append(_Node(i, i + 1, "pp", (_Reading(word, None, "sg", 2, forms=(word,) * 3),),
                               head_tile=i, prep=PREP_REFERENCES[word]))
            i += 1
            continue
        if word in QUESTION_WORDS - {"wer", "wen", "wem", "was"}:
            if word == "wie" and i + 1 < len(tokens) and tokens[i + 1].casefold() == "viel":
                head = _adjective_head(tokens, i + 1, removed, lex)
                if head is not None:
                    nodes.append(_Node(i, head + 1, "np", _readings(tokens[head], lex),
                                       head_tile=head, adjective_tiles=(i + 1,)))
                    i = head + 1
                    continue
                nodes.append(_Node(i, i + 2, "adverb", lemma="wie viel"))
                i += 2
                continue
            if word == "wie" and i + 1 < len(tokens) and tokens[i + 1].casefold() in lex.adjective_forms:
                nodes.append(_Node(i, i + 2, "adjective", adjective_tiles=(i + 1,), marker="wie"))
                i += 2
                continue
            # wie after an adjective is the existing comparison connector.
            if word != "wie" or not any(n.kind == "adjective" for n in nodes):
                nodes.append(_Node(i, i + 1, "adverb", lemma=word))
                i += 1
                continue
        if (word in INTENSIFIERS and i + 1 < len(tokens) and i + 1 not in removed
                and (tokens[i + 1].casefold() in lex.adjective_forms or tokens[i + 1].casefold() in lex.adverbs)
                and (word != "so" or tokens[i + 1].casefold() not in lex.adjective_forms)):
            i += 1
            word = tokens[i].casefold()
        if (word in ("gut", "schlecht", "besser") and i + 1 < len(tokens) and i + 1 not in removed
                and tokens[i + 1] in ("Deutsch", "Englisch", "Vietnamesisch")):
            nodes.append(_Node(start, i + 1, "adverb", lemma=word))
            i += 1
            continue
        if relative and i == 0:
            tile, reading = relative
            nodes.append(_Node(0, tile + 1, "pp" if tile else "np", (reading,),
                               head_tile=tile, prep=word if tile else None))
            i = tile + 1
            continue
        if word in lex.phrases:
            entry = lex.phrases[word]
            nodes.append(_Node(i, i + 1, "pp", lemma=entry["form"], fixed_role=entry["role"]))
            i += 1
            continue
        marker = word if word in ("so", "am") else None
        adjective_index = i + 1 if marker else i
        if (adjective_index < len(tokens) and adjective_index not in removed
                and tokens[adjective_index].casefold() in lex.adjective_forms
                and _adjective_head(tokens, adjective_index, removed, lex) is None):
            nodes.append(_Node(start, adjective_index + 1, "adjective",
                               adjective_tiles=(adjective_index,), marker=marker))
            i = adjective_index + 1
            continue
        if (word in lex.adverbs and word not in ("halb", "eins", "viertel") and not _pronouns(tokens[i])
                and _adjective_head(tokens, i, removed, lex) is None):
            nodes.append(_Node(start, i + 1, "adverb", lemma=word))
            i += 1
            continue
        comparison = word in ("als", "wie")
        if comparison:
            i += 1
            word = tokens[i].casefold() if i < len(tokens) else ""
        prep = contraction = det = det_tile = None
        if word in lex.contractions:
            row = lex.contractions[word]
            prep, det, contraction, det_tile = row["prep"], row["article"], word, i
            i += 1
        elif word in lex.prepositions:
            prep = lex.prepositions[word]["lemma"]
            i += 1
        # An article that cannot attach (after a contraction, or before a second article) is one tile too
        # many: strand it alone so the phrase around it still parses. Pronoun readings ("ihr") stay.
        while (i + 1 < len(tokens) and i not in removed and i + 1 not in removed
               and tokens[i].casefold() in DETERMINERS and not _pronouns(tokens[i])
               and ((det is not None and tokens[i + 1] in lex.noun_forms)
                    or (det is None and tokens[i + 1].casefold() in DETERMINERS
                        and not (tokens[i + 1].casefold() in ("beide", "beiden")
                                 and any(k == "def" for k, *_ in DETERMINERS[tokens[i].casefold()]))))):
            nodes.append(_Node(i, i + 1, "stranded", lemma=tokens[i]))
            i += 1
        if i < len(tokens) and i not in removed and det is None:
            # A determiner attaches only to a following noun, so "ihr" can remain a pronoun.
            if (tokens[i].casefold() in DETERMINERS
                    and _adjective_head(tokens, i + 1, removed, lex, after_determiner=True) is not None):
                det, det_tile = tokens[i].casefold(), i
                i += 1
        definite_both = False
        if (det in DETERMINERS and any(k == "def" for k, *_ in DETERMINERS[det])
                and i < len(tokens) and i not in removed and tokens[i].casefold() in ("beide", "beiden")
                and _adjective_head(tokens, i + 1, removed, lex, after_determiner=True) is not None):
            definite_both = True
            i += 1
        number_tile = None
        if (i < len(tokens) and i not in removed and _quantity_value(tokens[i], lex) is not None
                and _adjective_head(tokens, i + 1, removed, lex, after_determiner=True) is not None):
            number_tile = i
            if det is None:
                det, det_tile = tokens[i].casefold(), i
            i += 1
        if (i + 2 < len(tokens) and tokens[i].casefold() == "ein"
                and tokens[i + 1].casefold() == "bisschen"
                and any(r.noun and r.noun.mass and r.number == "sg" for r in _readings(tokens[i + 2], lex))):
            i += 2
        adjective_start = i
        head = _adjective_head(tokens, i, removed, lex, after_determiner=det is not None)
        if head is not None:
            i = head
        adjective_tiles = tuple(j for j in range(adjective_start, i)
                                if tokens[j].casefold() in lex.adjective_forms
                                and tokens[j].casefold() not in INTENSIFIERS)
        if i < len(tokens) and i not in removed:
            readings = _readings(tokens[i], lex)
            if readings:
                nodes.append(_Node(start, i + 1, "comparison" if comparison else "pp" if prep else "np", readings,
                                   det, det_tile, i, prep, contraction, adjective_tiles=adjective_tiles,
                                   marker=tokens[start].casefold() if comparison else None,
                                   number_tile=number_tile, definite_both=definite_both))
                i += 1
                continue
            if tokens[i].casefold() == "sich":
                nodes.append(_Node(start, i + 1, "pp" if prep else "np", (),
                                   det, det_tile, i, prep, contraction))
                i += 1
                continue
        # Known but stranded tiles are learner errors, not unknown vocabulary.
        end = max(start + 1, i)
        nodes.append(_Node(start, end, "stranded", lemma=tokens[start]))
        i = end
    # Coordination occupies one slot; each child keeps its own case and adjective checks.
    index = 0
    while index < len(nodes):
        first = nodes[index]
        children, separators = [first], []
        end = index
        while end + 2 < len(nodes):
            separator, child = nodes[end + 1:end + 3]
            comma = separator.lemma == "," and child.lemma.casefold() in JOINERS
            if comma and end + 3 < len(nodes):
                separator, child = child, nodes[end + 3]
            word = separator.lemma.casefold()
            if (separator.kind != "stranded" or word not in JOINERS | {","}
                    or child.kind != first.kind or first.kind not in ("np", "pp", "adjective", "adverb")
                    or first.kind == "adverb" and word != "sondern"
                    or nodes[end].end != separator.start - int(comma) or separator.end != child.start):
                break
            separators.append(separator.start)
            children.append(child)
            end += 2 + int(comma)
        if separators and any(tokens[j].casefold() in JOINERS for j in separators):
            errors = _list_issues(tokens, separators, len(children), first.kind)
            for j in separators:
                if tokens[j].casefold() in ("und", "oder") and j > 0 and tokens[j - 1] == ",":
                    errors.append(_issue("extra_word", j - 1, got=","))
            if index and first.kind != "adverb" and nodes[index - 1].kind == first.kind and nodes[index - 1].end == first.start and len(children) == 2:
                previous = nodes[index - 1]
                children.insert(0, previous)
                errors.append(_issue("missing_comma", first.start, ",", "joining_comma"))
                index -= 1
                first = previous
            nodes[index:end + 1] = [replace(first, end=children[-1].end,
                                           joined=tuple(children), join_issues=tuple(errors))]
        index += 1
    # A comparison plus its adjective is one constituent, including before the finite verb.
    for index in range(len(nodes) - 1, 0, -1):
        previous, node = nodes[index - 1:index + 1]
        if previous.kind == "adjective" and node.kind == "comparison" and previous.end == node.start:
            previous.comparison = node
            previous.end = node.end
            del nodes[index]
    for index, node in enumerate(nodes):
        if node.kind == "comparison":
            adjective = next((n for n in reversed(nodes[:index])
                              if n.kind == "adjective" and n.comparison is None), None)
            if adjective:
                adjective.comparison = node
    return nodes


def _det_form(stem, kind, gender, case):
    index = tuple(CASES).index(case)
    if kind == "def":
        return DEFINITE[gender][index]
    if kind in ("question", "demonstrative", "each", "all", "some", "both"):
        if kind in ("all", "some", "both"):
            gender = "pl"
        return next(form for form, readings in DETERMINERS.items()
                    if (kind, stem, gender, case) in readings)
    ending = EIN_ENDINGS[gender][index]
    return ("eur" if stem == "euer" and ending else stem) + ending


def _genitive_parses(nodes, tokens):
    """Keep independent objects, pronoun + noun and one-level attributes as competing readings."""
    if not nodes:
        yield []
        return
    first, *rest = nodes
    for tail in _genitive_parses(rest, tokens):
        yield [first, *tail]
        if first.kind == "np" and first.det_tile == first.start and not first.definite_both:
            pronouns = _pronouns(tokens[first.start])
            if pronouns:
                # "kauft ihr Wein": ihr may be the subject, rather than Wein's possessive.
                yield [_Node(first.start, first.start + 1, "np", pronouns, head_tile=first.start),
                       replace(first, start=first.start + 1, det=None, det_tile=None), *tail]
    if (rest and first.kind in ("np", "pp", "comparison")
            and any(r.noun for r in first.readings)
            and rest[0].kind == "np" and first.end == rest[0].start
            and any(r.noun for r in rest[0].readings)):
        # Case belongs to the reading, so even a wrong article remains correctable.
        for tail in _genitive_parses(rest[1:], tokens):
            yield [replace(first, end=rest[0].end, gen=rest[0]), *tail]
        if (first.det is None and not first.joined and not first.adjective_tiles
                and first.head_tile == first.start + bool(first.prep)
                and any(r.noun and r.noun.personal_name and r.noun.genitive for r in first.readings)
                and rest[0].det is None and not rest[0].joined
                and any(r.noun and not r.noun.personal_name for r in rest[0].readings)):
            possessor = replace(first, start=first.head_tile, kind="np", prep=None, marker=None)
            for tail in _genitive_parses(rest[1:], tokens):
                yield [replace(rest[0], start=first.start, kind=first.kind, prep=first.prep,
                               marker=first.marker, gen=possessor), *tail]


def _clause_parses(tokens, removed, lex, relative=None):
    nodes = _parse(tokens, removed, lex, relative)
    for reading in _genitive_parses(nodes, tokens):
        yield reading, False
    for node in nodes:
        # After a spoken hour, a bare number can instead be a separate noun phrase.
        if (node.kind == "adverb" and node.end - node.start >= 3
                and tokens[node.end - 2].casefold() == "uhr"
                and _quantity_value(tokens[node.end - 1], lex) is not None):
            alternative = _parse(tokens, removed, lex, relative, split_clock_at=node.end - 1)
            for reading in _genitive_parses(alternative, tokens):
                yield reading, True


def _attributive_issues(node, noun, number, kind, case, tokens, lex):
    gender = "pl" if number == "pl" else noun.gender
    declension = "weak" if kind in ("def", "question", "demonstrative", "all", "each") else "mixed" if kind and kind not in ("number", "some", "both") else "strong"
    ending = ADJECTIVE_ENDINGS[declension][gender][tuple(CASES).index(case)]
    separators = [i for i in range(node.start, node.head_tile) if tokens[i].casefold() in JOINERS | {","}]
    issues = _list_issues(tokens, separators, len(node.adjective_tiles), "adjective") if separators else []
    for tile in node.adjective_tiles:
        got = tokens[tile].casefold()
        alternatives = []
        for adjective, degree in lex.adjective_forms[got]:
            if adjective.adverb_only:
                continue
            expected = adjective.form(degree, ending)
            if kind == "both" and got == adjective.form(degree, "en"):
                expected = got
            if adjective.lemma in ("viel", "wenig") and degree == "positive" and noun.mass and number == "sg" and kind is None:
                expected = adjective.lemma
            current = []
            if got != expected.casefold():
                canonical = {adjective.form(degree, e).casefold() for e in ("", "e", "en", "er", "es", "em")}
                group = ("comparative_form" if degree != "positive" and
                         (got not in canonical or adjective.uninflected_comparative) else "adjective_ending")
                current.append(_issue(group, tile, expected, template="quantity" if adjective.lemma in ("viel", "wenig") else group, got=tokens[tile], noun=noun.lemma,
                                      gender=gender, case=case, det=node.det, declension=declension))
            if degree == "superlative" and kind != "def":
                article = DEFINITE[gender][tuple(CASES).index(case)]
                definite_form = adjective.form(degree, ADJECTIVE_ENDINGS["weak"][gender][tuple(CASES).index(case)])
                current.append(_issue("comparative_form", node.det_tile if kind else tile,
                                      article if kind else f"{article} {definite_form}",
                                      got=tokens[node.det_tile] if kind else tokens[tile],
                                      adjective_tile=tile if kind else None, adjective_form=definite_form))
            alternatives.append(current)
        issues += min(alternatives, key=_score) if alternatives else [_issue("extra_word", tile, got=tokens[tile])]
    return issues


def _predicate_choice(node, subject, tokens, lex, *, adverb=False):
    if node.joined:
        children = tuple(_predicate_choice(child, subject, tokens, lex, adverb=adverb) for child in node.joined)
        if any(child is None for child in children):
            return None
        return _Choice(replace(children[0].phrase, end=node.end),
                       list(node.join_issues) + [i for c in children for i in c.issues],
                       adjectives=tuple(a for c in children for a in c.adjectives), joined=children)
    tile = node.adjective_tiles[0]
    got = tokens[tile].casefold()
    comparison = node.comparison
    if adverb and node.marker == "wie" and got == "lange" and not comparison:
        return _Choice(Phrase(node.start, node.end, "adverb", "wie lange"), [])
    degree = ("superlative" if node.marker == "am" and not comparison else
              "comparative" if comparison and node.marker != "so" else "positive")
    if adverb and not node.marker and not comparison and any(
            a.adverb_only and got == a.comparative.casefold() for a, _ in lex.adjective_forms[got]):
        degree = "comparative"
    error_tile = node.start if node.marker == "am" and comparison else tile
    error_got = " ".join(tokens[node.start:tile + 1]) if error_tile != tile else tokens[tile]
    alternatives = []
    for adjective, reading_degree in lex.adjective_forms[got]:
        if (adjective.adverb_only and not adverb) or reading_degree != degree:
            continue
        expected = adjective.form(degree, "en" if degree == "superlative" else "")
        issues = []
        if got != expected.casefold() or (node.marker == "am" and comparison):
            group = ("adjective_ending" if degree == "positive" and not (
                node.marker == "so" and got == adjective.comparative.casefold()) else "comparative_form")
            issues.append(_issue(group, error_tile, expected, got=error_got,
                                 det="sein/werden", noun=subject.phrase.lemma,
                                 gender="pl" if subject.phrase.number == "pl" else subject.phrase.gender or "n",
                                 case="nom", declension="predicative"))
        alternatives.append((issues, adjective.lemma))
    if not alternatives:
        # The context determines the degree: bare predicates are positive, am marks a superlative.
        for adjective, reading_degree in lex.adjective_forms[got]:
            if adverb or not adjective.adverb_only:
                expected = adjective.form(degree, "en" if degree == "superlative" else "")
                if not node.marker and not comparison and reading_degree == "superlative":
                    expected = "am " + adjective.form("superlative", "en")
                alternatives.append(([_issue("comparative_form", error_tile, expected, got=error_got)], adjective.lemma))
    if not alternatives:
        return None
    issues, lemma = min(alternatives, key=lambda entry: _score(entry[0]))
    if comparison:
        connector = "wie" if node.marker == "so" else "als"
        if comparison.marker != connector:
            issues = issues + [_issue("comparison_word", comparison.start, connector,
                                      got=tokens[comparison.start])]
        choices = _np_choices(comparison, "nom", "comparison", "sein/werden", tokens, lex)
        if choices:
            issues = issues + min(choices, key=lambda c: _score(c.issues)).issues
        else:
            issues = issues + [_issue("missing_element", comparison.start, "Nominativ", "goal")]
    return _Choice(Phrase(node.start, node.end, "adverb" if adverb else "adjective", lemma), issues, adjectives=(lemma,))


def _np_choices(node, case, role, verb, tokens, lex, context=None):
    if node.joined:
        groups = [_np_choices(child, case, role, verb, tokens, lex, context) for child in node.joined]
        if any(not group for group in groups):
            return []
        children = tuple(min(group, key=lambda c: _score(c.issues)) for group in groups)
        person = 3 if any(c.person == 0 for c in children) else 4 if any(c.person == 1 for c in children) else 5
        return [_Choice(Phrase(node.start, node.end, role, " + ".join(c.phrase.lemma for c in children),
                               case, number="pl", prep=node.prep),
                        list(node.join_issues) + [i for c in children for i in c.issues], person,
                        adjectives=tuple(a for c in children for a in c.adjectives), joined=children)]
    context = dict(context or {})
    prefix_genitive = node.gen is not None and node.gen.start < node.head_tile
    template = context.pop("template", "subject_case" if role == "subject" else "object_case")
    choices = []
    amount = _quantity_value(tokens[node.number_tile], lex) if node.number_tile is not None else None
    quantifier = node.definite_both or any(k in ("all", "some", "both") for k, *_ in DETERMINERS.get(node.det, ()))
    distributive = any(k == "each" for k, *_ in DETERMINERS.get(node.det, ()))
    quantity_plural = quantifier or (amount is not None and amount != 1) or any(
        tokens[t].casefold() in ("viele", "vielen", "vieler", "wenige", "wenigen", "weniger")
        and any(degree == "positive" for _, degree in lex.adjective_forms[tokens[t].casefold()])
        for t in node.adjective_tiles)
    readings = tuple(
        replace(r, number="pl", person=5) if quantity_plural and r.noun and not r.noun.mass and r.noun.plural
        else replace(r, number="sg", person=2) if (amount == 1 or distributive) and r.noun and not r.noun.plural_only
        else r for r in node.readings)
    for reading in dict.fromkeys(readings):
        if reading.lemma in ("das", "dies") and (role != "subject" or verb != "sein" and reading.number == "pl"):
            continue
        if case == "gen" and not reading.noun:
            continue
        issues = []
        gender = "pl" if reading.number == "pl" else reading.gender
        kinds = [("number", node.det)] if amount is not None and node.det_tile == node.number_tile else [(None, None)] if node.det is None else list(dict.fromkeys(
            (kind, stem) for kind, stem, _, _ in DETERMINERS[node.det]))
        for kind, stem in kinds:
            current = list(issues)
            def case_error(tile, expected, got):
                return _issue("relative_pronoun" if reading.relative else "wrong_case" if reading.noun else "pronoun_case", tile, expected,
                              "relative_pronoun" if reading.relative else template, verb=verb, case=case, got=got, **context)
            if reading.noun:
                noun = reading.noun
                if node.definite_both:
                    both_tile = node.det_tile + 1
                    if tokens[both_tile].casefold() != "beiden":
                        current.append(_issue("adjective_ending", both_tile, "beiden", got=tokens[both_tile],
                                              noun=noun.lemma, gender="pl", case=case, det=node.det, declension="weak"))
                if (kind is None and not node.contraction and not prefix_genitive and reading.number == "sg" and not noun.mass
                        and not (role != "subject" and verb in noun.bare_after)
                        and not (case == "gen" and node.adjective_tiles)):
                    current.append(_issue("missing_element", node.head_tile, DEFINITE[gender][tuple(CASES).index(case)],
                                          "article", noun=noun.lemma))
                if kind and kind != "number":
                    unlicensed_number = (kind in ("indef", "each") and reading.number == "pl"
                                         or kind in ("all", "some", "both") and reading.number != "pl")
                    expected = (DEFINITE[gender][tuple(CASES).index(case)]
                                if unlicensed_number and kind in ("indef", "each") else
                                _det_form(stem, kind, gender, case))
                    if node.det != expected or unlicensed_number:
                        got = tokens[node.det_tile]
                        same_gender = any(k == kind and s == stem and g == gender
                                          for k, s, g, _ in DETERMINERS[node.det])
                        if node.contraction:
                            expected = next((form for form, row in lex.contractions.items()
                                             if row["prep"] == node.prep and row["article"] == expected),
                                            f"{node.prep} {expected}")
                        if same_gender:
                            issue = case_error(node.det_tile, expected, got)
                            if kind == "neg":
                                issue = replace(issue, group="wrong_article")
                            if role == "subject":
                                issue = _issue(issue.group, node.det_tile, expected, "subject_article",
                                               noun=noun.lemma, gender=gender, case=case, got=got)
                            current.append(issue)
                        else:
                            current.append(_issue("wrong_article", node.det_tile, expected, noun=noun.lemma,
                                                  gender=gender, got=got))
                expected_noun = noun.form(case, reading.number)
                accepted = noun.genitive if case == "gen" and reading.number == "sg" else (expected_noun,)
                if tokens[node.head_tile] not in (accepted or (expected_noun,)):
                    current.append(_issue("genitive_ending", node.head_tile, expected_noun,
                                          noun=noun.lemma, got=tokens[node.head_tile])
                                   if case == "gen" and reading.number == "sg" and (
                                       noun.personal_name or noun.gender in ("m", "n")) else
                                   _issue("wrong_case", node.head_tile, expected_noun,
                                          "plural_form" if quantity_plural and tokens[node.head_tile] == noun.lemma and reading.number == "pl" else
                                          "dat_plural_n" if reading.number == "pl" and case == "dat" else "weak_noun" if noun.oblique and reading.number == "sg" and case != "nom" else template,
                                          noun=noun.lemma, verb=verb, case=case, got=tokens[node.head_tile], **context))
                current += _attributive_issues(node, noun, reading.number, kind, case, tokens, lex)
            else:
                expected = reading.forms[tuple(CASES).index(case)]
                got = tokens[node.head_tile]
                optional_ending = reading.lemma == "jemand" and got.casefold() == "jemand"
                if not optional_ending and (got != expected if reading.lemma == "Sie" else
                                            got.casefold() != expected.casefold()):
                    current.append(case_error(node.head_tile, expected, tokens[node.head_tile]))
            phrase = Phrase(node.start, node.gen.start if node.gen and not prefix_genitive else node.end, role, reading.lemma, case,
                            reading.gender, reading.number, node.prep)
            genitives = (_np_choices(node.gen, "gen", "genitive", verb, tokens, lex,
                                     {"template": "genitive_case"}) if node.gen else [None])
            for gen in genitives:
                choices.append(_Choice(phrase, current + (gen.issues if gen else []), reading.person, kind,
                                       tuple(a.lemma for tile in node.adjective_tiles
                                             for a, _ in lex.adjective_forms[tokens[tile].casefold()]), gen,
                                       quantity=tokens[node.number_tile].casefold() if node.number_tile is not None else None))
    return choices


def _pp_compatible(node, slot, lex):
    if node.joined:
        return all(_pp_compatible(child, slot, lex) for child in node.joined)
    if node.fixed_role:
        return slot.get("role") == node.fixed_role
    if "prep" in slot:
        return node.prep == slot["prep"]
    role = lex.roles[slot["role"]]
    return lex.prepositions[node.prep.casefold()]["case"] == "wechsel" or node.prep in role["also"]


def _pp_choice(node, slot, verb, tokens, lex):
    if node.joined:
        children = tuple(_pp_choice(child, slot, verb, tokens, lex) for child in node.joined)
        roles = [{role for role in lex.roles if _pp_compatible(child, {"role": role}, lex)
                  and (child.prep is None or lex.prepositions[child.prep.casefold()]["case"] != "wechsel"
                       or choice.phrase.case == lex.roles[role]["wechsel"])}
                 for child, choice in zip(node.joined, children)]
        roles = [r or {"prep:" + (child.prep or child.fixed_role or "")} for r, child in zip(roles, node.joined)]
        errors = list(node.join_issues) + [i for c in children for i in c.issues]
        if not slot and not set.intersection(*roles):
            errors.append(_issue("extra_word", node.joined[1].start, got=tokens[node.joined[1].start]))
        return _Choice(replace(children[0].phrase, end=node.end), errors, joined=children)
    if node.fixed_role:
        return _Choice(Phrase(node.start, node.end, "pp", node.lemma, "dat", number="sg"), [])
    prep_case = lex.prepositions[node.prep.casefold()]["case"]
    fixed = slot is not None and "prep" in slot
    case = (slot["case"] if fixed else
            lex.roles[slot["role"]]["wechsel"] if slot and prep_case == "wechsel" else
            "dat" if prep_case == "wechsel" else prep_case)
    context = {"template": "pp_genitive_case" if prep_case == "gen" else "fixed_case" if fixed else "pp_case",
               "prep": slot["prep"] if fixed else node.prep}
    choices = _np_choices(node, case, "pp", verb, tokens, lex, context)
    if not choices:
        return _Choice(Phrase(node.start, node.end, "pp", node.prep, case, prep=node.prep),
                       [_issue("missing_element", node.start, node.prep, "goal")])
    choice = min(choices, key=lambda c: _score(c.issues))
    if fixed and node.prep != slot["prep"]:
        choice.issues.append(_issue("wrong_preposition", node.start, slot["prep"], verb=verb, got=node.prep))
    return choice


HABIT_REPAIRS = {"wrong_case", "pronoun_case", "wrong_article", "adjective_ending"}
WAITING_PLACES = {"Bahnsteig", "Balkon", "Hof", "Markt", "Parkplatz", "Platz", "Straße", "Terrasse"}
GO_ACTIVITIES = {"einkaufen", "essen", "joggen", "laufen", "schwimmen", "spazieren", "tanzen"}
TEMPERATURE_PREDICATES = {"heiß", "kalt", "warm"}


def _prefer_familiar_repair(choices, spec, goal, habits):
    def cost(choice):
        return len(choice.issues), spec is not None and not _matches(choice, spec)

    standard = min(choices, key=lambda c: (cost(c), _score(c.issues)))
    if not standard.issues or any(i.group not in HABIT_REPAIRS for i in standard.issues):
        return choices
    focus = (goal or {}).get("focus", ())
    quiet = (goal or {}).get("quiet", ())
    primary = _ordered(standard.issues, goal)[0].group
    alternatives = []
    preferred = []
    for choice in choices:
        if (choice.phrase.lemma != standard.phrase.lemma or cost(choice) != cost(standard)
                or any(i.group not in HABIT_REPAIRS for i in choice.issues)):
            alternatives.append(choice)
            continue
        group = _ordered(choice.issues, goal)[0].group
        if (group in habits and (group in focus) == (primary in focus)
                and (group in quiet) == (primary in quiet)):
            preferred.append(choice)
        elif (group in focus) != (primary in focus) or (group in quiet) != (primary in quiet):
            alternatives.append(choice)
    return preferred + alternatives if preferred else choices


def _assign(nodes, subject_index, subject, frame, verb, tokens, lex, goal, *, require_object=False, habit_groups=()):
    """DP over occupied slots: O(nodes * slots * 2**slots), not a reading product."""
    slots = [(role, frame[role]) for role in ("obj", "obj2") if role in frame]
    slots += [("pp", pp) for pp in frame.get("pps", [])]
    if frame.get("adjective"):
        slots.append(("adjective", None))
    if verb.get("reflexive"):
        slots.append(("reflexive", verb["reflexive"]))
    object_goals = {role: goal[key] for key, role in (("obj", "object"), ("obj2", "object2"))
                    if goal and key in goal}
    habits = HABIT_REPAIRS.intersection(habit_groups)

    def state_score(state):
        errors, selected = state
        # Among equally small repairs, keep the objects in the roles named by the exercise.
        mismatches = sum(not _matches(c, object_goals[c.phrase.role]) for c in selected
                         if c.phrase.role in object_goals)
        return len(errors), mismatches, _score(errors)

    states = {0: ([], [])}
    for index, node in enumerate(nodes):
        if index == subject_index or any(n.comparison is node for n in nodes):
            continue
        next_states = {}
        for mask, (issues, choices) in states.items():
            alternatives = []
            is_calendar = frame.get("calendar") and (node.kind == "calendar" or node.lemma in WEEKDAYS)
            if is_calendar:
                for j, (role, _) in enumerate(slots):
                    if role == "obj" and not mask & (1 << j):
                        alternatives.append((mask | (1 << j), _Choice(
                            Phrase(node.start, node.end, "object",
                                   node.lemma.capitalize() if node.kind == "adverb" else node.lemma,
                                   "nom", number="sg"),
                            list(node.join_issues))))
            elif node.kind == "adverb":
                children = tuple(_Choice(Phrase(n.start, n.end, "adverb", n.lemma), []) for n in node.joined)
                alternatives.append((mask, _Choice(Phrase(node.start, node.end, "adverb", node.lemma), list(node.join_issues), joined=children)))
                if node.lemma in ("ein bisschen", "mehr"):
                    for j, (role, case) in enumerate(slots):
                        if role == "obj" and not mask & (1 << j):
                            alternatives.append((mask | (1 << j), _Choice(
                                Phrase(node.start, node.end, "object", node.lemma, case), [])))
            elif node.kind == "adjective":
                if verb["lemma"] == "haben" and node.end == node.start + 1 and tokens[node.start].casefold() == "viel":
                    for j, (role, case) in enumerate(slots):
                        if role == "obj" and not mask & (1 << j):
                            alternatives.append((mask | (1 << j), _Choice(
                                Phrase(node.start, node.end, "object", "viel", case), [])))
                for j, (role, _) in enumerate(slots):
                    if role == "adjective" and not mask & (1 << j):
                        choice = _predicate_choice(node, subject, tokens, lex)
                        if choice:
                            alternatives.append((mask | (1 << j), choice))
                surface = tokens[node.adjective_tiles[0]].casefold()
                if (verb["lemma"] not in ("sein", "werden") or
                        any(n.kind == "pp" or (n.kind == "adjective" and n is not node) for n in nodes)):
                    choice = _predicate_choice(node, subject, tokens, lex, adverb=True)
                    if choice:
                        alternatives.append((mask, choice))
                if surface in lex.adverbs and not node.marker and not node.comparison and (
                        verb["lemma"] not in ("sein", "werden") or
                        any(n.kind == "pp" for n in nodes)):
                    alternatives.append((mask, _Choice(Phrase(node.start, node.end, "adverb", surface), [])))
            elif node.kind == "pp":
                compatible = [j for j, (role, slot) in enumerate(slots)
                              if role == "pp" and not mask & (1 << j) and _pp_compatible(node, slot, lex)]
                for j, (role, slot) in enumerate(slots):
                    if role != "pp" or mask & (1 << j):
                        continue
                    if j in compatible or (not compatible and "prep" in slot and not node.fixed_role):
                        alternatives.append((mask | (1 << j), _pp_choice(node, slot, verb["lemma"], tokens, lex)))
                # A matching frame owns the case unless auf names an ordinary waiting spot.
                waiting_place = verb["lemma"] == "warten" and node.prep == "auf" and any(
                    r.lemma in WAITING_PLACES for r in node.readings)
                if not compatible or waiting_place:
                    # shortcut: only transport targets of warten + für are unambiguous here;
                    # other free PPs (including a human beneficiary) need no inferred intention.
                    wrong_wait_target = (verb["lemma"] == "warten" and node.prep == "für"
                                         and any(r.lemma in ("Bus", "Zug", "Taxi", "Straßenbahn", "U-Bahn", "S-Bahn")
                                                 for r in node.readings))
                    occupied_wait_target = (verb["lemma"] == "warten" and node.prep == "auf"
                                            and not waiting_place and not compatible)
                    if not wrong_wait_target and not occupied_wait_target:
                        alternatives.append((mask, _pp_choice(node, None, verb["lemma"], tokens, lex)))
            elif node.kind == "np":
                for j, (role, slot) in enumerate(slots):
                    if mask & (1 << j):
                        continue
                    if role in ("obj", "obj2"):
                        if node.readings and node.readings[0].lemma in WORK_PHRASES and not (
                                verb["lemma"] == "haben" or verb["lemma"] == "geben" and subject.phrase.lemma == "es"):
                            continue
                        context = {"template": "temperature_case"} if verb["lemma"] == "sein" and slot == "dat" else None
                        choices_for_slot = _np_choices(node, slot, "object" if role == "obj" else "object2",
                                                       verb["lemma"], tokens, lex, context)
                        if habits and len(choices_for_slot) > 1:
                            choices_for_slot = _prefer_familiar_repair(
                                choices_for_slot, (goal or {}).get(role), goal, habits)
                        for choice in choices_for_slot:
                            alternatives.append((mask | (1 << j), choice))
                    elif role == "reflexive" and node.det is None and not any(r.noun for r in node.readings):
                        expected = REFLEXIVES[slot][subject.person]
                        got = tokens[node.head_tile]
                        errors = [] if got.casefold() == expected else [
                            _issue("wrong_case", node.head_tile, expected, "object_case",
                                   verb=verb["lemma"], case=slot, got=got)]
                        alternatives.append((mask | (1 << j), _Choice(
                            Phrase(node.start, node.end, "reflexive", "sich", slot,
                                   number=subject.phrase.number), errors)))
                    elif role == "pp" and "prep" in slot:
                        for choice in _np_choices(node, slot["case"], "pp", verb["lemma"], tokens, lex,
                                                  {"template": "fixed_case", "prep": slot["prep"]}):
                            choice.issues.append(_issue("missing_element", node.start, slot["prep"], "preposition",
                                                        verb=verb["lemma"], prep=slot["prep"], case=slot["case"]))
                            alternatives.append((mask | (1 << j), choice))
            if not alternatives:
                # No slot or adjunct can take this phrase: it is a tile too many, not a meaning error.
                alternatives.append((mask, _Choice(Phrase(node.start, node.end, "object", node.lemma),
                                                   [_issue("extra_word", node.start, None,
                                                           got=" ".join(tokens[node.start:node.end]))])))
            for new_mask, choice in alternatives:
                candidate = (issues + choice.issues, choices + [choice])
                if new_mask not in next_states or state_score(candidate) < state_score(next_states[new_mask]):
                    next_states[new_mask] = candidate
        states = next_states
    candidates = []
    for mask, (issues, choices) in states.items():
        if require_object and not any(c.phrase.role in ("object", "object2") for c in choices):
            issues = issues + [_issue("missing_element", template="object_required", verb=verb["lemma"])]
        for j, (role, case) in enumerate(slots):
            if role == "reflexive" and not mask & (1 << j):
                issues = issues + [_issue("missing_element", None, REFLEXIVES[case][subject.person],
                                          "reflexive", verb=verb["lemma"])]
        candidates.append((issues, choices))
    return min(candidates, key=lambda c: _score(c[0]))


def _hint(spec, case, lex):
    if isinstance(spec, list):
        return " und ".join(_hint(item, case, lex) for item in spec)
    if isinstance(spec, dict) and "pronoun" in spec:
        return spec["pronoun"]
    if isinstance(spec, str):
        return spec
    if "phrase" in spec:
        return spec["phrase"]
    noun = lex.nouns[spec["noun"]]
    kind = spec.get("det", "def")
    stem = {"indef": "ein", "neg": "kein", "poss": "mein", "demonstrative": "dies",
            "all": "all", "some": "einig", "both": "beid", "each": "jed"}.get(kind, "der")
    quantity = spec.get("quantity")
    number = spec.get("number", "pl" if quantity and number_value(quantity, lex) != 1 and not noun.mass else "sg")
    gender = "pl" if noun.plural_only or number == "pl" else noun.gender
    if kind in ("indef", "each") and gender == "pl":
        stem = "der"
    article = _det_form(stem, "def" if stem == "der" else kind, gender, case)
    if noun.personal_name:
        return noun.form(case, number)
    if "gen" in spec and lex.nouns[spec["gen"]["noun"]].personal_name:
        return f"{_hint(spec['gen'], 'gen', lex)} {noun.form(case, number)}"
    hint = f"{quantity or article} {noun.form(case, number)}"
    return hint + " " + _hint(spec["gen"], "gen", lex) if "gen" in spec else hint


def _same_quantity(got, expected):
    if got == expected:
        return True
    lex = load_lexicon()
    return got is not None and number_value(got, lex) == number_value(expected, lex)


def _matches(choice, spec):
    if isinstance(spec, list):
        return len(choice.joined) == len(spec) and all(_matches(c, s) for c, s in zip(choice.joined, spec))
    if isinstance(spec, dict) and "pronoun" in spec:
        if "number" in spec and (choice.joined or choice.phrase.number != spec["number"]):
            return False
        return choice.phrase.case == spec.get("case", choice.phrase.case) and _matches(choice, spec["pronoun"])
    if choice.joined:
        return any(_matches(c, spec) for c in choice.joined)
    if isinstance(spec, str):
        # Pronoun goals may use an inflected form, e.g. obj: dich.
        if spec in ("Sie", "Ihnen"):
            return choice.phrase.lemma == "Sie"
        readings = _pronouns(spec)
        case_index = tuple(CASES).index(choice.phrase.case) if choice.phrase.case in CASES else 0
        lemmas = {r.lemma for r in readings if r.forms[case_index].casefold() == spec.casefold()}
        lemmas = lemmas or {r.lemma for r in readings} or {spec}
        return choice.phrase.lemma in lemmas
    return (choice.phrase.lemma == spec.get("noun", spec.get("phrase"))
            and ("adjective" not in spec or spec["adjective"] in choice.adjectives)
            and ("case" not in spec or spec["case"] == choice.phrase.case)
            and ("number" not in spec or spec["number"] == choice.phrase.number)
            and ("quantity" not in spec or _same_quantity(choice.quantity, spec["quantity"]))
            and (spec.get("det", "any") == "any" or choice.det_kind == spec["det"])
            and ("gen" not in spec or choice.gen is not None and _matches(choice.gen, spec["gen"])))


def _goal_issues(goal, choices, main, modal, finite_index, frame, lex, tense, polite=False, tokens=()):
    issues = []
    activity = main if modal == "gehen" else None
    if activity:
        main, modal = modal, None
    if goal.get("activity", activity) != activity:
        issues.append(_issue("wrong_meaning", finite_index))
    if goal.get("tense", tense) != tense:
        issues.append(_issue("wrong_meaning", finite_index, template="past_tense" if goal.get("tense") == "past" else "wrong_meaning"))
    if goal.get("polite") and not polite:
        issues.append(_issue("wrong_meaning", finite_index, template="polite_form"))
    for role, phrase_role in (("subj", "subject"), ("obj", "object"), ("obj2", "object2")):
        if role not in goal:
            continue
        found = next((c for c in choices if c.phrase.role == phrase_role), None)
        if found is None:
            case = "nom" if role == "subj" else frame.get(role, "akk")
            issues.append(_issue("missing_element", None, _hint(goal[role], case, lex), "goal"))
        elif not _matches(found, goal[role]):
            spec = goal[role]
            if (isinstance(spec, dict) and "quantity" in spec
                    and found.phrase.lemma == spec.get("noun") and not _same_quantity(found.quantity, spec["quantity"])):
                issues.append(_issue("wrong_meaning", found.phrase.start, template="quantity_goal"))
                continue
            if (role == "subj" and isinstance(spec, dict) and spec.get("pronoun") == "sie"
                    and spec.get("number") in ("sg", "pl") and found.phrase.lemma == "sie"):
                issues.append(_issue("wrong_meaning", finite_index,
                                     template="sie_singular" if spec["number"] == "sg" else "sie_plural"))
                continue
            address = role == "subj" and goal[role] in ("du", "ihr", "Sie") and (found.phrase.lemma in ("du", "ihr", "Sie") or (found.phrase.lemma == "sie" and found.phrase.number == "pl"
                                                                                  and tokens[found.phrase.start] == "Sie"))
            issues.append(_issue("wrong_meaning", found.phrase.start,
                                 template="address" if address else "wrong_meaning", person=goal[role]))
    if goal.get("verb", main) != main:
        if modal is None and lex.verbs[main].get("modal") and goal.get("modal") == main:
            issues.append(_issue("missing_element", None, goal["verb"], "goal"))
        else:
            issues.append(_issue("wrong_meaning", finite_index))
    elif goal.get("modal", modal) != modal:
        issues.append(_issue("wrong_meaning", finite_index))
    adjective_choices = choices + [c.gen for c in choices if c.gen]
    if "adjective" in goal and not any(goal["adjective"] in c.adjectives for c in adjective_choices):
        issues.append(_issue("wrong_meaning", next((c.phrase.start for c in adjective_choices if c.adjectives), finite_index)))
    pps = [c for c in choices if c.phrase.role == "pp"]
    for spec in goal.get("pps", []):
        exact = next((c for c in pps if _matches(c, spec) and c.phrase.prep == spec.get("prep")), None)
        if exact is not None:
            pps.remove(exact)
            continue
        same_role = next((c for c in pps if c.phrase.prep == spec.get("prep")), None)
        if same_role is None and pps:
            same_role = pps[0]
        if same_role:
            if (same_role.phrase.prep != spec.get("prep")
                    and any(pp.get("prep") == spec.get("prep") for pp in frame.get("pps", [])
                            if "prep" in pp)):
                issues.append(_issue("wrong_preposition", same_role.phrase.start, spec["prep"],
                                     verb=main, got=same_role.phrase.prep))
            else:
                issues.append(_issue("wrong_meaning", same_role.phrase.start))
            pps.remove(same_role)
        else:
            prep = spec.get("prep")
            case = spec.get("case") or (lex.prepositions[prep.casefold()]["case"] if prep else "dat")
            if case == "wechsel":
                fixed = next((pp for pp in frame.get("pps", []) if pp.get("prep") == prep), None)
                role = next((pp["role"] for pp in frame.get("pps", []) if "role" in pp), "place")
                case = fixed["case"] if fixed else lex.roles[role]["wechsel"]
            hint = _hint(spec, case, lex)
            issues.append(_issue("missing_element", None, f"{prep} {hint}" if prep else hint, "goal"))
    for adverb in goal.get("adverbs", []):
        if not any(c.phrase.role == "adverb" and c.phrase.lemma == adverb.casefold()
                   or c.phrase.role == "adjective" and adverb in INTENSIFIERS and any(
                       t.casefold() == adverb for t in tokens[c.phrase.start:c.phrase.end - 1]) for c in choices):
            issues.append(_issue("missing_element", None, adverb, "goal"))
    return issues


def _goal_frames(verb, goal):
    """A goal that names a preposition the verb fixes (freuen auf) selects that frame, so a wrong case
    cannot slip through as a free place adjunct under another frame (freuen über)."""
    frames = verb["frames"] or [{}]
    if verb["lemma"] in ("sein", "werden"):
        frames = frames + [{"obj": "nom"}]
    named_objects = {role for role in ("obj", "obj2") if goal and role in goal}
    if named_objects:
        frames = [f for f in frames if named_objects <= f.keys()] or frames
    wanted = {spec.get("prep") for spec in (goal or {}).get("pps", [])} - {None}
    fixed = [f for f in frames if wanted & {pp.get("prep") for pp in f.get("pps", [])}]
    return fixed or frames


def _analyses(tokens, lex, goal, subordinate=False, fronted=False, relative=None, question=None, habit_groups=()):
    participles = {}
    for lemma, verb in lex.verbs.items():
        if verb["participle"]:
            participles.setdefault(verb["participle"].casefold(), []).append(lemma)
    for finite_index, surface in enumerate(tokens):
        finite_readings = list(lex.verb_forms.get(surface.casefold(), ()))
        finite_readings += [lemma for lemma, forms in PAST.items() if surface.casefold() in forms]
        if subordinate:
            finite_readings += [lemma for lemma, v in lex.verbs.items() if v.get("particle")
                                and surface.casefold() in [v["particle"] + f for f in v["present"]]]
        for finite_lemma in dict.fromkeys(finite_readings):
            finite = lex.verbs[finite_lemma]
            joined = subordinate and finite.get("particle") and surface.casefold() in [
                finite["particle"] + f for f in finite["present"]]
            target = lex.verbs.get(goal.get("verb"), {}) if goal else {}
            if (target.get("particle") and not finite.get("modal") and finite_lemma != goal["verb"]
                    and surface.casefold() in [f.casefold() for f in target["present"]]
                    and target["particle"] not in [t.casefold() for t in tokens]):
                # Only a goal can distinguish "kaufe" from an intended "kaufe ... ein".
                continue
            past = surface.casefold() in PAST.get(finite_lemma, ())
            polite = surface.casefold() in finite.get("polite", ())
            polite_modal = polite and finite_lemma == "werden"
            if not joined and not past and not polite and surface.casefold() not in [f.casefold() for f in finite["present"]]:
                # An infinitive in the finite slot is still correctable to the subject's form.
                if surface.casefold() != finite_lemma.casefold():
                    continue
            mains = [(None, finite_lemma, "past" if past else "present")]
            if finite.get("modal") or polite_modal or finite_lemma == "gehen":
                other_verbs = [(i, lemma) for i, token in enumerate(tokens) if i != finite_index
                               for lemma in lex.verb_forms.get(token.casefold(), ())
                               if not lex.verbs[lemma].get("modal")
                               and (finite_lemma != "gehen" or lemma in GO_ACTIVITIES)]
                if finite_lemma == "gehen" and other_verbs:
                    mains = []
                mains += [(i, lemma, "past" if past else "present") for i, lemma in other_verbs]
            if finite_lemma in ("haben", "sein") and not past and not polite:
                # An authored participle belongs to the auxiliary's bracket, not an extra noun tile.
                if any(i != finite_index and token == token.lower() and token in participles
                       for i, token in enumerate(tokens)):
                    mains = []
                for i, token in enumerate(tokens):
                    if i == finite_index:
                        continue
                    readings = set(participles.get(token.casefold(), ()))
                    if token.casefold() in lex.verbs:
                        readings.add(token.casefold())
                    else:
                        readings.update(lemma for lemma in lex.verb_forms.get(token.casefold(), ())
                                        if not lex.verbs[lemma].get("particle")
                                        or (goal and goal.get("verb") == lemma))
                    mains += [(i, lemma, "perfekt") for lemma in sorted(readings)
                              if lex.verbs[lemma]["participle"]]
            for infinitive_index, main_lemma, tense in mains:
                main = lex.verbs[main_lemma]
                particle = main.get("particle") if infinitive_index is None and not joined else None
                particle_indices = [i for i, token in enumerate(tokens)
                                    if i != finite_index and token.casefold() == particle] if particle else []
                if particle_indices:
                    endings = particle_indices
                elif particle:
                    # A shared finite form without a particle identifies its ordinary base verb.
                    base_exists = any(not lex.verbs[v].get("particle") for v in lex.verb_forms[surface.casefold()])
                    if base_exists and (not goal or goal.get("verb") != main_lemma):
                        continue
                    endings = [None]
                else:
                    endings = [None]
                for particle_index in endings:
                    removed = {i for i in (finite_index, infinitive_index, particle_index) if i is not None}
                    extra_zu = {i for i, t in enumerate(tokens) if t.casefold() == "zu" and
                                infinitive_index is not None and finite.get("modal") and
                                (i == infinitive_index - 1 or i == len(tokens) - 1)}
                    removed |= extra_zu
                    for nodes, split_clock in _clause_parses(tokens, removed, lex, relative):
                        common = [_issue("zu_infinitive", i, main_lemma, got="zu") for i in extra_zu]
                        if polite_modal and infinitive_index is None:
                            common.append(_issue("verb_position", finite_index, template="end", got=surface))
                        if polite and ((finite_lemma == "können" and not question) or
                                       (finite_lemma in ("haben", "werden") and not any(t.casefold() == "gern" for t in tokens)) or
                                       (finite_lemma == "sein" and (subordinate or not any(t.casefold() in ("das", "es", "dies") for t in tokens)))):
                            common.append(_issue("wrong_meaning", finite_index, template="polite_scope"))
                        before_finite = sum(node.end <= finite_index and node.lemma != "nicht" for node in nodes)
                        if tense == "perfekt" and infinitive_index < finite_index:
                            before_finite += 1
                        if subordinate and finite_index != len(tokens) - 1:
                            common.append(_issue("sub_verb_position", finite_index, got=surface))
                        elif not subordinate:
                            wrong_position = (finite_index != 0 if fronted or question == "yesno" else before_finite != 1)
                            if question == "w":
                                wrong_position |= not any(n.start == 0 and n.end == finite_index
                                                          for n in nodes) or not _is_w_start(tokens, lex)
                            if wrong_position:
                                common.append(_issue("verb_position", finite_index, None,
                                                     "question_position" if question else "v2", got=surface))
                        if subordinate and particle:
                            common.append(_issue("split_particle_in_sub", finite_index,
                                                 particle + surface.casefold()))
                        elif particle and particle_index is None:
                            common.append(_issue("missing_element", None, particle, "particle", verb=main_lemma, particle=particle))
                        for end_index in (particle_index, infinitive_index):
                            expected_end = len(tokens) - (2 if subordinate else 1)
                            if subordinate and finite.get("modal") and finite_index != len(tokens) - 1:
                                # Moving the modal to the end shifts the infinitive's slot too.
                                expected_end = len(tokens) - 1
                            negation_after_end = (not subordinate and tokens[-1].casefold() == "nicht"
                                                  and end_index == len(tokens) - 2)
                            adverb_after_end = (not subordinate and tokens[-1].casefold() in ("auch", "schon")
                                                and end_index == len(tokens) - 2)
                            if (end_index is not None and end_index != expected_end
                                    and not (subordinate and particle) and not negation_after_end and not adverb_after_end):
                                common.append(_issue("participle_position" if tense == "perfekt" else "verb_position",
                                                     end_index, None, "participle_position" if tense == "perfekt" else "end",
                                                     got=tokens[end_index]))
                        if tense == "perfekt":
                            if finite_lemma != main["aux"]:
                                common.append(_issue("wrong_auxiliary", finite_index, main["aux"],
                                                     verb=main_lemma, got=finite_lemma))
                            if tokens[infinitive_index].casefold() != main["participle"].casefold():
                                common.append(_issue("participle_form", infinitive_index, main["participle"],
                                                     got=tokens[infinitive_index]))
                        elif infinitive_index is not None and tokens[infinitive_index].casefold() != main_lemma.casefold():
                            common.append(_issue("wrong_conjugation", infinitive_index, main_lemma, "infinitive",
                                                 got=tokens[infinitive_index]))
                        subjects = [(i, choice) for i, node in enumerate(nodes) if node.kind == "np"
                                    for choice in _np_choices(node, "nom", "subject", main_lemma, tokens, lex)]
                        calendar = (main_lemma == "sein"
                                    and sum(n.kind == "calendar" or n.lemma in WEEKDAYS for n in nodes) == 1)
                        if calendar and not subjects and any(n.lemma in DATE_REFERENCE for n in nodes):
                            subjects = [(-1, _Choice(Phrase(0, 0, "subject", "es", "nom", number="sg"), [], 2))]
                        temperature = main_lemma == "sein" and any(
                            adjective.lemma in TEMPERATURE_PREDICATES
                            for node in nodes if node.kind == "adjective"
                            for adjective, _ in lex.adjective_forms[tokens[node.adjective_tiles[0]].casefold()])
                        if (temperature and any(node.kind == "np" for node in nodes)
                                and not any(not subject.issues for _, subject in subjects)):
                            # Mir ist kalt has dative experiencer and third-person agreement.
                            impersonal = (-1, _Choice(Phrase(0, 0, "subject", "es", "nom", number="sg"), [], 2))
                            has_dative = any(not choice.issues
                                             for node in nodes if node.kind == "np"
                                             for choice in _np_choices(node, "dat", "object", main_lemma, tokens, lex))
                            subjects = [impersonal] if has_dative else [*subjects, impersonal]
                        if past and finite_lemma == "geben" and any(
                                c.phrase.lemma == "es" and c.phrase.start in (0, finite_index + 1)
                                for _, c in subjects):
                            # In es gab, a following noun is the accusative object, not a
                            # cheaper nominative subject with es reassigned as its object.
                            subjects = [(i, c) for i, c in subjects
                                        if c.phrase.lemma not in lex.nouns or c.phrase.start < finite_index]
                        if not subjects:
                            subjects = [(-1, _Choice(Phrase(0, 0, "subject", "ich", "nom", number="sg"),
                                                     [_issue("missing_element", None, None, "subject")], 0))]
                        for subject_index, subject in subjects:
                            agreement = []
                            expected = (PAST[finite_lemma] if past else finite["polite"] if polite else finite["present"])[subject.person]
                            if joined:
                                expected = finite["particle"] + expected
                            if surface.casefold() != expected.casefold():
                                label = " ".join(tokens[subject.phrase.start:subject.phrase.end]) or subject.phrase.lemma
                                agreement.append(_issue("wrong_conjugation", finite_index, expected,
                                                        subj=label, got=surface))
                            if past and finite_lemma == "geben" and subject.phrase.lemma != "es":
                                agreement.append(_issue("wrong_meaning", finite_index, template="es_gab"))
                            frames = [{"obj": "akk"}] if past and finite_lemma == "geben" else _goal_frames(main, goal)
                            if finite_lemma == "gehen" and infinitive_index is not None:
                                frames = [*frames, *({**f, "pps": [*f.get("pps", ()), {"role": "direction"}]}
                                                     for f in frames)]
                            if temperature and subject.phrase.lemma == "es":
                                frames = [*frames, {"obj": "dat", "adjective": True}]
                            if finite_lemma == "geben" and subject.phrase.lemma == "es" and not past:
                                frames = [{"obj": "akk"}, *frames]
                            if main_lemma == "gehen" and subject.phrase.lemma == "es" and any(
                                    t.casefold() in ("wie", "gut", "schlecht", "besser") for t in tokens):
                                frames = [*frames, {"obj": "dat"}]
                            if main_lemma == "tun" and any(t.casefold() in ("weh", "leid") for t in tokens):
                                frames = [*frames, {"obj": "dat"}]
                            if (main_lemma == "sein" and subject.phrase.lemma in ("das", "dies")
                                    and any(i != subject_index and n.kind == "np" and any(r.noun for r in n.readings)
                                            for i, n in enumerate(nodes))):
                                frames = [f for f in frames if f.get("obj") == "nom"]
                            if any(n.kind == "adjective" and any(not a.adverb_only for a, _ in
                                   lex.adjective_forms[tokens[n.adjective_tiles[0]].casefold()]) for n in nodes):
                                # A recognised complement selects its valency frame; another frame must
                                # not replace a correctable adjective with a cheaper extra-word error.
                                frames = [f for f in frames if f.get("adjective")] or frames
                            if any(i != subject_index and n.kind == "np" for i, n in enumerate(nodes)):
                                frames = [f for f in frames if "obj" in f] or frames
                            elif calendar and subject.phrase.lemma in ("es", "das"):
                                frames = [{"obj": "nom", "calendar": True}]
                            for frame in frames:
                                require_object = (not subordinate and main["frames"]
                                        and not (goal or {}).get("obj")
                                        and all("obj" in f for f in main["frames"])
                                        # frei haben is the everyday idiom for having time off.
                                        and not (main_lemma == "haben" and any(
                                            n.kind == "adjective" and tokens[n.adjective_tiles[0]].casefold() == "frei"
                                            for n in nodes))
                                        and not (finite.get("modal") and infinitive_index is None))
                                errors, choices = _assign(nodes, subject_index, subject, frame, main, tokens, lex, goal,
                                                          require_object=require_object, habit_groups=habit_groups)
                                choices = ([subject] if subject_index >= 0 else []) + choices
                                position = []
                                predicate = next((c.phrase for c in choices if c.phrase.role == "object"
                                                  and c.phrase.case == "nom"), None)
                                if (finite_lemma == "sein" and subject.phrase.lemma in ("das", "dies")
                                        and predicate and predicate.number != subject.phrase.number):
                                    expected = (PAST["sein"] if past else finite["polite"] if polite else finite["present"])[
                                        5 if predicate.number == "pl" else 2]
                                    position.append(_issue("wrong_conjugation", finite_index, expected,
                                                           subj=tokens[subject.phrase.start], got=surface))
                                if subordinate and not relative and not question and subject_index >= 0 and subject.phrase.start != 0:
                                    position.append(_issue("verb_position", subject.phrase.start,
                                                           "subject", "goal"))
                                errors = common + position + subject.issues + agreement + errors
                                for n in nodes:
                                    if n.lemma in ("wo", "wohin", "woher"):
                                        roles = {p.get("role") for f in main["frames"] for p in f.get("pps", [])}
                                        roles |= {"origin"} if any(p.get("prep") in ("aus", "von") for f in main["frames"] for p in f.get("pps", [])) else set()
                                        wanted = {"wo": "place", "wohin": "direction", "woher": "origin"}[n.lemma]
                                        if wanted not in roles:
                                            role = next((r for r in ("place", "direction", "origin") if r in roles), "place")
                                            expected = {"place": "wo", "direction": "wohin", "origin": "woher"}[role]
                                            errors += [_issue("question_word", n.start, expected, verb=main_lemma, got=tokens[n.start],
                                                role_vi={"place": "nơi chốn", "direction": "hướng đi", "origin": "nguồn gốc"}[role],
                                                role_en={"place": "a place", "direction": "a destination", "origin": "an origin"}[role])]
                                phrases = [p for c in choices for p in _choice_phrases(c)]
                                phrases.append(Phrase(finite_index, finite_index + 1, "verb", finite_lemma))
                                if infinitive_index is not None:
                                    phrases.append(Phrase(infinitive_index, infinitive_index + 1,
                                                          "participle" if tense == "perfekt" else "infinitive", main_lemma))
                                if particle_index is not None:
                                    phrases.append(Phrase(particle_index, particle_index + 1, "particle", particle))
                                modal = finite_lemma if infinitive_index is not None and tense != "perfekt" else None
                                yield errors, phrases, choices, main_lemma, modal, finite_index, frame, tense, polite, split_clock


INFINITIVE_INTRODUCERS = {"um", "ohne", "statt", "anstatt"}


def _zu_form(verb):
    particle = verb.get("particle", "")
    return particle + "zu" + verb["lemma"][len(particle):] if particle else "zu " + verb["lemma"]


def _check_infinitive(tokens, lex, goal, controller):
    """Reuse NP/PP readings, valency and goal checks with an inherited subject."""
    candidates = []
    person = next((p[1] for p in PRONOUNS if p[0] == controller.lemma and p[3] == controller.number),
                  5 if controller.number == "pl" else 2)
    subject = _Choice(replace(controller, start=0, end=0), [], person)
    for index, token in enumerate(tokens):
        for lemma, verb in lex.verbs.items():
            expected = _zu_form(verb)
            particle = verb.get("particle")
            # Tokens are casefolded, so the lemma must be too (schließen -> schliessen).
            folded, folded_expected = lemma.casefold(), expected.casefold()
            split_prefix = index - 2 if particle and index >= 2 and tokens[index - 1].casefold() == "zu" and tokens[index - 2].casefold() == particle else None
            split_form = split_prefix is not None and token.casefold() == folded[len(particle):]
            if token.casefold() not in (folded, folded_expected.replace(" ", "")) and not split_form:
                continue
            markers = {i for i, t in enumerate(tokens) if t.casefold() == "zu" and
                       (i == index - 1 or i + 1 == len(tokens) or
                        not (tokens[i + 1] in lex.noun_forms or tokens[i + 1].casefold() in DETERMINERS))}
            correct = (token.casefold() == folded_expected and not markers if verb.get("particle") else
                       token.casefold() == folded and markers == {index - 1})
            common = [] if correct else [_issue("zu_infinitive", min(markers) if markers else index,
                                                expected, got=token)]
            if index != len(tokens) - 1:
                common.append(_issue("verb_position", index, None, "end", got=token))
            removed = markers | {index}
            if split_form:
                removed.add(split_prefix)
            for nodes, split_clock in _clause_parses(tokens, removed, lex):
                for frame in _goal_frames(verb, goal):
                    errors, choices = _assign(nodes, -1, subject, frame, verb, tokens, lex, goal)
                    if split_clock and (common or errors):
                        continue
                    goal_errors = _goal_issues(goal, choices, lemma, None, index, frame, lex, "present", tokens=tokens) if not errors and goal else []
                    phrases = [p for c in choices for p in ([c.phrase, c.gen.phrase] if c.gen else [c.phrase])]
                    phrases += [Phrase(index, index + 1, "infinitive", lemma)]
                    phrases += [Phrase(i, i + 1, "infinitive_marker", "zu") for i in markers]
                    candidates.append((_score(common + errors), _score(goal_errors),
                                       _result(common + errors + goal_errors, phrases)))
    if not candidates:
        return _result([_issue("missing_element", None, (goal or {}).get("verb", "Infinitiv"), "goal")], [])
    return min(candidates, key=lambda c: c[:2])[2]


def _infinitive_clause(tokens, lex, goal, commas, question=None):
    infgoal = (goal or {}).get("infinitive")
    candidates = []
    boundaries = [(i, i, t.casefold()) for i, t in enumerate(tokens)
                  if t.casefold() in INFINITIVE_INTRODUCERS]
    words_lower = {t.casefold() for t in tokens}
    have_complement = bool({"Lust", "Zeit"} & set(tokens) or "viel" in words_lower) or any(
        v.get("zu_infinitive") is True and v["participle"] in words_lower for v in lex.verbs.values())
    licensed_indices = {i for i, t in enumerate(tokens) for v in (
        *lex.verb_forms.get(t.casefold(), ()),
        *(lemma for lemma, forms in PAST.items() if t.casefold() in forms))
        if lex.verbs[v].get("zu_infinitive") is True or v == "haben" and have_complement}
    licensed = bool(licensed_indices)
    if not boundaries and not licensed:
        return None
    infinitive_forms = {f.casefold() for f in (*lex.verbs, *(_zu_form(v).replace(" ", "") for v in lex.verbs.values()))}
    if not boundaries and not any(t.casefold() in infinitive_forms and licensed_indices - {i}
                                  for i, t in enumerate(tokens)):
        return None
    if not commas and _check_clause(tokens, lex, None, question=question).ok:
        return None
    if licensed:
        boundaries += [(i, None, None) for i in (commas or range(1, len(tokens)))]
    for boundary, intro_index, introducer in boundaries:
        fronted = intro_index == 0
        splits = (commas or range(2, len(tokens))) if fronted else [boundary]
        if intro_index is None:
            splits = [boundary]
        for split in splits:
            orders = [fronted] if intro_index is not None else [False, True]
            for fronted in orders:
                comma = split if split in commas else split - 1 if split - 1 in commas else None
                if commas and commas != [comma]:
                    continue
                end = comma if comma is not None else split
                start = comma + 1 if comma is not None else split
                main_indices = list(range(start, len(tokens))) if fronted else list(range(end))
                inf_indices = list(range(1 if intro_index == 0 else 0, end)) if fronted else list(range(
                    intro_index + 1 if intro_index is not None else start, len(tokens)))
                if not main_indices or not inf_indices:
                    continue
                if introducer is None and not licensed_indices.intersection(main_indices):
                    continue
                words = [tokens[i] for i in inf_indices]
                if not any(t.casefold() in infinitive_forms or introducer == "um" and
                           t.casefold() in lex.verb_forms for t in words):
                    continue
                main = _check_clause([tokens[i] for i in main_indices], lex, goal, fronted=fronted, question=question)
                main = _remap(main, main_indices)
                controller = next((p for p in main.phrases if p.role == "subject"), None)
                if controller is None:
                    continue
                if introducer is None:
                    verb = lex.verbs.get(main.main_verb, {})
                    licensed = verb.get("zu_infinitive") is True or (
                        main.main_verb == "haben" and any(p.role == "object" and p.lemma in
                            verb.get("zu_infinitive", []) for p in main.phrases))
                    if not licensed:
                        continue
                sub = _check_infinitive(words, lex, infgoal, controller)
                purpose_issue = []
                nodes = _parse(words, set(), lex) if introducer == "um" else []
                subjects = ([c for c in _np_choices(nodes[0], "nom", "subject", "Infinitiv", words, lex)
                             if not c.issues] if nodes and nodes[0].kind == "np" else [])
                finite_sub = (_check_clause(words, lex, (goal or {}).get("subordinate"), subordinate=True)
                              if subjects and words[-1].casefold() in lex.verb_forms else None)
                explicit = subjects and (words[0].casefold() in ("ich", "du", "er", "wir")
                    or any(i.group == "extra_word" and i.tile == 0 for i in sub.issues)
                    or finite_sub is not None and finite_sub.ok and words[0] not in lex.noun_forms)
                if explicit:
                    explicit_subject = subjects[0].phrase
                    if (explicit_subject.lemma, explicit_subject.number) != (controller.lemma, controller.number):
                        purpose_issue.append(_issue("wrong_conjunction", intro_index, "damit",
                                                    "wrong_conjunction_purpose", got="um"))
                    else:
                        purpose_issue.append(_issue("extra_word", inf_indices[0], got=words[0]))
                    if finite_sub is not None and not any(p.role == "infinitive_marker" for p in sub.phrases):
                        sub = _remap(finite_sub, inf_indices)
                    else:
                        sub = _check_infinitive(words[nodes[0].end:], lex, infgoal, explicit_subject)
                        sub = _remap(sub, inf_indices[nodes[0].end:])
                else:
                    sub = _remap(sub, inf_indices)
                issues = main.issues + sub.issues
                issues += purpose_issue
                integrated = introducer is None and any(
                    p.role == "object" and p.lemma == "viel" for p in main.phrases)
                if comma is None and not integrated:
                    issues.append(_issue("missing_comma", split, ","))
                elif comma is not None and integrated:
                    issues.append(_issue("extra_word", comma, got=","))
                if infgoal is not None and infgoal.get("introducer") != introducer:
                    issues.append(_issue("wrong_meaning", intro_index))
                if any("relative" in spec for spec in _noun_specs(goal)):
                    issues.append(_issue("missing_element", None, "relative clause", "goal"))
                subgoal = (goal or {}).get("subordinate")
                if introducer == "um" and subgoal and "subj" in subgoal and not _matches(
                        _Choice(controller, []), subgoal["subj"]):
                    issues.append(_issue("wrong_conjunction", intro_index, "damit",
                                         "wrong_conjunction_purpose", got="um"))
                elif subgoal:
                    issues.append(_issue("missing_element", None, subgoal.get("conjunction", "clause"), "goal"))
                phrases = main.phrases + sub.phrases
                if intro_index is not None:
                    phrases.append(Phrase(intro_index, intro_index + 1, "conjunction", introducer))
                if comma is not None:
                    phrases.append(Phrase(comma, comma + 1, "punctuation", ","))
                candidates.append(_result(issues, phrases))
    return min(candidates, key=lambda c: _score(c.issues)) if candidates else None


def _joining_clause(tokens, lex, goal, question=None, cache=None):
    commas = [i for i, t in enumerate(tokens) if t == ","]
    finite_conjunctions = lex.conjunctions.keys() - INFINITIVE_INTRODUCERS
    simple = not any(t.casefold() in finite_conjunctions for t in tokens)
    joins = [i for i, t in enumerate(tokens)
             if t.casefold() in JOINERS or simple and i and t.casefold() in ADVERB_CONNECTORS
             and (any(comma < i for comma in commas)
                  or t.casefold() != "dann" and any(word.casefold() in lex.verb_forms for word in tokens[i + 1:]))]
    required = (goal or {}).get("joining")
    if not joins:
        return None
    if required is None and any(isinstance((goal or {}).get(k), list) for k in ("subj", "obj", "obj2")):
        required = {"conjunction": "und"}  # a list goal means und unless the goal says otherwise
    cache = {} if cache is None else cache

    def check_part(words, part_goal):
        # Several boundaries share the same clause; cache only for this row's analysis.
        key = (tuple(words), repr(part_goal))
        if key not in cache:
            cache[key] = check_sentence(words, part_goal, _join_cache=cache)
        return cache[key]

    candidates = []
    # The phrase parser owns joins within one slot.
    if not any(t.casefold() in lex.conjunctions for t in tokens):
        candidates.append(_check_clause(tokens, lex, goal, question=question))
    for index in joins:
        word = tokens[index].casefold()
        adverb = word in ADVERB_CONNECTORS
        comma = max((i for i in commas if i < index), default=None) if adverb else (
            index - 1 if index > 0 and tokens[index - 1] == "," else None)
        left_indices = list(range(comma if comma is not None else index))
        right_start = (comma + 1 if comma is not None else index) if adverb else index + 1
        right_indices = list(range(right_start, len(tokens)))
        if not left_indices or not right_indices:
            continue
        left_tokens = [tokens[i] for i in left_indices]
        right_tokens = [tokens[i] for i in right_indices]
        if not any(t.casefold() in lex.verb_forms for t in left_tokens):
            continue
        left_goal = {k: v for k, v in (goal or {}).items() if k != "joining"}
        if word == "sondern":
            left_goal["_negation_contrast"] = True
        confused = word == "denn" and left_goal.get("subordinate", {}).get("conjunction") == "weil"
        if confused:
            left_goal.pop("subordinate")
        left = check_part(left_tokens, left_goal)
        main_start, main_end = 0, len(left_tokens)
        sub_start = next((i for i, t in enumerate(left_tokens) if t.casefold() in lex.conjunctions), None)
        if sub_start == 0:
            main_start = next((i + 1 for i, t in enumerate(left_tokens) if t == ","), 0)
        elif sub_start is not None:
            main_end = sub_start
        finite = next((p for p in left.phrases if p.role == "verb" and main_start <= p.start < main_end), None)
        subjects = [p for p in left.phrases if p.role == "subject" and main_start <= p.start < main_end]
        if finite is None or not subjects:
            continue
        shared_form = not adverb and not any(t.casefold() in lex.verb_forms for t in right_tokens[:-1]) and any(
            p.role in ("participle", "infinitive") and main_start <= p.start < main_end for p in left.phrases) and (
            right_tokens[-1].casefold() in lex.verbs or any(
                right_tokens[-1].casefold() == v["participle"] for v in lex.verbs.values()))
        has_finite = any(t.casefold() in lex.verb_forms or t.casefold() in {f for fs in PAST.values() for f in fs} for t in right_tokens)
        if not has_finite and not shared_form:
            continue
        subject_indices = list(range(min(p.start for p in subjects), max(p.end for p in subjects)))
        right_goal = {k: v for k, v in (required or {}).items() if k != "conjunction"}
        variants = [(right_tokens, right_indices)]
        if shared_form:
            prefix = subject_indices + [finite.start]
            variants = [([tokens[i] for i in prefix] + right_tokens, prefix + right_indices)]
        elif word in ("und", "oder", "aber"):
            # Elision is licensed only when no overt subject is present in the second clause.
            sub_start = next((i for i, t in enumerate(right_tokens) if t.casefold() in lex.conjunctions), len(right_tokens))
            main_words = right_tokens[:sub_start]
            parsed = _parse(main_words, {i for i, t in enumerate(main_words) if t.casefold() in lex.verb_forms}, lex)
            overt = any(n.kind == "np" and any(r.forms and main_words[n.head_tile].casefold() == r.forms[0].casefold()
                                               for r in n.readings) for n in parsed)
            if not overt:
                variants.append(([tokens[i] for i in subject_indices] + right_tokens, subject_indices + right_indices))
        left = _remap(left, left_indices)
        for right_words, mapping in variants:
            right = _remap(check_part(right_words, right_goal or None), mapping)
            shared_left = left
            if (word in ("und", "oder", "aber")
                    and (any(i._template == "object_required" for i in left.issues)
                         or left_goal.get("obj") and not any(p.role == "object" for p in left.phrases))):
                # Recheck the later object with the first verb's case and valency too.
                objects = [p for p in right.phrases if p.role in ("object", "object2")]
                shared = sorted({i for p in objects for i in range(p.start, p.end)})
                if shared:
                    shared_left = _remap(check_part(left_tokens + [tokens[i] for i in shared], left_goal),
                                         left_indices + shared)
            issues = shared_left.issues + right.issues
            if word == "denn" and right.phrases and any(
                    p.role == "verb" and p.end == len(tokens) for p in right.phrases) and any(
                    i.group == "verb_position" for i in right.issues):
                issues = left.issues + [i for i in right.issues if i.group != "verb_position"]
                issues += [_issue("wrong_conjunction", index, "weil", "joining_conjunction", got=word)]
            if not adverb:
                issues = [replace(i, _template="joining_position", _values={"join": word})
                          if i.group == "verb_position" else i for i in issues]
            if (adverb or word in ("aber", "denn", "sondern")) and comma is None:
                issues += [_issue("missing_comma", index, ",", "joining_comma")]
            if shared_form and word in ("und", "oder") and tokens[index - 1] == ",":
                issues += [_issue("extra_word", index - 1, got=",")]
            if word == "sondern" and not any(t.casefold() == "nicht" or t.casefold().startswith("kein") for t in left_tokens):
                issues += [_issue("wrong_conjunction", index, "aber", "joining_conjunction", got=word)]
            if required and required.get("conjunction", word) != word:
                issues += [_issue("wrong_conjunction", index, required["conjunction"], "joining_conjunction", got=word)]
            if confused:
                issues += [_issue("wrong_conjunction", index, "weil", "joining_conjunction", got=word)]
            marker = [] if adverb else [Phrase(index, index + 1, "conjunction", word)]
            candidates.append(_result(issues, shared_left.phrases + right.phrases + marker))
    if not candidates:
        return _result([_issue("extra_word", joins[0], got=tokens[joins[0]])], [])
    result = min(candidates, key=lambda c: _score(c.issues))
    sub_count = sum(p.role == "conjunction" and p.lemma in set(lex.conjunctions) | QUESTION_WORDS
                    for p in result.phrases)
    finite_count = len({p.start for p in result.phrases if p.role == "verb"})
    forms_count = len({p.start for p in result.phrases if p.role in ("participle", "infinitive")})
    if sub_count > 1 or finite_count - sub_count > 2 or finite_count == 1 and forms_count > 2:
        result = _result(result.issues + [_issue("extra_word", joins[-1], got=tokens[joins[-1]])], result.phrases)
    if required and required.get("conjunction", tokens[joins[0]].casefold()) != tokens[joins[0]].casefold() and not any(i.group == "wrong_conjunction" for i in result.issues):
        result = _result(result.issues + [_issue("wrong_conjunction", joins[0], required["conjunction"], "joining_conjunction", got=tokens[joins[0]])], result.phrases)
    return result


def _questions(tokens, lex, goal, marked, habit_groups=()):
    w = _is_w_start(tokens, lex)
    # Indirect W-questions share the verb-final analysis, including case checks.
    starts = [i for i in range(1, len(tokens)) if _is_w_start(tokens, lex, i)
              and (tokens[i].casefold() != "wie" or tokens[i - 1] == "," or
                  tokens[i - 1].casefold() not in lex.adjective_forms and any(
                      verb in ("wissen", "fragen", "sagen", "verstehen")
                      for t in tokens[:i] for verb in lex.verb_forms.get(t.casefold(), ())))]
    if not w and not any(t.casefold() in lex.conjunctions for t in tokens):
        for index in starts:
            split = index - int(tokens[index - 1] == ",")
            main = _check_clause(tokens[:split], lex, goal)
            if main.main_verb is None:
                continue
            sub = _check_clause(tokens[index:], lex, (goal or {}).get("subordinate"), subordinate=True, question="w")
            sub = _remap(sub, list(range(index, len(tokens))))
            issues = main.issues + sub.issues
            if main.main_verb not in ("wissen", "fragen", "sagen", "verstehen"):
                issues += [_issue("clause_needs_verb", index, verb=main.main_verb, conjunction=tokens[index])]
            if split == index:
                issues += [_issue("missing_comma", index, ",")]
            required = (goal or {}).get("subordinate", {}).get("conjunction")
            if required and required != tokens[index].casefold():
                issues += [_issue("wrong_conjunction", index, required, "wrong_conjunction_question", got=tokens[index])]
            return _result(issues, main.phrases + sub.phrases + [Phrase(index, index + 1, "conjunction", tokens[index].casefold())])
    question = (goal or {}).get("question") or ("w" if w else "yesno" if marked else None)
    if question:
        # Licensed Lust/Zeit haben + zu also works as a question: Hast du Zeit, ein Eis zu essen?
        infinitive = _infinitive_clause(tokens, lex, goal, [i for i, t in enumerate(tokens) if t == ","], question)
        return infinitive if infinitive is not None else _check_clause(
            tokens, lex, goal, question=question, habit_groups=habit_groups)
    return None


def check_sentence(tokens: list[str], goal: dict | None = None, *, habit_groups=(), _join_cache=None) -> CheckResult:
    for key in ("focus", "quiet"):
        groups = (goal or {}).get(key, [])
        if not isinstance(groups, list) or any(not isinstance(g, str) or g not in PRIORITY for g in groups):
            raise ValueError(f"{key} must be a list of checker groups")
    result = _check_sentence(tokens, goal, habit_groups=habit_groups, _join_cache=_join_cache)
    issues = _ordered(result.issues, goal)
    if not issues:
        return result
    primary = issues[0]
    return replace(result, issues=issues, error_group=primary.group, tile=primary.tile, expected=primary.expected)


def _check_sentence(tokens: list[str], goal: dict | None = None, *, habit_groups=(), _join_cache=None) -> CheckResult:
    """Choose the least-corrected grammatical reading, then check the requested meaning."""
    lex = load_lexicon()
    marked = getattr(tokens, "question", False)
    imperative = getattr(tokens, "exclamation", False) or (goal or {}).get("mood") == "imperative"
    tokens = list(tokens)
    if tokens and tokens[-1] == ".":
        tokens.pop()
    if not tokens:
        issue = _issue("empty")
        return CheckResult(False, issue.group, None, None, [issue], [])
    known = (set(DETERMINERS) | {f.casefold() for row in PRONOUNS for f in row[4]}
             | {form for forms in (*INDEFINITE_PRONOUNS.values(), *PLURAL_PRONOUNS.values()) for form in forms}
             | set(PREP_REFERENCES)
             | {"sich", ",", "als", "wie", "so", "das", "dies", "denen", "ja", "nein", "bis"} | JOINERS | QUESTION_WORDS
             | {f for forms in PAST.values() for f in forms} | set(lex.adjective_forms)
             | set(lex.conjunctions) | set(lex.verb_forms) | set(lex.prepositions) | set(lex.contractions)
             | {form.casefold() for form in lex.phrases} | set(lex.adverbs)
             | set(lex.numbers)
             | {v["participle"].casefold() for v in lex.verbs.values() if v["participle"]}
             | {v["particle"] for v in lex.verbs.values() if "particle" in v}
             | {v["particle"] + f for v in lex.verbs.values() if "particle" in v for f in v["present"]})
    known |= {_zu_form(v).replace(" ", "") for v in lex.verbs.values()}
    for index, token in enumerate(tokens):
        if not isinstance(token, str) or (token not in lex.noun_forms and token.casefold() not in known
                and token.casefold() not in WEEKDAYS and token.casefold() not in MONTHS
                and token.casefold() not in ORDINAL_DAYS and token.casefold() not in NOMINATIVE_DAYS
                and token.casefold() not in CALENDAR_MODIFIERS
                and number_value(token, lex) is None and not re.fullmatch(CLOCK_PATTERN, token)
                and not re.fullmatch(r"[0-9]{1,2}\.", token)):
            raise LexiconError(f"Unknown tile {index}: {token!r}")
    if imperative:
        return _imperative(tokens, lex, goal)
    if tokens[0].casefold() in ("ja", "nein", "doch"):
        start = 2 if len(tokens) > 1 and tokens[1] == "," else 1
        inner_goal = {k: v for k, v in (goal or {}).items() if k != "reply"}
        checked = _remap(check_sentence(tokens[start:], inner_goal or None), list(range(start, len(tokens))))
        issues = checked.issues + ([] if start == 2 else [_issue("missing_comma", 1, ",", "joining_comma")])
        if (goal or {}).get("reply") == "doch" and tokens[0].casefold() != "doch":
            issues.append(_issue("negation", 0, template="negation_reply"))
        return _result(issues, checked.phrases + [Phrase(0, start, "adverb", tokens[0].casefold())])
    question = (goal or {}).get("question") or ("w" if _is_w_start(tokens, lex) else "yesno" if marked else None)
    joining = _joining_clause(tokens, lex, goal, question, _join_cache)
    if joining is not None:
        return joining
    questions = _questions(tokens, lex, goal, marked, habit_groups)
    if questions is not None:
        return questions
    conjunctions = [i for i, t in enumerate(tokens) if t.casefold() in lex.conjunctions
                    and t.casefold() not in INFINITIVE_INTRODUCERS
                    and not (t.casefold() == "als" and i > 0 and (
                        any(degree == "comparative" for _, degree in lex.adjective_forms.get(tokens[i - 1].casefold(), ()))
                        or i > 1 and tokens[i - 2].casefold() == "so"))
                    and (t.casefold() != "als" or i == 0 or tokens[i - 1] == ","
                         or any(w.casefold() in lex.verb_forms or w.casefold() in
                                {f for forms in PAST.values() for f in forms} for w in tokens[i + 1:]))]
    commas = [i for i, t in enumerate(tokens) if t == ","]
    subgoal = (goal or {}).get("subordinate")
    if not conjunctions:
        infinitive = _infinitive_clause(tokens, lex, goal, commas)
        if infinitive is not None:
            return infinitive
    if conjunctions:
        index = conjunctions[0]
        if len(conjunctions) != 1 or len(commas) > 1:
            return _result([_issue("extra_word", index, got=tokens[index])], [])
        fronted = index == 0
        if fronted:
            # Without punctuation, let the existing readings locate the boundary.
            splits = commas or range(2, len(tokens))
        else:
            splits = [index - 1 if index > 0 and tokens[index - 1] == "," else index]
        candidates = []
        for split in splits:
            has_comma = split in commas
            if commas and (not fronted and commas != [index - 1]):
                continue
            main_indices = (list(range(split + int(has_comma), len(tokens))) if fronted
                            else list(range(split)))
            sub_indices = (list(range(1, split)) if fronted else list(range(index + 1, len(tokens))))
            if not main_indices or not sub_indices:
                continue
            main = _check_clause([tokens[i] for i in main_indices], lex, goal, fronted=fronted)
            sub = _check_clause([tokens[i] for i in sub_indices], lex, subgoal, subordinate=True)
            main = _remap(main, main_indices)
            sub = _remap(sub, sub_indices)
            issues = main.issues + sub.issues
            if any("relative" in spec for spec in _noun_specs(goal)):
                issues.append(_issue("missing_element", None, "relative clause", "goal"))
            if not has_comma:
                issues.append(_issue("missing_comma", split, ","))
            conjunction = tokens[index].casefold()
            issues += _conjunction_issues(conjunction, index, main, sub, tokens, main_indices, lex)
            joining_goal = (goal or {}).get("joining")
            if joining_goal:
                issues.append(_issue("wrong_conjunction", index, joining_goal.get("conjunction", "und"),
                                     "joining_conjunction", got=conjunction))
            if (goal or {}).get("infinitive") is not None and not any(
                    i._template == "wrong_conjunction_purpose" for i in issues):
                issues.append(_issue("missing_element", None, "zu + Infinitiv", "goal"))
            requested_conjunction = (subgoal or {}).get("conjunction", conjunction)
            if requested_conjunction != conjunction:
                if {requested_conjunction, conjunction} == {"ob", "dass"}:
                    if not any(issue.group == "wrong_conjunction" and issue.tile == index for issue in issues):
                        issues.append(_issue("wrong_conjunction", index, requested_conjunction,
                                             "wrong_conjunction_question", got=conjunction))
                else:
                    issues.append(_issue("wrong_meaning", index))
            phrases = main.phrases + sub.phrases + [Phrase(index, index + 1, "conjunction", conjunction)]
            if has_comma:
                phrases.append(Phrase(split, split + 1, "punctuation", ","))
            candidates.append(_result(issues, phrases))
        if candidates:
            return min(candidates, key=lambda c: _score(c.issues))
        return _result([_issue("extra_word", index, got=tokens[index])], [])
    relative = _relative_clause(tokens, lex, goal, commas)
    if relative is not None:
        if subgoal:
            return _result(relative.issues + [_issue("missing_element", None,
                           subgoal.get("conjunction", "clause"), "goal")], relative.phrases)
        return relative
    checked = _check_clause(tokens, lex, goal, habit_groups=habit_groups)
    if commas:
        return _result(checked.issues + [_issue("extra_word", commas[0], got=",")], checked.phrases)
    required = subgoal or (goal or {}).get("infinitive") or (goal or {}).get("joining") or next((s["relative"] for s in _noun_specs(goal) if "relative" in s), None)
    if required is not None:
        return _result(checked.issues + [_issue("missing_element", None,
                                              required.get("conjunction", "relative clause"), "goal")], checked.phrases)
    return checked


def _imperative(tokens, lex, goal):
    """Normalize the implicit subject for the existing clause/valency checker."""
    candidates = []
    persons = [(goal or {}).get("person")] if (goal or {}).get("person") else ["du", "ihr", "Sie"]
    please = {i for i, t in enumerate(tokens) if t.casefold() == "bitte"}
    for index, surface in enumerate(tokens):
        for lemma in lex.verb_forms.get(surface.casefold(), ()):
            verb = lex.verbs[lemma]
            if "imperative" not in verb:
                continue
            for person in persons:
                if person not in verb["imperative"]:
                    continue
                p = {"du": 1, "ihr": 4, "Sie": 5}[person]
                forms = verb["imperative"][person]
                explicit = next((i for i, t in enumerate(tokens) if i != index and
                    (t.casefold() == "du" or i < index and t.casefold() in ("ich", "er", "sie", "es", "wir", "ihr") or t == "Sie" and person == "Sie" or
                     t.casefold() == "ihr" and not any(f.get("obj") == "dat" for f in verb["frames"]))), None)
                removed = please | {index} | ({explicit} if explicit is not None else set())
                rest = [i for i in range(len(tokens)) if i not in removed]
                normalized = [person, verb["present"][p], *[tokens[i] for i in rest]]
                target = {k: v for k, v in (goal or {}).items() if k not in ("mood", "person", "exclamation")}
                target["subj"] = person
                checked = _check_clause(normalized, lex, target)
                checked.phrases = [phrase for phrase in checked.phrases if phrase.start != 0]
                checked = _remap(checked, [index, index, *rest])
                issues = list(checked.issues)
                position_removed = please | ({explicit} if person != "Sie" and explicit is not None else set())
                if index != next((i for i in range(len(tokens)) if i not in position_removed), -1):
                    issues.append(_issue("verb_position", index, template="imperative_position"))
                if (surface.casefold() not in forms or person != "Sie" and explicit is not None
                        or person == "Sie" and explicit is not None and tokens[explicit] != "Sie"):
                    issues.append(_issue("imperative_form", index, forms[0], person=person, got=surface))
                if person == "Sie" and explicit is None:
                    issues.append(_issue("missing_element", None, "Sie", "goal"))
                candidates.append(replace(_result(issues, checked.phrases), main_verb=checked.main_verb))
    if not candidates:
        return _result([_issue("missing_element", None, (goal or {}).get("verb", "Verb"), "goal")], [])
    return min(candidates, key=lambda result: _score(result.issues))


def _remap(checked, indices):
    """Keep evidence and correction tiles in the original sentence coordinates."""
    issues = []
    for issue in checked.issues:
        values = dict(issue._values)
        if values.get("adjective_tile") is not None:
            values["adjective_tile"] = indices[values["adjective_tile"]]
        issues.append(replace(issue, tile=indices[issue.tile] if issue.tile is not None else None,
                              _values=values))
    return replace(checked, issues=issues, phrases=[replace(p, start=indices[p.start],
                   end=indices[p.end - 1] + 1) for p in checked.phrases if p.end > p.start])


def _conjunction_issues(conjunction, index, main, sub, tokens, main_indices, lex):
    issues = []
    verb = main.main_verb
    if conjunction == "damit":
        subjects = [next((p for p in clause.phrases if p.role == "subject"), None) for clause in (main, sub)]
        if all(subjects) and (subjects[0].lemma, subjects[0].number) == (subjects[1].lemma, subjects[1].number):
            issues.append(_issue("wrong_conjunction", index, "um … zu", "wrong_conjunction_purpose", got=conjunction))
    if conjunction in ("ob", "dass") and verb and verb != "wissen":
        statement = lex.verbs[verb].get("clause") == "dass"
        expected = "ob" if verb == "fragen" else "dass" if statement else None
        if expected is None:
            issues.append(_issue("clause_needs_verb", index, verb=verb, conjunction=conjunction))
        elif conjunction != expected:
            issues.append(_issue("wrong_conjunction", index, expected, "wrong_conjunction_question",
                                 got=conjunction))
    if conjunction in ("als", "wenn"):
        subwords = [tokens[i].casefold() for p in sub.phrases for i in range(p.start, p.end)]
        past = any(w in {f for forms in PAST.values() for f in forms} for w in subwords)
        past = past or any(p.role == "participle" for p in sub.phrases)
        repeated = any(w in ("immer", "oft", "morgens", "abends")
                       for w in subwords + [tokens[i].casefold() for i in main_indices])
        expected = "als" if past and not repeated else "wenn"
        if conjunction != expected:
            issues.append(_issue("wrong_conjunction", index, expected, got=conjunction))
    return issues


def _noun_specs(goal):
    if not goal:
        return []
    specs = [goal[k] for k in ("subj", "obj", "obj2") if isinstance(goal.get(k), dict)]
    specs += goal.get("pps", [])
    return specs + [s["gen"] for s in specs if "gen" in s]


RELATIVE_FORMS = {"der", "die", "das", "den", "dem", "denen"}


def _relative_clause(tokens, lex, goal, commas):
    starts = [commas[0] + 1] if commas else []
    closing_verbs = set(lex.verb_forms) | {v["participle"].casefold() for v in lex.verbs.values() if v["participle"]}
    closing_verbs |= {v["particle"] for v in lex.verbs.values() if "particle" in v}
    # Also find a missing opening comma after a noun or the main clause's closing verb.
    starts += [i for i in range(1, len(tokens)) if (tokens[i - 1] in lex.noun_forms
               or tokens[i - 1].casefold() in closing_verbs)
               and (tokens[i].casefold() in RELATIVE_FORMS
                    or tokens[i].casefold() in lex.prepositions and i + 1 < len(tokens)
                    and tokens[i + 1].casefold() in RELATIVE_FORMS) and i not in starts]
    candidates = []
    for start in starts:
        tile = start + int(tokens[start].casefold() in lex.prepositions) if start < len(tokens) else start
        if tile >= len(tokens) or (tokens[tile].casefold() not in RELATIVE_FORMS
                and not (start - 1 in commas and tokens[tile].casefold() in
                         {f.casefold() for row in PRONOUNS for f in row[4]})):
            continue
        opening = start - 1 in commas
        before = start - int(opening)
        if len(commas) > 2:
            return _result([_issue("extra_word", commas[2], got=",")], [])
        # End-position and embedded relatives share one clause parser.
        ends = [commas[1]] if len(commas) == 2 else [len(tokens), *range(tile + 2, len(tokens))]
        for end in ends:
            closing = end in commas
            main_indices = list(range(before)) + list(range(end + int(closing), len(tokens)))
            sub_indices = list(range(start, end))
            if not main_indices or not sub_indices or tile not in sub_indices:
                continue
            main = _check_clause([tokens[i] for i in main_indices], lex, goal)
            main = _remap(main, main_indices)
            # Infer a missing closing comma only around an embedded relative,
            # whose main finite verb follows it, not around a stranded adjunct.
            if end < len(tokens) and not closing and not any(
                    p.role == "verb" and p.start >= end for p in main.phrases):
                continue
            # A final relative may follow the main clause's closing verb/particle.
            antecedent = next((p for p in reversed(main.phrases) if p.end <= before
                               and p.lemma in lex.nouns
                               and (p.end == before or end == len(tokens) and all(
                                   q.role in ("verb", "participle", "infinitive", "particle")
                                   for q in main.phrases if p.end <= q.start < before))), None)
            if antecedent is None:
                continue
            gender = "pl" if antecedent.number == "pl" else antecedent.gender
            forms = (*DEFINITE[gender][:2], "denen" if gender == "pl" else DEFINITE[gender][2])
            reading = _Reading(antecedent.lemma, antecedent.gender, antecedent.number,
                               5 if antecedent.number == "pl" else 2, forms=forms, relative=True)
            specs = [s for s in _noun_specs(goal) if "relative" in s]
            spec = next((s for s in specs if s.get("noun") == antecedent.lemma), None)
            relative_goal = spec["relative"] if spec else None
            sub = _check_clause([tokens[i] for i in sub_indices], lex, relative_goal, subordinate=True,
                                relative=(tile - start, reading))
            # Every relative must assign its pronoun a role, including in a malformed clause.
            if not any(p.start == 0 and p.lemma == antecedent.lemma and p.case for p in sub.phrases):
                continue
            sub = _remap(sub, sub_indices)
            issues = main.issues + sub.issues
            if specs and spec is None:
                issues.append(_issue("wrong_meaning", tile))
            if not opening:
                issues.append(_issue("missing_comma", start, ","))
            if end < len(tokens) and not closing:
                issues.append(_issue("missing_comma", end, ","))
            phrases = main.phrases + sub.phrases + [Phrase(i, i + 1, "punctuation", ",") for i in commas]
            candidates.append(_result(issues, phrases))
    return min(candidates, key=lambda c: _score(c.issues)) if candidates else None


def _choice_phrases(choice):
    if choice.joined:
        return [p for child in choice.joined for p in _choice_phrases(child)]
    # A name before the noun stays in the same tile group as its head.
    return [choice.phrase] + (_choice_phrases(choice.gen)
                              if choice.gen and choice.gen.phrase.start >= choice.phrase.end else [])


TIME_ADVERBS = {"heute", "morgen", "gestern", "jetzt", "bald", "dann", "morgens", "abends"}


def _negation_issues(tokens, phrases, choices, finite_index, lex, subordinate=False, contrast=False):
    words = [t.casefold() for t in tokens]
    negatives = [i for i, w in enumerate(words) if w == "nicht"]
    kein = bool(NEGATIVE_DETERMINERS.intersection(words))
    issues = []
    for i, word in enumerate(words):
        if word in NEGATIVE_DETERMINERS and not any(
                p.lemma in lex.nouns and p.start <= i < p.end for p in phrases):
            issues.append(_issue("negation", i, "nicht"))
    for i in negatives:
        if kein:
            issues.append(_issue("negation", i, template="negation_double"))
        if not subordinate and i < finite_index:
            issues.append(_issue("negation", i, template="negation_vietnamese"))
            continue
        following = next((p for p in phrases if p.start == i + 1 and p.role not in ("verb", "subject")), None)
        noun = next((c for c in choices if c.phrase.start == i + 1 and c.phrase.lemma in lex.nouns), None)
        if not noun and not contrast and "sondern" not in words[i + 1:] and not any(
                p.role in ("adjective", "pp", "particle", "infinitive", "participle") for p in phrases):
            noun = next((c for c in choices if c.phrase.end == i and c.phrase.lemma in lex.nouns), None)
        if noun and noun.phrase.role != "pp" and noun.det_kind in (None, "indef"):
            gender = "pl" if noun.phrase.number == "pl" else noun.phrase.gender
            expected = _det_form("kein", "neg", gender, noun.phrase.case)
            issues.append(_issue("negation", i, expected, noun=noun.phrase.lemma))
        elif not contrast and "sondern" not in words[i + 1:]:
            closing = [p for p in phrases if p.role in ("adjective", "pp", "particle", "infinitive", "participle")]
            misplaced = (i != len(tokens) - 1 and not following and not (subordinate and i + 1 == finite_index))
            misplaced |= bool(following and following.role not in ("adjective", "pp", "particle", "infinitive", "participle"))
            misplaced |= any(p.end == i for p in closing if p.role in ("adjective", "pp", "particle", "infinitive", "participle"))
            if misplaced:
                issues.append(_issue("negation", i, template="negation_position"))
    return issues


def _middle_field_issues(phrases, finite_index, lex, frame, choices, subordinate=False):
    issues = []
    middle = [p for p in phrases if p.start > finite_index]
    fixed_preps = {pp["prep"] for pp in frame.get("pps", []) if "prep" in pp}
    for time in (p for p in middle if p.role == "adverb" and p.lemma in TIME_ADVERBS):
        place = next((p for p in middle if p.end <= time.start and
                      (p.role == "pp" and p.prep not in fixed_preps and (p.prep in ("in", "an", "auf", "nach", "zu", "bei", "aus", "von")
                       or p.lemma.casefold() in lex.phrases) or p.role == "adverb" and p.lemma in ("hier", "dort"))), None)
        if place:
            issues.append(_issue("word_order", place.start, template="word_order_time"))
    closing = [p for p in phrases if p.role in ("participle", "infinitive", "particle")]
    for adverb in (p for p in phrases if p.role == "adverb" and p.lemma in ("auch", "schon")):
        if (not subordinate and adverb.start > 0 and adverb.end == finite_index
                or any(p.end <= adverb.start for p in closing)):
            issues.append(_issue("word_order", adverb.start, template="word_order_bracket_adverb"))
            continue
        if adverb not in middle or closing:
            continue
        if adverb.end != max(p.end for p in phrases):
            continue
        preceding = next((p for p in middle if p.end == adverb.start), None)
        if preceding and ((preceding.role in ("object", "object2") and preceding.lemma in lex.nouns
                           and any(c.phrase == preceding and c.det_kind in (None, "indef") for c in choices))
                          or (adverb.lemma == "schon" and preceding.role == "pp"
                              and preceding.prep in ("in", "an", "auf", "nach", "zu", "bei", "aus", "von"))):
            issues.append(_issue("word_order", adverb.start, template="word_order_adverb"))
    for obj in (p for p in middle if p.role in ("object", "object2") and p.lemma == "es"):
        if any(p.role == "adverb" and p.lemma in TIME_ADVERBS and p.end <= obj.start for p in middle):
            issues.append(_issue("word_order", obj.start, template="word_order_es"))
    for gern in (p for p in middle if p.lemma == "gern"):
        if gern.end == max(p.end for p in phrases) and any(
                p.role in ("object", "object2", "pp") and finite_index < p.start < gern.start for p in phrases):
            issues.append(_issue("word_order", gern.start, template="word_order_gern"))
    return issues


def _check_clause(tokens, lex, goal, subordinate=False, fronted=False, relative=None, question=None, habit_groups=()):
    """Share agreement, valency and meaning checks across the two clause orders."""
    best = None
    analyses = _analyses(tokens, lex, goal, subordinate, fronted, relative, question, habit_groups)
    if goal and "subj" in goal:
        analyses = list(analyses)
        # Bind the subject across tokenisations, retaining ambiguous readings at that position.
        positions = {c.phrase.start for a in analyses for c in a[2]
                     if c.phrase.role == "subject" and not c.issues and _matches(c, goal["subj"])}
        analyses = [a for a in analyses if any(c.phrase.role == "subject" and c.phrase.start in positions
                                              for c in a[2])] or analyses
    for analysis in analyses:
        errors, phrases, choices, main, modal, finite_index, frame, tense, polite, split_clock = analysis
        objects = sorted((p for p in phrases if p.role in ("object", "object2")), key=lambda p: p.start)
        if len(objects) == 2 and objects[0].role != objects[1].role and objects[0].start > finite_index:
            a, b = objects
            ap, bp = a.lemma not in lex.nouns, b.lemma not in lex.nouns
            wrong = (not ap and bp) or (ap == bp and a.case != ("akk" if ap else "dat"))
            if wrong:
                errors = errors + [_issue("pronoun_order" if ap or bp else "word_order", a.start,
                                           template="pronoun_order" if ap or bp else "word_order_nouns")]
        negation_errors = _negation_issues(tokens, phrases, choices, finite_index, lex, subordinate,
                                          (goal or {}).get("_negation_contrast", False))
        # A bare noun following nicht needs kein, not an unrelated missing-article diagnosis.
        if any(i.group == "negation" and i._template == "negation" for i in negation_errors):
            errors = [i for i in errors if not (i._template == "article" and i.tile is not None
                       and any(n.tile < i.tile for n in negation_errors))]
            errors = [i for i in errors if not (i.group == "extra_word" and any(
                n.tile == i.tile and n._template == "negation" for n in negation_errors))]
        errors = errors + negation_errors + _middle_field_issues(phrases, finite_index, lex, frame, choices, subordinate)
        if split_clock and errors:
            continue
        # An adjacent possessed NP is an attribute reading, not a cheaper discarded phrase.
        orphan_attributes = sum(
            i.group == "extra_word" and i.tile is not None
            and any(p.end == i.tile and p.lemma in lex.nouns and (
                tokens[i.tile].casefold() in DETERMINERS and p.case != "dat"
                or lex.nouns[p.lemma].personal_name and tokens[i.tile] in lex.noun_forms)
                    for p in phrases)
            for i in errors)
        grammar_score = (len(errors) + 2 * orphan_attributes, _score(errors))
        goal_errors = _goal_issues(goal, choices, main, modal, finite_index, frame, lex, tense, polite, tokens) if not errors and goal else []
        if not errors and main == "wissen" and any(
                p.role == "object" and p.lemma in lex.nouns and lex.nouns[p.lemma].personal_name for p in phrases):
            # With a location or state complement, wissen can take a person as its object.
            has_complement = any(p.role == "pp" and (p.prep in (
                "in", "bei", "an", "auf", "unter", "vor", "hinter", "neben", "zwischen",
                "außer", "außerhalb") or p.lemma == "zu Hause") for p in phrases)
            if not has_complement:
                goal_errors.insert(0, _issue("wrong_meaning", finite_index, template="know_person"))
        if not errors and goal:
            if goal.get("negated") and not any(t.casefold() in NEGATIVE_WORDS for t in tokens):
                goal_errors.append(_issue("wrong_meaning", finite_index, template="negation_goal"))
            if goal.get("reply") == "doch":
                goal_errors.append(_issue("negation", 0, template="negation_reply"))
            degree_words = {t.casefold() for p in phrases if p.role == "adjective" for t in tokens[p.start:p.end - 1]
                            if t.casefold() in INTENSIFIERS}
            if "adjective" in goal and "zu" in degree_words and "zu" not in goal.get("adverbs", []):
                goal_errors.append(_issue("wrong_meaning", finite_index))
        score = (grammar_score, _score(goal_errors))
        if best is None or score < best[0]:
            best = (score, errors + goal_errors, phrases, main)
    if best is None:
        issues = [_issue("missing_element", None, goal.get("verb", "Verb") if goal else "Verb", "goal")]
        if any(t in lex.noun_forms or t.casefold() in lex.adjective_forms for t in tokens) and any(_pronouns(t) for t in tokens):
            issues = [_issue("missing_element", template="missing_sein")]
        phrases, main_verb = [], None
    else:
        _, issues, phrases, main_verb = best
    issues = [_issue("zu_infinitive", i.tile, "zu + Infinitiv", got="zu")
              if i.group == "extra_word" and i.tile is not None and tokens[i.tile].casefold() == "zu"
              else i for i in issues]
    return replace(_result(issues, phrases), main_verb=main_verb)


def _result(issues, phrases):
    issues = _ordered(issues)
    primary = issues[0] if issues else None
    return CheckResult(not issues, primary.group if primary else None, primary.tile if primary else None,
                       primary.expected if primary else None, issues, sorted(dict.fromkeys(phrases), key=lambda p: p.start))
