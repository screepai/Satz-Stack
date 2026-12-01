"""Listen puzzles show only a real meaning after the answer, never the Parsons instruction."""
import json
import sqlite3
from pathlib import Path

import pytest

BANK = Path(__file__).resolve().parents[1] / "data" / "puzzles_de.sqlite"


def test_listen_gloss_is_meaning_or_absent():
    rows = sqlite3.connect(BANK).execute("select data from puzzles where type='listen'").fetchall()
    assert rows
    for (data,) in rows:
        data = json.loads(data)
        for key in ("gloss", "gloss_en"):
            gloss = data.get(key)
            assert gloss is None or not gloss.lower().startswith(("xếp", "put ", "order ")), gloss
            assert gloss is None or gloss[:1] == gloss[:1].upper(), gloss


@pytest.mark.parametrize("prompt,meaning", [
    ('Xếp các mảnh thành câu: "con chó ở đây."', "Con chó ở đây."),
    ("Put the sentence in order: “You visit her.”", "You visit her."),
    ("Xếp câu Perfekt với gehen (đi (bộ)).", None),
])
def test_quoted_meaning(prompt, meaning):
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen", Path(__file__).resolve().parents[1] / "scripts" / "generate_bank_de.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen._quoted_meaning(prompt) == meaning
