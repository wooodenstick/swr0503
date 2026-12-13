"""Stage 5: trading-session arithmetic is explicit about holidays."""

from __future__ import annotations

from datetime import date

import pytest

from swr0503.util.calendar import add_trading_sessions


def test_five_sessions_from_friday_lands_next_friday():
    # 2025-01-03 is a Friday.
    assert add_trading_sessions(date(2025, 1, 3), 5) == date(2025, 1, 10)


def test_weekend_is_skipped():
    # 2025-01-04 is a Saturday; the next session is Monday 2025-01-06.
    assert add_trading_sessions(date(2025, 1, 4), 1) == date(2025, 1, 6)


def test_supplied_holiday_is_skipped():
    # 2025-01-08 Wednesday treated as a holiday.
    deadline = add_trading_sessions(date(2025, 1, 3), 5, holidays={date(2025, 1, 8)})
    assert deadline == date(2025, 1, 13)


def test_zero_sessions_returns_start():
    assert add_trading_sessions(date(2025, 1, 3), 0) == date(2025, 1, 3)


def test_negative_sessions_raises():
    with pytest.raises(ValueError):
        add_trading_sessions(date(2025, 1, 3), -1)
