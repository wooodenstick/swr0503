"""Domain vocabulary for SWR0503.

These enums are the single source of truth for the allowed values in the
canonical report schema (src/swr0503/schema/report.schema.json). Keep the two
in sync: tests/test_schema.py asserts the schema is pinned to SCHEMA_VERSION.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

SCHEMA_VERSION = "1.0.0"
TOOL_VERSION = "0.1.0"


class StrEnum(str, Enum):
    """String-valued enum usable directly in JSON payloads."""

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return str(self.value)


class Mode(StrEnum):
    RESEARCH = "research"
    PAPER = "paper"


class Exchange(StrEnum):
    NSE = "NSE"
    BSE = "BSE"


class Regime(StrEnum):
    SUPPORTIVE = "supportive"
    MIXED = "mixed"
    DEFENSIVE = "defensive"
    DISORDERLY = "disorderly"
    INSUFFICIENT_DATA = "insufficient_data"


class Decision(StrEnum):
    BUY_CANDIDATE = "BUY_CANDIDATE"
    WAIT = "WAIT"
    HOLD = "HOLD"
    EXIT_REDUCE = "EXIT_REDUCE"
    REJECT = "REJECT"
    NO_TRADE = "NO_TRADE"


class Confidence(StrEnum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    UNAVAILABLE = "unavailable"


class ClaimType(StrEnum):
    FACT = "fact"
    CALCULATION = "calculation"
    INTERPRETATION = "interpretation"
    HYPOTHESIS = "hypothesis"
    FORECAST = "forecast"


class SourceClass(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    EXPERT = "expert"
    CROWD = "crowd"
    MARKET_DATA = "market_data"


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    PARTIALLY_VERIFIED = "partially_verified"
    UNVERIFIED = "unverified"
    CONTRADICTED = "contradicted"


class CandidateStatus(StrEnum):
    WATCH = "watch"
    QUALIFIED = "qualified"
    DEFERRED = "deferred"
    REJECTED = "rejected"


class SetupType(StrEnum):
    TREND_PULLBACK = "trend_pullback"
    BREAKOUT = "breakout"
    RELATIVE_STRENGTH = "relative_strength"
    EVENT = "event"


class RiskCheckResult(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    DEFER = "defer"


class Freshness(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    UNKNOWN = "unknown"


class DataValidation(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class RejectionStage(StrEnum):
    VALIDATION = "validation"
    EVALUATE = "evaluate"
    RISK = "risk"


@dataclass(frozen=True)
class Bar:
    """A single end-of-day OHLCV observation for one instrument."""

    symbol: str
    exchange: Exchange
    session: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    series: str | None = None


@dataclass(frozen=True)
class SourceMeta:
    """Provenance for one loaded dataset."""

    source_id: str
    kind: str  # "csv" | "fixture"
    description: str
    retrieved_at: datetime | None
    first_session: date | None
    last_session: date | None
    row_count: int


@dataclass(frozen=True)
class Dataset:
    """An immutable collection of bars plus its provenance."""

    source: SourceMeta
    bars: tuple[Bar, ...]

    def grouped(self) -> dict[str, tuple[Bar, ...]]:
        groups: dict[str, list[Bar]] = {}
        for bar in self.bars:
            groups.setdefault(bar.symbol, []).append(bar)
        return {symbol: tuple(rows) for symbol, rows in groups.items()}

    def symbols(self) -> tuple[str, ...]:
        return tuple(sorted(self.grouped()))

