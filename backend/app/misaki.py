"""Misaki German chat: safety checks, validated game actions and authored fallbacks."""
from __future__ import annotations

import logging
import random
import re
import unicodedata
from functools import partial
from typing import Any, Optional

from . import bank, custom, custom_gen, i18n, misaki_agent, misaki_animation, misaki_learning, misaki_rag, misaki_reinforcement, rows, stories, tutor, tutor_prompts
from . import misaki_profile
from .misaki_limits import LIMITS
from .difficulty import EASY, LEVELS, STANDARD
from .i18n import tr

logger = logging.getLogger(__name__)

TOPICS = ("variables", "conditions", "loops", "functions")
MOODS = ("neutral", "happy", "excited", "thinking", "worried", "sad", "shy", "dizzy")
MAX_TEXT = LIMITS["reply_chars"]  # reply text sent to the client
MAX_RAW_TEXT = 2500     # what we accept from the tutor before cutting it down
MAX_IDEA = LIMITS["idea_chars"]
MAX_NOTE = LIMITS["puzzle_note_chars"]
MAX_SENTENCES = 2500  # The creator enforces its own, lower text limit.
MAX_REVIEW_ATTEMPTS = LIMITS["review_attempts"]
MISAKI_LEVELS = (1, 2, 3, 4)
ACTION_TYPES = ("open_grammar_card", "rescue", "rows", "practice_tray", "skills", "pvp_training", "make_puzzle", "article_drill", "inline_puzzle", "stories")

TOPIC_NAMES = {
    "variables": ("Mạo từ", "Articles"), "conditions": ("Cách & giới từ", "Cases & prepositions"),
    "loops": ("Động từ", "Verbs"), "functions": ("Trật tự câu", "Word order"),
}


def topic_name(topic: str) -> str:
    vi, en = TOPIC_NAMES[topic]
    return tr(vi, en)


# --------------------------------------------------------------------------- text helpers


def fold(text: str) -> str:
    """Lower-case, accent-free (``đ`` -> ``d``, ``ß`` -> ``ss``), apostrophes dropped, punctuation turned into single spaces."""
    text = text.lower().replace("đ", "d").replace("ß", "ss").replace("’", "").replace("'", "")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


_URL = re.compile(
    r"(?:https?://|ftp://|www\.)\S+"
    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|vn|io|edu|gov|info|xyz|app|dev|ly|me|co|tv|gg)\b(?:/\S*)?",
    re.I)


def strip_urls(text: str) -> str:
    return re.sub(r"[ \t]{2,}", " ", _URL.sub("", text)).strip()


def clean_text(value: Any, limit: int) -> str:
    """Plain text from the tutor: a string, URLs removed, at most ``limit`` characters. ``ValueError`` if nothing is left."""
    if not isinstance(value, str):
        raise ValueError("text is not a string")
    text = strip_urls(value.replace("\r\n", "\n").strip())
    if not text:
        raise ValueError("empty text")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def normalize_mood(value: Any) -> str:
    if isinstance(value, str) and value.strip().lower() in MOODS:
        return value.strip().lower()
    return "neutral"


# --------------------------------------------------------------------------- safety (spec section 5)

# Folded (accent-free) patterns. Kept narrow on purpose: a false alarm only costs a kind, fixed reply.
_CRISIS = re.compile(r"\b(?:" + "|".join([
    # Vietnamese
    r"tu sat", r"tu tu", r"tu van tu", r"muon chet", r"chet di", r"chet quach", r"chet cho xong",
    r"khong muon song", r"het muon song", r"chan song", r"muon bien mat khoi", r"ket thuc cuoc song",
    r"tu lam (?:dau|dau minh|hai|bi thuong|minh bi thuong|minh dau)", r"tu hai (?:ban than|minh)",
    r"cat tay", r"rach tay", r"uong thuoc ngu de chet", r"nhay (?:lau|cau)",
    r"bi (?:danh dap|bao hanh|bao luc|hiep|cuong buc|xam hai|lam dung|nguoc dai|dam doi)",
    r"(?:bo|me|ba|cha|anh|chi|thay|ong|chu|bac|nguoi lon) (?:toi |minh )?(?:danh dap|danh toi|danh minh|dam toi|bao hanh)",
    r"bi (?:bo|me|ba|cha|anh|chi|thay|ong|chu|bac|nguoi lon) (?:danh|dam|dap)",
    # English
    r"suicid\w*", r"kill (?:myself|my self)", r"killing myself", r"want to die", r"wanna die", r"wish i (?:was|were) dead",
    r"better off dead", r"end (?:my|it all|my own) life", r"ending my life", r"dont want to (?:live|be alive|exist)",
    r"do not want to (?:live|be alive|exist)", r"no reason to live", r"self harm\w*", r"hurt(?:ing)? myself",
    r"harm(?:ing)? myself", r"cut(?:ting)? myself", r"hurts? me on purpose", r"being (?:abused|molested|raped|hit)",
    r"(?:abuses|abused|molests|molested|rapes|raped|touches|touched) me", r"sexually abus\w*",
    r"hits me", r"beats me", r"beating me",
    # German (folded: ä->a, ö->o, ü->u, ß->ss)
    r"selbstmord", r"suizid\w*", r"mich umbringen", r"umbringen will", r"will sterben", r"mochte sterben",
    r"nicht mehr leben", r"keinen sinn mehr zu leben", r"mich selbst verletzen", r"selbstverletz\w*",
    r"werde geschlagen", r"schlagt mich", r"missbraucht mich",
]) + r")\b")


_CRISIS_JA = re.compile(r"死にたい|自殺したい|生きていたくない|自分を傷つけたい|虐待されている")


def is_crisis(text: str) -> bool:
    """True when the message reads as a serious personal or safety issue (self-harm, abuse, wanting to die...)."""
    if not isinstance(text, str) or not text.strip():
        return False
    if _CRISIS_JA.search(text):
        return True
    folded = fold(text)
    if not _CRISIS.search(folded):
        return False
    # "từ từ" (slowly) folds to "tu tu" (suicide, tự tử): the accented slow form alone is not a crisis.
    nfc = unicodedata.normalize("NFC", text.lower())
    if "từ từ" in nfc and "tự tử" not in nfc and not _CRISIS.search(re.sub(r"\btu tu\b", " ", folded)):
        return False
    return True


def safety_reply() -> dict:
    return {
        "text": tr(
            "Mình rất vui vì bạn đã nói với mình. Chuyện này quan trọng lắm, nhưng mình chỉ là một nhân vật trong "
            "trò chơi nên không giúp bạn đủ được. Bạn hãy nói ngay với một người lớn bạn tin tưởng hoặc thầy cô nhé. "
            "Bạn cũng có thể gọi Tổng đài quốc gia bảo vệ trẻ em 111 (miễn phí, 24/7).",
            "I'm really glad you told me. This is important, and I'm only a game character, so I can't help "
            "you enough. Please talk to a trusted adult or a teacher right now. You can also call your local "
            "emergency number or a child helpline."),
        "source": "safety", "mood": "worried", "action": None,
    }


# --------------------------------------------------------------------------- actions (spec section 2)


def rows_level_ids() -> set[str]:
    return set(rows.load_levels())


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_action(raw: Any, *, level: str = STANDARD) -> Optional[dict]:
    """The action as one of the whitelisted shapes (only the known fields), or ``None`` when it is invalid."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")
    if kind == "open_grammar_card":
        from .grammar_cards import CARDS
        key = raw.get("key")
        return {"type": kind, "key": key} if isinstance(key, str) and key in CARDS else None
    if kind == "inline_puzzle":
        puzzle_id = raw.get("puzzle_id")
        if not isinstance(puzzle_id, str) or not puzzle_id.strip() or len(puzzle_id) > 80 or custom.is_custom_id(puzzle_id):
            return None
        try:
            row = bank.get_puzzle(puzzle_id)
        except bank.BankError:
            return None
        if row.get("debug_only") or row.get("type") not in misaki_agent._INLINE_PUZZLE_TYPES:
            return None
        safe_level = level if level in LEVELS else STANDARD
        return {"type": "inline_puzzle", "puzzle": bank.public_puzzle(row, safe_level)}
    if kind == "rescue":
        mode, level, focus = raw.get("mode"), raw.get("level"), raw.get("focus_topic")
        if focus == "":
            focus = None
        if mode not in ("rescue", "practice") or level not in LEVELS or not (focus is None or focus in TOPICS):
            return None
        return {"type": "rescue", "mode": mode, "level": level, "focus_topic": focus}
    if kind == "rows":
        level_id = raw.get("level_id")
        if not isinstance(level_id, str) or level_id not in rows_level_ids():
            return None
        return {"type": "rows", "level_id": level_id}
    if kind in ("practice_tray", "skills", "article_drill"):
        return {"type": kind}
    if kind == "stories":
        story_id = raw.get("story_id")
        if story_id is None:
            return {"type": "stories"}
        if isinstance(story_id, str) and story_id in stories.story_ids():
            return {"type": "stories", "story_id": story_id}
        return None
    if kind == "pvp_training":
        level = raw.get("misaki")
        if not _is_int(level) or level not in MISAKI_LEVELS:
            return None
        return {"type": "pvp_training", "misaki": level}
    if kind == "make_puzzle":
        topic, idea = raw.get("topic"), raw.get("idea", "")
        if topic not in TOPICS or not isinstance(idea, (str, type(None))):
            return None
        idea = strip_urls(idea or "")
        if len(idea) > MAX_IDEA:
            return None
        if "from_mistakes" in raw and type(raw["from_mistakes"]) is not bool:
            return None
        action = {"type": "make_puzzle", "topic": topic, "idea": idea}
        if "from_mistakes" in raw:
            action["from_mistakes"] = raw["from_mistakes"]
        return action
    return None


# Letters only Vietnamese uses (đ, ă, ơ, ư and the vowels with a hook or dot below). Three or more in an English
# reply means the model ignored the language: treat it as unusable so the learner gets the authored line instead.
_VI_LETTERS = set("đăơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ")


def wrong_language(text: str, language: Optional[str] = None) -> bool:
    if language == "ja":
        return re.search(r"[\u3041-\u3096\u30a1-\u30fa]", text) is None
    return i18n.resolve(language) == "en" and sum(ch in _VI_LETTERS for ch in text.lower()) >= 3


def speech_text(value: Any, language: str) -> Optional[str]:
    try:
        text = clean_text(value, MAX_TEXT)
        if not wrong_language(text, language):
            return text
    except ValueError:
        pass
    return None


def translate_speech(text: str, language: str, client: Optional[str]) -> Optional[str]:
    result = tutor.feedback(tutor_prompts.VOICE_TRANSLATION_TASK,
                            {"text": text, "voice_language": language}, "", client=client)
    return speech_text(result["text"], language)


def validate_chat_reply(raw: dict, *, requested_topic: Optional[str] = None, follow_up: bool = False,
                        previous_action: Optional[dict] = None, review_topic: Optional[str] = None,
                        voice_language: Optional[str] = None, level: str = STANDARD) -> dict:
    """Only a validated native game tool can supply a button."""
    raw = tutor_prompts.decode_chat_call(raw.get("function_calls"))
    text = raw.get("text")
    if isinstance(text, str):
        text = text[:MAX_RAW_TEXT]
        if wrong_language(text):
            raise ValueError("reply not in the request's language")
    text = clean_text(text, MAX_TEXT)
    proposal = raw["action"]
    kind = proposal["type"] if proposal else None
    if kind == "repeat_offer":
        action = previous_action
    elif kind == "follow_up_puzzle":
        if review_topic not in TOPICS:
            raise ValueError("A follow-up needs a checked topic")
        action = validate_action({"type": "make_puzzle", "topic": review_topic, "idea": proposal.get("idea")}, level=level)
    else:
        action = validate_action(proposal, level=level)
    if proposal is not None and action is None:
        raise ValueError("invalid Misaki tool arguments")
    if follow_up and not (action and action["type"] == "make_puzzle"):
        raise ValueError("a requested follow-up needs a playable puzzle")
    action_topic = (
        action.get("focus_topic")
        or action.get("topic")
        or (action.get("puzzle", {}).get("topic") if isinstance(action.get("puzzle"), dict) else None)
    ) if action else None
    if kind != "repeat_offer" and requested_topic and action_topic and action_topic != requested_topic:
        raise ValueError("action focuses on a different topic from the learner's request")
    reply = {"text": text, "mood": normalize_mood(raw.get("mood")), "action": action}
    if (animation := misaki_animation.sanitize(raw.get("animation"))) is not None:
        reply["animation"] = animation
    if (strategy := misaki_reinforcement.sanitize_strategy(raw.get("strategy"))) is not None:
        reply["strategy"] = strategy
    if (focus_grammar := misaki_reinforcement.sanitize_focus_grammar(raw.get("focus_grammar"))) is not None:
        reply["focus_grammar"] = focus_grammar
    if voice_language and (spoken := speech_text(raw.get("speech_text"), voice_language)):
        reply["speech_text"] = spoken
    return reply


def validate_puzzle_reply(raw: dict, *, voice_language: Optional[str] = None) -> dict:
    sentences = raw.get("sentences")
    if not isinstance(sentences, str) or not sentences.strip() or len(sentences) > MAX_SENTENCES:
        raise ValueError("missing or invalid sentences")
    try:
        if len(custom_gen.split_sentences(sentences)) > 4:
            raise ValueError("at most four sentences")
    except custom_gen.InvalidSource as exc:
        raise ValueError("invalid sentences") from exc
    try:
        note = clean_text(raw.get("note"), MAX_NOTE)
        if wrong_language(note):
            note = ""
    except ValueError:
        note = ""
    reply = {"sentences": sentences, "note": note}
    if note and voice_language and (spoken := speech_text(raw.get("speech_text"), voice_language)):
        reply["speech_text"] = spoken
    return reply


# --------------------------------------------------------------------------- canned Misaki (spec section 4)


_MAKE_PUZZLE = re.compile(
    r"\b(?:(?:viet|tao|lam)(?: cho (?:minh|toi|em|ban))?(?: mot| vai)? (?:cau do|bai tap)"
    r"|(?:make|write|create)(?: me| for me)?(?: a| an| some)? (?:puzzles?|exercises?))\b")

_PRACTICE = re.compile(r"\b(luyen tap|luyen|practice|practise|drill|choi)\b")
_ARTICLE_DRILL = re.compile(r"\b(?:der|die|das|genders?|giong cua danh tu|article drill)\b")
_MISTAKE_PRACTICE = re.compile(
    r"\b(?:on lai loi sai|sai hoai|sai mai|keep (?:making mistakes|failing|getting .{0,30}wrong)"
    r"|practi[cs]e my mistakes)\b")
_BORED = re.compile(r"\b(chan|buon chan|nham chan|bored|boring)\b")
_STUCK = re.compile(
    r"\b(kho|sai hoai|sai mai|sai hoai sai mai|khong hieu|khong lam duoc|bi ket|stuck|hard|difficult|confus\w*"
    r"|keep (?:failing|getting)|dont (?:get|understand)|cant (?:do|solve|get))\b")
_DE_TOPICS = {
    "variables": re.compile(r"\b(mao tu|giong|articles?|gender|der|die|das|ein|eine|kein|plural)\b"),
    "conditions": re.compile(r"\b(cach|gioi tu|cases?|prepositions?|akkusativ|accusative|dativ|dative|nominativ|nominative)\b"),
    "loops": re.compile(r"\b(dong tu|chia dong tu|verbs?|conjugat\w*|warten|helfen)\b"),
    "functions": re.compile(r"\b(trat tu cau|word order|v2|separable|modal|weil|dass|satzbau)\b"),
}


# Small talk (all matched on the folded text, so accents and case never matter).
_WHO_ARE_YOU = re.compile(
    r"\b(?:who are (?:you|u)|who r (?:you|u)|what (?:are you|is misaki|does misaki (?:mean|stand for))"
    r"|introduce yourself|tell me about yourself|your (?:full )?name"
    r"|ban la ai|chi la ai|misaki la (?:ai|gi)|ten misaki (?:la gi|nghia la gi|viet tat)"
    r"|gioi thieu(?: ve)? (?:ban than|minh|ban)|viet tat cua misaki)\b")
_HOW_ARE_YOU = re.compile(
    r"\b(?:how are (?:you|u)|how r (?:you|u)|hows it going|how is it going|how have you been|how do you do|hows life"
    r"|whats up|ban (?:co )?khoe (?:khong|ko|hok|k)\b|khoe khong|ban (?:co )?on khong|ban the nao|ban sao roi"
    r"|dao nay (?:sao|the nao|ra sao|co khoe|ban sao)|ban dang the nao|ban (?:co )?vui khong)")
_THANKS = re.compile(r"\b(?:thanks?|thank you|thx|cam on|camon)\b")
_GREETING = re.compile(r"\b(?:hi|hello|hey|hiya|howdy|yo|alo|chao|xin chao|good (?:morning|afternoon|evening|day))\b")
_WHAT_TO_PLAY = re.compile(
    r"\b(?:what (?:should|can|do) i (?:play|do|try|practice|practise|start)(?: next| now| today)?"
    r"|what to (?:play|do|try)|whats next|what next|play next|something to (?:play|do|try)"
    r"|suggest (?:me )?(?:something|a game|a level)|recommend\w*|any (?:ideas?|suggestions?)"
    r"|nen (?:choi|lam|luyen)(?: gi)?|choi gi|lam gi (?:tiep|bay gio|nhi|day)|goi y (?:cho minh |bai |man |tro choi )?"
    r"|tiep theo (?:la )?(?:gi|nao)|bai tiep theo)\b")
MAX_GREETING_WORDS = 8   # "hi" inside a long message is rarely a greeting


def _strong_topics(folded: str) -> list[str]:
    return [topic for topic in TOPICS if _DE_TOPICS[topic].search(folded)]


def _topic_of(folded: str, mood_word: bool) -> Optional[str]:
    hits = _strong_topics(folded)
    return hits[0] if hits else None


def canned_chat(messages: list[dict], context: Optional[dict] = None) -> dict:
    """Rule-based Misaki: ``{"text", "mood", "action"}``. Works with no AI at all (Vietnamese or English by request)."""
    context = context or {}
    level = context.get("level") if context.get("level") in LEVELS else STANDARD
    last = next((m["text"] for m in reversed(messages) if m.get("role") == "user"), "")
    folded = fold(last)
    bored, stuck = bool(_BORED.search(folded)), bool(_STUCK.search(folded))
    topic = _topic_of(folded, bored or stuck)
    if context.get("recent_mistakes") and _MISTAKE_PRACTICE.search(folded):
        topic = topic or next((t for t in (context.get("weak_topics") or []) if t in TOPICS), "functions")
        return {"text": tr("Mình sẽ tạo một bộ câu đố từ những lỗi sai gần đây của bạn để ôn lại nhé.",
                           "I'll make a puzzle set from your recent mistakes so you can practice them."),
                "mood": "happy", "action": {"type": "make_puzzle", "topic": topic, "idea": "",
                                            "from_mistakes": True}}
    if _MAKE_PUZZLE.search(folded):
        topic = topic or next((t for t in (context.get("weak_topics") or []) if t in TOPICS), "functions")
        name = topic_name(topic)
        return {"text": tr(f"Mình sẽ viết một bộ câu đố về {name} cho bạn nhé!",
                           f"I'll write a puzzle set about {name} for you!"),
                "mood": "happy", "action": {"type": "make_puzzle", "topic": topic, "idea": last[:MAX_IDEA]}}
    if _ARTICLE_DRILL.search(folded) and (not topic or topic == "variables"):
        return _article_offer()
    if topic:
        name = topic_name(topic)
        return {"text": tr(f"Được thôi! Mình mở Luyện tập chủ đề {name} cho bạn nhé.",
                           f"Sure! Let's open Practice on {name}."),
                "mood": "happy",
                "action": {"type": "rescue", "mode": "practice", "level": level, "focus_topic": topic}}
    if _WHAT_TO_PLAY.search(folded):
        return _recommendation(context, level)
    if bored:
        return {"text": tr("Chán rồi à? Vậy mình đấu một ván tập với mình cho vui nhé, thua cũng không sao đâu.",
                           "Feeling bored? Let's play a practice match against me, it's just for fun."),
                "mood": "excited", "action": {"type": "pvp_training", "misaki": 1}}
    if stuck:
        return {"text": tr("Ai cũng có lúc bị kẹt, không sao đâu. Mình mở khay luyện tập các lỗi bạn hay sai để ôn lại từng chút nhé.",
                           "Everyone gets stuck sometimes, it's okay. Let's open practice for the mistakes you make most and go over them step by step."),
                "mood": "worried", "action": {"type": "practice_tray"}}
    if _WHO_ARE_YOU.search(folded):
        return _pick(_who_are_you(), messages)
    if _HOW_ARE_YOU.search(folded):
        return _pick(_how_are_you(), messages)
    if _THANKS.search(folded):
        return _pick(_thanks(), messages)
    if _GREETING.search(folded) and len(folded.split()) <= MAX_GREETING_WORDS:
        return _pick(_greetings(), messages)
    return _pick(_catch_all(), messages)


def _recommendation(context: dict, level: str) -> dict:
    """"What should I play next?": one concrete pick from the learner's own context, with an action."""
    weak = next((t for t in (context.get("weak_topics") or []) if t in TOPICS), None)
    if weak == "variables":
        return _article_offer()
    if weak:
        name = topic_name(weak)
        return {"text": tr(f"Dạo này bạn hay vướng {name}, nên mình gợi ý luyện tập {name} nhé. Bấm nút bên dưới là vào chơi liền!",
                           f"You've been tripping on {name} lately, so I'd go with some {name} practice. Press the button below to jump in!"),
                "mood": "excited",
                "action": {"type": "rescue", "mode": "practice", "level": level, "focus_topic": weak}}
    if level == EASY:
        levels = {lid: lv for lid, lv in rows.load_levels().items() if lid in rows_level_ids()}
        if levels:
            first = min(levels.values(), key=lambda lv: lv.get("order", 0))
            title = tr(first["title"], first.get("title_en") or first["title"])
            return {"text": tr(f"Bạn mới bắt đầu nên thử Satz Rows màn \"{title}\" nhé, màn này nhẹ nhàng thôi. Bấm nút bên dưới để chơi!",
                               f"Since you're just starting, try the Satz Rows level \"{title}\", it's a gentle one. Press the button below to play!"),
                    "mood": "excited", "action": {"type": "rows", "level_id": first["id"]}}
    return {"text": tr("Mình nghĩ bạn nên thử một ván Wort Rescue ở đúng trình độ của bạn. Bấm nút bên dưới nhé, mình tin bạn làm được!",
                       "I think a Wort Rescue round at your level is just right for you. Press the button below, I believe in you!"),
            "mood": "excited", "action": {"type": "rescue", "mode": "rescue", "level": level, "focus_topic": None}}


def _article_offer() -> dict:
    return {"text": tr("Cùng luyện der, die, das và giống của danh từ nhé!",
                       "Let's practice der, die, das and noun genders!"),
            "mood": "happy", "action": {"type": "article_drill"}}


def _greetings() -> list[dict]:
        return [{"text": tr("Chào bạn! Mình là Misaki, cùng luyện tiếng Đức A1–A2 nhé. Bạn muốn ôn mạo từ hay ghép câu?",
                            "Hi! I'm Misaki. Let's practice A1–A2 German. Would you like to review articles or build sentences?"),
                 "mood": "happy", "action": None}]


def _who_are_you() -> list[dict]:
    return [
        {"text": tr("Mình là MISAKI — viết tắt của Meta-Inference System for Adaptive Knowledge Internalization! Nghe như tên trùm cuối nhỉ? Còn ngoài đời, mình chỉ là Multimodal Interactive Speaking And Knowledge Instructor: bạn đồng hành luyện nói và học tiếng Đức A1–A2 trong Satz Stack. Bạn muốn bắt đầu từ chủ đề nào?",
                    "I'm MISAKI — Meta-Inference System for Adaptive Knowledge Internalization! Sounds like a final boss, right? Off duty I'm just the Multimodal Interactive Speaking And Knowledge Instructor: your partner for speaking and learning A1–A2 German in Satz Stack. Which topic would you like to start with?"),
         "mood": "happy", "action": None},
    ]


def _how_are_you() -> list[dict]:
    return [
        {"text": tr("Mình khỏe, nhất là khi có bạn ghé chơi! Mình đang mê giải câu đố lắm. Còn bạn thì sao, hôm nay vui không?",
                    "I'm doing great, especially now that you're here! I'm really into puzzles today. How about you, is your day going well?"),
         "mood": "happy", "action": None},
        {"text": tr("Mình vui lắm, cảm ơn bạn đã hỏi! Hôm nay mình vừa nghĩ ra mấy câu đố hay. Còn bạn khỏe không, có muốn thử một câu không?",
                    "I'm happy, thanks for asking! I just thought up a few fun puzzles today. How are you, want to try one?"),
         "mood": "shy", "action": None},
    ]


def _thanks() -> list[dict]:
    return [
        {"text": tr("Không có gì đâu! Mình luôn sẵn sàng giúp bạn.", "You're welcome! I'm always happy to help."),
         "mood": "happy", "action": None},
        {"text": tr("Hihi, được giúp bạn là mình vui rồi! Cần gì cứ nói nhé.", "Hehe, I'm glad I could help! Just say the word if you need more."),
         "mood": "shy", "action": None},
    ]


def _catch_all() -> list[dict]:
    return [
            {"text": tr("Mình có thể giúp bạn luyện mạo từ, cách, động từ và trật tự câu tiếng Đức. Bạn muốn ôn phần nào?",
                        "I can help with German articles, cases, verbs and word order. Which would you like to review?"), "mood": "thinking", "action": None},
            {"text": tr("Cùng luyện tiếng Đức nhé. Bạn muốn ghép câu hay ôn từ?",
                        "Let's practice German. Would you like to build sentences or review words?"), "mood": "happy", "action": None},
            {"text": tr("Mình sẵn sàng giúp bạn học tiếng Đức và chơi Satz Stack. Bạn đang vướng phần nào?",
                        "I'm here to help with German and Satz Stack. Which part is troubling you?"), "mood": "neutral", "action": None},
        ]


def _pick(options: list[dict], messages: list[dict]) -> dict:
    """Rotate deterministically through ``options`` (by how many things the learner has said) and never repeat the
    reply Misaki gave last, so the same kind of message does not get the same line twice in a row."""
    user_turns = sum(1 for m in messages if m.get("role") == "user")
    previous = next((m["text"].strip() for m in reversed(messages) if m.get("role") == "misaki"), None)
    start = user_turns % len(options)
    for step in range(len(options)):
        choice = options[(start + step) % len(options)]
        if choice["text"] != previous:
            return choice
    return options[start]


# --------------------------------------------------------------------------- chat flow


_CANNED_REVIEW_QUESTION = re.compile(
    r"\b(?:review|how did i do|what did i get|what (?:did i do|went) wrong|why (?:was|is) (?:my|that|it)|"
    r"which (?:puzzles?|answers?)|on lai|dung va sai|dung o dau|sai o dau|tai sao minh|vi sao minh)\b"
)


def _checked_review(pending: dict) -> list[dict]:
    puzzles = None
    if pending.get("set_id"):
        try:
            puzzles = custom.misaki_puzzles(pending["set_id"])
        except custom.CustomError as exc:
            if exc.status == 422:
                raise
            return []
    checked = []
    counts: dict[str, int] = {}
    for attempt in reversed(pending["attempts"]):
        puzzle_id = attempt["puzzle_id"]
        if puzzles is not None:
            puzzle = puzzles.get(puzzle_id)
            if puzzle is None:
                continue
        elif custom.is_custom_id(puzzle_id):
            # Custom attempts need the pending set id and its server-owned Misaki marker.
            continue
        else:
            try:
                puzzle = bank.get_puzzle(puzzle_id)
            except bank.BankError:
                continue
        if counts.get(puzzle_id, 0) >= 2:
            continue
        option_id, order = attempt.get("option_id"), attempt.get("order")
        try:
            result = bank.check_answer(puzzle, option_id=option_id, order=order,
                                       reveal=attempt.get("reveal", False))
            evidence = bank.attempt_context(puzzle, result, option_id=option_id, order=order)
        except bank.BankError:
            continue
        counts[puzzle_id] = counts.get(puzzle_id, 0) + 1
        checked.append({**evidence, "puzzle_id": puzzle_id, "topic": puzzle["topic"], "correct": result["correct"],
                        "error_group": result["error_group"], "review_focus": result.get("review_focus")})
    return list(reversed(checked))


def _checked_rows_review(pending: dict) -> list[dict]:
    level_id = pending["level_id"]
    lv = rows.get_level(level_id)
    current = rows.run_level(lv, pending["rows"])
    previous = rows.run_level(lv, pending["previous_rows"]) if pending.get("previous_rows") is not None else None
    target = current["row"] if current["row"] is not None else previous["row"] if previous else None
    row = target if target is not None else 0
    checked = []
    for result in (previous, current):
        if result is None or (result is previous and (result["passed"] or result["row"] != row)):
            continue
        evidence = result["sentences"][row]
        correct = row in result["rows_passed"]
        checked.append({**evidence, "puzzle_id": f"{level_id}:{row}", "type": "rows", "topic": lv["concept"],
                        "choice": evidence["sentence"], "correct": correct, "diagnosis": result["message"],
                        "solution": evidence["sentence"] if correct else None, "reference": None,
                        "error_group": result["error_group"], "review_focus": result.get("review_focus")})
    return checked


def _review_reply(review: list[dict]) -> dict:
    right = sum(attempt["correct"] for attempt in review)
    wrong = len(review) - right
    summary = tr(f"Các lượt gần đây: {right} đúng, {wrong} sai.", f"Recent attempts: {right} correct, {wrong} incorrect.")
    details = [summary]
    latest_wrong = next((attempt for attempt in reversed(review) if not attempt["correct"]), None)
    if latest_wrong:
        detail = latest_wrong["reference"] or latest_wrong["diagnosis"]
        if latest_wrong["choice"]:
            choice = " · ".join(latest_wrong["choice"].splitlines())
            detail = tr(f"Bạn chọn `{choice}`. ", f"You chose `{choice}`. ") + detail
        details.append(detail)
    latest_right = next((attempt for attempt in reversed(review) if attempt["correct"]), None)
    if latest_right:
        choice = latest_right["choice"]
        reference = latest_right["reference"] or ""
        if choice and choice not in reference:
            details.append(tr(f"Bạn đã trả lời đúng: `{choice}`", f"You got it right: `{choice}`"))
        if reference and not latest_wrong:
            details.append(reference)
    return {"text": clean_text(" ".join(details), MAX_TEXT), "mood": "thinking" if wrong else "happy", "action": None}


def _offer_review_retry(reply: dict, review: list[dict], context: dict) -> dict:
    miss = next((attempt for attempt in reversed(review) if attempt["review_focus"]), None)
    if not miss:
        return reply
    try:
        puzzle_id = miss["puzzle_id"]
        if miss["type"] == "rows":
            level_id, row = puzzle_id.split(":")
            original = rows.review_source(rows.get_level(level_id), int(row))
        else:
            original = custom.get_puzzle(puzzle_id) if custom.is_custom_id(puzzle_id) else bank.get_puzzle(puzzle_id)
        retry = bank.review_variant(original, miss["review_focus"])
    except (bank.NotFound, custom.CustomError):
        return reply
    if not retry:
        return reply
    return {**reply, "action": {"type": "retry_puzzle", "focus": miss["review_focus"],
                                "puzzle": bank.public_puzzle(retry, context.get("level") or STANDARD)}}


CHECKED_ACTIVITY_MODES = frozenset({"clinic", "roleplay", "speaking", "exam"})


def _learner_context(context: Optional[dict]) -> dict:
    if not context:
        return {}
    learner: dict[str, Any] = {"level": context.get("level"), "weak_topics": list(context.get("weak_topics") or [])}
    if context.get("profile"):
        learner["reported_profile"] = context["profile"]
        learner["reported_recurring_mistakes"] = misaki_profile.patterns(context.get("grammar_history", []))
    if context.get("recent_mistakes"):
        learner["recent_mistakes"] = True
    if context.get("grammar_history"):
        learner["reported_grammar_history"] = [
            point for point in context["grammar_history"] if point["key"] in bank.KEYS]
    if context.get("mistake_habits"):
        learner["reported_mistake_habits"] = list(context["mistake_habits"][:8])
    if context.get("due_reviews"):
        learner["reported_due_reviews"] = [
            item for item in context["due_reviews"][:LIMITS["due_reviews"]] if item.get("grammar") in bank.KEYS]
    if reinforced := misaki_reinforcement.summarize_for_agent(context.get("reinforcement")):
        learner["reinforcement"] = reinforced
    if diary := context.get("diary"):
        sessions = []
        for entry in diary[:LIMITS["diary_entries"]]:
            if not isinstance(entry, dict):
                continue
            item = {k: v for k, v in entry.items() if v not in (None, "")}
            if isinstance(item.get("note"), str):
                item["note"] = _redact_chat(item["note"])[:120]
            if item.get("date") and item.get("mode"):
                sessions.append(item)
        if sessions:
            learner["recent_sessions"] = sessions
    if leeches := context.get("leeches"):
        clean_leeches = [_redact_chat(w)[:60] for w in leeches[:8] if isinstance(w, str) and w.strip()]
        if clean_leeches:
            learner["vocab_leeches"] = clean_leeches
    return learner


def _ai_context(messages: list[dict], context: Optional[dict], review: list[dict]) -> dict:
    ctx = {"messages": [{"role": m["role"], "text": m["text"]} for m in messages],
           "rows_levels": sorted(rows_level_ids())}
    if context:
        ctx["learner"] = {"level": context.get("level"), "weak_topics": list(context.get("weak_topics") or [])}
        if context.get("profile"):
            ctx["learner"]["reported_profile"] = context["profile"]
            ctx["learner"]["reported_recurring_mistakes"] = misaki_profile.patterns(context.get("grammar_history", []))
        if context.get("recent_mistakes"):
            ctx["learner"]["recent_mistakes"] = True
    if review:
        ctx["puzzle_review"] = review
    return ctx


def _respect_rows_unlocks(reply: dict, completed: Optional[list[str]]) -> dict:
    action = reply.get("action")
    if completed is None or not action or action["type"] != "rows":
        return reply
    levels = rows.list_levels()
    target = next((i for i, level in enumerate(levels) if level["id"] == action["level_id"]), -1)
    if target <= 0 or levels[target - 1]["id"] in completed:
        return reply
    playable = target - 1
    while playable > 0 and levels[playable - 1]["id"] not in completed:
        playable -= 1
    wanted, previous = levels[target]["order"], levels[target - 1]["order"]
    text = tr(f"Màn {wanted} đang khóa. Hoàn thành Màn {previous} để mở nhé.",
              f"Level {wanted} is locked. Finish Level {previous} to unlock it.")
    if playable < target - 1:
        first = levels[playable]["order"]
        text += tr(f" Bạn có thể bắt đầu ở Màn {first}.", f" You can start with Level {first}.")
    return {"text": text, "source": "canned", "mood": "happy",
            "action": {"type": "rows", "level_id": levels[playable]["id"]}}


def _redact_chat(text: str) -> str:
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[^\W\d_]{2,}", "[đã ẩn]", text)
    return re.sub(r"(?<!\w)\+?\d(?:(?:[ ()\-]|\.(?=\d))*\d){7,}(?!\w)", "[đã ẩn]", text)


def _tag_reinforcement(reply: dict, *, activity: Optional[dict] = None, review: Optional[list[dict]] = None) -> dict:
    if reply.get("source") == "safety":
        return reply
    strategy = misaki_reinforcement.infer_strategy(
        reply.get("strategy"),
        action=reply.get("action"),
        word_cards=reply.get("word_cards"),
        sentence_checks=reply.get("sentence_checks"),
    )
    focus = misaki_reinforcement.infer_focus_grammar(
        reply.get("focus_grammar"),
        action=reply.get("action"),
        activity=activity,
        sentence_checks=reply.get("sentence_checks"),
        review=review,
    )
    if strategy and reply.get("strategy") != strategy:
        reply = {**reply, "strategy": strategy}
    if focus and reply.get("focus_grammar") != focus:
        reply = {**reply, "focus_grammar": focus}
    return reply


def chat(messages: list[dict], context: Optional[dict], client: Optional[str], *,
         voice_language: Optional[str] = None, rehearsal: bool = False,
         on_event: Optional[Any] = None) -> dict:
    """``{"text", "source", "mood", "action"}``. The safety check runs first and never calls the tutor."""
    last = messages[-1]["text"]
    if is_crisis(last):
        return safety_reply()
    context = context or {}
    provider = tutor.provider()
    redacted_messages = [
        {**m, "text": _redact_chat(m["text"]) if m["role"] == "user" else m["text"]}
        for m in messages
    ]
    if context.get("activity"):
        spec = context["activity"]
        if spec.get("custom_scenario") and is_crisis(spec["custom_scenario"]):
            return safety_reply()
        activity = misaki_learning.describe(spec)
        # One name everywhere (`activity.sentence_checks`, reply `sentence_checks`) for the checker's verdicts.
        # Clinic is about the learner's own sentences, so it reports every one, even unverifiable ones; the
        # conversational modes only surface sentences the checker could actually verify.
        sentence_checks = None
        if activity["mode"] in CHECKED_ACTIVITY_MODES:
            batch = misaki_agent.check_sentences_batch(last, lang=i18n.cur())
            sentence_checks = batch if activity["mode"] == "clinic" else [c for c in batch if c.get("checked")]
            sentence_checks = sentence_checks or None
            if sentence_checks:
                activity = {**activity, "sentence_checks": sentence_checks}
        if provider is None:
            reply = {**misaki_learning.fallback(activity, checks=sentence_checks), "source": "canned"}
            if sentence_checks:
                reply["sentence_checks"] = [misaki_agent._public_check_card(c) for c in sentence_checks]
            return _tag_reinforcement(reply, activity=activity)

        def validate_activity(raw):
            reply = validate_chat_reply(raw, voice_language=voice_language)
            if reply.get("action") is not None:
                raise ValueError("activity replies cannot launch another activity")
            return reply

        if provider == "gemini":
            envelope = {
                "learner": _learner_context(context),
                "activity": activity,
                **({"voice_language": voice_language} if voice_language else {}),
            }
            if memory_recall := misaki_rag.recall_memory(_redact_chat(last), context.get("memory") or ()):
                envelope["memory_recall"] = memory_recall
            return _tag_reinforcement(
                misaki_agent.run_chat_agent(
                    messages=redacted_messages,
                    context_envelope=envelope,
                    lang=i18n.cur(),
                    fallback=lambda: misaki_learning.fallback(activity, checks=sentence_checks),
                    validate=validate_activity,
                    client=client,
                    allow_action=False,
                    level=context.get("level") if context.get("level") in LEVELS else STANDARD,
                    completed=context.get("rows_completed"),
                    voice_language=voice_language,
                    initial_checks=sentence_checks,
                    on_event=on_event,
                ),
                activity=activity,
            )
        canned = misaki_learning.fallback(activity, checks=sentence_checks)
        ai_context = _ai_context(redacted_messages, context, [])
        ai_context["activity"] = activity
        query = activity.get("card", {}).get("title", "") + " " + _redact_chat(last)
        ai_context["retrieved_context"] = misaki_rag.retrieve(query, i18n.cur(), client=client)
        if voice_language:
            ai_context["voice_language"] = voice_language
        reply = tutor.ask_json(tutor_prompts.CHAT_TASK, ai_context, canned, validate_activity, client=client)
        if sentence_checks:
            reply["sentence_checks"] = [misaki_agent._public_check_card(c) for c in sentence_checks]
        return _tag_reinforcement(reply, activity=activity)
    folded = fold(last)
    configured = provider is not None
    pending = context.get("puzzle_review")
    rows_pending = context.get("rows_review")
    puzzle_request = context.get("puzzle_request")
    follow_up = puzzle_request == "follow_up"
    wants_review = bool(puzzle_request or ((pending or rows_pending) and _CANNED_REVIEW_QUESTION.search(folded)))
    review = []
    if configured or wants_review:
        if rows_pending:
            review = _checked_rows_review(rows_pending)
        elif pending:
            review = _checked_review(pending)
    review_topic = review[-1]["topic"] if review else None
    if wants_review and not review and puzzle_request:
        return {"text": tr("Mình chưa tìm thấy lượt làm đã chấm. Bạn thử trả lời một câu đố mới của mình nhé.",
                           "I couldn't find a checked attempt. Try answering one of my new puzzles first."),
                "mood": "thinking", "action": None, "source": "canned"}

    def build_canned() -> dict:
        if wants_review and not review:
            return {"text": tr("Mình chưa tìm thấy lượt làm đã chấm. Bạn thử trả lời một câu đố mới của mình nhé.",
                               "I couldn't find a checked attempt. Try answering one of my new puzzles first."),
                    "mood": "thinking", "action": None}
        if follow_up:
            return {"text": tr("Thử thêm một câu cùng chủ đề nhé.", "Try one more puzzle on the same idea."),
                    "mood": "thinking", "action": validate_action({"type": "make_puzzle", "topic": review_topic, "idea": ""})}
        return _review_reply(review) if wants_review else canned_chat(messages, context)

    if not configured:
        reply = {**build_canned(), "source": "canned"}
    else:
        previous_action = None
        if len(messages) > 1 and messages[-2]["role"] == "misaki":
            previous_action = validate_action(context.get("previous_action"))
        memory = [_redact_chat(text) for text in context.get("memory", []) if not is_crisis(text)]
        topics = _strong_topics(folded)
        requested_topic = review_topic if follow_up else topics[0] if len(topics) == 1 else None
        level = context.get("level") if context.get("level") in LEVELS else STANDARD
        validate = partial(validate_chat_reply, requested_topic=requested_topic, follow_up=follow_up,
                           previous_action=previous_action, review_topic=review_topic, voice_language=voice_language,
                           level=level)
        if provider == "gemini":
            recalled = misaki_rag.recall_memory(_redact_chat(last), memory)
            envelope: dict[str, Any] = {
                "learner": _learner_context(context),
                "puzzle_review": review or None,
                "puzzle_request": puzzle_request,
                "previous_action": previous_action,
                "voice_language": voice_language,
                "memory_recall": recalled or None,
            }
            reply = misaki_agent.run_chat_agent(
                messages=redacted_messages,
                context_envelope=envelope,
                lang=i18n.cur(),
                fallback=build_canned,
                validate=validate,
                client=client,
                allow_action=True,
                level=level,
                completed=context.get("rows_completed"),
                review=review,
                voice_language=voice_language,
                on_event=on_event,
            )
        else:
            canned = build_canned()
            ai_context = _ai_context(redacted_messages, context, review)
            ai_context["retrieved_context"] = misaki_rag.retrieve(_redact_chat(last), i18n.cur(), memory, client=client)
            if context.get("grammar_history"):
                ai_context.setdefault("learner", {})["reported_grammar_history"] = [
                    point for point in context["grammar_history"] if point["key"] in bank.KEYS]
            if voice_language:
                ai_context["voice_language"] = voice_language
            if previous_action:
                ai_context["previous_action"] = previous_action
            if puzzle_request:
                ai_context["puzzle_request"] = puzzle_request
            reply = tutor.ask_json(tutor_prompts.CHAT_TASK, ai_context, canned, validate, client=client)
    if wants_review and not follow_up and (puzzle_request == "review" or (pending and pending.get("set_id"))):
        reply = _offer_review_retry(reply, review, context)
    return _tag_reinforcement(_respect_rows_unlocks(reply, context.get("rows_completed")), review=review)


# Each set is checked through the same creator as learner-pasted sentences.
AUTHORED: dict[str, list[str]] = {
    "variables": [
        "Der Hund ist hier.\nDie Katze ist dort.",
        "Der Mann hat einen Hund.\nDie Frau hat eine Katze.",
        "Das Kind liest ein Buch.\nDie Frau liest eine Zeitung.",
    ],
    "conditions": [
        "Das Buch liegt auf dem Tisch.\nIch lege das Buch auf den Tisch.",
        "Der Hund ist im Park.\nIch gehe in den Park.",
        "Das Buch liegt im Regal.\nIch stelle das Buch in das Regal.",
    ],
    "loops": [
        "Ich trinke Kaffee.\nDu trinkst Tee.",
        "Ich spiele heute.\nDu spielst heute.",
        "Wir kommen heute.\nIhr kommt heute.",
    ],
    "functions": [
        "Wir rufen die Oma an.\nIch rufe den Mann an.",
        "Ich kann nach Hause gehen.\nWir können nach Hause gehen.",
        "Du rufst die Oma an.\nIhr ruft den Mann an.",
    ],
}


def _canned_note(topic: str) -> str:
    name = topic_name(topic)
    return tr(f"Mình viết sẵn vài câu tiếng Đức về {name} cho bạn. Hãy chú ý quy tắc khi giải nhé!",
              f"I wrote some German sentences about {name} for you. Look for the grammar pattern as you solve them!")


def _mistake_set(puzzle_ids: list[str], level: str, client: Optional[str]) -> Optional[dict]:
    sentences = []
    for puzzle_id in puzzle_ids:
        if custom.is_custom_id(puzzle_id):
            continue
        try:
            sentence = bank.get_puzzle(puzzle_id)["solution_code"]
        except bank.NotFound:
            continue
        try:
            generated, _, _, sentence = custom_gen.make_puzzles(sentence)
        except custom_gen.InvalidSource:
            continue
        if generated and sentence not in sentences and len("\n".join([*sentences, sentence])) <= 600:
            sentences.append(sentence)
    if not sentences:
        return None
    try:
        made = custom.create_set("\n".join(sentences), level, client, from_misaki=True)
    except custom.CustomError as exc:
        if exc.status != 422:
            raise
        return None
    return {"set": made, "source": "canned",
            "note": tr("Mình tạo bộ câu đố này từ những lỗi sai gần đây của bạn. Cùng ôn lại nhé!",
                       "I built this puzzle set from your recent mistakes. Let's practice them again!")}


def make_puzzle(topic: str, idea: str, level: str, client: Optional[str], *,
                voice_language: Optional[str] = None, from_puzzles: Optional[list[str]] = None) -> dict:
    """Only create_set can accept a tutor's sentences; its rate limit passes through."""
    if from_puzzles and (made := _mistake_set(from_puzzles, level, client)):
        return made
    if tutor.configured():
        context = {"topic": topic, "idea": idea, "level": level}
        if voice_language:
            context["voice_language"] = voice_language
        validator = partial(validate_puzzle_reply, voice_language=voice_language)
        reply = tutor.ask_json("misaki_puzzle", context, {"sentences": "", "note": ""}, validator, client=client)
        for attempt in range(2):
            if reply["source"] != "ai":
                break
            try:
                made = custom.create_set(reply["sentences"], level, client, from_misaki=True)
            except custom.CustomError as exc:
                if exc.status == 429:
                    raise
                logger.info("misaki puzzle: AI sentences rejected (%s, attempt=%d)", exc.status, attempt + 1)
                if attempt == 0 and tutor.provider() == "gemini":
                    repair_ctx = {**context, "previous_sentences": reply["sentences"], "checker_error": str(exc)}
                    reply = tutor.ask_json("misaki_puzzle", repair_ctx, {"sentences": "", "note": ""},
                                           validator, client=client, cache=False)
                    continue
                break
            else:
                result = {"set": made, "source": "ai", "note": reply["note"] or _canned_note(topic)}
                if "speech_text" in reply:
                    result["speech_text"] = reply["speech_text"]
                return result
    candidates = AUTHORED[topic][:]
    random.shuffle(candidates)
    last = None
    for text in candidates:
        try:
            return {"set": custom.create_set(text, level, client, from_misaki=True),
                    "source": "canned", "note": _canned_note(topic)}
        except custom.CustomError as exc:
            if exc.status == 429:
                raise
            last = exc
    raise custom.CustomError(
        tr("Misaki chưa nghĩ ra câu đố nào lúc này. Bạn thử lại sau nhé.",
           "Misaki couldn't come up with a puzzle right now. Please try again later."), 503) from last
