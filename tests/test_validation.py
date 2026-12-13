"""Stage 3: deterministic data validation flags bad data, never repairs it."""

from __future__ import annotations

from datetime import date

from swr0503.data.validation import validate_dataset
from swr0503.domain import Bar, DataValidation, Dataset, Exchange, SourceMeta


def bar(
    symbol: str = "AAA",
    session: date = date(2025, 1, 6),
    open_: float = 100.0,
    high: float = 105.0,
    low: float = 98.0,
    close: float = 103.0,
    volume: int = 1000,
) -> Bar:
    return Bar(
        symbol=symbol,
        exchange=Exchange.NSE,
        session=session,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
    )


def dataset(bars: list[Bar]) -> Dataset:
    sessions = [item.session for item in bars]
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


def codes(report) -> set[str]:
    return {issue.code for issue in report.issues}


def test_clean_dataset_passes():
    report = validate_dataset(
        dataset([bar(session=date(2025, 1, 6)), bar(session=date(2025, 1, 7))])
    )
    assert report.status is DataValidation.PASS
    assert report.is_usable
    assert not report.issues


def test_high_below_low_fails():
    report = validate_dataset(dataset([bar(open_=100, high=95, low=98, close=99)]))
    assert report.status is DataValidation.FAIL
    assert "ohlc_inconsistent" in codes(report)


def test_close_outside_high_low_fails():
    report = validate_dataset(dataset([bar(open_=100, high=104, low=98, close=106)]))
    assert report.status is DataValidation.FAIL
    assert "ohlc_inconsistent" in codes(report)


def test_non_positive_price_fails():
    report = validate_dataset(dataset([bar(open_=0)]))
    assert report.status is DataValidation.FAIL
    assert "invalid_price" in codes(report)


def test_duplicate_bar_fails():
    duplicate = bar(session=date(2025, 1, 6))
    report = validate_dataset(dataset([duplicate, duplicate]))
    assert report.status is DataValidation.FAIL
    assert "duplicate_bar" in codes(report)


def test_missing_session_warns_but_is_usable():
    bars = [
        bar(symbol="AAA", session=date(2025, 1, 6)),
        bar(symbol="AAA", session=date(2025, 1, 7)),
        bar(symbol="BBB", session=date(2025, 1, 6)),
    ]
    report = validate_dataset(dataset(bars))
    assert report.status is DataValidation.WARN
    assert report.is_usable
    assert "missing_session" in codes(report)


def test_zero_volume_warns():
    report = validate_dataset(dataset([bar(volume=0)]))
    assert report.status is DataValidation.WARN
    assert "zero_volume" in codes(report)


def test_stale_data_fails():
    report = validate_dataset(
        dataset([bar(session=date(2025, 1, 6))]),
        as_of=date(2025, 1, 20),
        max_staleness_days=4,
    )
    assert report.status is DataValidation.FAIL
    assert "stale_data" in codes(report)


def test_future_session_warns():
    report = validate_dataset(
        dataset([bar(session=date(2025, 1, 10))]),
        as_of=date(2025, 1, 6),
    )
    assert report.status is DataValidation.WARN
    assert "future_session" in codes(report)


def test_volume_outlier_warns():
    sessions = [date(2025, 1, 6 + offset) for offset in range(5)]
    bars = [bar(session=session, volume=1000) for session in sessions]
    bars.append(bar(session=date(2025, 1, 13), volume=200000))
    report = validate_dataset(dataset(bars))
    assert "volume_outlier" in codes(report)


def test_empty_dataset_fails():
    report = validate_dataset(dataset([]))
    assert report.status is DataValidation.FAIL
    assert "empty_dataset" in codes(report)


def test_failures_and_warnings_are_partitioned():
    report = validate_dataset(dataset([bar(open_=0), bar(session=date(2025, 1, 7), volume=0)]))
    assert report.status is DataValidation.FAIL
    assert all(issue.severity == "fail" for issue in report.failures)
    assert all(issue.severity == "warn" for issue in report.warnings)
