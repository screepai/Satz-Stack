from pathlib import Path

import pytest

from app.diagnostics import frontend_projection


def test_browser_feedback_groups_match_checker_contract():
    root = Path(__file__).resolve().parents[2]
    if not (root / "frontend").is_dir():
        pytest.skip("frontend/ not present")
    groups = root / "frontend/js/feedback-groups.js"
    assert groups.read_text(encoding="utf-8") == frontend_projection(), "Run python -m app.diagnostics from backend/"
