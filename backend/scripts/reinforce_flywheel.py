"""Offline CLI for Level 3 Verifier-Gated Content Flywheel.

Usage (from backend/):
    python -m scripts.reinforce_flywheel --days 30 --propose offline
    python -m scripts.reinforce_flywheel --days 30 --propose gemini --promote
"""
from __future__ import annotations

import argparse
import json
import sys

from app import reinforce_flywheel


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mine struggle clusters and promote checker-verified German drills.")
    parser.add_argument("--days", type=int, default=30, help="Lookback window in days (default: 30).")
    parser.add_argument("--min-tries", type=int, default=3, help="Minimum outcome count per cluster (default: 3).")
    parser.add_argument("--propose", choices=("offline", "gemini"), default="offline",
                        help="Candidate proposer: deterministic offline cards or Gemini (still verifier-gated).")
    parser.add_argument("--promote", action="store_true",
                        help="Write verified drills to content/verified_drills.yaml and reinforce.sqlite.")
    args = parser.parse_args(argv)

    report = reinforce_flywheel.run_flywheel(
        days=args.days,
        min_tries=args.min_tries,
        propose_mode=args.propose,
        promote=args.promote,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
