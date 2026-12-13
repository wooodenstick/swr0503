"""Injectable clock so runs are reproducible when `--now` is provided."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    """Wall clock in UTC. Non-deterministic; use only for live runs."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FixedClock:
    """Deterministic clock frozen at a single instant."""

    def __init__(self, instant: datetime) -> None:
        if instant.tzinfo is None:
            raise ValueError("FixedClock requires a timezone-aware datetime.")
        self._instant = instant

    def now(self) -> datetime:
        return self._instant

    @classmethod
    def from_iso(cls, value: str) -> "FixedClock":
        return cls(parse_iso(value))


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 timestamp, requiring an explicit timezone."""
    normalized = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp lacks a timezone offset: {value!r}")
    return parsed


def make_clock(now: str | None) -> Clock:
    """Return a FixedClock when `now` is supplied, else SystemClock."""
    if now:
        return FixedClock.from_iso(now)
    return SystemClock()
