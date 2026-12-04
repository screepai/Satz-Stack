"""Authored activity context. Learners advance goals; only game puzzles award checked results."""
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
}


class ActivitySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["roleplay", "teach_back", "lesson", "speaking"]
    scenario: Literal["bakery", "tickets", "directions"] | None = None
    grammar: str | None = Field(default=None, max_length=40)
    step: int = Field(default=0, ge=0, le=2)

    @model_validator(mode="after")
    def valid_activity(self):
        if self.mode == "roleplay":
            if self.scenario is None or self.grammar is not None:
                raise ValueError("a roleplay needs a scenario")
        elif self.mode in {"teach_back", "lesson"}:
            if self.grammar not in grammar_cards.CARDS or self.scenario is not None:
                raise ValueError("the activity needs a known grammar card")
        elif self.scenario is not None or self.grammar is not None or self.step != 0:
            raise ValueError("speaking has no scenario, grammar or step")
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
    from . import misaki_speech
    topics = {point["key"]: point["topic"] for point in POINTS}
    return {
        "roleplays": [{"id": key, "title": _pair(value["title"]),
                       "steps": [{"goal": _pair(goal), "cue": cue, "example": example}
                                 for goal, cue, example in value["steps"]]}
                      for key, value in ROLEPLAYS.items()],
        "cards": [{**card(key), "topic": topics[key]} for key in grammar_cards.CARDS],
        "speaking_available": misaki_speech.configured(),
    }


def describe(spec):
    if spec["mode"] == "roleplay":
        scenario = ROLEPLAYS[spec["scenario"]]
        goal, cue, example = scenario["steps"][spec["step"]]
        return {"mode": "roleplay", "scenario": _pair(scenario["title"]), "role": scenario["role"],
                "step": spec["step"], "goal": _pair(goal), "partner_cue": cue, "example": example}
    if spec["mode"] in {"teach_back", "lesson"}:
        return {"mode": spec["mode"], "step": spec["step"], "card": card(spec["grammar"])}
    return {"mode": "speaking"}


def fallback(activity):
    if activity["mode"] == "roleplay":
        text = activity["partner_cue"] + tr(" Một cách trả lời: ", " One possible reply: ") + activity["example"]
    elif activity["mode"] in {"teach_back", "lesson"}:
        rule = activity["card"]
        text = tr("Đối chiếu lời giải thích của bạn với quy tắc này: ", "Compare your explanation with this rule: ") + rule["rule"] + " " + rule["example"]
    else:
        text = tr("Thử nói một câu ngắn về ngày của bạn nhé. Ví dụ: Ich lerne heute Deutsch.",
                  "Try a short sentence about your day. For example: Ich lerne heute Deutsch.")
    return {"text": text[:600], "mood": "thinking", "action": None}
