"""Baseline opportunity discovery.

Turns validated OHLCV bars into a watchlist of *setup signals*. This is not a
recommendation stage: no entry, stop, target, position size or decision label is
produced here.

Three transparent baselines are implemented, each with explicit, declarative
thresholds (see DiscoveryConfig). There is deliberately no composite score:

- trend_pullback: established uptrend, price pulled back near the fast SMA,
  RSI inside a neutral pullback band.
- breakout: close above the prior N-session high with above-average volume.
- relative_strength: stock outperforms the benchmark over a fixed lookback and
  trades above its fast SMA (requires a benchmark dataset).

Detectors are evaluated independently. A symbol may produce more than one
signal; evaluation (a later stage) decides what, if anything, qualifies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from swr0503.analysis.indicators import (
    atr,
    pct_return,
    relative_strength_pct,
    rsi,
    sma,
)
from swr0503.domain import Bar, Dataset, Exchange, SetupType

MeasurementKind = Literal["fact", "calculation"]


@dataclass(frozen=True)
class Measurement:
    name: str
    value: float | None
    kind: MeasurementKind
    method: str


@dataclass(frozen=True)
class DiscoveredSetup:
    symbol: str
    exchange: Exchange
    setup: SetupType
    session: date
    reference_close: float
    measurements: tuple[Measurement, ...]
    rationale: str


@dataclass(frozen=True)
class Skip:
    symbol: str
    reason_code: str
    detail: str


@dataclass(frozen=True)
class DiscoveryResult:
    setups: tuple[DiscoveredSetup, ...]
    skipped: tuple[Skip, ...]
    no_signal: tuple[str, ...]
    declared_symbols: int
    evaluated_symbols: int

    @property
    def coverage_pct(self) -> float:
        if self.declared_symbols == 0:
            return 0.0
        return 100.0 * self.evaluated_symbols / self.declared_symbols


@dataclass(frozen=True)
class DiscoveryConfig:
    # Global
    min_history: int = 25
    sma_fast: int = 20
    sma_slow: int = 50
    rsi_period: int = 14
    atr_period: int = 14
    # Trend pullback
    pullback_band_pct: float = 2.0
    pullback_rsi_low: float = 40.0
    pullback_rsi_high: float = 60.0
    # Breakout
    breakout_lookback: int = 20
    volume_baseline: int = 20
    breakout_volume_factor: float = 1.5
    # Relative strength
    rs_lookback: int = 20
    rs_threshold_pct: float = 3.0


DEFAULT_CONFIG = DiscoveryConfig()


def _closes(rows: list[Bar]) -> list[float]:
    return [bar.close for bar in rows]


def _common_measurements(rows: list[Bar], config: DiscoveryConfig) -> list[Measurement]:
    closes = _closes(rows)
    return [
        Measurement(
            name="close",
            value=closes[-1],
            kind="fact",
            method="latest session close",
        ),
        Measurement(
            name="volume",
            value=float(rows[-1].volume),
            kind="fact",
            method="latest session traded quantity",
        ),
        Measurement(
            name=f"sma_{config.sma_fast}",
            value=sma(closes, config.sma_fast),
            kind="calculation",
            method=f"simple moving average of last {config.sma_fast} closes",
        ),
        Measurement(
            name=f"rsi_{config.rsi_period}",
            value=rsi(closes, config.rsi_period),
            kind="calculation",
            method=f"Wilder RSI over {config.rsi_period} sessions",
        ),
        Measurement(
            name=f"atr_{config.atr_period}",
            value=atr(rows, config.atr_period),
            kind="calculation",
            method=f"Wilder ATR over {config.atr_period} sessions",
        ),
        Measurement(
            name=f"return_{config.rs_lookback}_sessions_pct",
            value=pct_return(closes, config.rs_lookback),
            kind="calculation",
            method=f"percentage change over last {config.rs_lookback} sessions",
        ),
    ]


def _detect_trend_pullback(
    rows: list[Bar], config: DiscoveryConfig
) -> DiscoveredSetup | None:
    closes = _closes(rows)
    if len(closes) < config.sma_slow + 1:
        return None

    fast = sma(closes, config.sma_fast)
    slow = sma(closes, config.sma_slow)
    strength = rsi(closes, config.rsi_period)
    if fast is None or slow is None or strength is None:
        return None

    close = closes[-1]
    in_uptrend = fast > slow and close > slow
    near_fast = close <= fast * (1.0 + config.pullback_band_pct / 100.0)
    neutral_rsi = config.pullback_rsi_low <= strength <= config.pullback_rsi_high
    if not (in_uptrend and near_fast and neutral_rsi):
        return None

    rationale = (
        f"Uptrend: SMA{config.sma_fast} ({fast:.2f}) > SMA{config.sma_slow} ({slow:.2f}) "
        f"and close {close:.2f} > SMA{config.sma_slow}. Price is within "
        f"{config.pullback_band_pct:.1f}% of SMA{config.sma_fast}, and RSI"
        f"({config.rsi_period}) {strength:.1f} sits in the pullback band "
        f"{config.pullback_rsi_low:.0f}-{config.pullback_rsi_high:.0f}."
    )

    measurements = _common_measurements(rows, config)
    measurements.append(
        Measurement(
            name=f"sma_{config.sma_slow}",
            value=slow,
            kind="calculation",
            method=f"simple moving average of last {config.sma_slow} closes",
        )
    )

    latest = rows[-1]
    return DiscoveredSetup(
        symbol=latest.symbol,
        exchange=latest.exchange,
        setup=SetupType.TREND_PULLBACK,
        session=latest.session,
        reference_close=close,
        measurements=tuple(measurements),
        rationale=rationale,
    )


def _detect_breakout(rows: list[Bar], config: DiscoveryConfig) -> DiscoveredSetup | None:
    if len(rows) < config.breakout_lookback + 2:
        return None

    prior = rows[-config.breakout_lookback - 1 : -1]
    prior_high = max(bar.high for bar in prior)
    latest = rows[-1]
    if latest.close <= prior_high:
        return None

    avg_volume = sma(
        [float(bar.volume) for bar in rows[:-1]], config.volume_baseline
    )
    if avg_volume is None or avg_volume <= 0:
        return None
    if latest.volume < config.breakout_volume_factor * avg_volume:
        return None

    rationale = (
        f"Close {latest.close:.2f} is above the prior {config.breakout_lookback}-session "
        f"high {prior_high:.2f} with volume {latest.volume} at least "
        f"{config.breakout_volume_factor:.1f}x the {config.volume_baseline}-session "
        f"average {avg_volume:.0f}."
    )

    measurements = _common_measurements(rows, config)
    measurements.extend(
        [
            Measurement(
                name=f"prior_{config.breakout_lookback}_session_high",
                value=prior_high,
                kind="calculation",
                method=f"highest high over the {config.breakout_lookback} sessions before the latest",
            ),
            Measurement(
                name=f"avg_volume_{config.volume_baseline}",
                value=avg_volume,
                kind="calculation",
                method=f"simple moving average of volume over the {config.volume_baseline} sessions before the latest",
            ),
        ]
    )

    return DiscoveredSetup(
        symbol=latest.symbol,
        exchange=latest.exchange,
        setup=SetupType.BREAKOUT,
        session=latest.session,
        reference_close=latest.close,
        measurements=tuple(measurements),
        rationale=rationale,
    )


def _detect_relative_strength(
    rows: list[Bar],
    benchmark_by_session: dict[date, float],
    config: DiscoveryConfig,
) -> DiscoveredSetup | None:
    if not benchmark_by_session:
        return None
    if len(rows) < config.rs_lookback + 1:
        return None

    window = rows[-config.rs_lookback - 1 :]
    if any(bar.session not in benchmark_by_session for bar in window):
        return None

    stock_closes = [bar.close for bar in window]
    benchmark_closes = [benchmark_by_session[bar.session] for bar in window]
    strength = relative_strength_pct(stock_closes, benchmark_closes, config.rs_lookback)
    if strength is None or strength < config.rs_threshold_pct:
        return None

    closes = _closes(rows)
    fast = sma(closes, config.sma_fast)
    if fast is None or closes[-1] <= fast:
        return None

    rationale = (
        f"Stock returned {pct_return(stock_closes, config.rs_lookback):.2f}% over "
        f"{config.rs_lookback} sessions versus the benchmark's "
        f"{pct_return(benchmark_closes, config.rs_lookback):.2f}%, a "
        f"{strength:.2f} percentage-point outperformance, with close above "
        f"SMA{config.sma_fast} ({fast:.2f})."
    )

    measurements = _common_measurements(rows, config)
    measurements.extend(
        [
            Measurement(
                name=f"benchmark_return_{config.rs_lookback}_sessions_pct",
                value=pct_return(benchmark_closes, config.rs_lookback),
                kind="calculation",
                method=f"benchmark percentage change over last {config.rs_lookback} sessions",
            ),
            Measurement(
                name=f"relative_strength_{config.rs_lookback}_pct_points",
                value=strength,
                kind="calculation",
                method=f"stock return minus benchmark return over {config.rs_lookback} sessions",
            ),
        ]
    )

    latest = rows[-1]
    return DiscoveredSetup(
        symbol=latest.symbol,
        exchange=latest.exchange,
        setup=SetupType.RELATIVE_STRENGTH,
        session=latest.session,
        reference_close=latest.close,
        measurements=tuple(measurements),
        rationale=rationale,
    )


def discover(
    dataset: Dataset,
    *,
    benchmark: Dataset | None = None,
    config: DiscoveryConfig = DEFAULT_CONFIG,
) -> DiscoveryResult:
    """Evaluate every symbol in `dataset` and return deterministic setup signals."""
    grouped = dataset.grouped()
    declared = len(grouped)
    skipped: list[Skip] = []
    no_signal: list[str] = []
    setups: list[DiscoveredSetup] = []

    benchmark_by_session: dict[date, float] = {}
    if benchmark is not None:
        benchmark_by_session = {
            bar.session: bar.close for bar in benchmark.bars
        }

    for symbol in sorted(grouped):
        rows = sorted(grouped[symbol], key=lambda bar: bar.session)
        if len(rows) < config.min_history:
            skipped.append(
                Skip(
                    symbol=symbol,
                    reason_code="insufficient_history",
                    detail=f"{len(rows)} bars available; minimum is {config.min_history}",
                )
            )
            continue

        found: list[DiscoveredSetup] = []
        for detector in (
            lambda: _detect_trend_pullback(rows, config),
            lambda: _detect_breakout(rows, config),
            lambda: _detect_relative_strength(rows, benchmark_by_session, config),
        ):
            setup = detector()
            if setup is not None:
                found.append(setup)

        if not found:
            no_signal.append(symbol)
        else:
            setups.extend(found)

    setups.sort(key=lambda setup: (setup.symbol, setup.setup.value))
    no_signal.sort()
    skipped.sort(key=lambda skip: skip.symbol)

    return DiscoveryResult(
        setups=tuple(setups),
        skipped=tuple(skipped),
        no_signal=tuple(no_signal),
        declared_symbols=declared,
        evaluated_symbols=declared - len(skipped),
    )
