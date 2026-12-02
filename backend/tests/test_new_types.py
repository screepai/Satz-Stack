"""New bank types share grading, keep listening private, and respect selection."""
import base64
import json
import random
from collections import Counter

import pytest
from app import bank, hints, listen_tts, tutor
from .ranked_bot import answer_body


def tiles(row, text):
    remaining = list(row["data"]["lines"])
    order = []
    for chunk in text.split(" | "):
        line = next(l for l in remaining if l["text"].casefold() == chunk.casefold())
        remaining.remove(line)
        order.append({"line_id": line["id"], "indent": 0})
    return order


@pytest.mark.parametrize("typ", ["transform", "listen", "reply"])
def test_new_type_grading_and_validation(all_rows, typ):
    rows = [r for r in all_rows if r["type"] == typ and not r["debug_only"]]
    assert {r["topic"] for r in rows} == set(bank.TOPICS)
    for row in rows:
        good = bank.check_answer(row, **answer_body(row, True))
        assert good["correct"], row["id"]
        assert 2 <= len(row["data"]["lines"]) - len(row["data"]["solution"]) <= 3
        with pytest.raises(bank.Malformed):
            bank.check_answer(row, order=[row["data"]["solution"][0]] * 2)
        with pytest.raises(bank.Malformed):
            bank.check_answer(row, order=[{"line_id": "made-up", "indent": 0}])


def test_unchanged_transform_is_distinct(all_rows):
    row = next(r for r in all_rows if r["type"] == "transform" and r["grammar"] == "pronomen")
    source = row["data"]["source"].rstrip(".")
    words = source.split()
    order = []
    while words:
        line = next(l for l in row["data"]["lines"] if " ".join(words[:len(l["text"].split())]).casefold() == l["text"].casefold())
        order.append({"line_id": line["id"], "indent": 0})
        words = words[len(line["text"].split()):]
    for lang in ("vi", "en"):
        result = bank.check_answer(row, order=order, lang=lang)
        assert result["error_group"] == "unchanged_transform"
        assert "changed" in result["message"] if lang == "en" else "thay đổi" in result["message"]


def test_reply_off_topic_is_wrong_meaning(all_rows):
    row = next(r for r in all_rows if r["type"] == "reply" and r["topic"] == "variables")
    result = bank.check_answer(row, order=tiles(row, "ich | kaufe | ein Buch"))
    assert result["error_group"] == "wrong_meaning"
    public = bank.public_puzzle(row, lang="en")
    assert public["bubble"] and public["bubble_translation"]


def test_listen_privacy_hint_ladder_and_ticket(client, all_rows, monkeypatch):
    monkeypatch.setattr(listen_tts, "available", lambda: True)
    row = next(r for r in all_rows if r["type"] == "listen")
    public = bank.public_puzzle(row)
    assert row["solution_code"] not in json.dumps(public, ensure_ascii=False)
    assert "gloss" not in public and "speech" not in public
    url = listen_tts.issue(row["solution_code"])
    token = url.split("/")[-1][:-4]
    assert listen_tts.read_token(token) == row["solution_code"]
    assert row["solution_code"].encode() not in base64.urlsafe_b64decode(token)
    for level in range(1, 5):
        result = client.get(f"/api/puzzle/{row['id']}/hint?level={level}", headers={"X-Lang": "en"})
        assert result.status_code == 200
        assert result.json()["grammar"] == row["grammar"]
        assert row["solution_code"] not in result.text
    assert "Replay slowly" in hints.puzzle_hint(row, 1, "en")["text"]
    assert "Word count" in hints.puzzle_hint(row, 2, "en")["text"]
    assert "First word" in hints.puzzle_hint(row, 3, "en")["text"]
    assert "Verb" in hints.puzzle_hint(row, 4, "en")["text"]
    result = client.post(f"/api/puzzle/{row['id']}/answer", json=answer_body(row, False))
    assert result.status_code == 200
    assert result.json()["listened_text"] == row["solution_code"]
    assert result.json()["gloss"] and result.json()["speech_audio"]
    guards = []
    context = tutor._provider_context(bank.german_context(row, ""), guards)
    assert context["goal"] == {} and context["phrases"] == [] and context["verb_frame"] == []
    assert row["solution_code"] not in json.dumps(context, ensure_ascii=False)
    assert tutor._leaks_answer(row["solution_code"], guards)


def test_reply_audio_reads_the_bubble_only(all_rows, monkeypatch):
    row = next(r for r in all_rows if r["type"] == "reply")
    monkeypatch.setattr(listen_tts, "available", lambda: True)
    url = bank.public_puzzle(row)["speech_audio"]
    assert listen_tts.read_token(url.split("/")[-1][:-4]) == row["data"]["bubble"]
    monkeypatch.setattr(listen_tts, "available", lambda: False)
    assert bank.public_puzzle(row)["speech_audio"] is None


def test_cant_listen_swap_and_session_flag(client, all_rows):
    row = next(r for r in all_rows if r["type"] == "listen")
    result = client.post(f"/api/puzzle/{row['id']}/cant-listen", json={}).json()
    assert result["no_penalty"] and result["listen_disabled"]
    assert result["puzzle"]["type"] != "listen"
    assert result["puzzle"]["topic"] == row["topic"]


def test_mix_is_per_type_and_met_grammar(all_rows):
    kwargs = dict(kind="rescue", topic="variables", tier=1, level="intermediate", template_id=None, exclude_ids=[], exclude_templates=[])
    rng = random.Random(42)
    for _ in range(40):
        assert bank.select_puzzle(**kwargs, rng=rng)["type"] in bank.BASE_TYPES
    counts = Counter(bank.select_puzzle(**kwargs, met_grammar=list(bank.KEYS), rng=rng)["type"] for _ in range(1000))
    for typ, target in (("transform", .20), ("listen", .15), ("reply", .15)):
        assert abs(counts[typ] / 1000 - target) < .045, counts
    for _ in range(30):
        assert bank.select_puzzle(**kwargs, met_grammar=list(bank.KEYS), exclude_types=("listen",), rng=rng)["type"] != "listen"


def test_listening_ticket_expiry_and_surplus_chunks(all_rows, monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(listen_tts, "available", lambda: True)
    monkeypatch.setattr(listen_tts, "_tickets", {})
    now = [100.0]
    monkeypatch.setattr(listen_tts.time, "time", lambda: now[0])
    token = listen_tts.issue("Nur ein Test.").split("/")[-1][:-4]
    now[0] += listen_tts.TICKET_TTL
    with pytest.raises(HTTPException) as failure:
        listen_tts.read_token(token)
    assert failure.value.status_code == 404
    row = next(r for r in all_rows if r["type"] == "listen")
    order = [{"line_id": line["id"], "indent": 0} for line in row["data"]["lines"]]
    result = bank.check_answer(row, order=order)
    assert result["error_group"] == "extra_word"
