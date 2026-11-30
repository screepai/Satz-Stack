"""Authored grammar catalogue shared by generation and practice."""
from pathlib import Path
import yaml

POINTS = yaml.safe_load((Path(__file__).resolve().parents[1] / "content/grammar_points.yaml").read_text(encoding="utf-8"))
KEYS = frozenset(p["key"] for p in POINTS)
