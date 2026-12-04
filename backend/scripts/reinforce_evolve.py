"""Offline CLI for Level 4 Playbook Evolution (Reflect -> Mutate -> Evaluate -> Promote).

Usage (from backend/):
    python -m scripts.reinforce_evolve --days 30 --propose offline
    python -m scripts.reinforce_evolve --days 30 --propose gemini --promote
"""
from __future__ import annotations

import argparse
import json
import sys

from app import reinforce_evolve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reflect on anonymized traces, mutate playbook, eval, and promote winners.")
    parser.add_argument("--days", type=int, default=30, help="Lookback window in days (default: 30).")
    parser.add_argument("--min-tries", type=int, default=3, help="Minimum outcomes per struggle cluster (default: 3).")
    parser.add_argument("--propose", choices=("offline", "gemini"), default="offline",
                        help="Rule proposer: deterministic offline or Gemini (still eval-gated).")
    parser.add_argument("--promote", action="store_true",
                        help="Write candidate to content/misaki_playbook.yaml ONLY if all gates pass and score improves.")
    args = parser.parse_args(argv)

    report = reinforce_evolve.run_evolution(
        days=args.days,
        min_tries=args.min_tries,
        propose_mode=args.propose,
        promote=args.promote,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
