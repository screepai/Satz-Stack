"""Write the browser's generated Misaki modules from their Python sources (the single source of truth):

- frontend/js/misaki-reinforcement-vocab.js from backend/app/misaki_reinforcement.py
- frontend/js/misaki-limits.js from backend/app/misaki_limits.py

Run from anywhere: backend/.venv/Scripts/python.exe backend/scripts/gen_misaki_vocab.py
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app import misaki_limits, misaki_reinforcement  # noqa: E402

TARGETS = (
    (misaki_reinforcement.JS_VOCAB_PATH, misaki_reinforcement.js_vocabulary_module),
    (misaki_limits.JS_LIMITS_PATH, misaki_limits.js_module),
)


def main() -> None:
    for path, render in TARGETS:
        out = BACKEND.parent / path
        out.write_text(render(), encoding="utf-8", newline="\n")
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
