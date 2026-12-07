"""Custom sentences use the bank's reconstruction/checking contract end to end."""
import itertools
import json
import re
import sqlite3

import pytest

from app import bank, custom, custom_gen, misaki_voice, pvp, ranked, rooms, rows, tutor
from app.difficulty import LEVELS
from app.checker import check_sentence, sentence_tokens
from .ranked_bot import answer_body


@pytest.fixture(autouse=True)
def custom_db(tmp_path, monkeypatch):
    path = tmp_path / "custom.sqlite"
    monkeypatch.setenv("SYNTAX_STACK_CUSTOM_DB", str(path))
    monkeypatch.setattr(custom, "DB_PATH", path)
    custom.reset_rate_limits()
    yield path
    custom.reset_rate_limits()


def create(client, text="Wir rufen die Oma an.", **kwargs):
    response = client.post("/api/custom/sets", json={"text": text, **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("sentence,topic", [
    ("Wir rufen die Oma an.", "functions"),
    ("Ich warte auf den Bus.", "conditions"),
    ("Der Mann gibt dem Kind einen Apfel.", "conditions"),
])
def test_requested_sets_and_all_answers_over_http(client, sentence, topic):
    made = create(client, sentence)
    assert re.fullmatch(r"[a-z2-7]{8}", made["id"])
    assert made["text"] == sentence
    assert made["topic"] == topic
    assert made["skipped"] == []
    assert {p["type"] for p in made["puzzles"]} == set(bank.BASE_TYPES)
    for n, public in enumerate(made["puzzles"], 1):
        pid = public["id"]
        assert pid == f"c-{made['id']}-{n}"
        row = custom.get_puzzle(pid)
        assert row["template_id"] == "custom" and row["debug_only"] == 0 and row["tier"] == 1
        assert row["expected_output"] == "" and row["solution_code"] == sentence
        assert len(row["hints"]) == len(row["hints_en"]) == 3
        assert row["prompt"] and row["prompt_en"] and row["explanation"] and row["explanation_en"]
        assert public == bank.public_puzzle(row)
        assert "goal" not in public and "solution_code" not in public
        assert row["data"]["lang"] == public["lang"] == "de"
        url = f"/api/puzzle/{pid}"
        correct = client.post(url + "/answer", json=answer_body(row, True))
        assert correct.status_code == 200, correct.text
        assert correct.json()["correct"] is True
        for level in (1, 2, 3):
            hint = client.get(url + "/hint", params={"level": level})
            assert hint.status_code == 200 and hint.json()["text"] == row["hints"][level - 1]
        if row["type"] == "parsons":
            # Phrase chunks may permit more than one grammatical order. Every order agrees with the checker.
            assert not client.post(url + "/answer", json=answer_body(row, False)).json()["correct"]
            for order in itertools.permutations(row["data"]["solution"]):
                reconstructed = bank.german_answer_sentence(row, order=order)
                expected = check_sentence(sentence_tokens(reconstructed), row["data"]["goal"]).ok
                response = client.post(url + "/answer", json={"order": order})
                assert response.status_code == 200 and response.json()["correct"] == expected
            for distractor in row["data"]["distractors"]:
                diag = check_sentence(sentence_tokens(distractor["sentence"]), row["data"]["goal"])
                assert not diag.ok
                assert distractor["note"] == diag.message("vi", reveal=True)
                assert distractor["note_en"] == diag.message("en", reveal=True)
        else:
            options = row["data"]["options"]
            assert 2 <= len(options) <= 4
            for option in options:
                response = client.post(url + "/answer", json={"option_id": option["id"], "reveal": True})
                assert response.status_code == 200, response.text
                assert response.json()["correct"] == option["correct"]
                reconstructed = bank.german_answer_sentence(row, option_id=option["id"])
                diag = check_sentence(sentence_tokens(reconstructed), row["data"]["goal"])
                assert diag.ok == option["correct"]
                if not diag.ok:
                    assert option["note"] == diag.message("vi", reveal=True)
                    assert option["note_en"] == diag.message("en", reveal=True)
            if row["type"] == "find_bug":
                assert any(o["line_id"] != row["data"]["bug_line"] for o in options)
        for level in LEVELS:
            view = bank.public_puzzle(row, level)
            if view["options"]:
                assert any(o["id"] == answer_body(row, True)["option_id"] for o in view["options"])


@pytest.mark.parametrize("sentence,topic", [
    ("Ich trinke Kaffee.", "loops"),
    ("Ich kann nach Hause gehen.", "functions"),
    ("Heute fahre ich mit dem Bus.", "conditions"),
    ("Ich freue mich auf den Urlaub.", "conditions"),
    ("Der Hund ist hier.", "variables"),
    ("Sie trinken Kaffee.", "loops"),
])
def test_goal_derivation_fallbacks_and_determinism(sentence, topic):
    result = custom_gen.make_puzzles(sentence)
    assert result == custom_gen.make_puzzles(sentence)
    puzzles, skipped, actual_topic, normalized = result
    assert actual_topic == topic and normalized == sentence and skipped == []
    assert len(puzzles) == 4
    for row in puzzles:
        assert check_sentence(sentence_tokens(sentence), row["data"]["goal"]).ok
        assert bank.check_answer(row, **answer_body(row, True))["correct"]
    bug = next(row for row in puzzles if row["type"] == "find_bug")
    assert any(o["line_id"] != bug["data"]["bug_line"] for o in bug["data"]["options"])
    parsons = puzzles[0]
    expected_first = "Sie" if sentence.startswith("Sie ") else sentence_tokens(sentence)[0].lower()
    first_id = parsons["data"]["solution"][0]["line_id"]
    first = next(l["text"] for l in parsons["data"]["lines"] if l["id"] == first_id)
    assert first.startswith(expected_first)


@pytest.mark.parametrize("sentence,wrong", [
    ("Wir rufen die Oma an.", "Wir die Oma an rufen."),
    ("Die Katze liegt unter dem Bett.", "Die Katze unter dem Bett liegt."),
    ("Heute fahre ich mit dem Bus.", "Heute ich mit dem Bus fahre."),
    ("Sie trinken Kaffee.", "Sie Kaffee trinken."),
])
def test_verb_position_distractors_are_verb_final(sentence, wrong):
    puzzles, _, _, _ = custom_gen.make_puzzles(sentence)
    row = next(p for p in puzzles if p["type"] == "predict_output")
    assert row["prompt"] == "Chọn câu đúng ngữ pháp."
    assert row["prompt_en"] == "Pick the grammatically correct sentence."
    option = next(o for o in row["data"]["options"] if o["text"] == wrong)
    assert not option["correct"]
    for option in row["data"]["options"]:
        reconstructed = bank.german_answer_sentence(row, option_id=option["id"])
        diag = check_sentence(sentence_tokens(reconstructed), row["data"]["goal"])
        assert diag.ok == option["correct"]
        assert bank.check_answer(row, option_id=option["id"])["correct"] == option["correct"]
        if not diag.ok:
            assert option["note"] == diag.message("vi", reveal=True)
            assert option["note_en"] == diag.message("en", reveal=True)
        if any(issue.group == "verb_position" for issue in diag.issues):
            assert reconstructed == wrong
            assert reconstructed.split()[0] == sentence.split()[0]


@pytest.mark.parametrize("sentence,code,answer,alternative", [
    ("Ich lege das Buch auf den Tisch.", "Ich lege das Buch auf ___ Tisch.", "den", "dem"),
    ("Das Buch liegt im Regal.", "Das Buch liegt ___ Regal.", "im", "ins"),
    ("Die Katze liegt unter dem Bett.", "Die Katze liegt unter ___ Bett.", "dem", "das"),
])
def test_two_way_preposition_gap(sentence, code, answer, alternative):
    puzzles, _, _, _ = custom_gen.make_puzzles(sentence)
    row = next(p for p in puzzles if p["type"] == "fill_blank")
    assert row["code"] == code
    assert row["prompt"] == "Chọn mạo từ đúng sau giới từ: Wo? → Dativ, Wohin? → Akkusativ."
    assert row["prompt_en"] == "Choose the right article after the preposition: Wo? → dative, Wohin? → accusative."
    assert any(o["text"] == answer and o["correct"] for o in row["data"]["options"])
    assert any(o["text"] == alternative and not o["correct"] for o in row["data"]["options"])
    for option in row["data"]["options"]:
        reconstructed = bank.german_answer_sentence(row, option_id=option["id"])
        diag = check_sentence(sentence_tokens(reconstructed), row["data"]["goal"])
        assert diag.ok == option["correct"]
        assert bank.check_answer(row, option_id=option["id"])["correct"] == option["correct"]
        if not diag.ok:
            assert option["note"] == diag.message("vi", reveal=True)
            assert option["note_en"] == diag.message("en", reveal=True)


@pytest.mark.parametrize("lang", ["vi", "en"])
def test_validation_messages(client, lang):
    headers = {"X-Lang": lang}
    response = client.post("/api/custom/sets", json={"text": "Ich trinke Quux Zzyzx."}, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "The game doesn't know these words yet: Quux, Zzyzx." if lang == "en"
        else "Trò chơi chưa biết các từ: Quux, Zzyzx.")
    response = client.post("/api/custom/sets", json={"text": "Ich trinkst Kaffee."}, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"] == check_sentence(sentence_tokens("Ich trinkst Kaffee.")).message(lang)
    for text in ("a" * 121, "Ich trinke.", "", "Ich bin hier!"):
        response = client.post("/api/custom/sets", json={"text": text}, headers=headers)
        assert response.status_code == 422 and isinstance(response.json()["detail"], str)
    too_long = client.post("/api/custom/sets", json={"text": "x" * 2000}, headers=headers)
    assert too_long.status_code == 422 and "600" in too_long.json()["detail"]


def test_punctuation_never_makes_a_known_word_unknown(client):
    headers = {"X-Lang": "en"}
    response = client.post("/api/custom/sets", json={"text": "Ich trinke Kaffee, weil ich Quux bin."},
                           headers=headers)
    assert response.json()["detail"] == "The game doesn't know these words yet: Quux."
    response = client.post("/api/custom/sets", json={"text": "Ich trinke Kaffee, Tee."}, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"] == check_sentence(sentence_tokens("Ich trinke Kaffee, Tee.")).message("en")
    semicolon = client.post("/api/custom/sets", json={"text": "Ich trinke Kaffee; Tee."}, headers=headers)
    assert semicolon.status_code == 422
    assert semicolon.json()["detail"] == custom_gen._CLAUSE_ERROR[1]
    assert client.post("/api/custom/sets", json={"text": "Ich schreibe eine E-Mail."},
                       headers=headers).status_code == 200


def test_shared_view_normalization_and_language(client, custom_db):
    made = create(client, "  Wir rufen die Oma an  ", level="easy")
    assert made["text"] == "Wir rufen die Oma an."
    shared = client.get(f"/api/custom/sets/{made['id']}?level=easy")
    assert shared.status_code == 200 and shared.json() == {**made, "text": None, "sentences": None}
    shared_en = client.get(f"/api/custom/sets/{made['id']}?level=standard", headers={"X-Lang": "en"})
    assert shared_en.status_code == 200 and shared_en.json()["text"] is None
    for puzzle in shared_en.json()["puzzles"]:
        assert puzzle["prompt"] == custom.get_puzzle(puzzle["id"])["prompt_en"]
    with sqlite3.connect(custom_db) as con:
        stored = con.execute("SELECT source_code FROM custom_sets").fetchone()[0]
    assert stored == made["text"]


@pytest.mark.parametrize("set_id", ["bad", "aaaaaaaa", "../../secret", "aaaaaaaa-extra"])
def test_missing_sets(client, set_id):
    assert client.get(f"/api/custom/sets/{set_id}").status_code == 404


def test_missing_puzzles_and_expiry(client, custom_db, monkeypatch):
    for pid in ("c-bad", "c-aaaaaaaa-1", "c-aaaaaaaa-100"):
        assert client.post(f"/api/puzzle/{pid}/answer", json={}).status_code == 404
        assert client.get(f"/api/puzzle/{pid}/hint?level=1").status_code == 404
    made = create(client)
    assert client.post(f"/api/puzzle/c-{made['id']}-99/answer", json={}).status_code == 404
    now = custom._now()
    monkeypatch.setattr(custom, "_now", lambda: now + custom.TTL_S + 1)
    assert client.get(f"/api/custom/sets/{made['id']}").status_code == 404
    assert client.get(f"/api/puzzle/{made['puzzles'][0]['id']}/hint?level=1").status_code == 404
    assert custom.purge_expired() == 1
    with sqlite3.connect(custom_db) as con:
        assert con.execute("SELECT COUNT(*) FROM custom_sets").fetchone()[0] == 0


def test_rate_limit_per_client_and_window(client, monkeypatch):
    now = custom._now()
    monkeypatch.setattr(custom, "_now", lambda: now)
    for _ in range(10):
        create(client)
    response = client.post("/api/custom/sets", json={"text": "Ich warte auf den Bus."})
    assert response.status_code == 429
    response = client.post("/api/custom/sets", json={"text": "Ich warte auf den Bus."},
                           headers={"CF-Connecting-IP": "another-client"})
    assert response.status_code == 200
    monkeypatch.setattr(custom, "_now", lambda: now + custom.RATE_WINDOW_S + 1)
    create(client)


def test_custom_endpoints_never_use_game_tokens_or_ai(client, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Custom puzzles must not use competition tokens or AI")

    for module, name in ((rooms, "log_answer"), (ranked, "record_answer"), (ranked, "record_hint"),
                         (pvp, "record_answer"), (pvp, "record_hint"), (tutor, "feedback"),
                         (misaki_voice, "issue")):
        monkeypatch.setattr(module, name, unexpected)
    made = create(client)
    auth = {"room": "room", "player_token": "player", "run_id": "run", "run_token": "run-token",
            "match_id": "match", "match_token": "match-token"}
    for puzzle in made["puzzles"]:
        row = custom.get_puzzle(puzzle["id"])
        url = f"/api/puzzle/{puzzle['id']}"
        answer = answer_body(row, True)
        response = client.post(url + "/answer", json={**answer, **auth})
        assert response.status_code == 200 and response.json()["correct"]
        response = client.get(url + "/hint", params={"level": 2, "coach": True, **auth})
        assert response.status_code == 200 and response.json()["source"] == "canned"
        response = client.post(url + "/explain?coach=true", json=answer)
        assert response.status_code == 200 and response.json()["source"] == "canned"
        assert "follow_up" not in response.json()
        assert client.get(url + "/rematch").status_code == 422


def test_skip_reasons_when_no_verified_distractors(client, monkeypatch):
    # Even a hypothetical vocabulary with no alternatives must produce documented skips.
    monkeypatch.setattr(custom_gen, "_replacements", lambda *args, **kwargs: [])
    made = create(client, "Ich trinke Kaffee.")
    skipped = {s["type"]: s["reason"] for s in made["skipped"]}
    assert set(skipped) == {"fill_blank", "find_bug"} and all(skipped.values())
    shared = client.get(f"/api/custom/sets/{made['id']}", headers={"X-Lang": "en"}).json()
    assert all(s["reason"] and s["reason"] != skipped[s["type"]] for s in shared["skipped"])


def test_old_python_sets_are_not_served(client, custom_db):
    made = create(client)
    with sqlite3.connect(custom_db) as con:
        con.execute("UPDATE custom_sets SET meta = ?, puzzles = ? WHERE id = ?",
                    (json.dumps({"code": "print('old')"}), json.dumps([]), made["id"]))
    assert client.get(f"/api/custom/sets/{made['id']}").status_code == 404


def test_incompatible_derived_goal_is_rejected(client, monkeypatch):
    monkeypatch.setattr(custom_gen, "_goal", lambda phrases, tokens: {"verb": "trinken", "subj": "du"})
    response = client.post("/api/custom/sets", json={"text": "Wir rufen die Oma an."}, headers={"X-Lang": "en"})
    assert response.status_code == 422
    assert response.json()["detail"] == "Can't make puzzles from this sentence yet."


@pytest.mark.parametrize("sentence", ["Ich lege das Buch auf den Tisch.", "Wir rufen die Oma an.",
                                      "Der Kellner bringt dem Kunden einen Kaffee."])
def test_custom_rows(client, monkeypatch, sentence):
    def unexpected(*args, **kwargs):
        pytest.fail("Custom Rows must not call AI")
    monkeypatch.setattr(tutor, "feedback", unexpected)
    monkeypatch.setattr(tutor, "ask_json", unexpected)
    before = client.get("/api/rows/levels").json()
    made = create(client, sentence)
    lid = made["rows_level"]
    assert lid == "c-" + made["id"]
    lv = custom.get_rows_level(lid)
    url = f"/api/rows/levels/{lid}"
    public = client.get(url).json()
    assert "solution" not in public and "sentences" not in public
    canonical = rows.canonical_rows(lv)
    assert client.post(url + "/run", json={"rows": canonical}).json()["passed"]
    traps = [t for t in lv["tokens"] if t["is_distractor"]]
    assert 2 <= len(traps) <= 3
    correct = [t for t in lv["tokens"] if not t["is_distractor"]]
    assert not {t["text"].casefold() for t in traps} & {t["text"].casefold() for t in correct}
    source_tokens = sentence_tokens(sentence)
    for trap in traps:
        counterpart = next(i for i in range(len(source_tokens))
                           if trap["text"] in custom_gen._replacements(source_tokens, i))
        changed = list(source_tokens)
        changed[counterpart] = trap["text"]
        assert not check_sentence(changed, lv["sentences"][0]["check"]).ok
        board = rows.canonical_rows(lv)
        board[0]["tokens"][counterpart]["id"] = trap["id"]
        result = client.post(url + "/run", json={"rows": board})
        assert result.status_code == 200 and not result.json()["passed"]
    if lv.get("practice"):
        practice = client.get(url + "/practice")
        assert practice.status_code == 200
        assert not client.post(url + "/run", json=practice.json()).json()["passed"]
    for level in (1, 2, 3):
        hint = client.get(url + f"/hint?level={level}")
        assert hint.status_code == 200
        coach = client.post(url + f"/hint?level={level}", json={"rows": []})
        assert coach.json() == hint.json()
    for lang in ("vi", "en"):
        review = client.post(url + "/hint?level=1", json={"rows": canonical, "review": True},
                             headers={"X-Lang": lang})
        assert review.status_code == 422
        assert review.json()["detail"] == ("Misaki doesn't review custom puzzle sets." if lang == "en"
                                           else "Misaki không nhận xét bộ câu đố tự tạo.")
    assert client.get("/api/rows/levels").json() == before
    assert client.get("/api/rows/levels/c-aaaaaaaa").status_code == 404


def test_custom_rows_legacy_and_generation_failure(client, custom_db, monkeypatch):
    def broken(*args):
        raise ValueError("invalid scene")
    monkeypatch.setattr(custom_gen, "make_rows_scene", broken)
    made = create(client)
    assert made["rows_level"] is None
    assert any(s["type"] == "rows" for s in made["skipped"])
    assert client.get(f"/api/rows/levels/c-{made['id']}").status_code == 404
    with sqlite3.connect(custom_db) as con:
        meta = json.loads(con.execute("SELECT meta FROM custom_sets").fetchone()[0])
        meta.pop("rows", None)
        con.execute("UPDATE custom_sets SET meta = ?", (json.dumps(meta),))
    assert client.get(f"/api/custom/sets/{made['id']}").json()["rows_level"] is None


def test_rows_without_practice_and_multiword_tiles(client):
    made = create(client, "Ich kann nach Hause gehen.")
    lv = custom.get_rows_level(made["rows_level"])
    assert "nach Hause" in [t["text"] for t in lv["tokens"]]
    assert "practice" not in lv
    assert client.get(f"/api/rows/levels/{made['rows_level']}/practice").status_code == 422


THREE_SENTENCES = "Ich warte auf den Bus.\nWir rufen die Oma an.\nDas Buch liegt im Regal."


def test_three_sentence_set_over_http(client):
    made = create(client, THREE_SENTENCES)
    assert made['sentences'] == THREE_SENTENCES.splitlines()
    assert made['text'] == THREE_SENTENCES
    assert made['topic'] == 'conditions'
    assert [p['sentence'] for p in made['puzzles']] == [1]*4 + [2]*4 + [3]*4
    for n, public in enumerate(made['puzzles'], 1):
        assert public['id'] == f"c-{made['id']}-{n}"
        puzzle = custom.get_puzzle(public['id'])
        url = f"/api/puzzle/{public['id']}/answer"
        assert client.post(url, json=answer_body(puzzle, True)).json()['correct']
        if puzzle['type'] == 'parsons':
            assert not client.post(url, json=answer_body(puzzle, False)).json()['correct']
        else:
            for option in puzzle['data']['options']:
                assert client.post(url, json={'option_id': option['id']}).json()['correct'] == option['correct']
    shared = client.get(f"/api/custom/sets/{made['id']}").json()
    assert shared['text'] is shared['sentences'] is None
    scene = custom.get_rows_level(made['rows_level'])
    url = f"/api/rows/levels/{made['rows_level']}"
    public = client.get(url, headers={'X-Lang': 'en'}).json()
    assert scene['rows'] == public['rows'] == 3
    assert public['sentence_goals'] == [f'Sentence {i}: build the correct sentence.' for i in range(1,4)]
    assert [t['pinned']['row'] for t in public['tokens'] if 'pinned' in t] == [0,1,2]
    assert client.post(url+'/run', json={'rows': rows.canonical_rows(scene)}).json()['passed']
    traps = [t for t in scene['tokens'] if t['is_distractor']]
    assert len(traps) <= 6
    assert len({t['text'].casefold() for t in traps}) == len(traps)
    for trap in traps:
        index = trap['sentence']-1
        source = sentence_tokens(made['sentences'][index])
        counterpart = trap['replace_index']
        board = rows.canonical_rows(scene)
        board[index]['tokens'][counterpart]['id'] = trap['id']
        assert not client.post(url+'/run', json={'rows': board}).json()['passed']
    assert client.get(url).json()['sentence_goals'] == [
        f'Câu {i}: ghép thành câu đúng.' for i in range(1, 4)]


def test_sentence_splitting_limits_errors_and_duplicates(client):
    made = create(client, 'Ich trinke Kaffee. Du trinkst Tee.')
    assert len(made['sentences']) == 2 and len(made['puzzles']) == 8
    made = create(client, 'Ich trinke Kaffee.\nich trinke kaffee.')
    assert made['sentences'] == ['Ich trinke Kaffee.'] and len(made['puzzles']) == 4
    response = client.post('/api/custom/sets', json={'text': 'Ich trinke Kaffee. '*6}, headers={'X-Lang':'en'})
    assert response.status_code == 422 and response.json()['detail'] == 'At most 5 sentences.'
    response = client.post('/api/custom/sets', json={'text': 'Ich trinke Kaffee. '*6})
    assert response.status_code == 422 and response.json()['detail'] == 'Tối đa 5 câu.'
    for invalid in ('Ich trinkst Kaffee.', 'Ich trinke Kaffee!', 'Ich trinke Kaffee?'):
        response = client.post('/api/custom/sets', json={'text': 'Ich trinke Kaffee.\n'+invalid}, headers={'X-Lang':'en'})
        assert response.status_code == 422 and response.json()['detail'].startswith('Sentence 2: ')


@pytest.mark.parametrize("sentence,check_goal", [
    ("Weil ich krank bin, bleibe ich zu Hause.", lambda g: g["subordinate"]["conjunction"] == "weil" and g["verb"] == "bleiben"),
    ("Obwohl es regnet, gehe ich spazieren.", lambda g: g["subordinate"]["conjunction"] == "obwohl" and g["activity"] == "spazieren"),
    ("Ich spreche langsam, damit er alles versteht.", lambda g: g["subordinate"]["conjunction"] == "damit"),
    ("Ich gehe nach Hause, als es dunkel war.", lambda g: g["subordinate"]["conjunction"] == "als" and g["subordinate"]["tense"] == "past"),
    ("Ich gehe nach Hause, bevor es dunkel wird.", lambda g: g["subordinate"]["conjunction"] == "bevor"),
    ("Ich frage, wann der Bus kommt.", lambda g: g["subordinate"]["conjunction"] == "wann"),
    ("Ich habe Zeit, ein Buch zu lesen.", lambda g: g["infinitive"]["verb"] == "lesen" and "introducer" not in g["infinitive"]),
    ("Ich habe Zeit, einzukaufen.", lambda g: g["infinitive"]["verb"] == "einkaufen"),
    ("Ich lerne Deutsch, um in Berlin zu arbeiten.", lambda g: g["infinitive"] == {"pps": [{"noun": "Berlin", "prep": "in", "det": "any"}], "verb": "arbeiten", "introducer": "um"}),
    ("Um fit zu bleiben, mache ich Sport.", lambda g: g["infinitive"]["introducer"] == "um" and g["verb"] == "machen"),
    ("Ich trinke Kaffee und du trinkst Tee.", lambda g: g["joining"]["conjunction"] == "und"),
    ("Ich trinke Kaffee, aber du trinkst Tee.", lambda g: g["joining"]["conjunction"] == "aber"),
    ("Ich trinke keinen Kaffee, sondern ich trinke Tee.", lambda g: g["joining"]["conjunction"] == "sondern" and g["negated"] is True),
    ("Ich bleibe zu Hause, denn ich bin krank.", lambda g: g["joining"]["conjunction"] == "denn"),
    ("Ich bin krank, deshalb bleibe ich zu Hause.", lambda g: g["joining"]["conjunction"] == "deshalb"),
    ("Das ist der Mann, der mir hilft.", lambda g: g["obj"]["relative"]["verb"] == "helfen"),
    ("Der Mann, der mir hilft, kommt aus Berlin.", lambda g: g["subj"]["relative"]["verb"] == "helfen" and g["verb"] == "kommen"),
    ("Das ist die Stadt, in der ich wohne.", lambda g: g["obj"]["relative"]["verb"] == "wohnen"),
    ("Doch, ich trinke Kaffee.", lambda g: g["reply"] == "doch" and g["verb"] == "trinken"),
    ("Er kauft Brot, Käse und Milch.", lambda g: isinstance(g["obj"], list) and len(g["obj"]) == 3),
])
def test_additional_clause_shapes_preserved(sentence, check_goal):
    puzzles, skipped, topic, normalized = custom_gen.make_puzzles(sentence)
    assert normalized == sentence and skipped == [] and len(puzzles) == 4
    goal = puzzles[0]["data"]["goal"]
    assert check_goal(goal), goal
    assert check_sentence(sentence_tokens(sentence), goal).ok
    for row in puzzles:
        assert bank.check_answer(row, **answer_body(row, True))["correct"]
        if row["type"] == "parsons":
            assert not bank.check_answer(row, **answer_body(row, False))["correct"]
        else:
            for option in row["data"]["options"]:
                assert bank.check_answer(row, option_id=option["id"])["correct"] == option["correct"]
    scene = custom_gen.make_set_rows([sentence], topic)
    assert rows.run_level(scene, rows.canonical_rows(scene))["passed"]
