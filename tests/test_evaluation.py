"""Stage 5: evaluation produces bounded, cost-aware candidates with evidence."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Sequence

import pytest

from swr0503.analysis.discovery import discover
from swr0503.analysis.evaluate import (
    DEFAULT_CONFIG,
    CostModel,
    EvaluationConfig,
    evaluate,
)
from swr0503.domain import Bar, Dataset, Exchange, SetupType, SourceMeta
from swr0503.util.calendar import add_trading_sessions

FIXED = datetime(2025, 1, 20, 12, 0, tzinfo=timezone.utc)


def make_bars(
    symbol: str,
    closes: Sequence[float],
    *,
    volumes: Sequence[int] | None = None,
    start: date = date(2025, 1, 1),
) -> list[Bar]:
    from datetime import timedelta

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


def pullback_series() -> list[Bar]:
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
    return make_bars("AAA", rise + pullback)


def breakout_series() -> list[Bar]:
    rise = [90.0 + 0.5 * index for index in range(30)]
    volumes = [1000] * 30 + [5000]
    return make_bars("BBB", rise + [107.0], volumes=volumes)


def relative_strength_series() -> tuple[list[Bar], list[Bar]]:
    stock = make_bars("CCC", [100.0 + 0.5 * index for index in range(30)])
    benchmark = make_bars("BENCH", [100.0 + 0.1 * index for index in range(30)])
    return stock, benchmark


def evaluate_bars(
    bars: Sequence[Bar],
    *,
    benchmark_bars: Sequence[Bar] | None = None,
    config: EvaluationConfig = DEFAULT_CONFIG,
):
    dataset = make_dataset(bars)
    benchmark = make_dataset(benchmark_bars) if benchmark_bars is not None else None
    discovery = discover(dataset, benchmark=benchmark)
    result = evaluate(dataset, discovery, retrieved_at=FIXED, config=config)
    return result, discovery


def test_pullback_candidate_is_bounded_and_cost_aware():
    result, _ = evaluate_bars(pullback_series())
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.setup is SetupType.TREND_PULLBACK
    assert candidate.stop < candidate.reference_close
    assert candidate.entry_low < candidate.entry_high
    assert candidate.targets == tuple(
        sorted(candidate.targets, key=lambda target: target.price)
    )
    assert candidate.net_reward_risk >= DEFAULT_CONFIG.min_net_reward_risk
    assert candidate.holding.max_sessions == 5
    assert candidate.holding.exit_deadline == add_trading_sessions(
        candidate.session, 5, DEFAULT_CONFIG.holidays
    )
    assert candidate.costs.total_pct > 0
    assert candidate.costs.per_share > 0


def test_breakout_candidate_uses_structural_level():
    result, discovery = evaluate_bars(breakout_series())
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.setup is SetupType.BREAKOUT
    prior_high = next(
        measurement.value
        for measurement in discovery.setups[0].measurements
        if measurement.name.endswith("_session_high")
    )
    assert prior_high is not None
    assert candidate.stop < prior_high
    assert candidate.entry_low == pytest.approx(prior_high)


def test_relative_strength_candidate_requires_aligned_benchmark():
    stock, benchmark = relative_strength_series()
    result, _ = evaluate_bars(stock, benchmark_bars=benchmark)
    assert len(result.candidates) == 1
    assert result.candidates[0].setup is SetupType.RELATIVE_STRENGTH


def test_insufficient_net_reward_risk_is_rejected():
    config = EvaluationConfig(min_net_reward_risk=99.0)
    result, _ = evaluate_bars(pullback_series(), config=config)
    assert result.candidates == ()
    assert len(result.rejected) == 1
    assert "insufficient_net_reward_risk" in result.rejected[0].reason_codes


def test_stop_too_wide_is_rejected_without_widening_limits():
    config = EvaluationConfig(max_stop_atr=0.1)
    result, _ = evaluate_bars(pullback_series(), config=config)
    assert result.candidates == ()
    assert "stop_too_wide" in result.rejected[0].reason_codes


def test_every_evidence_reference_resolves():
    result, _ = evaluate_bars(pullback_series())
    candidate = result.candidates[0]
    known = {item.evidence_id for item in result.evidence}
    assert candidate.evidence_refs
    assert set(candidate.evidence_refs) <= known
    assert candidate.evidence_refs == tuple(sorted(candidate.evidence_refs))
    assert all(item.retrieved_at == FIXED for item in result.evidence)


def test_fixture_limitation_is_disclosed():
    result, _ = evaluate_bars(pullback_series())
    limitations = " ".join(result.candidates[0].limitations).lower()
    assert "fixture" in limitations
    assert "holiday" in limitations


def test_evaluation_is_deterministic():
    first, _ = evaluate_bars(pullback_series())
    second, _ = evaluate_bars(pullback_series())
    assert [item.candidate_id for item in first.candidates] == [
        item.candidate_id for item in second.candidates
    ]
    assert [item.evidence_id for item in first.evidence] == [
        item.evidence_id for item in second.evidence
    ]


def test_candidate_id_is_prefixed():
    result, _ = evaluate_bars(pullback_series())
    assert result.candidates[0].candidate_id.startswith("CAND-")


def test_no_setups_produces_empty_evaluation():
    result, discovery = evaluate_bars(make_bars("FLAT", [100.0] * 30))
    assert discovery.setups == ()
    assert result.candidates == ()
    assert result.rejected == ()
    assert result.considered == 0


def test_cost_model_round_trip_math():
    model = CostModel()
    expected = 2 * (0.03 + 0.00325 + 0.0001) + 2 * (0.03 + 0.00325 + 0.0001) * 0.18 + 0.1 + 0.003 + 2 * 0.05
    assert model.round_trip_pct() == pytest.approx(expected)
    assert 0.0 < model.round_trip_pct() < 1.0
