"""Perfekt vocabulary, grammar, generated bank, and pasted-sentence integration."""
import shutil
from collections import Counter

import pytest
import yaml

from app import bank, custom, rows
from app.checker import check_sentence, sentence_tokens
from app.lexicon import DEFAULT_PATH, LexiconError, load_lexicon
from scripts import generate_bank_de as gen
from .ranked_bot import answer_body


def check(sentence, goal=None):
    return check_sentence(sentence_tokens(sentence), goal)


def test_every_verb_has_authored_perfekt_metadata_in_order():
    lex = load_lexicon()
    assert len(lex.verbs) == 276
    for lemma, verb in lex.verbs.items():
        keys = list(verb)
        present = keys.index("present")
        assert keys[present + 1:present + 3] == ["participle", "aux"], lemma
        if verb.get("modal"):
            assert verb["participle"] is verb["aux"] is None
        else:
            assert verb["participle"] and verb["aux"] in ("haben", "sein")
            if verb.get("reflexive"):
                assert verb["aux"] == "haben"
    for lemma in ("gehen", "fahren", "fliegen", "kommen", "aufstehen", "einsteigen",
                  "umziehen", "passieren", "sterben", "werden", "sein", "bleiben"):
        assert lex.verbs[lemma]["aux"] == "sein"
    assert {v for v, row in lex.verbs.items() if row.get("modal")} == {
        "können", "müssen", "wollen", "möchten", "dürfen", "sollen", "mögen"}
    for lemma, participle in {"essen": "gegessen", "fahren": "gefahren", "aufstehen": "aufgestanden",
                              "einkaufen": "eingekauft", "telefonieren": "telefoniert",
                              "verstehen": "verstanden", "werden": "geworden"}.items():
        assert lex.verbs[lemma]["participle"] == participle


@pytest.mark.parametrize("field,value,message", [
    ("participle", None, "participle"), ("participle", "", "participle"),
    ("participle", "ist gewesen", "participle"), ("participle", 1, "participle"),
    ("aux", "werden", "aux"), ("aux", None, "aux"),
])
def test_loader_rejects_invalid_perfekt(tmp_path, field, value, message):
    for path in DEFAULT_PATH.glob("*.yaml"):
        shutil.copyfile(path, tmp_path / path.name)
    path = tmp_path / "verbs.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf8"))
    data["verbs"][0][field] = value
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf8")
    with pytest.raises(LexiconError, match=message):
        load_lexicon(tmp_path)


@pytest.mark.parametrize("mutation,message", [
    (lambda verbs: verbs[0].pop("aux"), "required"),
    (lambda verbs: next(v for v in verbs if v.get("modal")).update(participle="gekonnt"), "modal"),
    (lambda verbs: next(v for v in verbs if v.get("reflexive")).update(aux="sein"), "reflexive"),
])
def test_loader_enforces_perfekt_invariants(tmp_path, mutation, message):
    for path in DEFAULT_PATH.glob("*.yaml"):
        shutil.copyfile(path, tmp_path / path.name)
    path = tmp_path / "verbs.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf8"))
    mutation(data["verbs"])
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf8")
    with pytest.raises(LexiconError, match=message):
        load_lexicon(tmp_path)


@pytest.mark.parametrize("lemma", [v for v, row in load_lexicon().verbs.items() if not row.get("modal")])
def test_every_non_modal_is_usable_in_perfekt(lemma):
    lex = load_lexicon()
    verb = lex.verbs[lemma]
    tokens = ["Ich", lex.verbs[verb["aux"]]["present"][0]]
    if verb.get("reflexive"):
        tokens.append("mich" if verb["reflexive"] == "akk" else "mir")
    # Exercise participles in complete sentences now that required objects are checked.
    if verb["frames"] and all("obj" in f for f in verb["frames"]):
        frame = verb["frames"][0]
        for role in ("obj", "obj2"):
            if role in frame:
                tokens += ["dem" if frame[role] == "dat" else "den", "Mann"]
        for pp in frame.get("pps", []):
            if "role" in pp:
                tokens += ["in", "der" if pp["role"] == "place" else "die", "Schule"]
            else:
                tokens += [pp["prep"], "dem" if pp["case"] == "dat" else "den", "Mann"]
    tokens.append(verb["participle"])
    result = check_sentence(tokens, {"subj": "ich", "verb": lemma, "tense": "perfekt"})
    assert result.ok, result.to_dict("en")
    assert any(p.role == "participle" and p.lemma == lemma for p in result.phrases)


@pytest.mark.parametrize("sentence", [
    "Ich habe Pizza gegessen.", "Du hast Wasser getrunken.", "Wir haben heute telefoniert.",
    "Ich bin nach Berlin gefahren.", "Er ist nach Hause gegangen.", "Wir sind heute geflogen.",
    "Ich bin heute aufgestanden.", "Wir haben heute eingekauft.", "Du bist heute eingestiegen.",
    "Ich habe mich auf den Urlaub gefreut.", "Wir haben uns für den Film interessiert.",
    "Heute bin ich nach Berlin gefahren.", "Nach Berlin bin ich heute gefahren.",
    "Der Mann hat dem Kind ein Buch gegeben.", "Ich habe das Buch auf den Tisch gelegt.",
    "Ich bin zu Hause geblieben.", "Ich bin zu Hause gewesen.", "Er ist heute gestorben.",
])
def test_valid_perfekt(sentence):
    result = check(sentence)
    assert result.ok, result.to_dict("en")


@pytest.mark.parametrize("sentence,code,expected", [
    ("Ich habe nach Berlin gefahren.", "wrong_auxiliary", "sein"),
    ("Ich bin Pizza gegessen.", "wrong_auxiliary", "haben"),
    ("Ich habe heute aufgestanden.", "wrong_auxiliary", "sein"),
    ("Ich bin mich heute gefreut.", "wrong_auxiliary", "haben"),
    ("Ich habe gegessen Pizza.", "participle_position", None),
    ("Ich bin gefahren nach Berlin.", "participle_position", None),
    ("Ich habe Pizza essen.", "participle_form", "gegessen"),
    ("Ich habe Pizza isst.", "participle_form", "gegessen"),
    ("Ich bin nach Berlin fahren.", "participle_form", "gefahren"),
    ("Ich habe heute einkaufen.", "participle_form", "eingekauft"),
    ("Ich hat heute gegessen.", "wrong_conjugation", "habe"),
    ("Ich habe auf dem Bus gewartet.", "wrong_case", "den"),
    ("Ich habe heute gefreut.", "missing_element", "mich"),
])
def test_perfekt_errors(sentence, code, expected):
    result = check(sentence)
    assert not result.ok and (result.error_group, result.expected) == (code, expected), result.to_dict("en")
    for issue in result.issues:
        assert issue.message("vi") and issue.message("en")
        assert issue.message("vi", reveal=False) and issue.message("en", reveal=False)


def test_participle_cannot_replace_finite_verb_in_second_position():
    result = check("Ich gefahren bin nach Berlin.")
    assert {i.group for i in result.issues} >= {"verb_position", "participle_position"}


def test_berlin_works_as_individual_tiles():
    assert check_sentence("Ich bin nach Berlin gefahren".split()).ok
    assert check_sentence("Ich habe nach Berlin gefahren".split()).error_group == "wrong_auxiliary"


def test_tense_goals_and_existing_present_modal_behavior():
    goal = {"subj": "ich", "verb": "essen", "tense": "perfekt"}
    assert check("Ich habe Pizza gegessen.", goal).ok
    assert check("Ich esse Pizza.").ok
    assert check("Ich esse Pizza.", goal).error_group == "wrong_meaning"
    assert not check("Ich habe Pizza gegessen.", dict(goal, tense="present")).ok
    for sentence in ("Ich habe einen Hund.", "Ich bin im Kino.", "Ich muss Pizza essen.",
                     "Ich möchte einen Kaffee.", "Ich mag Pizza.", "Ich kaufe heute ein."):
        assert check(sentence).ok
    assert not check("Ich habe Pizza müssen.").ok
    # The current present checker only supports V2 statements, so questions remain unsupported.
    assert not check("Bin ich nach Berlin gefahren.").ok


@pytest.mark.slow
def test_perfekt_bank_blocks_cover_both_topics_all_types_and_tiers(bank_build):
    puzzles, report, problems = bank_build
    assert problems == []
    # Blocks of the perfekt grammar point; clause puzzles (nebensaetze, relativsaetze) may use the Perfekt too.
    perfekt = [p for p in puzzles if not p["debug_only"] and p["grammar"] == "perfekt"
               and p["data"]["goal"].get("tense") == "perfekt" and p["type"] in bank.BASE_TYPES]
    cells = Counter((p["topic"], p["type"], p["tier"]) for p in perfekt)
    assert set(cells) == {(topic, typ, tier) for topic in ("loops", "functions")
                          for typ in bank.BASE_TYPES for tier in (1, 2, 3)}
    assert sum(cells.values()) == 360
    for tpl in gen.load_templates():
        if tpl["type"] not in bank.BASE_TYPES:
            continue
        for number, block in enumerate(tpl["blocks"], 1):
            if (not isinstance(block["goal"], dict) or block["goal"].get("tense") != "perfekt"
                    or block.get("grammar") != "perfekt"):
                continue
            actual = next(r for r in report if r["template"] == tpl["id"] and r["block"] == number)
            assert actual["kept"] == block["count"] and actual["drops"] == []
            assert "{V.vi}" in block["prompt"] and "{V.en}" in block["prompt_en"]
            if tpl["type"] == "find_bug":
                # Neutral wording: it must not reveal whether the auxiliary or the word order is wrong.
                assert block["prompt_en"].startswith(("One word in the sentence is wrong; find it and fix it.",
                                                      "One part of the sentence is wrong; find it and fix it."))
                for word in ("auxiliary", "position", "Fix the"):
                    assert word not in block["prompt_en"]
                assert "trợ động từ" not in block["prompt"] and "vị trí" not in block["prompt"]
    for tier in (1, 2, 3):
        verbs = {p["data"]["goal"]["verb"] for p in perfekt if p["tier"] == tier}
        assert len(verbs) >= 12, (tier, sorted(verbs))
    tier3 = {p["data"]["goal"]["verb"] for p in perfekt if p["tier"] == 3}
    assert {"aufstehen", "freuen", "interessieren"} <= tier3
    sentences = {p["solution_code"] for p in perfekt}
    assert not {"Ich habe mich heute interessiert.", "Du hast dich heute interessiert.",
                "Ich habe mich heute gefreut.", "Du hast dich heute gefreut."} & sentences
    for sentence in sentences:
        assert " heute interessiert" not in sentence and " heute gefreut" not in sentence
    for sentence in sentences:
        assert check(sentence, next(p["data"]["goal"] for p in perfekt if p["solution_code"] == sentence)).ok


def test_perfekt_pools_pair_each_verb_with_a_sensible_phrase():
    lex = load_lexicon()
    for tpl in gen.load_templates():
        if tpl["type"] not in bank.BASE_TYPES:
            continue
        for block in tpl["blocks"]:
            if not isinstance(block["goal"], dict) or block["goal"].get("tense") != "perfekt" or block["goal"].get("subordinate"):
                continue
            pool = block["params"]["X"]
            assert len(pool) >= 12 and block["count"] <= len(pool)
            assert len({(x["v"], x["r"]) for x in pool}) == len(pool)
            for x in pool:
                verb = lex.verbs[x["v"]]
                assert 0 <= x["p"] <= 5 and x["r"].strip()
                assert ("%" in x["r"]) == bool(verb.get("reflexive")), x
            if block["tier"] == 1:
                assert all(lex.verbs[x["v"]]["aux"] == "haben" and not lex.verbs[x["v"]].get("particle")
                           for x in pool)
            if block["tier"] == 2:
                assert {"sein", "haben"} == {lex.verbs[x["v"]]["aux"] for x in pool}
            if block["tier"] == 3:
                assert sum(bool(lex.verbs[x["v"]].get("particle")) for x in pool) >= 6
                assert sum(bool(lex.verbs[x["v"]].get("reflexive")) for x in pool) >= 3


@pytest.mark.parametrize("sentence", ["Ich bin nach Berlin gefahren.", "Ich habe Pizza gegessen.",
                                      "Ich habe mich heute gefreut.", "Wir sind heute aufgestanden."])
def test_pasted_perfekt_creates_a_set_and_rows(client, tmp_path, monkeypatch, sentence):
    monkeypatch.setattr(custom, "DB_PATH", tmp_path / "custom.sqlite")
    custom.reset_rate_limits()
    try:
        response = client.post("/api/custom/sets", json={"text": sentence})
        assert response.status_code == 200, response.text
        made = response.json()
        assert made["skipped"] == [] and made["topic"] == "functions"
        assert {p["type"] for p in made["puzzles"]} == set(bank.BASE_TYPES)
        for public in made["puzzles"]:
            row = custom.get_puzzle(public["id"])
            assert row["data"]["goal"]["tense"] == "perfekt"
            assert bank.check_answer(row, **answer_body(row, True))["correct"]
            if row["type"] != "parsons":
                for option in row["data"]["options"]:
                    sentence_option = bank.german_answer_sentence(row, option_id=option["id"])
                    assert check(sentence_option, row["data"]["goal"]).ok == option["correct"]
        scene = custom.get_rows_level(made["rows_level"])
        assert scene["sentences"][0]["check"]["tense"] == "perfekt"
        assert rows.run_level(scene, rows.canonical_rows(scene))["passed"]
        predict = next(custom.get_puzzle(p["id"]) for p in made["puzzles"] if p["type"] == "predict_output")
        codes = {i.group for o in predict["data"]["options"] if not o["correct"]
                 for i in check(o["text"], predict["data"]["goal"]).issues}
        assert {"wrong_auxiliary", "participle_position"} <= codes
        bug = next(custom.get_puzzle(p["id"]) for p in made["puzzles"] if p["type"] == "find_bug")
        assert check(bug["code"], bug["data"]["goal"]).error_group == "wrong_auxiliary"
    finally:
        custom.reset_rate_limits()
