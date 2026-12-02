"""Canned hints for Wort Rescue and Satz Rows (always ``source: "canned"``).

AI feedback does not go through this module: ``app/tutor.py`` (``tutor.feedback``) is called
directly from ``app/main.py`` and falls back to the authored text produced here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from . import i18n


def puzzle_feedback(puzzle, result, issue, counts, *, scored, lang):
    if not result.get("error_group"):
        return None
    hint = puzzle_hint(puzzle, 1, lang)["text"]
    if puzzle["type"] in ("transform", "reply") and issue:
        if issue._template == "wrong_conjugation":
            hint = i18n.tr("Kiểm tra đuôi động từ theo chủ ngữ '{subj}'.",
                           "Check the verb ending for the subject '{subj}'.", lang).format(**issue._values)
        elif issue._template == "object_case":
            hint = i18n.tr("Động từ '{verb}' yêu cầu tân ngữ ở cách nào?",
                           "Which case does '{verb}' require for this object?", lang).format(**issue._values)
        elif issue._template in ("sie_singular", "sie_plural", "subject_article"):
            hint = issue.message(lang, reveal=False)
    return stepped_feedback(result, counts, hint, scored=scored)


def stepped_feedback(result: dict, counts: dict[str, int], hint: str, *, scored: bool = False) -> dict | None:
    """Client-owned pedagogy state never grants a reveal or changes grading."""
    group = result.get("error_group")
    if not group:
        return None
    count = min(counts.get(group, 0) + 1, 3)
    return {"count": count, "stage": "hint" if count == 1 else "rule" if count == 2 or scored else "offer_answer",
            "text": hint if count == 1 else result["message"],
            "grammar": result.get("grammar") if count >= 2 else None,
            "show_answer": count >= 3 and not scored}


@dataclass(frozen=True)
class Hint:
    level: int
    text: str
    source: str = "canned"

    def as_dict(self) -> dict:
        return {"level": self.level, "text": self.text, "source": self.source}


class HintProvider(Protocol):
    def puzzle_hint(self, puzzle: dict, level: int, lang: Optional[str] = None) -> Hint:
        """``puzzle`` is the stored puzzle row (with ``hints`` as a list of 3 strings, ``hints_en`` in English)."""

    def rows_hint(self, level_cfg: dict, level: int, error_group: Optional[str],
                  lang: Optional[str] = None, question: bool = False) -> Hint:
        """``level_cfg`` is the loaded Satz Rows level (hints / group_hints keys, plus the ``_en`` siblings)."""


# Generic Satz Rows fallbacks, used when a level file has no hints for an error group.
GENERIC_ROWS_HINTS = {
    "negation": ["Xem từ phủ định và vị trí của nó.", "Kein phủ định danh từ có ein hoặc không có mạo từ; nicht cho phần còn lại.", "Nicht đứng trước tính từ, cụm giới từ và phần động từ cuối; nếu không thì ở cuối câu."],
    "word_order": ["Xem thứ tự các thành phần sau động từ.", "Thời gian trước nơi chốn; gern sau động từ và chủ ngữ đại từ.", "Hai tân ngữ là danh từ: Dativ trước Akkusativ."],
    "question_word": ["Xem từ hỏi: nơi chốn, hướng đi hay nguồn gốc?",
                      "wo hỏi nơi chốn, wohin hỏi hướng đi, woher hỏi nguồn gốc.",
                      "Đọc động từ và xem nó đi với cụm nơi chốn, hướng đi hay nguồn gốc."],
    "missing_element": [
        "Câu còn thiếu một phần: ai, làm gì, với ai hay ở đâu?",
        "Đọc lại yêu cầu của hàng này và kiểm tra từng ý đã có mảnh nào thể hiện chưa.",
        "Xem mảnh động từ: nó có cần giới từ, đại từ phản thân hay một phần đứng cuối câu không?"
    ],
    "verb_position": [
        "Trong câu kể tiếng Đức, động từ chia luôn đứng ở vị trí thứ hai.",
        "Trước động từ chỉ có đúng một thành phần: chủ ngữ, một trạng từ hoặc một cụm từ.",
        "Nếu câu bắt đầu bằng Heute, chủ ngữ đứng ngay sau động từ: Heute gehe ich ... Phần tách và động từ nguyên mẫu đứng cuối câu."
    ],
    "extra_word": [
        "Có một mảnh không thuộc câu này.",
        "Đọc câu thành tiếng: mảnh nào bị lặp hoặc không có chỗ?",
        "Bỏ mảnh được tô đỏ ra khỏi hàng rồi kiểm tra lại."
    ],
    "wrong_preposition": [
        "Động từ này luôn đi với một giới từ cố định.",
        "Học động từ cùng giới từ của nó: warten auf, denken an, sprechen mit.",
        "Đổi mảnh giới từ được tô đỏ thành giới từ mà động từ cần."
    ],
    "wrong_case": [
        "Giới từ hoặc động từ quyết định cách của danh từ đi sau.",
        "Akkusativ: der thành den. Dativ: der thành dem, die thành der, das thành dem.",
        "Xem từ đứng trước mảnh được tô đỏ: nó cần Akkusativ hay Dativ? Rồi đổi mạo từ cho đúng cách."
    ],
    "wrong_article": [
        "Mỗi danh từ có một giống: der, die hoặc das.",
        "Mạo từ phải hợp với giống và số của danh từ.",
        "Học danh từ cùng mạo từ của nó (der Bus, die Schule, das Kino) rồi chọn lại mạo từ."
    ],
    "wrong_conjugation": [
        "Động từ chia phải hợp với chủ ngữ.",
        "ich → -e, du → -st, er/sie/es → -t, wir/sie → -en.",
        "Tìm chủ ngữ của câu rồi chọn dạng động từ đúng với nó. Sau möchten hay können, động từ chính giữ nguyên mẫu."
    ],
    "wrong_meaning": [
        "Câu đúng ngữ pháp nhưng chưa nói đúng ý của hàng này.",
        "So sánh từng từ với câu tiếng Việt: ai, cái gì, ở đâu?",
        "Có mảnh nào đúng ngữ pháp nhưng sai nghĩa không, ví dụ Zug thay cho Bus?"
    ]
}


# The same fallbacks in English (same groups, same three levels).
GENERIC_ROWS_HINTS_EN = {
    "negation": ["Check the negative word and its position.", "Kein negates nouns with an indefinite or zero article; nicht handles the rest.", "Nicht precedes adjectives, prepositional phrases and closing verb parts; otherwise it goes last."],
    "word_order": ["Check the order of the parts after the verb.", "Time before place; gern follows the verb and pronoun subject.", "Two noun objects: dative before accusative."],
    "question_word": ["Check the question word: a place, a destination or an origin?",
                         "wo asks about a place, wohin a destination, woher an origin.",
                         "Read the verb and check whether its frame takes a place, destination or origin."],
    "missing_element": [
        "Part of the sentence is missing: who, does what, with whom or where?",
        "Read this row's goal again and check that every idea has a tile on the row.",
        "Look at the verb tile: does it need a preposition, a reflexive pronoun or a part at the end of the sentence?"
    ],
    "verb_position": [
        "In a German statement the conjugated verb is always in second position.",
        "Exactly one part comes before the verb: the subject, an adverb or a phrase.",
        "If the sentence starts with Heute, the subject comes right after the verb: Heute gehe ich ... Separable parts and infinitives go at the end."
    ],
    "extra_word": [
        "One tile doesn't belong in this sentence.",
        "Read the sentence aloud: which tile is repeated or has no place?",
        "Take the tile marked in red off the row and check again."
    ],
    "wrong_preposition": [
        "This verb always goes with one fixed preposition.",
        "Learn the verb together with its preposition: warten auf, denken an, sprechen mit.",
        "Swap the red preposition tile for the one the verb needs."
    ],
    "wrong_case": [
        "The preposition or the verb decides the case of the noun that follows.",
        "Accusative: der becomes den. Dative: der becomes dem, die becomes der, das becomes dem.",
        "Look at the word before the red tile: does it need the accusative or the dative? Then change the article to match."
    ],
    "wrong_article": [
        "Every noun has a gender: der, die or das.",
        "The article has to match the noun's gender and number.",
        "Learn each noun with its article (der Bus, die Schule, das Kino), then choose the article again."
    ],
    "wrong_conjugation": [
        "The verb form has to match the subject.",
        "ich → -e, du → -st, er/sie/es → -t, wir/sie → -en.",
        "Find the sentence's subject, then pick the verb form that goes with it. After möchten or können, the main verb stays in the infinitive."
    ],
    "wrong_meaning": [
        "The sentence is grammatical but doesn't say what this row asks.",
        "Compare each word with the Vietnamese sentence: who, what, where?",
        "Is a tile grammatical but wrong in meaning, such as Zug instead of Bus?"
    ]
}


# verb_position for a question row: the generic text above is about statements (verb second).
QUESTION_VERB_POSITION_HINTS = [
    "Trong câu hỏi, động từ đứng đầu câu (câu hỏi có/không) hoặc ngay sau từ để hỏi.",
    "Câu hỏi có/không: Fährt der Zug? Câu hỏi có từ hỏi: Wohin fährt der Zug?",
    "Đặt động từ chia lên đầu câu hoặc ngay sau từ hỏi (wo, wohin, woher), rồi mới đến chủ ngữ."
]
QUESTION_VERB_POSITION_HINTS_EN = [
    "In a question, the verb goes first (yes/no) or right after the question word.",
    "Yes/no question: Fährt der Zug? Question with a question word: Wohin fährt der Zug?",
    "Put the conjugated verb first, or right after the question word (wo, wohin, woher), and the subject after it."
]


class CannedHintProvider:
    source = "canned"

    def puzzle_hint(self, puzzle: dict, level: int, lang: Optional[str] = None) -> Hint:
        hints = i18n.pick(puzzle, "hints", lang)
        return Hint(level, hints[level - 1], self.source)

    def rows_hint(self, level_cfg: dict, level: int, error_group: Optional[str],
                  lang: Optional[str] = None, question: bool = False) -> Hint:
        en = i18n.resolve(lang) == "en"
        if error_group:
            group_hints = (level_cfg.get("group_hints_en" if en else "group_hints") or {}).get(error_group)
            if not group_hints and question and error_group == "verb_position":
                group_hints = QUESTION_VERB_POSITION_HINTS_EN if en else QUESTION_VERB_POSITION_HINTS
            if not group_hints:
                group_hints = (GENERIC_ROWS_HINTS_EN if en else GENERIC_ROWS_HINTS).get(error_group)
            if group_hints:
                return Hint(level, group_hints[level - 1], self.source)
        return Hint(level, i18n.pick(level_cfg, "hints", lang)[level - 1], self.source)


_provider: HintProvider = CannedHintProvider()


def puzzle_hint(puzzle: dict, level: int, lang: Optional[str] = None) -> dict:
    if puzzle["type"] == "listen":
        from .checker import sentence_tokens, check_sentence
        tokens = sentence_tokens(puzzle["solution_code"])
        en = i18n.resolve(lang) == "en"
        if level == 1:
            text = "Replay slowly." if en else "Nghe lại chậm hơn."
        elif level == 2:
            count = len([w for t in tokens for w in t.split() if w != ","])
            text = f"Word count: {count}." if en else f"Số từ: {count}."
        elif level == 3:
            text = f"First word: {tokens[0].split()[0]}." if en else f"Từ đầu tiên: {tokens[0].split()[0]}."
        else:
            verb = next(p for p in check_sentence(tokens, puzzle["data"]["goal"]).phrases if p.role == "verb")
            text = ("Verb: " if en else "Động từ: ") + tokens[verb.start] + "."
        return Hint(level, text).as_dict()
    return _provider.puzzle_hint(puzzle, level, lang).as_dict()


def rows_hint(level_cfg: dict, level: int, error_group: Optional[str], lang: Optional[str] = None,
              question: bool = False) -> dict:
    return _provider.rows_hint(level_cfg, level, error_group, lang, question).as_dict()
