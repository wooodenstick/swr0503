"""Stage 4: indicators are pure, documented and pinned by known series."""

from __future__ import annotations

from datetime import date

import pytest

from swr0503.analysis.indicators import (
    atr,
    pct_return,
    relative_strength_pct,
    rsi,
    sma,
    true_range,
)
from swr0503.domain import Bar, Exchange


def make_bar(close: float, *, high: float, low: float, session: date | None = None) -> Bar:
    return Bar(
        symbol="TEST",
        exchange=Exchange.NSE,
        session=session or date(2025, 1, 6),
        open=close,
        high=high,
        low=low,
        close=close,
        volume=1000,
    )


def test_sma_basic():
    assert sma([1, 2, 3, 4, 5], 3) == 4.0


def test_sma_insufficient_history_returns_none():
    assert sma([1, 2], 3) is None


def test_sma_rejects_non_positive_period():
    with pytest.raises(ValueError):
        sma([1, 2, 3], 0)


def test_rsi_flat_series_is_neutral():
    assert rsi([100.0] * 20, 14) == 50.0


def test_rsi_monotonic_rise_is_100():
    assert rsi([float(value) for value in range(1, 21)], 14) == 100.0


def test_rsi_monotonic_fall_is_0():
    assert rsi([float(value) for value in range(20, 0, -1)], 14) == 0.0


def test_rsi_insufficient_history_returns_none():
    assert rsi([1.0, 2.0, 3.0], 14) is None


def test_rsi_stays_in_bounds():
    series = [100, 101, 99, 102, 98, 103, 97, 104, 96, 105, 95, 106, 94, 107, 93, 108]
    value = rsi([float(item) for item in series], 14)
    assert value is not None
    assert 0.0 <= value <= 100.0


def test_pct_return_basic():
    assert pct_return([100.0, 110.0], 1) == pytest.approx(10.0)


def test_pct_return_insufficient_history():
    assert pct_return([100.0], 1) is None


def test_pct_return_rejects_zero_start():
    assert pct_return([0.0, 10.0], 1) is None


def test_relative_strength_is_difference_of_returns():
    stock = [100.0, 110.0]
    benchmark = [100.0, 105.0]
    assert relative_strength_pct(stock, benchmark, 1) == pytest.approx(5.0)


def test_true_range_includes_gap():
    previous_close = 100.0
    bar = make_bar(106.0, high=110.0, low=105.0)
    assert true_range(previous_close, bar) == 10.0


def test_atr_constant_range():
    bars = [make_bar(100.0, high=101.0, low=99.0) for _ in range(20)]
    assert atr(bars, 14) == pytest.approx(2.0)


def test_atr_insufficient_history_returns_none():
    assert atr([make_bar(100.0, high=101.0, low=99.0) for _ in range(5)], 14) is None
