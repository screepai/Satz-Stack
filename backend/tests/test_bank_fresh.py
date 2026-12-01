"""The committed puzzle bank must equal a fresh generation from the templates, mistakes and lexicon.

If this fails after a content change, run ``python scripts/generate_bank_de.py`` and commit
``data/puzzles_de.sqlite`` together with the change.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def _rows(path: Path) -> list[tuple]:
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT * FROM puzzles ORDER BY id").fetchall()
    finally:
        con.close()


def test_committed_bank_matches_a_fresh_build(tmp_path):
    out = tmp_path / "fresh.sqlite"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "scripts/generate_bank_de.py", "--out", str(out)],
                          cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    fresh, committed = _rows(out), _rows(BACKEND / "data" / "puzzles_de.sqlite")
    assert len(fresh) == len(committed), "regenerate data/puzzles_de.sqlite"
    assert fresh == committed, "regenerate data/puzzles_de.sqlite"
