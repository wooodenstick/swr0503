"""Stage 9: end-to-end pipeline tests (determinism, abstention, config)."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping, Sequence

import pytest

from swr0503.domain import DataValidation, Decision
from swr0503.pipeline import (
    ConfigError,
    DataLoadError,
    RunSettings,
    execute,
    load_run_config,
)
from swr0503.report.schema_validate import validate_report
from swr0503.util.clock import FixedClock

REPO = Path(__file__).resolve().parents[1]
APPROVED_FIXTURE = REPO / "tests" / "fixtures" / "risk_limits_approved_test.json"
REAL_CONFIG = REPO / "config" / "risk_limits.json"

NOW = datetime(2025, 4, 10, 18, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
FIXED = FixedClock(NOW)
SYMBOLS = ("AAA", "UP0", "UP1", "UP2", "UP3", "UP4")


def trading_sessions(count: int) -> list[date]:
    sessions: list[date] = []
    current = date(2025, 1, 1)
    while len(sessions) < count:
        if current.weekday() < 5:
            sessions.append(current)
        current += timedelta(days=1)
    return sessions


def pullback_series() -> list[float]:
    rise = [100.0 + index for index in range(60)]
    pullback = [158.0, 157.0, 156.0, 155.0, 154.0, 153.0, 152.0, 151.0, 150.0, 149.0, 148.0, 147.0]
    return rise + pullback


def write_csv(
    path: Path,
    series: Mapping[str, Sequence[float]],
    *,
    sessions: int = 72,
    close_override: tuple[str, int, float] | None = None,
    volume: int = 100_000,
) -> Path:
    calendar = trading_sessions(sessions)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            ["symbol", "exchange", "date", "open", "high", "low", "close", "volume"]
        )
        for symbol, closes in series.items():
            for index, close in enumerate(closes):
                value = close
                if close_override and close_override[:2] == (symbol, index):
                    value = close_override[2]
                writer.writerow(
                    [
                        symbol,
                        "NSE",
                        calendar[index].isoformat(),
                        f"{value:.4f}",
                        f"{value * 1.005:.4f}",
                        f"{value * 0.995:.4f}",
                        f"{value:.4f}",
                        volume,
                    ]
                )
    return path


def healthy_csv(tmp_path: Path) -> Path:
    series = {"AAA": pullback_series()}
    for index in range(5):
        series[f"UP{index}"] = [100.0 + item for item in range(72)]
    return write_csv(tmp_path / "ohlcv_FICTIONAL_healthy.csv", series)


def settings_for(
    data_file: Path, limits: Path = REAL_CONFIG, **kwargs
) -> RunSettings:
    return RunSettings(
        data_file=data_file,
        risk_limits=limits,
        universe_id="pipeline-test",
        **kwargs,
    )


def run_once(
    tmp_path: Path,
    data_file: Path,
    *,
    limits: Path = REAL_CONFIG,
    as_of: date | None = None,
    out_name: str = "runs",
    clock: FixedClock = FIXED,
    **settings_kwargs,
):
    return execute(
        settings_for(data_file, limits, **settings_kwargs),
        clock=clock,
        as_of=as_of,
        out_dir=tmp_path / out_name,
    )


# --- happy path ---------------------------------------------------------------


def test_pipeline_writes_a_schema_valid_report_pair(tmp_path):
    outcome = run_once(tmp_path, healthy_csv(tmp_path))
    validate_report(outcome.document)
    assert outcome.json_path.is_file()
    assert outcome.markdown_path.is_file()
    assert outcome.report_id == "SWR-RPT-20250410-0001"
    assert outcome.document["decision"]["overall"] == Decision.WAIT.value
    assert outcome.document["decision"]["capital_authorized"] is False
    assert outcome.data_validation.status is not DataValidation.FAIL
    assert "SYNTHETIC FIXTURE DATA" in outcome.markdown


def test_pipeline_is_reproducible_with_a_fixed_clock(tmp_path):
    data = healthy_csv(tmp_path)
    first = run_once(tmp_path, data, out_name="first")
    second = run_once(tmp_path, data, out_name="second")
    assert first.document == second.document
    assert first.markdown == second.markdown
    assert first.json_path.read_text(encoding="utf-8") == second.json_path.read_text(
        encoding="utf-8"
    )


def test_unapproved_real_limits_wait_and_withhold_size(tmp_path):
    outcome = run_once(tmp_path, healthy_csv(tmp_path), limits=REAL_CONFIG)
    assert outcome.document["decision"]["overall"] == Decision.WAIT.value
    assert outcome.document["risk"]["sizing_status"] == "withheld"
    assert outcome.document["trade_plans"][0]["position_size"] is None
    assert "risk_limits_unapproved" in outcome.document["decision"]["reason_codes"]


def test_approved_test_limits_can_be_buy_candidate_but_never_authorize_capital(tmp_path):
    outcome = run_once(tmp_path, healthy_csv(tmp_path), limits=APPROVED_FIXTURE)
    document = outcome.document
    assert document["decision"]["overall"] == Decision.BUY_CANDIDATE.value
    assert document["decision"]["capital_authorized"] is False
    plan = document["trade_plans"][0]
    assert plan["authorized"] is True
    assert plan["position_size"] and plan["position_size"] > 0
    assert plan["withheld_reason"] is None


def test_instruments_metadata_is_used_when_supplied(tmp_path):
    from swr0503.risk.engine import InstrumentContext

    instruments = {
        "AAA": InstrumentContext("AAA", "Capital Goods", "industrials", 50_000_000.0)
    }
    outcome = run_once(
        tmp_path,
        healthy_csv(tmp_path),
        limits=APPROVED_FIXTURE,
        instruments=instruments,
    )
    checks = {
        check["rule"]: check["detail"]
        for check in outcome.document["trade_plans"][0]["risk_report"]["checks"]
    }
    assert "50000000" in checks["liquidity_minimum"]
    assert any(
        "Operator-supplied" in note for note in outcome.document["uncertainties"]
    )


def test_benchmark_is_loaded_validated_and_reported(tmp_path):
    data = healthy_csv(tmp_path)
    benchmark = write_csv(
        tmp_path / "benchmark.csv",
        {"NIFTY": [200.0 + item for item in range(72)]},
    )
    outcome = run_once(tmp_path, data, benchmark_file=benchmark)
    validate_report(outcome.document)
    assert outcome.document["market_assessment"]["benchmarks"]
    assert outcome.document["market_assessment"]["benchmarks"][0]["symbol"] == "NIFTY"
    assert [source["kind"] for source in outcome.document["data_quality"]["sources"]] == [
        "fixture",
        "csv",
    ]


# --- abstention ---------------------------------------------------------------


def test_invalid_price_produces_no_trade_report_and_fail_status(tmp_path):
    data = write_csv(
        tmp_path / "ohlcv_FICTIONAL_bad.csv",
        {"AAA": pullback_series()},
        close_override=("AAA", 70, -5.0),
    )
    outcome = run_once(tmp_path, data)
    validate_report(outcome.document)
    assert outcome.data_validation.status is DataValidation.FAIL
    assert outcome.document["decision"]["overall"] == Decision.NO_TRADE.value
    assert outcome.document["decision"]["confidence"] == "unavailable"
    assert "invalid_price" in outcome.document["decision"]["reason_codes"]
    assert outcome.document["trade_plans"] == []


def test_stale_data_abstains(tmp_path):
    data = healthy_csv(tmp_path)
    outcome = run_once(tmp_path, data, as_of=date(2025, 5, 1))
    assert outcome.data_validation.status is DataValidation.FAIL
    assert outcome.document["decision"]["overall"] == Decision.NO_TRADE.value
    assert "stale_data" in outcome.document["decision"]["reason_codes"]


def test_as_of_removes_future_bars_before_analysis(tmp_path):
    data = healthy_csv(tmp_path)
    sessions = trading_sessions(72)
    cutoff = sessions[50]
    outcome = run_once(tmp_path, data, as_of=cutoff)
    source = outcome.document["data_quality"]["sources"][0]
    assert source["last_session"] == cutoff.isoformat()
    assert source["row_count"] == 51 * len(SYMBOLS)
    assert outcome.document["run"]["as_of"] == cutoff.isoformat()


def test_missing_data_file_raises_data_load_error(tmp_path):
    with pytest.raises(DataLoadError, match="not found"):
        run_once(tmp_path, tmp_path / "does-not-exist.csv")


def test_missing_sessions_are_warned_not_invented(tmp_path):
    data = healthy_csv(tmp_path)
    lines = data.read_text(encoding="utf-8").splitlines()
    # Drop one BBB-like row: use UP0's first bar (third data row).
    kept = [line for index, line in enumerate(lines) if index != 3]
    data.write_text("\n".join(kept) + "\n", encoding="utf-8")
    outcome = run_once(tmp_path, data)
    assert outcome.data_validation.status in {
        DataValidation.WARN,
        DataValidation.PASS,
    }
    warnings = outcome.document["data_quality"]["sources"][0]["warnings"]
    assert any("missing_session" in item for item in warnings)


# --- configuration ------------------------------------------------------------


def write_config(tmp_path: Path, data_file: Path, limits: Path = REAL_CONFIG, **extra) -> Path:
    document = {
        "schema_version": "1.0.0",
        "universe_id": "config-test",
        "data_file": str(data_file),
        "risk_limits": str(limits),
    }
    document.update(extra)
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_config_loads_and_resolves_paths(tmp_path, monkeypatch):
    write_csv(tmp_path / "data.csv", {"AAA": [100.0 + number for number in range(30)]})
    (tmp_path / "limits.json").write_text(
        REAL_CONFIG.read_text(encoding="utf-8"), encoding="utf-8"
    )
    config = tmp_path / "run.json"
    config.write_text(
        json.dumps(
            {
                "data_file": "data.csv",
                "risk_limits": "limits.json",
                "universe_id": "relative",
                "instruments": {
                    "AAA": {
                        "sector": "Capital Goods",
                        "correlation_group": "industrials",
                        "avg_daily_turnover_inr": 123456,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    settings = load_run_config("run.json")
    assert settings.data_file == (tmp_path / "data.csv").resolve()
    assert settings.risk_limits == (tmp_path / "limits.json").resolve()
    assert settings.universe_id == "relative"
    assert settings.instruments["AAA"].avg_daily_turnover_inr == 123456
    assert settings.config_path == config.resolve()


@pytest.mark.parametrize(
    "document, message",
    [
        ({}, "data_file"),
        ({"data_file": "x.csv"}, "risk_limits"),
        ({"data_file": 3, "risk_limits": "r.json"}, "data_file"),
        (
            {"data_file": "x.csv", "risk_limits": "r.json", "surprise": True},
            "unknown",
        ),
        (
            {
                "data_file": "x.csv",
                "risk_limits": "r.json",
                "schema_version": "9.9.9",
            },
            "schema_version",
        ),
        (
            {"data_file": "x.csv", "risk_limits": "r.json", "max_staleness_days": -1},
            "max_staleness_days",
        ),
        (
            {
                "data_file": "x.csv",
                "risk_limits": "r.json",
                "instruments": {"AAA": {"sector": "x"}},
            },
            "missing",
        ),
    ],
)
def test_config_rejects_invalid_documents(tmp_path, document, message):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_run_config(path)


def test_missing_config_raises_config_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_run_config(tmp_path / "absent.json")
