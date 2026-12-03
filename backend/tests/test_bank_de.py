"""German bank generation, public contract, checking and live game integration."""
import itertools
import os
import secrets
import sqlite3
import subprocess
import sys
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app import bank, pvp, ranked, rooms
from app.difficulty import LEVELS
from app.checker import check_sentence, sentence_text, sentence_tokens
from app.main import app
from scripts import generate_bank_de as gen
from .ranked_bot import ApiSource, Bot, answer_body


@pytest.fixture
def german_bank(de_path, monkeypatch):
    monkeypatch.setattr(bank, "DB_PATH", de_path)


@pytest.mark.slow
def test_generator_schema_metadata_and_coverage(de_path, de_rows):
    primary = [row for row in de_rows if not row["debug_only"]]
    templates = Counter(row["template_id"] for row in primary)
    cells = Counter((row["topic"], row["tier"]) for row in primary)
    # 24 authored templates plus one derived listening template per topic.
    assert len(gen.load_templates()) == 24
    assert len(templates) == 24 + len(gen.TOPICS)
    assert all(n >= gen.MIN_TEMPLATE_VARIANTS for t, n in templates.items() if not t.endswith(("_transform", "_reply")))
    assert len(cells) == 12 and min(cells.values()) >= gen.MIN_CELL_VARIANTS
    assert all(row["data"]["lang"] == "de" for row in de_rows)
    with sqlite3.connect(de_path) as con, sqlite3.connect(bank.DB_PATH) as committed:
        assert con.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall() == committed.execute(
            "SELECT sql FROM sqlite_master ORDER BY name").fetchall()
        # SQLite writes its own version into the header. Bank freshness checks the stored puzzle rows.
        assert con.execute("SELECT key, value FROM meta ORDER BY key").fetchall() == committed.execute(
            "SELECT key, value FROM meta ORDER BY key").fetchall()


@pytest.mark.slow
def test_failed_coverage_preserves_existing_bank(tmp_path, monkeypatch, capsys):
    out = tmp_path / "keep.sqlite"
    out.write_bytes(b"existing bank")
    monkeypatch.setattr(gen, "MIN_TEMPLATE_VARIANTS", 10000)
    assert gen.main(["--out", str(out)]) == 1
    assert out.read_bytes() == b"existing bank"
    assert list(tmp_path.iterdir()) == [out]
    report = capsys.readouterr().out
    assert "PROBLEM" in report and "distractor passed" in report


def test_template_expressions_and_phrase_tokens():
    ctx = {"X": gen.param({"g": {"pps": [{"phrase": "nach Hause"}]}})}
    assert gen.render("{X.g}", ctx) == {"pps": [{"phrase": "nach Hause"}]}
    assert gen.render("{[1, 2]}", {}) == [1, 2]
    assert gen.art("euer", gen.noun("Mutter"), "dat") == "eurer"
    assert gen.art("neg", gen.noun("Kind"), "dat", "pl") == "keinen"
    assert gen.noun("Bus").vi
    assert gen.contr("in", "dem") == "im"
    assert gen.contr("mit", "dem") == "mit dem"
    assert sentence_tokens("Nach Hause fahre ich mit dem Bus.") == [
        "Nach Hause", "fahre", "ich", "mit", "dem", "Bus"]
    assert check_sentence(sentence_tokens("Nach Hause fahre ich mit dem Bus.")).ok


def test_position_prepositions_and_case_pair(de_rows):
    prepositions = {"in", "an", "auf", "über", "unter", "vor", "hinter", "neben", "zwischen"}
    for typ in bank.BASE_TYPES:
        seen = {pp.get("prep") for row in de_rows
                if row["topic"] == "conditions" and row["type"] == typ and not row["debug_only"]
                for pp in row["data"]["goal"].get("pps", [])}
        assert prepositions <= seen, (typ, prepositions - seen)
    assert check_sentence(sentence_tokens("Das Buch liegt auf dem Tisch.")).ok
    assert check_sentence(sentence_tokens("Ich lege das Buch auf den Tisch.")).ok
    wrong = check_sentence(sentence_tokens("Ich lege das Buch auf dem Tisch."))
    assert not wrong.ok
    assert any(issue.group == "wrong_case" for issue in wrong.issues)


def test_default_bank_and_environment_override(de_path):
    env = dict(os.environ)
    env.pop("SYNTAX_STACK_DB", None)
    script = "from app.bank import DB_PATH; print(DB_PATH)"
    default = subprocess.check_output([sys.executable, "-c", script], env=env, text=True).strip()
    assert default == str(gen.DEFAULT_OUT)
    env["SYNTAX_STACK_DB"] = str(de_path)
    assert subprocess.check_output([sys.executable, "-c", script], env=env, text=True).strip() == str(de_path)


@pytest.mark.slow
@pytest.mark.parametrize("topic", bank.TOPICS)
@pytest.mark.parametrize("typ", bank.TYPES)
def test_every_stored_answer_and_distractor(de_rows, german_bank, topic, typ):
    from .test_i18n import allowed_words, assert_english

    for row in de_rows:
        if row["topic"] != topic or row["type"] != typ:
            continue
        bodies = []
        if row["type"] in bank.TILE_TYPES:
            bodies = [answer_body(row, True), answer_body(row, False)]
        else:
            bodies = [{"option_id": o["id"]} for o in row["data"]["options"]]
        allowed = allowed_words(row)
        for body in bodies:
            for reveal in (False, True):
                args = {k: v for k, v in body.items() if k in ("option_id", "order", "line_id")}
                vi = bank.check_answer(row, **args, reveal=reveal, lang="vi")
                en = bank.check_answer(row, **args, reveal=reveal, lang="en")
                for key in ("correct", "error_group", "actual_output", "solution_code"):
                    assert vi[key] == en[key], (row["id"], key)
                assert_english(en["message"], allowed, row["id"])
                if en["explanation"]:
                    assert_english(en["explanation"], allowed, row["id"])
                    assert vi["explanation"]
                    assert_english(en["explanation"],allowed,row["id"])
                assert vi["message"] != en["message"] or not vi["correct"] and not vi["message"]

        data = row["data"]
        assert check_sentence(sentence_tokens(row["solution_code"]), data["goal"]).ok, row["id"]
        assert bank.check_answer(row, **answer_body(row, True))["correct"], row["id"]
        if row["type"] in bank.TILE_TYPES:
            assert not bank.check_answer(row, order=[{"line_id": l["id"], "indent": 0}
                                                     for l in data["lines"]])["correct"], row["id"]
            for distractor in data["distractors"]:
                assert not check_sentence(sentence_tokens(distractor["sentence"]), data["goal"]).ok
        else:
            for option in data["options"]:
                if row["type"] == "fill_blank":
                    sentence = row["code"].replace("___", option["text"])
                elif row["type"] == "predict_output":
                    sentence = option["text"]
                else:
                    sentence = bank.german_edit_sentence(data["lines"], option["line_id"], option["text"],
                                                         data["bug_line"], data["bug_span"])
                assert check_sentence(sentence_tokens(sentence), data["goal"]).ok == option["correct"], (
                    row["id"], option)
                result = bank.check_answer(row, option_id=option["id"])
                assert result["correct"] == option["correct"] and result["actual_output"] is None


def keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from keys(item)


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("lang", ["vi", "en"])
@pytest.mark.slow
def test_public_contract_has_no_solution_fields(de_rows, level, lang):
    forbidden = {"correct", "solution", "solution_code", "goal", "bug_line", "bug_span", "sentence",
                 "distractors", "note", "explanation", "hints", "name", "group"}
    for row in de_rows:
        public = bank.public_puzzle(row, level, lang)
        assert public["lang"] == "de" and public["expected_output"] is None
        assert not set(keys(public)) & forbidden
        assert public == bank.public_puzzle(row, level, lang)
        if row["type"] in ("fill_blank", "predict_output"):
            assert all(set(opt) == {"id", "text"} for opt in public["options"])
            assert any(opt["id"] == answer_body(row, True)["option_id"] for opt in public["options"])
            assert public["code"].count("___") == (1 if row["type"] == "fill_blank" else 0)
            if row["type"] == "predict_output":
                assert public["code"] == ""
        elif row["type"] in bank.TILE_TYPES:
            assert public["code"] == "" and public["options"] is None
            assert all(set(line) == {"id", "text"} for line in public["lines"])
        else:
            assert public["code"] and "[" not in public["code"]
            assert all(set(line) == {"id", "text", "indent"} and line["indent"] == 0
                       and " " not in line["text"] for line in public["lines"])
            assert all(set(opt) == {"id", "line_id", "text"} for opt in public["options"])


@pytest.mark.parametrize("typ", bank.TYPES)
@pytest.mark.parametrize("lang", ["vi", "en"])
def test_answer_results_and_reveal(de_rows, german_bank, typ, lang):
    row = next(row for row in de_rows if row["type"] == typ)
    good = bank.check_answer(row, **answer_body(row, True), lang=lang)
    assert set(good) == {"correct", "error_group", "message", "actual_output", "solution_code", "explanation",
                         "gender_marks", "sentence", "grammar"} | ({"listened_text", "gloss"} if typ == "listen" else set())
    assert good["correct"] and good["solution_code"] == row["solution_code"]
    assert good["sentence"] == row["solution_code"]
    assert good["actual_output"] is good["error_group"] is None
    assert good["message"] == ("Correct! The sentence is right." if lang == "en" else "Chính xác! Câu này đúng.")
    wrong = ({"order": [{"line_id": l["id"], "indent": 0} for l in row["data"]["lines"]]}
             if typ in bank.TILE_TYPES else answer_body(row, False))
    for reveal in (False, True):
        result = bank.check_answer(row, **wrong, reveal=reveal, lang=lang)
        assert not result["correct"] and result["actual_output"] is None
        assert result["solution_code"] == (row["solution_code"] if reveal else None)
        assert bool(result["explanation"]) == reveal
        assert ("gender_marks" in result) == reveal


def test_parsons_accepts_alternative_order_and_uses_checker_diagnosis(de_rows, german_bank):
    row = next(r for r in de_rows if r["template_id"] == "satzbau_parsons" and r["tier"] == 1)
    solution = row["data"]["solution"]
    # Authored order: adverb, finite verb, subject, destination; both orders are valid German.
    assert bank.check_answer(row, order=solution)["correct"]
    alternative = [solution[i] for i in (2, 1, 0, 3)]
    assert bank.check_answer(row, order=alternative)["correct"]
    texts = {l["id"]: l["text"] for l in row["data"]["lines"]}
    distractor = row["data"]["distractors"][0]
    wrong = next(list(perm) for perm in itertools.permutations(solution)
                 if sentence_text([texts[s["line_id"]] for s in perm]).casefold()
                 == sentence_text([distractor["sentence"]]).casefold())
    for lang in ("vi", "en"):
        for reveal in (False, True):
            result = bank.check_answer(row, order=wrong, reveal=reveal, lang=lang)
            diag = check_sentence(sentence_tokens(distractor["sentence"]), row["data"]["goal"])
            assert result["error_group"] == diag.error_group
            assert result["message"] == diag.message(lang, reveal)
            if reveal:
                assert distractor["note_en" if lang == "en" else "note"] in result["explanation"]
    with pytest.raises(bank.Malformed):
        bank.check_answer(row, order=[dict(s, indent=1) for s in solution])
    with pytest.raises(bank.Malformed):
        bank.check_answer(row, order=solution[:-1])


@pytest.mark.slow
def test_find_bug_wrong_word_and_wrong_fix(de_rows, german_bank):
    wrong_fixes = 0
    for row in (r for r in de_rows if r["type"] == "find_bug"):
        data = row["data"]
        assert 2 <= len(data["options"]) <= gen.MAX_DISTRACTORS + 1
        for opt in data["options"]:
            span = data["bug_span"] if opt["line_id"] == data["bug_line"] else 1
            index = next(i for i, line in enumerate(data["lines"]) if line["id"] == opt["line_id"])
            original = " ".join(line["text"] for line in data["lines"][index:index + span])
            assert opt["text"].casefold() != original.casefold()
            if not opt["correct"]:
                result = bank.check_answer(row, option_id=opt["id"])
                assert result["error_group"] == ("wrong_line" if opt["line_id"] != data["bug_line"] else "wrong_fix")
                wrong_fixes += result["error_group"] == "wrong_fix"
    assert wrong_fixes > 0


@pytest.mark.parametrize("topic", bank.TOPICS)
def test_debug_forms_and_pvp_default_bug_family(de_rows, german_bank, topic):
    for template in {r["template_id"] for r in de_rows if r["topic"] == topic and r["type"] == "fill_blank"}:
        row = bank.select_puzzle(kind="debug", topic=topic, tier=1, level="standard", template_id=template,
                                 exclude_ids=[], exclude_templates=[])
        assert row["type"] == "find_bug" and row["debug_only"]
    row = bank.select_puzzle(kind="debug", topic=topic, tier=1, level="standard", template_id=f"{topic}_bug",
                             exclude_ids=[], exclude_templates=[])
    assert row["topic"] == topic and row["type"] == "find_bug"


def test_german_topic_display_names(german_bank):
    from app import main, misaki, pvp_coach
    assert bank.content_language() == "de"
    assert main.TOPIC_NAMES_VI == pvp_coach.TOPIC_VI == dict(
        variables="Mạo từ", conditions="Cách & giới từ", loops="Động từ", functions="Trật tự câu")
    assert main.TOPIC_NAMES_EN == pvp_coach.TOPIC_EN == dict(
        variables="Articles", conditions="Cases & prepositions", loops="Verbs", functions="Word order")
    assert misaki.topic_name("loops") == "Động từ"


@pytest.fixture
def de_client(german_bank, tmp_path, monkeypatch):
    for module in (ranked, rooms):
        monkeypatch.setattr(module, "DB_PATH", tmp_path / f"{module.__name__.split('.')[-1]}.sqlite")
        monkeypatch.setattr(module, "_db_path_cache", None)
        module.reset_rate_limits()
    monkeypatch.setattr(pvp, "SPEED", 20.0)
    monkeypatch.setattr(pvp, "TICK_S", 0.01)
    monkeypatch.setattr(pvp, "LOCK_LIMIT_S", 1e9)
    monkeypatch.setattr(pvp, "LAND_DELAY_S", 1e9)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_URL", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_TUTOR_TOKEN", raising=False)
    monkeypatch.delenv("SYNTAX_STACK_GEMINI_API_KEY", raising=False)
    pvp.reset()
    with TestClient(app) as client:
        yield client
    pvp.reset()
    ranked.reset_rate_limits()
    rooms.reset_rate_limits()


def test_rescue_run_and_ranked_fetch(de_client):
    response = de_client.post("/api/runs", json=dict(kind="ranked", level="easy", nickname="Mèo Xanh 42",
                                                   device_id=secrets.token_hex(16)))
    assert response.status_code == 200, response.text
    run = response.json()
    source = ApiSource(de_client, run)
    bot = Bot(run["seed"], run["level"], source)
    moves = bot.play(60)
    assert source.served and all(p["lang"] == "de" for p in source.served)
    result = de_client.post(f"/api/runs/{run['run_id']}/finish", json={"run_token": run["run_token"], "moves": moves})
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "verified"


def test_room_fetch_logging_and_sentence_contexts(de_client, de_rows):
    made = de_client.post("/api/rooms", json=dict(level="standard", title="German", names="free"))
    assert made.status_code == 200, made.text
    room = made.json()
    joined = de_client.post(f"/api/rooms/{room['code']}/join", json={"nickname": "An"}).json()
    for typ in bank.BASE_TYPES:
        row = next(r for r in de_rows if r["type"] == typ and not r["debug_only"])
        response = de_client.post("/api/puzzle/next", json=dict(kind="rescue", topic=row["topic"], tier=row["tier"],
                                                             template_id=row["template_id"]))
        assert response.status_code == 200 and response.json()["lang"] == "de"
        row = bank.get_puzzle(response.json()["id"])
        body = answer_body(row, True)
        result = de_client.post(f"/api/puzzle/{row['id']}/answer", json=dict(body, room=room["code"],
                                                                        player_token=joined["player_token"]))
        assert result.status_code == 200 and result.json()["correct"]
        wrong = ({"order": [{"line_id": l["id"], "indent": 0} for l in row["data"]["lines"]]}
                 if typ in bank.TILE_TYPES else answer_body(row, False))
        explanation = de_client.post(f"/api/puzzle/{row['id']}/explain", json=wrong)
        assert explanation.status_code == 200, explanation.text
        hint = de_client.get(f"/api/puzzle/{row['id']}/hint", params={"level": 1, "coach": True})
        assert hint.status_code == 200, hint.text
        context = bank.attempt_context(row, result.json(), **body)
        assert context["lang"] == "de" and context["actual_output"] is context["expected_output"] is None
    summary = de_client.get(f"/api/rooms/{room['code']}/summary", headers={"X-Teacher-Key": room["teacher_key"]})
    assert summary.status_code == 200 and summary.json()["players"][0]["answers"] == len(bank.BASE_TYPES)


def test_pvp_match_start_and_german_puzzle(de_client):
    from .test_pvp_match import Client, prime_lock, solve

    response = de_client.post("/api/pvp/bot", json=dict(level="easy", nickname="Mèo Xanh 42",
                                                      device_id=secrets.token_hex(16)))
    assert response.status_code == 200, response.text
    player = Client(de_client, response.json()["ticket"])
    try:
        player.until("lobby")
        player.send(t="ready")
        player.until("start")
        player.until("state")
        prime_lock(player)
        player.act(t="place", i=0, r=7, c=0)
        puzzle, result = solve(de_client, player)
        assert puzzle["lang"] == "de" and result["correct"] and result["actual_output"] is None
    finally:
        player.close()


@pytest.mark.slow
def test_find_bug_decoys_have_unique_text_and_matching_word_class(de_rows):
    lex = gen.load_lexicon()
    for row in (r for r in de_rows if r["type"] == "find_bug"):
        data = row["data"]
        texts = [o["text"].casefold() for o in data["options"]]
        assert len(texts) == len(set(texts)), row["id"]
        lines = data["lines"]
        for opt in data["options"]:
            if opt["line_id"] == data["bug_line"]:
                continue
            i = next(i for i, line in enumerate(lines) if line["id"] == opt["line_id"])
            word, replacement = lines[i]["text"], opt["text"].casefold()
            lower = word.casefold()
            if lower in gen.DETERMINERS and (lower != "ihr" or lines[i + 1]["text"] in lex.noun_forms):
                assert replacement in gen.DETERMINERS, (row["id"], opt)
                assert {r[1] for r in gen.DETERMINERS[lower]} & {
                    r[1] for r in gen.DETERMINERS[replacement]}
            elif any(lower == f.casefold() for r in gen.PRONOUNS for f in r[4]):
                assert any(lower == r[4][case].casefold() and
                           replacement == other[4][case].casefold()
                           for case in range(3) for r in gen.PRONOUNS for other in gen.PRONOUNS)
            elif lower in lex.verb_forms:
                assert any(replacement in {f.casefold() for f in [lemma, *lex.verbs[lemma]["present"]]}
                           for lemma in lex.verb_forms[lower]), (row["id"], opt)
            elif lower in lex.prepositions or lower in lex.contractions:
                assert replacement in lex.prepositions or replacement in lex.contractions
            else:
                assert word in lex.noun_forms, (row["id"], word)
                assert any(replacement == n.form(case, number).casefold()
                           for n, _ in lex.noun_forms[word] for case in gen.CASES
                           for number in ("sg", "pl") if number == "sg" or n.plural)


@pytest.mark.parametrize("word", ["heute", "morgen", "nach Hause", "zu Hause"])
@pytest.mark.slow
def test_adverbs_and_phrases_have_no_decoys(word):
    assert gen.decoy_replacements(word) == []
