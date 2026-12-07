"""Authored + dynamic learning activities. Only the deterministic checker awards verified results."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import grammar_cards, i18n
from .grammar import POINTS
from .i18n import tr


ROLEPLAYS = {
    "bakery": {
        "title": ("Ở tiệm bánh", "At the bakery"), "role": "You are a bakery clerk.",
        "steps": [
            (("Chào và gọi một món bánh.", "Greet the clerk and order some bread."), "Guten Tag! Was möchten Sie?", "Ich möchte ein Brot, bitte."),
            (("Hỏi giá món bánh.", "Ask how much it costs."), "Ein Brot, gern. Haben Sie noch eine Frage?", "Wie viel kostet das Brot?"),
            (("Cảm ơn và chào tạm biệt.", "Thank the clerk and say goodbye."), "Das kostet zwei Euro.", "Danke! Auf Wiedersehen!"),
        ],
    },
    "tickets": {
        "title": ("Mua vé tàu", "Buying a train ticket"), "role": "You work at a train ticket counter.",
        "steps": [
            (("Xin mua một vé đi Berlin.", "Ask for a ticket to Berlin."), "Guten Tag! Wohin möchten Sie fahren?", "Ich möchte eine Fahrkarte nach Berlin, bitte."),
            (("Hỏi giờ tàu chạy.", "Ask when the train leaves."), "Eine Fahrkarte nach Berlin. Was möchten Sie wissen?", "Wann fährt der Zug ab?"),
            (("Cảm ơn và kết thúc cuộc nói chuyện.", "Thank the clerk and finish the conversation."), "Der Zug fährt um neun Uhr ab.", "Vielen Dank! Auf Wiedersehen!"),
        ],
    },
    "directions": {
        "title": ("Hỏi đường", "Asking for directions"), "role": "You are a helpful passer-by giving simple directions.",
        "steps": [
            (("Lịch sự hỏi nhà ga ở đâu.", "Politely ask where the station is."), "Guten Tag! Kann ich Ihnen helfen?", "Entschuldigung, wo ist der Bahnhof?"),
            (("Hỏi có thể đi bộ đến đó không.", "Ask whether you can walk there."), "Der Bahnhof ist in der Nähe.", "Kann ich zu Fuß dorthin gehen?"),
            (("Cảm ơn người chỉ đường.", "Thank the person for helping."), "Ja. Gehen Sie geradeaus und dann nach links.", "Vielen Dank für Ihre Hilfe!"),
        ],
    },
    "doctor": {
        "title": ("Đi khám bác sĩ (A2)", "At the doctor's (A2)"), "role": "You are a friendly doctor at a clinic speaking clear A2 German.",
        "steps": [
            (("Nói bạn bị đau gì và từ bao giờ.", "Describe your symptom and since when."), "Guten Tag! Was fehlt Ihnen denn?", "Ich habe seit zwei Tagen Kopfschmerzen."),
            (("Trả lời câu hỏi và hỏi cần làm gì.", "Answer and ask what you should do."), "Haben Sie auch Fieber? Sie sollten viel trinken.", "Nein, kein Fieber. Muss ich Medikamente nehmen?"),
            (("Xin giấy nghỉ ốm hoặc cảm ơn hẹn tái khám.", "Ask for a sick note or thank the doctor."), "Nehmen Sie bitte diese Tabletten und ruhen Sie sich aus.", "Kann ich bitte eine Krankschreibung bekommen? Vielen Dank!"),
        ],
    },
    "restaurant": {
        "title": ("Đặt bàn & gọi món (A2)", "At a restaurant (A2)"), "role": "You are a polite server at a cozy German restaurant.",
        "steps": [
            (("Hỏi còn bàn cho hai người không.", "Ask if there is a table for two."), "Guten Abend! Haben Sie reserviert?", "Nein, haben Sie noch einen Tisch für zwei Personen?"),
            (("Gọi món chính và đồ uống.", "Order a main dish and a drink."), "Gern, hier entlang. Was möchten Sie essen und trinken?", "Ich hätte gern die Suppe und ein stilles Wasser, bitte."),
            (("Gọi thanh toán bằng thẻ hoặc tiền mặt.", "Ask to pay by card or cash."), "Hat es Ihnen geschmeckt?", "Ja, sehr lecker! Können wir bitte mit Karte zahlen?"),
        ],
    },
    "apartment": {
        "title": ("Xem phòng trọ (A2)", "Viewing an apartment (A2)"), "role": "You are a landlord showing a small student apartment.",
        "steps": [
            (("Chào chủ nhà và hỏi về tiền thuê phòng.", "Greet the landlord and ask about the rent."), "Hallo! Kommen Sie rein. Gefällt Ihnen das Zimmer?", "Ja, das Zimmer ist sehr hell. Wie hoch ist die Miete?"),
            (("Hỏi xem tiền thuê đã gồm chi phí phụ chưa.", "Ask whether utilities are included."), "Die Miete ist vierhundert Euro im Monat.", "Sind die Nebenkosten schon inklusive?"),
            (("Nói bạn rất thích và hỏi khi nào có thể dọn vào.", "Say you like it and ask when you can move in."), "Ja, Heizung und Wasser sind dabei.", "Super! Ab wann kann ich einziehen?"),
        ],
    },
}


EXAMS = {
    "a1_schreiben": {
        "title": ("Goethe A1 · Viết (Schreiben)", "Goethe A1 · Writing (Schreiben)"),
        "level": "A1",
        "kind": "writing",
        "scenario": ("Viết email ngắn mời bạn đến quán cà phê hoặc buổi tiệc cuối tuần.",
                     "Write a short email inviting a friend to a café or weekend party."),
        "steps": [
            (("Nêu lý do viết thư và thời gian hẹn.", "State why you are writing and suggest a day/time."),
             "Teil 1/3 — Schreiben Sie: Warum schreiben Sie? Wann treffen Sie sich?",
             "Hallo Anna, ich möchte am Samstag Kaffee trinken."),
            (("Nói địa điểm gặp và hỏi bạn ấy có thể mang gì.", "Say where to meet and mention what to bring."),
             "Teil 2/3 — Schreiben Sie: Wo treffen Sie sich?",
             "Wir treffen uns im Café in der Stadt."),
            (("Viết câu hỏi xác nhận và lời chào kết thư lịch sự.", "Ask for a reply and add a friendly closing."),
             "Teil 3/3 — Fragen Sie: Hast du Zeit? Schreiben Sie einen Gruß.",
             "Hast du Zeit? Bitte schreib mir bald. Viele Grüße!"),
        ],
    },
    "a2_schreiben": {
        "title": ("Goethe A2 · Viết (Schreiben)", "Goethe A2 · Writing (Schreiben)"),
        "level": "A2",
        "kind": "writing",
        "scenario": ("Viết tin nhắn xin lỗi không đến được cuộc hẹn, giải thích lý do bằng `weil` và hẹn lịch mới.",
                     "Write a message apologizing for missing an appointment, giving a reason with `weil`, and proposing a new time."),
        "steps": [
            (("Xin lỗi và nói rõ bạn không thể đến cuộc hẹn hôm nay.", "Apologize and say you cannot make today's appointment."),
             "Teil 1/3 — Entschuldigen Sie sich: Sie können heute nicht kommen.",
             "Es tut mir leid, aber ich kann heute nicht kommen."),
            (("Giải thích lý do bằng mệnh đề `weil` (động từ ở cuối).", "Explain the reason using a `weil` clause (verb at the end)."),
             "Teil 2/3 — Warum nicht? Schreiben Sie einen Satz mit „weil“.",
             "Ich bleibe zu Hause, weil ich krank bin."),
            (("Đề xuất ngày giờ mới lịch sự và hẹn gặp lại.", "Propose a new day/time politely and close."),
             "Teil 3/3 — Schlagen Sie einen neuen Termin vor.",
             "Können wir uns am Montag treffen? Bis bald!"),
        ],
    },
    "a1_sprechen": {
        "title": ("Goethe A1 · Nói (Sprechen)", "Goethe A1 · Speaking (Sprechen)"),
        "level": "A1",
        "kind": "speaking",
        "scenario": ("Mô phỏng phần thi Nói Start Deutsch 1: tự giới thiệu, đặt câu hỏi theo thẻ từ và nhờ giúp đỡ lịch sự.",
                     "Start Deutsch 1 Speaking mock: self-introduction, theme-card question, and polite request."),
        "steps": [
            (("Teil 1: Tự giới thiệu ngắn (tên giả, quốc gia, ngôn ngữ, sở thích).", "Teil 1: Brief self-introduction (use a nickname, country, languages, hobby)."),
             "Guten Tag! Stellen Sie sich bitte kurz vor.",
             "Hallo! Ich komme aus Vietnam und ich lerne Deutsch."),
            (("Teil 2: Đặt một câu hỏi về chủ đề «Ăn uống» hoặc «Cuối tuần».", "Teil 2: Ask one question about the topic 'Food/Drink' or 'Weekend'."),
             "Gut! Thema: Essen und Trinken. Stellen Sie mir bitte eine Frage.",
             "Was trinken Sie gern am Morgen?"),
            (("Teil 3: Đưa ra một lời nhờ vả lịch sự dùng `bitte` hoặc `können`.", "Teil 3: Make a polite request using `bitte` or `können`."),
             "Sehr gut! Bitten Sie jetzt höflich um das Buch oder ein Glas Wasser.",
             "Können Sie mir bitte das Buch geben?"),
        ],
    },
    "a2_sprechen": {
        "title": ("Goethe A2 · Nói (Sprechen)", "Goethe A2 · Speaking (Sprechen)"),
        "level": "A2",
        "kind": "speaking",
        "scenario": ("Mô phỏng phần thi Nói Goethe A2: hỏi đáp đời sống, kể việc đã làm bằng Perfekt và cùng lên kế hoạch.",
                     "Goethe A2 Speaking mock: daily-life Q&A, past experience in Perfekt, and planning an activity together."),
        "steps": [
            (("Teil 1: Kể ngắn bạn thường làm gì vào cuối tuần.", "Teil 1: Briefly say what you usually do on weekends."),
             "Hallo! Was machen Sie normalerweise am Wochenende?",
             "Am Wochenende treffe ich meine Freunde und spiele Fußball."),
            (("Teil 2: Kể 1–2 việc bạn ĐÃ làm hôm qua bằng thì Perfekt.", "Teil 2: Tell 1-2 things you DID yesterday using Perfekt."),
             "Interessant! Und was haben Sie gestern gemacht?",
             "Gestern habe ich ein Buch gelesen und Kaffee getrunken."),
            (("Teil 3: Cùng hẹn đi xem phim hoặc ăn trưa vào tuần tới.", "Teil 3: Plan a movie or lunch together next week."),
             "Wollen wir nächste Woche zusammen essen gehen? Wann haben Sie Zeit?",
             "Ja, gern! Am Freitag habe ich Zeit. Gehen wir um sechs Uhr?"),
        ],
    },
}


# The 5-minute lesson's steps, in order. The browser renders each id; the server only bounds `step`.
LESSON_STEPS = ("review", "explain", "challenge")
# Input limits shared with the browser through the catalogue.
LIMITS = {"custom_scenario": 120, "grammar": 40}
# Scripted activities: each script is a list of (goal, cue, example) steps.
SCRIPTS = {"roleplay": ROLEPLAYS, "exam": EXAMS}
MAX_STEP = max([len(LESSON_STEPS), *(len(script["steps"]) for scripts in SCRIPTS.values() for script in scripts.values())]) - 1


def step_count(mode, script_id=None):
    """How many steps the activity has, or None when it takes no step."""
    if mode in SCRIPTS:
        return len(SCRIPTS[mode][script_id]["steps"]) if script_id else MAX_STEP + 1
    if mode in {"teach_back", "lesson"}:
        return len(LESSON_STEPS)
    return None


class ActivitySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["roleplay", "teach_back", "lesson", "speaking", "clinic", "exam"]
    scenario: Literal[tuple(ROLEPLAYS)] | None = None
    custom_scenario: str | None = Field(default=None, max_length=LIMITS["custom_scenario"])
    exam_id: Literal[tuple(EXAMS)] | None = None
    grammar: str | None = Field(default=None, max_length=LIMITS["grammar"])
    step: int = Field(default=0, ge=0, le=MAX_STEP)

    @model_validator(mode="after")
    def valid_activity(self):
        if self.custom_scenario is not None:
            cleaned = " ".join(self.custom_scenario.split())
            if not cleaned:
                raise ValueError("custom_scenario cannot be blank")
            self.custom_scenario = cleaned
        if self.mode == "roleplay":
            has_preset = self.scenario is not None
            has_custom = self.custom_scenario is not None
            if has_preset == has_custom or self.grammar is not None or self.exam_id is not None:
                raise ValueError("a roleplay needs either a preset scenario or a custom_scenario")
        elif self.mode == "exam":
            if self.exam_id is None or self.scenario is not None or self.custom_scenario is not None or self.grammar is not None:
                raise ValueError("exam requires an exam_id and no scenario or grammar")
        elif self.mode in {"teach_back", "lesson"}:
            if self.grammar not in grammar_cards.CARDS or self.scenario is not None or self.custom_scenario is not None or self.exam_id is not None:
                raise ValueError("the activity needs a known grammar card")
        elif self.mode == "clinic":
            if self.scenario is not None or self.custom_scenario is not None or self.exam_id is not None or self.step != 0:
                raise ValueError("clinic takes only an optional grammar focus")
            if self.grammar is not None and self.grammar not in grammar_cards.CARDS:
                raise ValueError("unknown grammar focus for clinic")
        elif self.scenario is not None or self.custom_scenario is not None or self.exam_id is not None or self.grammar is not None or self.step != 0:
            raise ValueError("speaking has no scenario, grammar or step")
        steps = step_count(self.mode, self.scenario or self.exam_id)
        if steps is not None and self.step >= steps:
            raise ValueError("step is past the end of the activity")
        return self


def _pair(value):
    return value[1 if i18n.cur() == "en" else 0]


def card(key):
    source = grammar_cards.CARDS[key]
    lang = i18n.cur()
    title = source["title"][lang]
    example = source["examples"][0]["de"]
    question = tr(f"Vì sao câu «{example}» dùng quy tắc «{title}»? Giải thích bằng lời của bạn nhé.",
                  f"Why does «{example}» use the rule «{title}»? Explain it in your own words.")
    return {"key": key, "title": title, "rule": source["rule"][lang], "example": example, "question": question}


def catalog():
    from . import misaki_live, misaki_speech, misaki_vision
    topics = {point["key"]: point["topic"] for point in POINTS}
    return {
        "roleplays": [{"id": key, "title": _pair(value["title"]),
                       "steps": [{"goal": _pair(goal), "cue": cue, "example": example}
                                 for goal, cue, example in value["steps"]]}
                      for key, value in ROLEPLAYS.items()],
        "exams": [{"id": key, "title": _pair(value["title"]), "level": value["level"], "kind": value["kind"],
                   "scenario": _pair(value["scenario"]),
                   "steps": [{"goal": _pair(goal), "cue": cue, "example": example}
                             for goal, cue, example in value["steps"]]}
                  for key, value in EXAMS.items()],
        "cards": [{**card(key), "topic": topics[key]} for key in grammar_cards.CARDS],
        "lesson_steps": list(LESSON_STEPS),
        "limits": dict(LIMITS),
        "speaking_available": misaki_speech.configured(),
        "photo_available": misaki_vision.configured(),
        "live_available": misaki_live.configured(),
    }


def describe(spec):
    if spec["mode"] == "roleplay":
        if spec.get("custom_scenario"):
            title = spec["custom_scenario"]
            return {
                "mode": "roleplay",
                "scenario": title,
                "dynamic": True,
                "role": f"Play a realistic, friendly A1-A2 German conversation partner for this situation: {title}.",
                "step": spec["step"],
                "goal": tr(
                    "Tiếp tục hội thoại tự nhiên bằng tiếng Đức A1–A2 và gợi mở bước tiếp theo.",
                    "Continue the conversation naturally in A1-A2 German and give a simple next cue.",
                ),
            }
        scenario = ROLEPLAYS[spec["scenario"]]
        goal, cue, example = scenario["steps"][spec["step"]]
        return {"mode": "roleplay", "scenario": _pair(scenario["title"]), "role": scenario["role"],
                "step": spec["step"], "goal": _pair(goal), "partner_cue": cue, "example": example}
    if spec["mode"] == "exam":
        exam = EXAMS[spec["exam_id"]]
        goal, cue, example = exam["steps"][spec["step"]]
        return {
            "mode": "exam",
            "exam_id": spec["exam_id"],
            "title": _pair(exam["title"]),
            "level": exam["level"],
            "kind": exam["kind"],
            "scenario": _pair(exam["scenario"]),
            "step": spec["step"],
            "goal": _pair(goal),
            "partner_cue": cue,
            "example": example,
        }
    if spec["mode"] in {"teach_back", "lesson"}:
        return {"mode": spec["mode"], "step": spec["step"], "card": card(spec["grammar"])}
    if spec["mode"] == "clinic":
        out = {"mode": "clinic"}
        if spec.get("grammar"):
            out["card"] = card(spec["grammar"])
        return out
    return {"mode": "speaking"}


def fallback(activity, checks=None):
    if activity["mode"] == "roleplay":
        if activity.get("dynamic"):
            text = tr(
                f"Cùng nhập vai tình huống «{activity['scenario']}» nhé! Thử nói một câu tiếng Đức ngắn để mở đầu.",
                f"Let's roleplay «{activity['scenario']}»! Try a short German sentence to keep the scene going.",
            )
        else:
            text = activity["partner_cue"] + tr(" Một cách trả lời: ", " One possible reply: ") + activity["example"]
    elif activity["mode"] == "exam":
        if checks:
            passed = sum(1 for c in checks if c.get("checked") and c.get("ok"))
            first_err = next((c for c in checks if not c.get("ok")), None)
            if first_err is None:
                text = tr(f"Tốt lắm! {passed} câu của bạn đạt kiểm tra ngữ pháp cho mục tiêu này. Mẫu tham khảo: {activity['example']}",
                          f"Nice work! {passed} sentence(s) passed the grammar checker for this exam point. Sample: {activity['example']}")
            else:
                text = (first_err.get("message") or "") + tr(f" Mẫu tham khảo: {activity['example']}", f" Sample: {activity['example']}")
            return {"text": text.strip()[:600], "mood": "happy" if first_err is None else "thinking", "action": None}
        text = activity["partner_cue"] + tr(" Mẫu tham khảo: ", " Sample: ") + activity["example"]
    elif activity["mode"] in {"teach_back", "lesson"}:
        rule = activity["card"]
        text = tr("Đối chiếu lời giải thích của bạn với quy tắc này: ", "Compare your explanation with this rule: ") + rule["rule"] + " " + rule["example"]
    elif activity["mode"] == "clinic":
        if checks:
            passed = sum(1 for c in checks if c.get("checked") and c.get("ok"))
            first_err = next((c for c in checks if not c.get("ok")), None)
            if first_err is None:
                text = tr(f"Tuyệt vời! Cả {passed} câu của bạn đều đạt kiểm tra ngữ pháp.",
                          f"Great job! All {passed} of your sentences passed the grammar checker.")
            elif first_err.get("unknown_words"):
                words = ", ".join(first_err["unknown_words"][:5])
                text = tr(f"Bộ kiểm tra A1–A2 chưa có các từ: {words}. Hãy thử diễn đạt lại bằng từ quen thuộc hơn nhé.",
                          f"The A1-A2 checker doesn't know: {words}. Try rephrasing with simpler words.")
            else:
                text = first_err.get("message") or tr("Hãy xem lại lỗi được đánh dấu bên dưới rồi sửa thử nhé.",
                                                      "Check the highlighted issue below and try revising your sentence.")
            return {"text": text[:600], "mood": "happy" if first_err is None else "thinking", "action": None}
        text = tr("Hãy viết 1–3 câu tiếng Đức ngắn để bộ kiểm tra chấm trực tiếp nhé.",
                  "Write 1-3 short German sentences and the checker will review each one.")
    else:
        text = tr("Thử nói một câu ngắn về ngày của bạn nhé. Ví dụ: Ich lerne heute Deutsch.",
                  "Try a short sentence about your day. For example: Ich lerne heute Deutsch.")
    return {"text": text[:600], "mood": "thinking", "action": None}
