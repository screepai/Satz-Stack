import pytest
"""The committed puzzle bank must equal a fresh generation from the templates, mistakes and lexicon.

If this fails after a content change, run ``python scripts/generate_bank_de.py`` and commit
``data/puzzles_de.sqlite`` together with the change.
"""
import sqlite3
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _rows(path: Path) -> list[tuple]:
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT * FROM puzzles ORDER BY id").fetchall()
    finally:
        con.close()


@pytest.mark.slow
def test_committed_bank_matches_a_fresh_build(de_path):
    fresh, committed = _rows(de_path), _rows(BACKEND / "data" / "puzzles_de.sqlite")
    assert len(fresh) == len(committed), "regenerate data/puzzles_de.sqlite"
    assert fresh == committed, "regenerate data/puzzles_de.sqlite"
