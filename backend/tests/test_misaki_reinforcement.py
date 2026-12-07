"""Tests for Misaki Levels 1 & 2 online reinforcement (strategy bandit + cross-mode transfer)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app import main, misaki, misaki_agent, misaki_reinforcement, tutor


def test_error_group_to_grammar_and_inference():
    assert misaki_reinforcement.error_group_to_grammar("wrong_article") == "genus"
    assert misaki_reinforcement.error_group_to_grammar("verb_position") == "v2"
    assert misaki_reinforcement.error_group_to_grammar("unknown_group") is None

    assert misaki_reinforcement.infer_strategy(None, action={"type": "inline_puzzle"}) == "inline_drill"
    assert misaki_reinforcement.infer_strategy(None, word_cards=[{"word": "Tisch"}]) == "word_anchor"
    assert misaki_reinforcement.infer_strategy("contrast_pair", word_cards=[{"word": "Tisch"}]) == "contrast_pair"
    assert misaki_reinforcement.infer_focus_grammar(
        None, sentence_checks=[{"checked": True, "ok": False, "error_group": "wrong_article"}]
    ) == "genus"


def test_summarize_for_agent_prioritizes_regressed_and_transfer_due():
    snap = {
        "preferred_strategies": ["contrast_pair", "inline_drill"],
        "avoid_strategies": ["hint_first"],
        "explore_strategy": "word_anchor",
        "transfer_skills": [
            {"grammar": "genus", "stage": "mastered", "confidence": 0.92, "modes": ["puzzle", "clinic"], "regressions": 0},
            {"grammar": "dativ", "stage": "regressed", "confidence": 0.45, "modes": ["puzzle", "roleplay"], "regressions": 2},
            {"grammar": "v2", "stage": "transfer_due", "confidence": 0.72, "modes": ["puzzle"], "regressions": 0},
        ],
    }
    summary = misaki_reinforcement.summarize_for_agent(snap)
    assert summary is not None
    assert summary["preferred_strategies"] == ["contrast_pair", "inline_drill"]
    assert summary["avoid_strategies"] == ["hint_first"]
    assert summary["explore_strategy"] == "word_anchor"
    assert summary["regressed_skills"][0]["grammar"] == "dativ"
    assert summary["regressed_skills"][0]["regressions"] == 2
    assert summary["transfer_due_skills"][0]["grammar"] == "v2"
    assert summary["mastered_skills"] == ["genus"]


def test_diagnose_habits_prioritizes_regressed_and_surfaces_reinforcement():
    learner = {
        "weak_topics": ["conditions"],
        "reinforcement": {
            "preferred_strategies": ["contrast_pair"],
            "avoid_strategies": ["hint_first"],
            "regressed_skills": [{"grammar": "dativ", "confidence": 0.4, "modes": ["puzzle", "clinic"], "regressions": 1}],
        },
    }
    diag = misaki_agent.execute_tool(
        "diagnose_habits", {}, lang="en", client="127.0.0.1", completed=[], unrevealed_review=False, learner=learner
    )
    assert diag["recommended_plan"][0]["action"] == "inline_puzzle"
    assert diag["recommended_plan"][0]["grammar"] == "dativ"
    assert diag["reinforcement"]["preferred_strategies"] == ["contrast_pair"]


def test_chat_endpoint_accepts_reinforcement_and_returns_strategy(client, monkeypatch):
    monkeypatch.setenv("SYNTAX_STACK_GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)

    captured: dict = {}

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {
                        "parts": [{
                            "functionCall": {
                                "name": "respond",
                                "args": {
                                    "text": "Mit takes Dativ: `mit dem Hund`, not `mit den Hund`.",
                                    "mood": "happy",
                                    "strategy": "contrast_pair",
                                    "focus_grammar": "dativ",
                                },
                            }
                        }]
                    },
                }]
            }

    def fake_post(url, *, json=None, headers=None, timeout=None):
        captured["body"] = json
        return _FakeResp()

    monkeypatch.setattr(tutor, "http_post", fake_post)

    resp = client.post(
        "/api/misaki/chat",
        headers={"X-Lang": "en"},
        json={
            "messages": [{"role": "user", "text": "Why is mit dem Hund right?"}],
            "voice": False,
            "context": {
                "level": "standard",
                "reinforcement": {
                    "preferred_strategies": ["contrast_pair"],
                    "avoid_strategies": ["hint_first"],
                    "explore_strategy": "word_anchor",
                    "strategy_stats": [{"strategy": "contrast_pair", "wins": 4, "tries": 4}],
                    "transfer_skills": [
                        {"grammar": "dativ", "stage": "regressed", "confidence": 0.4, "modes": ["puzzle", "clinic"], "regressions": 1}
                    ],
                },
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["strategy"] == "contrast_pair"
    assert body["focus_grammar"] == "dativ"
    # Verify reinforcement context reached the agent prompt envelope
    user_payload = captured["body"]["contents"][-1]["parts"][0]["text"]
    assert "contrast_pair" in user_payload
    assert "regressed_skills" in user_payload


def test_browser_vocabulary_module_is_generated_from_python_source():
    """frontend/js/misaki-reinforcement-vocab.js must match misaki_reinforcement.py exactly.

    If this fails, run: backend/.venv/Scripts/python.exe backend/scripts/gen_misaki_vocab.py"""
    from pathlib import Path

    from app import misaki_reinforcement

    path = Path(__file__).resolve().parents[2] / misaki_reinforcement.JS_VOCAB_PATH
    on_disk = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert on_disk == misaki_reinforcement.js_vocabulary_module()
    assert set(misaki_reinforcement.STAGE_PRIORITY) == set(misaki_reinforcement.TRANSFER_STAGES)
