import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ["SYNTAX_STACK_DB"] = str(BACKEND / "data" / "puzzles_de.sqlite")

from app import bank  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def ensure_bank():
    """The committed bank is read-only input; tests never regenerate it in place."""
    assert bank.DB_PATH.exists(), "Generate data/puzzles_de.sqlite before running tests"


@pytest.fixture(scope="session")
def bank_build(tmp_path_factory, request):
    """One build, shared by xdist workers; publish only a complete result."""
    import pickle
    import time
    from scripts import generate_bank_de as gen

    root = tmp_path_factory.getbasetemp()
    if hasattr(request.config, "workerinput"):
        root = root.parent
    result = root / "bank-build.pickle"
    lock = root / "bank-build.lock"
    deadline = time.monotonic() + 300
    while not result.exists():
        try:
            lock.mkdir()
        except FileExistsError:
            assert time.monotonic() < deadline, "Timed out waiting for bank generation"
            time.sleep(0.1)
            continue
        try:
            if not result.exists():
                built = gen.build()
                assert built[2] == []
                out = root / "puzzles_de.sqlite"
                # Exercise the CLI entry point using the same build and its coverage report.
                with pytest.MonkeyPatch.context() as patch:
                    patch.setattr(gen, "build", lambda seed: built)
                    assert gen.main(["--out", str(out)]) == 0
                pending = result.with_suffix(".tmp")
                pending.write_bytes(pickle.dumps(built))
                pending.replace(result)
        finally:
            lock.rmdir()
    return pickle.loads(result.read_bytes())


@pytest.fixture(scope="session")
def de_path(bank_build, tmp_path_factory, request):
    root = tmp_path_factory.getbasetemp()
    if hasattr(request.config, "workerinput"):
        root = root.parent
    return root / "puzzles_de.sqlite"


@pytest.fixture(scope="session", autouse=True)
def _worker_databases(tmp_path_factory):
    from app import custom, ranked, reinforce_store, rooms, sync, misaki_embeddings
    root = tmp_path_factory.mktemp("application-databases")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(misaki_embeddings, "index_path", lambda: root / "misaki_embeddings.sqlite")
        for module in (custom, ranked, reinforce_store, rooms, sync):
            patch.setattr(module, "DB_PATH", root / (module.__name__.split(".")[-1] + ".sqlite"))
            patch.setattr(module, "_db_path_cache", None)
        yield


@pytest.fixture(scope="session")
def de_rows(de_path):
    import sqlite3
    with sqlite3.connect(de_path) as con:
        con.row_factory = sqlite3.Row
        return [bank._row_to_dict(row) for row in con.execute("SELECT * FROM puzzles ORDER BY id")]


@pytest.fixture(autouse=True)
def _reset_tutor_state():
    """Tutor cache and daily counters are process-wide; isolate every test."""
    from app import tutor, misaki_embeddings
    misaki_embeddings.reset()
    tutor.reset()
    yield
    tutor.reset()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


@pytest.fixture(scope="session")
def all_rows():
    import json
    import sqlite3
    con = sqlite3.connect(bank.DB_PATH)
    con.row_factory = sqlite3.Row
    rows = []
    for r in con.execute("SELECT * FROM puzzles ORDER BY id"):
        d = dict(r)
        d["hints"] = json.loads(d["hints"])
        d["data"] = json.loads(d["data"])
        rows.append(d)
    con.close()
    return rows

