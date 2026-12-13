"""Indicators and measurements.

Pure functions only: no I/O, no hidden state, no randomness. Each function
documents its method and returns None when there is insufficient history rather
than guessing. Tests use known series to pin behaviour.

These are descriptive measurements, not votes. Callers must not treat several
correlated indicators as independent confirmation.
"""

from __future__ import annotations

from math import isfinite
from typing import Sequence

from swr0503.domain import Bar


def _clean(values: Sequence[float]) -> list[float]:
    return [float(value) for value in values]


def sma(values: Sequence[float], period: int) -> float | None:
    """Simple moving average of the last `period` values."""
    if period <= 0:
        raise ValueError("period must be positive")
    seq = _clean(values)
    if len(seq) < period:
        return None
    window = seq[-period:]
    if not all(isfinite(value) for value in window):
        return None
    return sum(window) / period


def pct_return(values: Sequence[float], lookback: int) -> float | None:
    """Percentage change from `lookback` sessions ago to the latest value."""
    if lookback <= 0:
        raise ValueError("lookback must be positive")
    seq = _clean(values)
    if len(seq) < lookback + 1:
        return None
    start = seq[-lookback - 1]
    end = seq[-1]
    if start <= 0 or not isfinite(start) or not isfinite(end):
        return None
    return (end / start - 1.0) * 100.0


def relative_strength_pct(
    stock_closes: Sequence[float],
    benchmark_closes: Sequence[float],
    lookback: int,
) -> float | None:
    """Stock return minus benchmark return over `lookback`, in percentage points.

    Positive means the stock outperformed the benchmark. Series must be aligned
    so that the last element of each is the same session; the caller is
    responsible for alignment.
    """
    stock = pct_return(stock_closes, lookback)
    benchmark = pct_return(benchmark_closes, lookback)
    if stock is None or benchmark is None:
        return None
    return stock - benchmark


def rsi(values: Sequence[float], period: int = 14) -> float | None:
    """Wilder's Relative Strength Index over closing prices.

    Returns a value in [0, 100], or None if there is insufficient history.
    Flat price series (no gains, no losses) return a neutral 50.
    """
    if period <= 0:
        raise ValueError("period must be positive")
    seq = _clean(values)
    if len(seq) < period + 1:
        return None
    if not all(isfinite(value) for value in seq):
        return None

    deltas = [seq[index] - seq[index - 1] for index in range(1, len(seq))]
    gains = [max(delta, 0.0) for delta in deltas]
    losses = [max(-delta, 0.0) for delta in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for index in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[index]) / period
        avg_loss = (avg_loss * (period - 1) + losses[index]) / period

    if avg_loss == 0:
        if avg_gain == 0:
            return 50.0
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def true_range(previous_close: float, bar: Bar) -> float:
    """True range for `bar`, given the previous session's close."""
    return max(
        bar.high - bar.low,
        abs(bar.high - previous_close),
        abs(bar.low - previous_close),
    )


def atr(bars: Sequence[Bar], period: int = 14) -> float | None:
    """Wilder's Average True Range over bars.

    Requires at least `period + 1` bars (the first bar provides the prior close).
    """
    if period <= 0:
        raise ValueError("period must be positive")
    if len(bars) < period + 1:
        return None

    ranges = [
        true_range(bars[index - 1].close, bars[index])
        for index in range(1, len(bars))
    ]
    if not all(isfinite(value) for value in ranges):
        return None

    value = sum(ranges[:period]) / period
    for current in ranges[period:]:
        value = (value * (period - 1) + current) / period
    return value
