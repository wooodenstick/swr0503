"""Terminal entry point for SWR0503.

Stage 1 scaffold: argument surface is defined, the pipeline is not yet wired.
The `run` command is implemented in later stages; until then it exits with
EXIT_NOT_IMPLEMENTED and says so, rather than pretending to work.
"""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from swr0503.domain import TOOL_VERSION

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NOT_IMPLEMENTED = 3
EXIT_DATA_INVALID = 4
EXIT_SCHEMA_INVALID = 5


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swr0503",
        description=(
            "SWR0503 - Indian equity swing-trading research engine. "
            "Decision-support only; never executes trades."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"swr0503 {TOOL_VERSION}",
    )

    sub = parser.add_subparsers(dest="command", metavar="<command>")

    run = sub.add_parser(
        "run",
        help="Run the research pipeline once and write a decision report.",
        description="Run data collection -> validation -> discovery -> evaluation -> "
        "risk gate -> decision -> report.",
    )
    run.add_argument(
        "--config",
        default="config/run.example.json",
        help="Path to the run configuration JSON (default: config/run.example.json).",
    )
    run.add_argument(
        "--data-dir",
        default="data/incoming",
        help="Directory holding OHLCV CSV inputs (default: data/incoming).",
    )
    run.add_argument(
        "--as-of",
        default=None,
        help="Research date (YYYY-MM-DD). Defaults to the latest available session.",
    )
    run.add_argument(
        "--now",
        default=None,
        help="Freeze the clock to an ISO-8601 instant for reproducible runs.",
    )
    run.add_argument(
        "--out",
        default="runs",
        help="Output directory for the JSON and Markdown report (default: runs).",
    )
    run.add_argument(
        "--mode",
        choices=["research", "paper"],
        default="research",
        help="Run mode (default: research).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return EXIT_USAGE

    if args.command == "run":
        print(
            "swr0503: the research pipeline is not implemented yet "
            "(Phase 1, stage 1 scaffold). See the implementation plan.",
            file=sys.stderr,
        )
        return EXIT_NOT_IMPLEMENTED

    parser.print_help()
    return EXIT_USAGE


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
