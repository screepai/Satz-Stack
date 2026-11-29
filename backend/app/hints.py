"""Canned hints for Code Rescue and Syntax Rows (always ``source: "canned"``).

AI feedback does not go through this module: ``app/tutor.py`` (``tutor.feedback``) is called
directly from ``app/main.py`` and falls back to the authored text produced here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from . import i18n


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
                  lang: Optional[str] = None) -> Hint:
        """``level_cfg`` is the loaded Syntax Rows level (hints / group_hints keys, plus the ``_en`` siblings)."""


# Generic Syntax Rows fallbacks, used when a level file has no hints for an error group.
GENERIC_ROWS_HINTS: dict[str, list[str]] = {
    "missing_element": [
        "Câu còn thiếu một phần: ai, làm gì, với ai hay ở đâu?",
        "Đọc lại yêu cầu của hàng này và kiểm tra từng ý đã có mảnh nào thể hiện chưa.",
        "Xem mảnh động từ: nó có cần giới từ, đại từ phản thân hay một phần đứng cuối câu không?",
    ],
    "verb_position": [
        "Trong câu kể tiếng Đức, động từ chia luôn đứng ở vị trí thứ hai.",
        "Trước động từ chỉ có đúng một thành phần: chủ ngữ, một trạng từ hoặc một cụm từ.",
        "Nếu câu bắt đầu bằng Heute, chủ ngữ đứng ngay sau động từ: Heute gehe ich ... Phần tách và động từ nguyên mẫu đứng cuối câu.",
    ],
    "extra_word": [
        "Có một mảnh không thuộc câu này.",
        "Đọc câu thành tiếng: mảnh nào bị lặp hoặc không có chỗ?",
        "Bỏ mảnh được tô đỏ ra khỏi hàng rồi kiểm tra lại.",
    ],
    "wrong_preposition": [
        "Động từ này luôn đi với một giới từ cố định.",
        "Học động từ cùng giới từ của nó: warten auf, denken an, sprechen mit.",
        "Đổi mảnh giới từ được tô đỏ thành giới từ mà động từ cần.",
    ],
    "wrong_case": [
        "Giới từ hoặc động từ quyết định cách của danh từ đi sau.",
        "Akkusativ: der thành den. Dativ: der thành dem, die thành der, das thành dem.",
        "Xem từ đứng trước mảnh được tô đỏ: nó cần Akkusativ hay Dativ? Rồi đổi mạo từ cho đúng cách.",
    ],
    "wrong_article": [
        "Mỗi danh từ có một giống: der, die hoặc das.",
        "Mạo từ phải hợp với giống và số của danh từ.",
        "Học danh từ cùng mạo từ của nó (der Bus, die Schule, das Kino) rồi chọn lại mạo từ.",
    ],
    "wrong_conjugation": [
        "Động từ chia phải hợp với chủ ngữ.",
        "ich → -e, du → -st, er/sie/es → -t, wir/sie → -en.",
        "Tìm chủ ngữ của câu rồi chọn dạng động từ đúng với nó. Sau möchten hay können, động từ chính giữ nguyên mẫu.",
    ],
    "wrong_meaning": [
        "Câu đúng ngữ pháp nhưng chưa nói đúng ý của hàng này.",
        "So sánh từng từ với câu tiếng Việt: ai, cái gì, ở đâu?",
        "Có mảnh nào đúng ngữ pháp nhưng sai nghĩa không, ví dụ Zug thay cho Bus?",
    ],
    "syntax": [
        "Mỗi dòng mã phải viết đúng cú pháp Python.",
        "Đọc lại dòng bị tô đỏ: có mảnh nào thừa, thiếu hoặc nằm sai chỗ không?",
        "Thử bỏ bớt mảnh gây nhiễu và ghép lại dòng đó từ đầu theo đúng thứ tự các mảnh.",
    ],
    "bad_indent": [
        "Thụt lề cho Python biết dòng nào thuộc về khối lệnh nào.",
        "Dòng ngay sau một lệnh kết thúc bằng dấu hai chấm phải thụt vào một mức; các dòng khác thì không.",
        "Đặt mảnh đầu tiên của dòng thân khối vào cột thụt lề số 1, còn các dòng còn lại bắt đầu ở cột 0.",
    ],
    "missing_colon": [
        "Các lệnh như if, for, def kết thúc bằng dấu hai chấm.",
        "Nhìn dòng bị tô đỏ: lệnh mở khối phải có mảnh ':' ở cuối.",
        "Đặt mảnh ':' vào cuối dòng if / for / def, sau mảnh cuối cùng của dòng đó.",
    ],
    "wrong_order": [
        "Chương trình chạy từ trên xuống dưới, nên cái gì được dùng thì phải được tạo trước.",
        "Biến hoặc hàm phải được tạo ở dòng đứng trước dòng sử dụng nó.",
        "Kiểm tra lại thứ tự các hàng: đặt dòng tạo biến (hoặc def) lên trước dòng dùng nó.",
    ],
    "output_mismatch": [
        "Chương trình chạy được nhưng in ra khác với yêu cầu.",
        "So sánh đầu ra thực tế với đầu ra mong đợi để xem thiếu, thừa hay sai giá trị nào.",
        "Kiểm tra từng mảnh số và từng mảnh gây nhiễu: có mảnh nào cho giá trị gần đúng nhưng không đúng không?",
    ],
    "missing_construct": [
        "Màn này yêu cầu dùng một cấu trúc cụ thể của Python.",
        "Đầu ra đúng chưa đủ; chương trình còn phải dùng đúng cấu trúc mà đề bài muốn luyện.",
        "Xem lại các mảnh trong khay: mảnh từ khóa (for, if, def, return) nào chưa được dùng?",
    ],
    "empty": [
        "Hãy kéo các mảnh mã từ khay lên bàn chơi.",
        "Mỗi hàng của bàn chơi là một dòng lệnh; đặt các mảnh của một dòng vào cùng một hàng.",
        "Bắt đầu với dòng đầu tiên của chương trình, rồi nhấn Chạy kiểm tra.",
    ],
}


# The same fallbacks in English (same groups, same three levels).
GENERIC_ROWS_HINTS_EN: dict[str, list[str]] = {
    "missing_element": [
        "Part of the sentence is missing: who, does what, with whom or where?",
        "Read this row's goal again and check that every idea has a tile on the row.",
        "Look at the verb tile: does it need a preposition, a reflexive pronoun or a part at the end of the sentence?",
    ],
    "verb_position": [
        "In a German statement the conjugated verb is always in second position.",
        "Exactly one part comes before the verb: the subject, an adverb or a phrase.",
        "If the sentence starts with Heute, the subject comes right after the verb: Heute gehe ich ... Separable parts and infinitives go at the end.",
    ],
    "extra_word": [
        "One tile doesn't belong in this sentence.",
        "Read the sentence aloud: which tile is repeated or has no place?",
        "Take the tile marked in red off the row and check again.",
    ],
    "wrong_preposition": [
        "This verb always goes with one fixed preposition.",
        "Learn the verb together with its preposition: warten auf, denken an, sprechen mit.",
        "Swap the red preposition tile for the one the verb needs.",
    ],
    "wrong_case": [
        "The preposition or the verb decides the case of the noun that follows.",
        "Accusative: der becomes den. Dative: der becomes dem, die becomes der, das becomes dem.",
        "Look at the word before the red tile: does it need the accusative or the dative? Then change the article to match.",
    ],
    "wrong_article": [
        "Every noun has a gender: der, die or das.",
        "The article has to match the noun's gender and number.",
        "Learn each noun with its article (der Bus, die Schule, das Kino), then choose the article again.",
    ],
    "wrong_conjugation": [
        "The verb form has to match the subject.",
        "ich → -e, du → -st, er/sie/es → -t, wir/sie → -en.",
        "Find the sentence's subject, then pick the verb form that goes with it. After möchten or können, the main verb stays in the infinitive.",
    ],
    "wrong_meaning": [
        "The sentence is grammatical but doesn't say what this row asks.",
        "Compare each word with the Vietnamese sentence: who, what, where?",
        "Is a tile grammatical but wrong in meaning, such as Zug instead of Bus?",
    ],
    "syntax": [
        "Every line of code has to follow Python's syntax.",
        "Look at the line highlighted in red: is a tile extra, missing or in the wrong place?",
        "Try removing the distracting tile and build that line again, tile by tile, in the right order.",
    ],
    "bad_indent": [
        "Indentation tells Python which block a line belongs to.",
        "The line right after a statement that ends with a colon must be indented one level; the other lines are not.",
        "Put the first tile of the block's body line at indent column 1, and start every other line at column 0.",
    ],
    "missing_colon": [
        "Statements like if, for and def end with a colon.",
        "Look at the line highlighted in red: the statement that opens a block needs a ':' tile at the end.",
        "Put the ':' tile at the end of the if / for / def line, after the last tile of that line.",
    ],
    "wrong_order": [
        "A program runs from top to bottom, so whatever is used must be created first.",
        "A variable or function must be created on a line before the line that uses it.",
        "Check the order of the rows: put the line that creates the variable (or the def) above the line that uses it.",
    ],
    "output_mismatch": [
        "The program runs but prints something different from what is needed.",
        "Compare the real output with the expected output to see which value is missing, extra or wrong.",
        "Check each number tile and each distracting tile: is there one that gives a nearly right value but not the right one?",
    ],
    "missing_construct": [
        "This level asks you to use a specific Python construct.",
        "The right output is not enough; the program also has to use the construct this level wants to practise.",
        "Look at the tiles in the tray: which keyword tile (for, if, def, return) have you not used yet?",
    ],
    "empty": [
        "Drag the code tiles from the tray onto the board.",
        "Each row of the board is one line of code; put the tiles of one line in the same row.",
        "Start with the first line of the program, then press Run check.",
    ],
}


class CannedHintProvider:
    source = "canned"

    def puzzle_hint(self, puzzle: dict, level: int, lang: Optional[str] = None) -> Hint:
        hints = i18n.pick(puzzle, "hints", lang)
        return Hint(level, hints[level - 1], self.source)

    def rows_hint(self, level_cfg: dict, level: int, error_group: Optional[str],
                  lang: Optional[str] = None) -> Hint:
        en = i18n.resolve(lang) == "en"
        if error_group:
            group_hints = (level_cfg.get("group_hints_en" if en else "group_hints") or {}).get(error_group)
            if not group_hints:
                group_hints = (GENERIC_ROWS_HINTS_EN if en else GENERIC_ROWS_HINTS).get(error_group)
            if group_hints:
                return Hint(level, group_hints[level - 1], self.source)
        return Hint(level, i18n.pick(level_cfg, "hints", lang)[level - 1], self.source)


_provider: HintProvider = CannedHintProvider()


def puzzle_hint(puzzle: dict, level: int, lang: Optional[str] = None) -> dict:
    return _provider.puzzle_hint(puzzle, level, lang).as_dict()


def rows_hint(level_cfg: dict, level: int, error_group: Optional[str], lang: Optional[str] = None) -> dict:
    return _provider.rows_hint(level_cfg, level, error_group, lang).as_dict()
