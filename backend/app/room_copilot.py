"""Live classroom Teacher Co-Pilot: aggregate misconception briefing and 1-click verified follow-up set."""
from __future__ import annotations

import json
import os
from typing import Any, Optional

from . import bank, custom, custom_gen, i18n, misaki, rooms, tutor, tutor_prompts
from .i18n import tr

_COPILOT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING", "description": "2 concise sentences summarizing class accuracy and top 1-2 misconceptions."},
        "teaching_tip": {"type": "STRING", "description": "1 concrete 2-minute classroom explanation or board activity tip."},
    },
    "required": ["summary", "teaching_tip"],
}

_COPILOT_PROMPT = (
    "You are Misaki, a concise German A1–A2 classroom co-pilot helping a teacher during a live Satz Stack lesson. "
    "Write in the requested language (`lang`: vi = Vietnamese, en = English), keeping German examples in German. "
    "Plain text only, no markdown or links. Use ONLY the supplied aggregate classroom statistics; never invent "
    "student names, scores, or errors. Return JSON with `summary` (max 2 short sentences, <=280 chars) naming the "
    "top 1–2 misconceptions, and `teaching_tip` (1 actionable classroom tip, <=220 chars)."
)


def _analyze_room(code: str, teacher_key: Optional[str], lang: str) -> dict[str, Any]:
    room, players, answers = rooms.teacher_snapshot(code, teacher_key)
    total_answers = len(answers)
    total_correct = sum(a["correct"] for a in answers)
    accuracy_pct = round(100 * total_correct / total_answers) if total_answers else 0

    topic_totals: dict[str, list[int]] = {}
    mistakes: dict[str, dict[str, Any]] = {}
    missed_puzzles: dict[str, dict[str, Any]] = {}

    for ans in answers:
        t = ans["topic"]
        bucket = topic_totals.setdefault(t, [0, 0])
        bucket[0] += 1
        bucket[1] += ans["correct"]
        if not ans["correct"]:
            if ans["mistake_key"]:
                m = mistakes.setdefault(ans["mistake_key"], {"count": 0, "topics": {}, "players": set()})
                m["count"] += 1
                m["topics"][t] = m["topics"].get(t, 0) + 1
                m["players"].add(ans["player_id"])
            pid = ans["puzzle_id"]
            p = missed_puzzles.setdefault(pid, {"wrong": 0, "topic": t, "players": set()})
            p["wrong"] += 1
            p["players"].add(ans["player_id"])

    top_misconceptions = [
        {
            "key": k,
            "label": rooms.mistake_label(k, lang),
            "count": m["count"],
            "players": len(m["players"]),
            "topic": max(m["topics"], key=m["topics"].get),
        }
        for k, m in sorted(mistakes.items(), key=lambda kv: (-kv[1]["count"], kv[0]))[:3]
    ]

    weakest_topic = None
    if topic_totals:
        scored = [
            (correct / count, -(count - correct), topic)
            for topic, (count, correct) in topic_totals.items()
            if count > correct
        ]
        if scored:
            scored.sort()
            weakest_topic = scored[0][2]
    if weakest_topic is None and top_misconceptions:
        weakest_topic = top_misconceptions[0]["topic"]

    missed_bank_ids = [
        pid for pid, _ in sorted(missed_puzzles.items(), key=lambda kv: (-kv[1]["wrong"], kv[0]))
        if not custom.is_custom_id(pid)
    ][:8]

    return {
        "room": room,
        "stats": {
            "players": len(players),
            "answers": total_answers,
            "correct": total_correct,
            "accuracy_pct": accuracy_pct,
        },
        "top_misconceptions": top_misconceptions,
        "weakest_topic": weakest_topic,
        "missed_bank_ids": missed_bank_ids,
        "topic_accuracy": {
            t: {"answers": c, "correct": ok, "pct": round(100 * ok / c)}
            for t, (c, ok) in topic_totals.items()
        },
    }


def _canned_briefing(analysis: dict, lang: str) -> dict:
    stats = analysis["stats"]
    top = analysis["top_misconceptions"]
    if stats["answers"] == 0:
        return {
            "summary": tr(
                "Lớp chưa có câu trả lời nào để phân tích. Hãy đợi học sinh làm vài câu rồi bấm Phân tích lại nhé.",
                "No student answers yet. Wait for a few submissions, then analyze the class again.",
                lang,
            ),
            "teaching_tip": tr(
                "Chiếu mã QR để học sinh vào phòng và giải câu đố đầu tiên.",
                "Project the QR code so students can join and solve their first puzzles.",
                lang,
            ),
        }
    if not top:
        return {
            "summary": tr(
                f"Cả lớp đã trả lời {stats['answers']} lượt với tỷ lệ đúng {stats['accuracy_pct']}% và chưa có lỗi lặp lại nổi bật.",
                f"The class has {stats['answers']} answers at {stats['accuracy_pct']}% accuracy with no recurring misconception yet.",
                lang,
            ),
            "teaching_tip": tr(
                "Lớp đang làm rất tốt — bạn có thể chuyển sang mức Chuẩn hoặc mở một bộ câu đố nâng cao hơn.",
                "The class is doing well—consider stepping up to Standard difficulty or a custom follow-up set.",
                lang,
            ),
        }
    first = top[0]
    if len(top) >= 2:
        second = top[1]
        summary = tr(
            f"Tỷ lệ đúng hiện tại {stats['accuracy_pct']}% ({stats['answers']} lượt). Hai lỗi nổi bật nhất là «{first['label']}» ({first['count']} lần, {first['players']} HS) và «{second['label']}» ({second['count']} lần).",
            f"Current accuracy is {stats['accuracy_pct']}% ({stats['answers']} answers). Top misconceptions: «{first['label']}» ({first['count']}x, {first['players']} students) and «{second['label']}» ({second['count']}x).",
            lang,
        )
    else:
        summary = tr(
            f"Tỷ lệ đúng hiện tại {stats['accuracy_pct']}% ({stats['answers']} lượt). Lỗi phổ biến nhất là «{first['label']}» ({first['count']} lần ở {first['players']} học sinh).",
            f"Current accuracy is {stats['accuracy_pct']}% ({stats['answers']} answers). Top misconception: «{first['label']}» ({first['count']}x across {first['players']} students).",
            lang,
        )
    tip = tr(
        f"Dành 2 phút viết một câu ví dụ cho «{first['label']}» lên bảng rồi tạo bộ câu đố ôn tập ngay bên dưới.",
        f"Take 2 minutes to walk through one board example for «{first['label']}», then launch a verified follow-up set below.",
        lang,
    )
    return {"summary": summary, "teaching_tip": tip}


def briefing(code: str, teacher_key: Optional[str], client: Optional[str]) -> dict:
    """Return an aggregate classroom briefing (AI when direct Gemini is configured, deterministic authored fallback otherwise)."""
    lang = i18n.cur()
    analysis = _analyze_room(code, teacher_key, lang)
    canned = _canned_briefing(analysis, lang)
    stats = analysis["stats"]
    result = {**canned, "source": "canned"}

    if stats["answers"] > 0 and tutor.provider() == "gemini":
        payload_ctx = {
            "level": analysis["room"]["level"],
            "stats": stats,
            "weakest_topic": analysis["weakest_topic"],
            "topic_accuracy": analysis["topic_accuracy"],
            "top_misconceptions": analysis["top_misconceptions"],
        }

        def ask(_url: str, payload: str) -> dict:
            model = tutor.gemini_model("coach")
            system = _COPILOT_PROMPT + (
                "\nWrite both fields in English only; keep German examples in German."
                if lang == "en" else "\nViết cả hai trường bằng tiếng Việt; giữ ví dụ tiếng Đức bằng tiếng Đức."
            )
            req = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": payload}]}],
                "generationConfig": {
                    "maxOutputTokens": 600,
                    "temperature": 0.4,
                    "thinkingConfig": {"thinkingLevel": "MINIMAL" if model == tutor_prompts.DEFAULT_MODEL else "LOW"},
                    "responseMimeType": "application/json",
                    "responseSchema": _COPILOT_SCHEMA,
                },
                "safetySettings": tutor.SAFETY_SETTINGS,
            }
            resp = tutor.http_post(
                tutor.GEMINI_ENDPOINT.format(model=model),
                json=req,
                headers={"x-goog-api-key": os.environ["SYNTAX_STACK_GEMINI_API_KEY"]},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            if tutor._is_blocked(data):
                raise tutor.ProviderBlocked()
            parsed = tutor_prompts.parse_response(data, "misaki_puzzle")
            summary = misaki.clean_text(parsed.get("summary"), 360)
            tip = misaki.clean_text(parsed.get("teaching_tip"), 280)
            if misaki.wrong_language(summary, lang) or misaki.wrong_language(tip, lang):
                raise ValueError("copilot reply in wrong language")
            return {"summary": summary, "teaching_tip": tip}

        value, source = tutor._run("room_copilot", payload_ctx, canned, client, lang, ask, cache=True)
        result = {**value, "source": source}

    return {
        "summary": result["summary"],
        "teaching_tip": result["teaching_tip"],
        "source": result["source"],
        "stats": stats,
        "focus_topic": analysis["weakest_topic"],
        "top_misconceptions": analysis["top_misconceptions"],
        "can_build_followup": stats["answers"] > 0,
    }


def followup_set(code: str, teacher_key: Optional[str], client: Optional[str]) -> dict:
    """Create a 1-click checker-verified follow-up custom puzzle set targeting the class's live weak spots."""
    lang = i18n.cur()
    analysis = _analyze_room(code, teacher_key, lang)
    level = analysis["room"]["level"]
    sentences: list[str] = []

    for pid in analysis["missed_bank_ids"]:
        try:
            sentence = bank.get_puzzle(pid)["solution_code"]
        except bank.BankError:
            continue
        try:
            generated, _, _, clean = custom_gen.make_puzzles(sentence)
        except custom_gen.InvalidSource:
            continue
        if generated and clean not in sentences and len("\n".join([*sentences, clean])) <= 600:
            sentences.append(clean)
        if len(sentences) >= 4:
            break

    if sentences:
        made = custom.create_set("\n".join(sentences), level, client, from_misaki=True)
        top_label = analysis["top_misconceptions"][0]["label"] if analysis["top_misconceptions"] else None
        note = (
            tr(f"Bộ ôn tập từ các câu lớp hay sai nhất (trọng tâm: {top_label}).",
               f"Follow-up set built from the class's most missed puzzles (focus: {top_label}).", lang)
            if top_label else
            tr("Bộ ôn tập từ các câu lớp vừa làm sai nhiều nhất.",
               "Follow-up set built from the puzzles the class missed most.", lang)
        )
        return {"set": made, "source": "canned", "note": note, "focus_topic": analysis["weakest_topic"]}

    topic = analysis["weakest_topic"] or "conditions"
    idea = analysis["top_misconceptions"][0]["label"] if analysis["top_misconceptions"] else ""
    built = misaki.make_puzzle(topic, idea[:200], level, client)
    return {**built, "focus_topic": topic}
