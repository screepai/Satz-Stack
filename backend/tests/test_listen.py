from copy import deepcopy

import pytest

from app import bank, pvp, ranked, rooms, listen_tts


@pytest.fixture
def listening_row(all_rows, monkeypatch):
    monkeypatch.setattr(listen_tts, "available", lambda: False)
    row = deepcopy(next(r for r in all_rows if r["type"] == "parsons"))
    # Deliberately shuffled tiles, including a separate comma and a phrase tile.
    row["data"]["lines"] = [
        {"id": "c", "text": ","},
        {"id": "b", "text": "weil ich lerne"},
        {"id": "a", "text": "Ich bleibe"},
    ]
    row["data"]["solution"] = [
        {"line_id": key, "indent": 0} for key in ("a", "c", "b")
    ]
    row["solution_code"] = "Ich bleibe, weil ich lerne."
    monkeypatch.setattr(bank, "select_puzzle", lambda **kwargs: row)
    for module in (pvp, ranked, rooms):
        monkeypatch.setattr(module, "serve_puzzle", lambda *args, **kwargs: None)
    return row


def fetch(client, **kwargs):
    response = client.post("/api/puzzle/next", json={"topic": "functions", "tier": 1, **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("custom", [False, True])
def test_listen_reads_correct_order(client, listening_row, custom):
    if custom:
        listening_row["id"] = "c-abcdefgh-1"
    public = fetch(client, listen=True)
    assert public["speech"] == listening_row["solution_code"]
    assert public["speech"] == bank.german_answer_sentence(
        listening_row, order=listening_row["data"]["solution"])


@pytest.mark.parametrize("typ", ["fill_blank", "predict_output", "find_bug"])
def test_other_types_have_no_speech(client, listening_row, all_rows, typ):
    listening_row.update(deepcopy(next(r for r in all_rows if r["type"] == typ)))
    assert "speech" not in fetch(client, listen=True)


@pytest.mark.parametrize("flags", [{}, {"listen": False}])
def test_listen_is_opt_in(client, listening_row, flags):
    assert "speech" not in fetch(client, **flags)


@pytest.mark.parametrize("field", [
    "room", "player_token", "run_id", "run_token", "match_id", "match_token",
])
def test_mode_credentials_suppress_speech_even_on_fallback(client, listening_row, field):
    assert "speech" not in fetch(client, listen=True, **{field: "test"})


@pytest.mark.parametrize("module,flags", [
    (rooms, {"room": "test", "player_token": "test"}),
    (ranked, {"run_id": "test", "run_token": "test"}),
    (pvp, {"match_id": "test", "match_token": "test"}),
])
def test_managed_modes_never_get_speech(client, listening_row, monkeypatch, module, flags):
    monkeypatch.setattr(module, "serve_puzzle", lambda *args, **kwargs: (listening_row, "easy") + (() if module is rooms else ("r_" + "0" * 20,)))  # scored serves add an alias
    assert "speech" not in fetch(client, listen=True, **flags)
