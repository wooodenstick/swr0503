"""Trading-session arithmetic.

Phase 1 uses weekdays plus an explicit holiday set. Exchange holidays are NOT
bundled: the caller must supply them. Until then, deadlines are approximate and
must be disclosed as a limitation.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable


def add_trading_sessions(
    start: date,
    count: int,
    holidays: Iterable[date] = (),
) -> date:
    """Return the date `count` trading sessions after `start` (start excluded).

    Weekends are skipped, and any dates in `holidays` are skipped. Raises
    ValueError for a negative count.
    """
    if count < 0:
        raise ValueError("count must be non-negative")
    holiday_set = frozenset(holidays)
    current = start
    remaining = count
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() >= 5:  # Saturday=5, Sunday=6
            continue
        if current in holiday_set:
            continue
        remaining -= 1
    return current
