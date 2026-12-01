import json
from pathlib import Path

import pytest

from app import tutor
from tests.test_rows import canon, swap


@pytest.mark.parametrize("level", ["d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18", "d19"])
def test_practice_board_runs_and_exposes_the_authored_mistake(client, level):
    base = f"/api/rows/levels/{level}"
    attempt = client.get(base + "/practice").json()
    response = client.post(base + "/run", json={**attempt, "trace": True}).json()
    assert response["passed"] is False
    assert response["error_group"]
    assert response["trace"]["steps"]
