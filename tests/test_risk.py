"""Stage 6: the risk engine has veto power and never sizes without approval."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import pytest

from swr0503.analysis.discovery import discover
from swr0503.analysis.evaluate import evaluate
from swr0503.domain import Bar, Candidate, Dataset, Exchange, RiskCheckResult, SourceMeta
from swr0503.risk.engine import (
    DEFAULT_CONFIG,
    InstrumentContext,
    PortfolioState,
    RiskConfig,
    assess,
)
from swr0503.risk.limits import RiskLimits, RiskLimitsError, load_risk_limits

FIXED = datetime(2025, 1, 20, 12, 0, tzinfo=timezone.utc)
REPO = Path(__file__).resolve().parents[1]
APPROVED_FIXTURE = REPO / "tests" / "fixtures" / "risk_limits_approved_test.json"
REAL_CONFIG = REPO / "config" / "risk_limits.json"

INSTRUMENT = InstrumentContext(
    symbol="AAA",
    sector="Capital Goods",
    correlation_group="industrials",
    avg_daily_turnover_inr=50_000_000.0,
)


def make_bars(
    symbol: str,
    closes: Sequence[float],
    *,
    volumes: Sequence[int] | None = None,
    start: date = date(2025, 1, 1),
) -> list[Bar]:
    bars: list[Bar] = []
    for index, close in enumerate(closes):
        volume = 1000 if volumes is None else volumes[index]
        bars.append(
            Bar(
                symbol=symbol,
                exchange=Exchange.NSE,
                session=start + timedelta(days=index),
                open=close,
                high=close * 1.005,
                low=close * 0.995,
                close=close,
                volume=volume,
            )
        )
    return bars


def make_dataset(bars: Sequence[Bar]) -> Dataset:
    sessions = [bar.session for bar in bars]
    meta = SourceMeta(
        source_id="TEST",
        kind="fixture",
        description="unit-test dataset",
        retrieved_at=None,
        first_session=min(sessions) if sessions else None,
        last_session=max(sessions) if sessions else None,
        row_count=len(bars),
    )
    return Dataset(source=meta, bars=tuple(bars))


def pullback_dataset() -> Dataset:
    rise = [100.0 + index for index in range(60)]
    pullback = [
        158.0,
        157.0,
        156.0,
        155.0,
        154.0,
        153.0,
        152.0,
        151.0,
        150.0,
        149.0,
        148.0,
        147.0,
    ]
    return make_dataset(make_bars("AAA", rise + pullback))


def evaluate_pullback() -> Candidate:
    dataset = pullback_dataset()
    discovery = discover(dataset)
    result = evaluate(dataset, discovery, retrieved_at=FIXED)
    assert len(result.candidates) == 1
    return result.candidates[0]


@pytest.fixture(scope="module")
def approved_limits() -> RiskLimits:
    return load_risk_limits(APPROVED_FIXTURE)


@pytest.fixture(scope="module")
def candidate() -> Candidate:
    return evaluate_pullback()


def approved_copy(limits: RiskLimits, **changes: object) -> RiskLimits:
    return replace(limits, **changes)


# --- subject: unapproved limits must defer and withhold sizing -----------------


def test_real_config_is_unapproved_and_defers(candidate):
    limits = load_risk_limits(REAL_CONFIG)
    assert not limits.is_approved
    assessment = assess(candidate, limits, PortfolioState(), INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.DEFER
    assert assessment.authorized is False
    assert assessment.position_size is None
    assert assessment.sizing_status == "withheld"
    assert assessment.veto_codes == ("risk_limits_unapproved",)


def test_unapproved_limits_never_produce_a_size_even_with_good_portfolio(candidate):
    limits = load_risk_limits(REAL_CONFIG)
    assessment = assess(
        candidate,
        limits,
        PortfolioState(capital_inr=10_000_000.0),
        INSTRUMENT,
    )
    assert assessment.position_size is None
    assert assessment.capital_required_inr is None
    assert assessment.planned_loss_inr is None


def test_approved_status_with_missing_limit_defers(approved_limits, candidate):
    limits = approved_copy(approved_limits, max_planned_loss_per_trade_inr=None)
    assessment = assess(candidate, limits, PortfolioState(), INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.DEFER
    assert "risk_limits_incomplete" in assessment.veto_codes
    assert assessment.position_size is None


def test_approved_status_without_approval_record_defers(approved_limits, candidate):
    limits = approved_copy(approved_limits, approved_by=None)
    assessment = assess(candidate, limits, PortfolioState(), INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.DEFER
    assert "risk_limits_approval_record_missing" in assessment.veto_codes


# --- subject: approved test fixture sizes correctly ----------------------------


def test_approved_limits_compute_a_position(approved_limits, candidate):
    assessment = assess(candidate, approved_limits, PortfolioState(), INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.PASS
    assert assessment.authorized is True
    assert assessment.sizing_status == "computed"
    assert assessment.position_size is not None
    assert assessment.position_size > 0
    assert assessment.veto_codes == ()
    assert assessment.capital_required_inr == pytest.approx(
        assessment.position_size * candidate.reference_close
    )
    assert assessment.planned_loss_inr <= approved_limits.max_planned_loss_per_trade_inr
    assert assessment.total_open_risk_after_inr <= approved_limits.max_aggregate_open_risk_inr


def test_size_is_capped_by_single_stock_allocation(approved_limits, candidate):
    assessment = assess(candidate, approved_limits, PortfolioState(), INSTRUMENT)
    cap = int(approved_limits.max_single_stock_allocation_inr // candidate.reference_close)
    assert assessment.position_size == cap


def test_per_trade_risk_caps_size_when_stock_limit_is_generous(candidate):
    limits = approved_copy(
        load_risk_limits(APPROVED_FIXTURE),
        max_single_stock_allocation_inr=10_000_000.0,
        max_sector_allocation_inr=10_000_000.0,
        max_correlated_exposure_inr=10_000_000.0,
        max_aggregate_open_risk_inr=10_000_000.0,
        capital_total_inr=10_000_000.0,
        max_deployment_inr=10_000_000.0,
    )
    portfolio = PortfolioState(capital_inr=10_000_000.0)
    assessment = assess(candidate, limits, portfolio, INSTRUMENT)
    risk_per_share = (candidate.reference_close - candidate.stop) + candidate.costs.per_share
    expected = int(limits.max_planned_loss_per_trade_inr // risk_per_share)
    assert assessment.position_size == expected
    assert assessment.planned_loss_inr <= limits.max_planned_loss_per_trade_inr


def test_lot_size_rounds_down(candidate):
    limits = load_risk_limits(APPROVED_FIXTURE)
    assessment = assess(
        candidate,
        limits,
        PortfolioState(),
        INSTRUMENT,
        RiskConfig(lot_size=100),
    )
    assert assessment.position_size is not None
    assert assessment.position_size % 100 == 0


# --- subject: hard limits veto ------------------------------------------------


def test_drawdown_amount_breach_fails(approved_limits, candidate):
    limits = approved_copy(approved_limits, max_portfolio_drawdown_inr=1000.0)
    assessment = assess(
        candidate, limits, PortfolioState(drawdown_inr=1001.0), INSTRUMENT
    )
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "drawdown_limit_breached" in assessment.veto_codes
    assert assessment.authorized is False


def test_drawdown_percent_breach_fails(approved_limits, candidate):
    limits = approved_copy(approved_limits, max_portfolio_drawdown_pct=1.0)
    assessment = assess(
        candidate, limits, PortfolioState(drawdown_pct=1.5), INSTRUMENT
    )
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "drawdown_pct_limit_breached" in assessment.veto_codes


def test_daily_loss_pause_fails(approved_limits, candidate):
    limits = approved_copy(approved_limits, loss_pause_daily_inr=5000.0)
    assessment = assess(
        candidate,
        limits,
        PortfolioState(daily_realized_loss_inr=5000.0),
        INSTRUMENT,
    )
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "daily_loss_pause" in assessment.veto_codes


def test_weekly_loss_pause_fails(approved_limits, candidate):
    limits = approved_copy(approved_limits, loss_pause_weekly_inr=9000.0)
    assessment = assess(
        candidate,
        limits,
        PortfolioState(weekly_realized_loss_inr=9000.0),
        INSTRUMENT,
    )
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "weekly_loss_pause" in assessment.veto_codes


def test_liquidity_minimum_fails(approved_limits, candidate):
    assessment = assess(
        candidate,
        approved_limits,
        PortfolioState(),
        replace(INSTRUMENT, avg_daily_turnover_inr=1_000.0),
    )
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "liquidity_minimum" in assessment.veto_codes
    assert assessment.position_size is None


def test_participation_limit_can_veto(approved_limits, candidate):
    tight = replace(INSTRUMENT, avg_daily_turnover_inr=1_000_000.0)
    limits = approved_copy(
        approved_limits,
        max_participation_pct=0.01,  # 0.01% of 1,000,000 = 100 rupees
        min_daily_turnover_inr=1_000.0,
    )
    assessment = assess(candidate, limits, PortfolioState(), tight)
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "participation_limit" in assessment.veto_codes


def test_holding_period_beyond_five_sessions_fails(approved_limits, candidate):
    long_holding = replace(candidate.holding, max_sessions=6)
    assessment = assess(
        replace(candidate, holding=long_holding),
        approved_limits,
        PortfolioState(),
        INSTRUMENT,
    )
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "holding_period_exceeded" in assessment.veto_codes


def test_sector_capacity_can_veto(approved_limits, candidate):
    portfolio = PortfolioState(
        sector_exposure={"Capital Goods": approved_limits.max_sector_allocation_inr}
    )
    assessment = assess(candidate, approved_limits, portfolio, INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "sector_limit" in assessment.veto_codes


def test_correlated_capacity_can_veto(approved_limits, candidate):
    portfolio = PortfolioState(
        correlated_exposure={
            "industrials": approved_limits.max_correlated_exposure_inr
        }
    )
    assessment = assess(candidate, approved_limits, portfolio, INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "correlated_limit" in assessment.veto_codes


def test_aggregate_open_risk_can_veto(approved_limits, candidate):
    portfolio = PortfolioState(open_risk_inr=approved_limits.max_aggregate_open_risk_inr)
    assessment = assess(candidate, approved_limits, portfolio, INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "aggregate_risk_limit" in assessment.veto_codes


def test_deployed_capital_can_veto(approved_limits, candidate):
    portfolio = PortfolioState(
        capital_inr=approved_limits.capital_total_inr,
        deployed_inr=approved_limits.max_deployment_inr,
    )
    assessment = assess(candidate, approved_limits, portfolio, INSTRUMENT)
    assert assessment.outcome is RiskCheckResult.FAIL
    assert "insufficient_capital" in assessment.veto_codes


# --- subject: loader refuses malformed or contradictory documents -------------


def write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def base_document() -> dict:
    return json.loads(APPROVED_FIXTURE.read_text(encoding="utf-8"))


def test_loader_rejects_missing_file(tmp_path):
    with pytest.raises(RiskLimitsError, match="not found"):
        load_risk_limits(tmp_path / "absent.json")


def test_loader_rejects_invalid_json(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(RiskLimitsError, match="invalid JSON"):
        load_risk_limits(path)


def test_loader_rejects_unknown_status(tmp_path):
    document = base_document()
    document["status"] = "maybe"
    path = write_json(tmp_path / "bad_status.json", document)
    with pytest.raises(RiskLimitsError, match="status"):
        load_risk_limits(path)


def test_loader_rejects_deployment_above_capital(tmp_path):
    document = base_document()
    document["capital"]["max_deployment_inr"] = document["capital"]["total_inr"] + 1
    path = write_json(tmp_path / "too_much.json", document)
    with pytest.raises(RiskLimitsError, match="cannot exceed"):
        load_risk_limits(path)


def test_loader_rejects_non_numeric_limit(tmp_path):
    document = base_document()
    document["limits"]["max_planned_loss_per_trade_inr"] = "lots"
    path = write_json(tmp_path / "text_limit.json", document)
    with pytest.raises(RiskLimitsError, match="must be a number"):
        load_risk_limits(path)


def test_loader_keeps_null_limits_as_missing(tmp_path):
    document = base_document()
    document["limits"]["max_planned_loss_per_trade_inr"] = None
    path = write_json(tmp_path / "null_limit.json", document)
    limits = load_risk_limits(path)
    assert limits.max_planned_loss_per_trade_inr is None
    assert "max_planned_loss_per_trade_inr" in limits.missing_required()
    assert not limits.is_approved


# --- subject: determinism -----------------------------------------------------


def test_assessment_is_deterministic(approved_limits, candidate):
    first = assess(candidate, approved_limits, PortfolioState(), INSTRUMENT)
    second = assess(candidate, approved_limits, PortfolioState(), INSTRUMENT)
    assert first == second
