"""Stage 7: decision assembly is explicit, deterministic, and safety-first."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import pytest

from swr0503.analysis.discovery import discover
from swr0503.analysis.evaluate import evaluate
from swr0503.data.validation import validate_dataset
from swr0503.decision.assemble import (
    DecisionConfig,
    assemble,
    assess_market,
    build_data_quality,
)
from swr0503.domain import (
    Bar,
    CandidateStatus,
    Confidence,
    DataValidation,
    Dataset,
    Decision,
    Exchange,
    Freshness,
    Regime,
    RejectionStage,
    RiskCheckResult,
    SourceMeta,
)
from swr0503.risk.engine import InstrumentContext
from swr0503.risk.limits import load_risk_limits

FIXED = datetime(2025, 1, 20, 12, 0, tzinfo=timezone.utc)
REPO = Path(__file__).resolve().parents[1]
APPROVED_FIXTURE = REPO / "tests" / "fixtures" / "risk_limits_approved_test.json"
REAL_CONFIG = REPO / "config" / "risk_limits.json"

GOOD_INSTRUMENT = InstrumentContext(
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


def pullback_bars(symbol: str = "AAA") -> list[Bar]:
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
    return make_bars(symbol, rise + pullback)


def healthy_dataset() -> Dataset:
    """One pullback plus a mostly advancing market (supportive breadth)."""
    bars = pullback_bars()
    for index in range(5):
        bars += make_bars(f"UP{index}", [100.0 + item for item in range(72)])
    return make_dataset(bars)


def no_setup_dataset() -> Dataset:
    bars: list[Bar] = []
    for index in range(3):
        bars += make_bars(f"UP{index}", [100.0 + item for item in range(60)])
    for index in range(2):
        bars += make_bars(f"DOWN{index}", [300.0 - item for item in range(60)])
    return make_dataset(bars)


def market_dataset(advances: int, declines: int) -> Dataset:
    bars: list[Bar] = []
    for index in range(advances):
        bars += make_bars(f"UP{index}", [100.0, 101.0])
    for index in range(declines):
        bars += make_bars(f"DOWN{index}", [100.0, 99.0])
    return make_dataset(bars)


def assemble_default(dataset: Dataset, *, limits, instruments=None, as_of=None):
    target = as_of or dataset.source.last_session or date(2025, 1, 1)
    validation = validate_dataset(dataset, as_of=target)
    discovery = discover(dataset)
    evaluation = evaluate(dataset, discovery, retrieved_at=FIXED)
    return assemble(
        dataset,
        validation,
        discovery,
        evaluation,
        limits=limits,
        as_of=target,
        instruments=instruments,
    )


# --- market context -----------------------------------------------------------


def test_supportive_breadth_classification():
    assessment = assess_market(market_dataset(5, 0))
    assert assessment.regime is Regime.SUPPORTIVE
    assert (assessment.advances, assessment.declines) == (5, 0)
    assert "5 of 5" in assessment.basis


def test_mixed_breadth_classification():
    assert assess_market(market_dataset(3, 2)).regime is Regime.MIXED


def test_defensive_breadth_classification():
    assert assess_market(market_dataset(1, 4)).regime is Regime.DEFENSIVE


def test_disorderly_breadth_classification():
    assessment = assess_market(market_dataset(0, 7))
    assert assessment.regime is Regime.DISORDERLY
    assert assessment.declines == 7


def test_insufficient_context_without_comparable_sessions():
    dataset = make_dataset(make_bars("ONE", [100.0]))
    assessment = assess_market(dataset)
    assert assessment.regime is Regime.INSUFFICIENT_DATA
    assert (assessment.advances, assessment.declines) == (0, 0)


def test_benchmark_reading_is_reported():
    benchmark = make_dataset(make_bars("NIFTY", [100.0 + item for item in range(30)]))
    assessment = assess_market(market_dataset(3, 2), benchmark=benchmark)
    reading = assessment.benchmarks[0]
    assert reading.symbol == "NIFTY"
    assert reading.lookback_sessions == 20
    assert reading.return_pct == pytest.approx((129 / 109 - 1) * 100)


def test_benchmark_with_one_session_is_reported_unavailable():
    benchmark = make_dataset(make_bars("NIFTY", [100.0]))
    assessment = assess_market(market_dataset(3, 2), benchmark=benchmark)
    reading = assessment.benchmarks[0]
    assert reading.return_pct is None
    assert reading.lookback_sessions is None


# --- the core decision policy -------------------------------------------------


def test_unapproved_limits_produce_wait_without_a_size():
    bundle = assemble_default(healthy_dataset(), limits=load_risk_limits(REAL_CONFIG))
    assert bundle.decision.overall is Decision.WAIT
    assert bundle.decision.capital_authorized is False
    assert bundle.decision.confidence is Confidence.LOW
    assert "risk_limits_unapproved" in bundle.decision.reason_codes
    assert "synthetic_fixture" in bundle.decision.reason_codes
    assert len(bundle.opportunities) == 1
    assert bundle.opportunities[0].status is CandidateStatus.DEFERRED
    assert len(bundle.trade_plans) == 1
    plan = bundle.trade_plans[0]
    assert plan.authorized is False
    assert plan.position_size is None
    assert plan.sizing_status == "withheld"
    assert plan.withheld_reason is not None
    assert "unapproved" in plan.withheld_reason.lower()
    assert bundle.risk.sizing_status == "withheld"
    assert bundle.risk.vetoes == (("risk_limits_unapproved", plan.candidate_id),)
    assert bundle.data_quality.overall is DataValidation.PASS


def test_approved_limits_can_produce_buy_candidate_but_never_capital_authorization():
    bundle = assemble_default(
        healthy_dataset(),
        limits=load_risk_limits(APPROVED_FIXTURE),
        instruments={"AAA": GOOD_INSTRUMENT},
    )
    assert bundle.decision.overall is Decision.BUY_CANDIDATE
    assert bundle.decision.capital_authorized is False
    assert bundle.decision.confidence is Confidence.LOW  # fixture + no benchmark
    assert bundle.opportunities[0].status is CandidateStatus.QUALIFIED
    plan = bundle.trade_plans[0]
    assert plan.authorized is True
    assert plan.position_size is not None and plan.position_size > 0
    assert plan.withheld_reason is None
    assert plan.sizing_status == "computed"
    assert bundle.risk.sizing_status == "computed"
    assert bundle.risk.vetoes == ()
    assert "risk_approved" in bundle.decision.reason_codes


def test_data_failure_forces_no_trade_and_no_plans():
    dataset = pullback_bars()
    ds = make_dataset(dataset)
    stale_as_of = date(2025, 4, 1)
    validation = validate_dataset(ds, as_of=stale_as_of)
    assert validation.status is DataValidation.FAIL
    discovery = discover(ds)
    evaluation = evaluate(ds, discovery, retrieved_at=FIXED)
    bundle = assemble(
        ds,
        validation,
        discovery,
        evaluation,
        limits=load_risk_limits(REAL_CONFIG),
        as_of=stale_as_of,
    )
    assert bundle.decision.overall is Decision.NO_TRADE
    assert bundle.decision.confidence is Confidence.UNAVAILABLE
    assert "data_validation_failed" in bundle.decision.reason_codes
    assert "stale_data" in bundle.decision.reason_codes
    assert bundle.opportunities == ()
    assert bundle.trade_plans == ()
    assert "not run" in bundle.risk.note


def test_disorderly_market_blocks_action_but_marks_watch():
    bars = pullback_bars()
    for index in range(7):
        bars += make_bars(f"DOWN{index}", [300.0 - item for item in range(72)])
    dataset = make_dataset(bars)
    bundle = assemble_default(dataset, limits=load_risk_limits(REAL_CONFIG))
    assert bundle.market.regime is Regime.DISORDERLY
    assert bundle.decision.overall is Decision.NO_TRADE
    assert "market_regime_disorderly" in bundle.decision.reason_codes
    assert bundle.opportunities[0].status is CandidateStatus.WATCH
    assert bundle.trade_plans == ()


def test_insufficient_market_context_blocks_action():
    dataset = make_dataset(make_bars("ONE", [100.0]))
    bundle = assemble_default(dataset, limits=load_risk_limits(REAL_CONFIG))
    assert bundle.decision.overall is Decision.NO_TRADE
    assert "market_context_unavailable" in bundle.decision.reason_codes


def test_no_candidates_is_no_trade():
    bundle = assemble_default(no_setup_dataset(), limits=load_risk_limits(REAL_CONFIG))
    assert bundle.decision.overall is Decision.NO_TRADE
    assert "no_qualified_opportunity" in bundle.decision.reason_codes
    assert bundle.opportunities == ()
    assert bundle.trade_plans == ()


def test_all_risk_vetoes_is_no_trade():
    illiquid = InstrumentContext(
        symbol="AAA",
        sector="Capital Goods",
        correlation_group="industrials",
        avg_daily_turnover_inr=1_000.0,
    )
    bundle = assemble_default(
        healthy_dataset(),
        limits=load_risk_limits(APPROVED_FIXTURE),
        instruments={"AAA": illiquid},
    )
    assert bundle.decision.overall is Decision.NO_TRADE
    assert "risk_vetoed_all" in bundle.decision.reason_codes
    assert "liquidity_minimum" in bundle.decision.reason_codes
    assert bundle.opportunities == ()
    assert len(bundle.trade_plans) == 1
    assert bundle.trade_plans[0].authorized is False
    assert bundle.trade_plans[0].position_size is None
    assert bundle.trade_plans[0].withheld_reason is not None
    assert "Risk veto" in bundle.trade_plans[0].withheld_reason
    risk_rejections = [
        item for item in bundle.rejected if item.stage is RejectionStage.RISK
    ]
    assert len(risk_rejections) == 1
    assert "liquidity_minimum" in risk_rejections[0].reason_codes


def test_evaluation_rejections_are_carried_into_the_bundle():
    # A gap-up breakout makes the structural stop far too wide to qualify.
    closes = [100.0] * 30 + [200.0]
    volumes = [1000] * 30 + [5000]
    dataset = make_dataset(make_bars("GAP", closes, volumes=volumes))
    bundle = assemble_default(dataset, limits=load_risk_limits(REAL_CONFIG))
    assert bundle.decision.overall is Decision.NO_TRADE
    assert bundle.opportunities == ()
    assert bundle.trade_plans == ()
    evaluate_rejections = [
        item for item in bundle.rejected if item.stage is RejectionStage.EVALUATE
    ]
    assert len(evaluate_rejections) == 1
    assert "stop_too_wide" in evaluate_rejections[0].reason_codes


# --- data quality and disclosure ---------------------------------------------


def test_data_quality_reports_warnings_and_freshness():
    bars = make_bars("AAA", [100.0 + item for item in range(30)])
    bars += make_bars("BBB", [100.0 + item for item in range(30)])
    # Remove a middle session from BBB to create a missing-session warning.
    bars = [bar for bar in bars if not (bar.symbol == "BBB" and bar.session == date(2025, 1, 10))]
    dataset = make_dataset(bars)
    validation = validate_dataset(dataset, as_of=date(2025, 1, 30))
    quality = build_data_quality(dataset, validation, as_of=date(2025, 1, 30))
    assert quality.overall is DataValidation.WARN
    assert quality.sources[0].validation is DataValidation.WARN
    assert quality.sources[0].freshness is Freshness.CURRENT
    assert any("missing_session" in warning for warning in quality.sources[0].warnings)


def test_stale_data_is_marked_stale_in_data_quality():
    dataset = make_dataset(pullback_bars())
    validation = validate_dataset(dataset, as_of=date(2025, 4, 1))
    quality = build_data_quality(dataset, validation, as_of=date(2025, 4, 1))
    assert quality.sources[0].freshness is Freshness.STALE
    assert quality.overall is DataValidation.FAIL


def test_benchmark_source_is_included_in_data_quality():
    dataset = make_dataset(pullback_bars())
    benchmark = make_dataset(make_bars("NIFTY", [100.0 + item for item in range(30)]))
    target = dataset.source.last_session
    validation = validate_dataset(dataset, as_of=target)
    benchmark_validation = validate_dataset(benchmark, as_of=target)
    quality = build_data_quality(
        dataset,
        validation,
        benchmark=benchmark,
        benchmark_report=benchmark_validation,
        as_of=target,
    )
    assert len(quality.sources) == 2
    assert {source.source_id for source in quality.sources} == {"TEST"}


def test_fixture_summary_is_labelled_synthetic():
    bundle = assemble_default(healthy_dataset(), limits=load_risk_limits(REAL_CONFIG))
    assert bundle.decision.summary.startswith("SYNTHETIC FIXTURE DATA")
    uncertainties = " ".join(bundle.uncertainties).lower()
    assert "synthetic fixture" in uncertainties


def test_unapproved_limits_are_disclosed_as_an_uncertainty():
    bundle = assemble_default(healthy_dataset(), limits=load_risk_limits(REAL_CONFIG))
    uncertainties = " ".join(bundle.uncertainties).lower()
    assert "unapproved" in uncertainties
    assert any("unapproved" in action.lower() for action in bundle.next_actions)


def test_decision_assembly_is_deterministic():
    limits = load_risk_limits(APPROVED_FIXTURE)
    first = assemble_default(healthy_dataset(), limits=limits, instruments={"AAA": GOOD_INSTRUMENT})
    second = assemble_default(healthy_dataset(), limits=limits, instruments={"AAA": GOOD_INSTRUMENT})
    assert first == second


def test_capital_authorized_is_false_for_every_decision_shape():
    wait = assemble_default(healthy_dataset(), limits=load_risk_limits(REAL_CONFIG))
    buy = assemble_default(
        healthy_dataset(),
        limits=load_risk_limits(APPROVED_FIXTURE),
        instruments={"AAA": GOOD_INSTRUMENT},
    )
    no_trade = assemble_default(no_setup_dataset(), limits=load_risk_limits(REAL_CONFIG))
    for bundle in (wait, buy, no_trade):
        assert bundle.decision.capital_authorized is False


def test_deployed_portfolio_is_reflected_in_risk_summary():
    limits = load_risk_limits(APPROVED_FIXTURE)
    bundle = assemble_default(
        healthy_dataset(),
        limits=limits,
        instruments={"AAA": GOOD_INSTRUMENT},
    )
    assert bundle.risk.capital_inr == limits.capital_total_inr
    assert bundle.risk.deployed_inr == 0.0
    assert bundle.risk.limits_status == "approved"


def test_blocking_regimes_are_configurable():
    config = DecisionConfig(blocking_regimes=frozenset())
    dataset = make_dataset(make_bars("ONE", [100.0]))
    validation = validate_dataset(dataset, as_of=date(2025, 1, 1))
    bundle = assemble(
        dataset,
        validation,
        discover(dataset),
        evaluate(dataset, discover(dataset), retrieved_at=FIXED),
        limits=load_risk_limits(REAL_CONFIG),
        as_of=date(2025, 1, 1),
        config=config,
    )
    assert bundle.decision.overall is Decision.NO_TRADE
    assert "market_context_unavailable" not in bundle.decision.reason_codes
    assert "no_qualified_opportunity" in bundle.decision.reason_codes
