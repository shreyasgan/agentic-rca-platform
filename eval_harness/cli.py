"""CLI entry point for running the A/B parity evaluation & CI merge gate."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from eval_harness.runner import render_markdown_scoreboard, run_ab_parity_evaluation


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Spec-Driven Multi-Agent A/B Parity Eval Harness")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("eval_artifacts"),
        help="Directory to write scoreboard.json and scoreboard.md",
    )
    args = parser.parse_args()

    report = run_ab_parity_evaluation(output_dir=args.output_dir)
    print(render_markdown_scoreboard(report))
    return 0 if report["merge_gate"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
