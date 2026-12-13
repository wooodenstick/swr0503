"""Stage 4: discovery produces deterministic setup signals (a watchlist)."""

from __future__ import annotations

from datetime import date, timedelta

from swr0503.analysis.discovery import DiscoveryConfig, discover
from swr0503.domain import Bar, Dataset, Exchange, SetupType, SourceMeta


def make_bars(
    symbol: str,
    closes: list[float],
    *,
    volumes: list[int] | None = None,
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


def make_dataset(bars: list[Bar]) -> Dataset:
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


def uptrend_then_pullback() -> list[Bar]:
    rise = [100.0 + index for index in range(60)]  # 100..159
    pullback = [158.0, 157.0, 156.0, 155.0, 154.0, 153.0, 152.0, 151.0, 150.0, 149.0, 148.0, 147.0]
    return make_bars("AAA", rise + pullback)


def flat_then_breakout() -> list[Bar]:
    closes = [100.0] * 30 + [110.0]
    volumes = [1000] * 30 + [5000]
    return make_bars("BBB", closes, volumes=volumes)


def test_detects_trend_pullback():
    result = discover(make_dataset(uptrend_then_pullback()))
    setups = [setup for setup in result.setups if setup.setup is SetupType.TREND_PULLBACK]
    assert len(setups) == 1
    setup = setups[0]
    assert setup.symbol == "AAA"
    names = {measurement.name: measurement for measurement in setup.measurements}
    assert names["close"].kind == "fact"
    assert names["rsi_14"].kind == "calculation"
    assert 40.0 <= names["rsi_14"].value <= 60.0
    assert "pullback" in setup.rationale.lower()


def test_detects_breakout_with_volume_confirmation():
    result = discover(make_dataset(flat_then_breakout()))
    setups = [setup for setup in result.setups if setup.setup is SetupType.BREAKOUT]
    assert len(setups) == 1
    setup = setups[0]
    assert setup.symbol == "BBB"
    names = {measurement.name: measurement.value for measurement in setup.measurements}
    assert names["prior_20_session_high"] is not None
    assert setup.reference_close == 110.0


def test_breakout_requires_volume_confirmation():
    closes = [100.0] * 30 + [110.0]
    bars = make_bars("BBB", closes)  # flat volume, no expansion
    result = discover(make_dataset(bars))
    assert not [setup for setup in result.setups if setup.setup is SetupType.BREAKOUT]


def test_detects_relative_strength_against_benchmark():
    stock_closes = [100.0 + 0.5 * index for index in range(30)]
    benchmark_closes = [100.0 + 0.1 * index for index in range(30)]
    stock = make_dataset(make_bars("CCC", stock_closes))
    benchmark = make_dataset(make_bars("BENCH", benchmark_closes))
    result = discover(stock, benchmark=benchmark)
    setups = [
        setup for setup in result.setups if setup.setup is SetupType.RELATIVE_STRENGTH
    ]
    assert len(setups) == 1
    names = {measurement.name: measurement.value for measurement in setups[0].measurements}
    assert names["relative_strength_20_pct_points"] > 3.0


def test_relative_strength_requires_benchmark():
    stock = make_dataset(make_bars("CCC", [100.0 + 0.5 * index for index in range(30)]))
    result = discover(stock, benchmark=None)
    assert not [
        setup for setup in result.setups if setup.setup is SetupType.RELATIVE_STRENGTH
    ]


def test_insufficient_history_is_skipped():
    result = discover(make_dataset(make_bars("DDD", [100.0] * 10)))
    assert result.setups == ()
    assert result.no_signal == ()
    assert len(result.skipped) == 1
    assert result.skipped[0].reason_code == "insufficient_history"
    assert result.evaluated_symbols == 0


def test_flat_series_produces_no_signal():
    result = discover(make_dataset(make_bars("EEE", [100.0] * 30)))
    assert result.setups == ()
    assert result.no_signal == ("EEE",)


def test_results_are_deterministic_regardless_of_input_order():
    bars = flat_then_breakout() + make_bars("AAA", [100.0] * 30 + [110.0], volumes=[1000] * 30 + [5000])
    forward = discover(make_dataset(bars))
    backward = discover(make_dataset(list(reversed(bars))))
    assert [(item.symbol, item.setup) for item in forward.setups] == [
        (item.symbol, item.setup) for item in backward.setups
    ]
    assert [item.symbol for item in forward.setups] == ["AAA", "BBB"]


def test_coverage_reflects_skips():
    bars = make_bars("AAA", [100.0 + index for index in range(30)])
    bars += make_bars("SHORT", [100.0] * 5)
    result = discover(make_dataset(bars), config=DiscoveryConfig(min_history=25))
    assert result.declared_symbols == 2
    assert result.evaluated_symbols == 1
    assert result.coverage_pct == 50.0
