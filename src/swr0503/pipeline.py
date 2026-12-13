"""End-to-end research pipeline.

One call loads the configured inputs, validates them, discovers setups, evaluates
candidates, applies the risk gate, assembles the decision and writes a validated
JSON + Markdown report. Every step is deterministic except the wall clock; pass
a fixed clock for a reproducible run.

Look-ahead protection: when a research date is supplied, bars after that date are
removed before any analysis. Future data is never available to the decision.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from swr0503.analysis.discovery import DiscoveryResult, Skip, discover
from swr0503.analysis.evaluate import EvaluationResult, evaluate
from swr0503.data.base import DataFormatError
from swr0503.data.csv_source import CsvDataSource
from swr0503.data.fixture_source import FIXTURE_MARKER, FixtureDataSource
from swr0503.data.validation import ValidationReport, validate_dataset
from swr0503.decision.assemble import assemble
from swr0503.decision.models import DecisionBundle
from swr0503.domain import SCHEMA_VERSION, DataValidation, Dataset, Mode
from swr0503.report.build import RunMeta, build_report, next_report_id
from swr0503.report.markdown import render_markdown
from swr0503.report.writer import write_report
from swr0503.risk.engine import InstrumentContext
from swr0503.risk.limits import load_risk_limits
from swr0503.util.clock import Clock
from swr0503.util.hashing import hash_inputs

DEFAULT_MAX_STALENESS_DAYS = 4
_ALLOWED_CONFIG_KEYS = {
    "schema_version",
    "universe_id",
    "data_file",
    "benchmark_file",
    "risk_limits",
    "max_staleness_days",
    "instruments",
}
_INSTRUMENT_KEYS = {"sector", "correlation_group", "avg_daily_turnover_inr"}


class PipelineError(ValueError):
    """Base class for errors that stop a run before a report exists."""


class ConfigError(PipelineError):
    """The run configuration is missing, malformed or contradictory."""


class DataLoadError(PipelineError):
    """An input file could not be read or parsed."""


@dataclass(frozen=True)
class RunSettings:
    """Resolved inputs for one run. Paths are absolute."""

    data_file: Path
    risk_limits: Path
    universe_id: str
    benchmark_file: Path | None = None
    max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS
    instruments: Mapping[str, InstrumentContext] = field(default_factory=dict)
    config_path: Path | None = None


@dataclass(frozen=True)
class RunOutcome:
    report_id: str
    document: dict[str, Any]
    markdown: str
    bundle: DecisionBundle
    json_path: Path
    markdown_path: Path
    data_validation: ValidationReport


def _resolve_path(value: str, field_name: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"'{field_name}' must be a non-empty path string")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def _parse_instruments(value: Any) -> dict[str, InstrumentContext]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError("'instruments' must be an object keyed by symbol")
    instruments: dict[str, InstrumentContext] = {}
    for symbol, raw in value.items():
        if not isinstance(symbol, str) or not symbol.strip():
            raise ConfigError("instrument symbols must be non-empty strings")
        if not isinstance(raw, dict):
            raise ConfigError(f"instrument '{symbol}' must be an object")
        unknown = set(raw) - _INSTRUMENT_KEYS
        if unknown:
            raise ConfigError(
                f"instrument '{symbol}' has unknown field(s): "
                + ", ".join(sorted(unknown))
            )
        missing = _INSTRUMENT_KEYS - set(raw)
        if missing:
            raise ConfigError(
                f"instrument '{symbol}' is missing field(s): "
                + ", ".join(sorted(missing))
            )
        sector = raw["sector"]
        group = raw["correlation_group"]
        turnover = raw["avg_daily_turnover_inr"]
        if not isinstance(sector, str) or not sector.strip():
            raise ConfigError(f"instrument '{symbol}' sector must be a non-empty string")
        if not isinstance(group, str) or not group.strip():
            raise ConfigError(
                f"instrument '{symbol}' correlation_group must be a non-empty string"
            )
        if isinstance(turnover, bool) or not isinstance(turnover, (int, float)):
            raise ConfigError(
                f"instrument '{symbol}' avg_daily_turnover_inr must be a number"
            )
        if turnover < 0:
            raise ConfigError(
                f"instrument '{symbol}' avg_daily_turnover_inr cannot be negative"
            )
        instruments[symbol] = InstrumentContext(
            symbol=symbol,
            sector=sector,
            correlation_group=group,
            avg_daily_turnover_inr=float(turnover),
        )
    return instruments


def load_run_config(path: str | Path) -> RunSettings:
    """Load and strictly validate a run configuration JSON document."""
    config_path = Path(path).expanduser()
    if not config_path.is_file():
        raise ConfigError(f"run configuration not found: {config_path}")
    try:
        document = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {config_path.name}: {exc}") from exc
    if not isinstance(document, dict):
        raise ConfigError("run configuration must be a JSON object")

    unknown = set(document) - _ALLOWED_CONFIG_KEYS
    if unknown:
        raise ConfigError("unknown run configuration field(s): " + ", ".join(sorted(unknown)))

    version = document.get("schema_version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise ConfigError(
            f"run configuration schema_version is {version!r}; expected {SCHEMA_VERSION!r}"
        )

    if "data_file" not in document:
        raise ConfigError("'data_file' is required")
    data_file = _resolve_path(document.get("data_file"), "data_file")
    if "risk_limits" not in document:
        raise ConfigError("'risk_limits' is required")
    risk_limits = _resolve_path(document.get("risk_limits"), "risk_limits")

    benchmark_file = None
    if document.get("benchmark_file") is not None:
        benchmark_file = _resolve_path(document.get("benchmark_file"), "benchmark_file")

    staleness = document.get("max_staleness_days", DEFAULT_MAX_STALENESS_DAYS)
    if isinstance(staleness, bool) or not isinstance(staleness, int) or staleness < 0:
        raise ConfigError("'max_staleness_days' must be a non-negative integer")

    universe_id = document.get("universe_id") or data_file.stem
    if not isinstance(universe_id, str) or not universe_id.strip():
        raise ConfigError("'universe_id' must be a non-empty string")

    return RunSettings(
        data_file=data_file,
        risk_limits=risk_limits,
        universe_id=universe_id,
        benchmark_file=benchmark_file,
        max_staleness_days=staleness,
        instruments=_parse_instruments(document.get("instruments")),
        config_path=config_path.resolve(),
    )


def load_market_data(path: Path) -> Dataset:
    """Load a fixture or real CSV, choosing the source by the fixture marker."""
    if not path.is_file():
        raise DataLoadError(f"market data file not found: {path}")
    source = (
        FixtureDataSource(path)
        if FIXTURE_MARKER in path.name.upper()
        else CsvDataSource(path)
    )
    try:
        dataset = source.load()
    except (DataFormatError, OSError) as exc:
        raise DataLoadError(f"cannot load {path.name}: {exc}") from exc
    if not dataset.bars:
        raise DataLoadError(f"market data file is empty: {path}")
    return dataset


def _truncate(dataset: Dataset, as_of: date) -> Dataset:
    """Drop bars after `as_of` so analysis cannot see the future."""
    bars = tuple(bar for bar in dataset.bars if bar.session <= as_of)
    if len(bars) == len(dataset.bars):
        return dataset
    sessions = [bar.session for bar in bars]
    source = replace(
        dataset.source,
        first_session=min(sessions) if sessions else None,
        last_session=max(sessions) if sessions else None,
        row_count=len(bars),
        description=(
            dataset.source.description
            + f" [truncated to sessions on or before {as_of.isoformat()}]"
        ),
    )
    return Dataset(source=source, bars=bars)


def _default_as_of(dataset: Dataset, benchmark: Dataset | None) -> date:
    sessions: list[date] = []
    if dataset.source.last_session is not None:
        sessions.append(dataset.source.last_session)
    if benchmark is not None and benchmark.source.last_session is not None:
        sessions.append(benchmark.source.last_session)
    if not sessions:
        raise DataLoadError(
            "the dataset has no sessions; supply --as-of to run an abstention report"
        )
    return max(sessions)


def execute(
    settings: RunSettings,
    *,
    clock: Clock,
    as_of: date | None = None,
    out_dir: str | Path = "runs",
    mode: Mode = Mode.RESEARCH,
) -> RunOutcome:
    """Run the full pipeline once and write the report pair."""
    started_at = clock.now()
    dataset = load_market_data(settings.data_file)
    benchmark = (
        load_market_data(settings.benchmark_file)
        if settings.benchmark_file is not None
        else None
    )

    target = as_of or _default_as_of(dataset, benchmark)
    dataset = _truncate(dataset, target)
    if benchmark is not None:
        benchmark = _truncate(benchmark, target)

    limits = load_risk_limits(settings.risk_limits)
    validation = validate_dataset(
        dataset, as_of=target, max_staleness_days=settings.max_staleness_days
    )
    benchmark_validation = (
        validate_dataset(
            benchmark, as_of=target, max_staleness_days=settings.max_staleness_days
        )
        if benchmark is not None
        else None
    )

    data_failed = validation.status is DataValidation.FAIL or (
        benchmark_validation is not None
        and benchmark_validation.status is DataValidation.FAIL
    )
    if data_failed:
        # Abstain before analysis: never run indicators over data that failed.
        grouped = dataset.grouped()
        discovery = DiscoveryResult(
            setups=(),
            skipped=tuple(
                Skip(
                    symbol=symbol,
                    reason_code="data_validation_failed",
                    detail="not evaluated because input data failed validation",
                )
                for symbol in sorted(grouped)
            ),
            no_signal=(),
            declared_symbols=len(grouped),
            evaluated_symbols=0,
        )
        evaluation = EvaluationResult(
            candidates=(), rejected=(), evidence=(), considered=0
        )
    else:
        discovery = discover(dataset, benchmark=benchmark)
        evaluation = evaluate(dataset, discovery, retrieved_at=started_at)

    bundle = assemble(
        dataset,
        validation,
        discovery,
        evaluation,
        limits=limits,
        as_of=target,
        instruments=settings.instruments,
        benchmark=benchmark,
        benchmark_validation=benchmark_validation,
    )

    if settings.instruments:
        bundle = replace(
            bundle,
            uncertainties=bundle.uncertainties
            + (
                "Operator-supplied sector, correlation and turnover metadata for "
                + ", ".join(sorted(settings.instruments))
                + " is unverified and needs independent confirmation.",
            ),
        )

    completed_at = clock.now()
    if completed_at < started_at:
        completed_at = started_at

    inputs = [settings.data_file, settings.risk_limits]
    if settings.benchmark_file is not None:
        inputs.append(settings.benchmark_file)
    if settings.config_path is not None:
        inputs.append(settings.config_path)
    input_hash = hash_inputs(inputs)

    directory = Path(out_dir).expanduser()
    report_id = next_report_id(directory, target)
    run_meta = RunMeta(
        started_at=started_at,
        completed_at=completed_at,
        as_of=target,
        input_hash=input_hash,
        universe_id=settings.universe_id,
        mode=mode,
    )
    document = build_report(bundle, run=run_meta, report_id=report_id)
    markdown = render_markdown(document)
    json_path, markdown_path = write_report(document, markdown, directory)

    return RunOutcome(
        report_id=report_id,
        document=document,
        markdown=markdown,
        bundle=bundle,
        json_path=json_path,
        markdown_path=markdown_path,
        data_validation=validation,
    )


def summarise(outcome: RunOutcome) -> str:
    """Compact terminal summary, decision first."""
    decision = outcome.document["decision"]
    quality = outcome.document["data_quality"]["overall"]
    lines = [
        f"Report {outcome.report_id}",
        f"Decision: {decision['overall']} (confidence: {decision['confidence']})",
        f"Capital authorised: {'yes' if decision['capital_authorized'] else 'no'}",
        f"Data quality: {quality}",
    ]
    if decision["reason_codes"]:
        lines.append("Reason codes: " + ", ".join(decision["reason_codes"]))
    lines.append(decision["summary"])
    lines.append(f"JSON: {outcome.json_path}")
    lines.append(f"Markdown: {outcome.markdown_path}")
    return "\n".join(lines)
