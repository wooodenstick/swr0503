"""Terminal entry point for SWR0503.

`swr0503 run` performs one research pass and writes a schema-validated JSON report
plus a decision-first Markdown report. It never places orders or moves capital.

Exit codes:
    0  report written; decision is a valid outcome (including NO_TRADE)
    2  usage or run-configuration error
    4  market/risk input could not be loaded, or data validation failed
       (a NO_TRADE abstention report is still written when validation fails)
    5  the report failed the canonical schema gate and was not written
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Sequence

from swr0503.domain import TOOL_VERSION, DataValidation, Mode
from swr0503.pipeline import (
    ConfigError,
    DataLoadError,
    RunOutcome,
    execute,
    load_run_config,
    summarise,
)
from swr0503.report.schema_validate import SchemaValidationError
from swr0503.risk.limits import RiskLimitsError
from swr0503.util.clock import make_clock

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
        description="Run data loading -> validation -> discovery -> evaluation -> "
        "risk gate -> decision -> schema-validated report.",
    )
    run.add_argument(
        "--config",
        default="config/run.example.json",
        help="Run configuration JSON (default: config/run.example.json).",
    )
    run.add_argument(
        "--data-file",
        default=None,
        help="Override the OHLCV CSV path from the run configuration.",
    )
    run.add_argument(
        "--benchmark-file",
        default=None,
        help="Override/set the benchmark OHLCV CSV path.",
    )
    run.add_argument(
        "--risk-limits",
        default=None,
        help="Override the risk-limits JSON path.",
    )
    run.add_argument(
        "--as-of",
        default=None,
        help="Research date (YYYY-MM-DD). Bars after it are excluded. "
        "Defaults to the latest available session.",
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
        choices=[mode.value for mode in Mode],
        default=Mode.RESEARCH.value,
        help="Run mode (default: research).",
    )
    return parser


def _parse_as_of(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ConfigError(f"--as-of must be YYYY-MM-DD, got {value!r}") from exc


def _apply_overrides(args: argparse.Namespace):
    settings = load_run_config(args.config)
    changes = {}
    if args.data_file is not None:
        changes["data_file"] = Path(args.data_file).expanduser().resolve()
    if args.benchmark_file is not None:
        changes["benchmark_file"] = Path(args.benchmark_file).expanduser().resolve()
    if args.risk_limits is not None:
        changes["risk_limits"] = Path(args.risk_limits).expanduser().resolve()
    return replace(settings, **changes) if changes else settings


def _print_outcome(outcome: RunOutcome) -> None:
    print(summarise(outcome), flush=True)
    if outcome.data_validation.status is DataValidation.FAIL:
        print(
            "Data validation failed. The run abstained: no setup or size is usable.",
            file=sys.stderr,
        )


def _run(args: argparse.Namespace) -> int:
    try:
        as_of = _parse_as_of(args.as_of)
        clock = make_clock(args.now)
        settings = _apply_overrides(args)
    except (ConfigError, ValueError) as exc:
        print(f"swr0503: {exc}", file=sys.stderr)
        return EXIT_USAGE

    try:
        outcome = execute(
            settings,
            clock=clock,
            as_of=as_of,
            out_dir=args.out,
            mode=Mode(args.mode),
        )
    except ConfigError as exc:
        print(f"swr0503: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except (DataLoadError, RiskLimitsError) as exc:
        print(f"swr0503: {exc}", file=sys.stderr)
        return EXIT_DATA_INVALID
    except SchemaValidationError as exc:
        print(f"swr0503: report failed schema validation: {exc}", file=sys.stderr)
        return EXIT_SCHEMA_INVALID

    _print_outcome(outcome)
    if outcome.data_validation.status is DataValidation.FAIL:
        return EXIT_DATA_INVALID
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits for --help/--version/usage errors
        return int(exc.code or 0)

    if args.command is None:
        parser.print_help()
        return EXIT_USAGE

    if args.command == "run":
        return _run(args)

    parser.print_help()
    return EXIT_USAGE


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
