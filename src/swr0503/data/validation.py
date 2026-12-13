"""Deterministic data validation.

Checks are explicit and report structured issues rather than silently repairing
data. A dataset with any `fail`-severity issue is not usable for a decision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal, Sequence

from swr0503.domain import Bar, DataValidation, Dataset

Severity = Literal["fail", "warn"]

DEFAULT_MAX_STALENESS_DAYS = 4
VOLUME_OUTLIER_FACTOR = 50.0


@dataclass(frozen=True)
class Issue:
    code: str
    severity: Severity
    detail: str
    symbol: str | None = None
    session: date | None = None


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple[Issue, ...]

    @property
    def failures(self) -> tuple[Issue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "fail")

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "warn")

    @property
    def status(self) -> DataValidation:
        if self.failures:
            return DataValidation.FAIL
        if self.warnings:
            return DataValidation.WARN
        return DataValidation.PASS

    @property
    def is_usable(self) -> bool:
        return self.status is not DataValidation.FAIL

    def affected_symbols(self) -> frozenset[str]:
        return frozenset(
            issue.symbol for issue in self.issues if issue.symbol is not None
        )


def _validate_bar(
    bar: Bar, issues: list[Issue], as_of: date | None
) -> None:
    prices = (bar.open, bar.high, bar.low, bar.close)
    if any((not math.isfinite(value)) or value <= 0 for value in prices):
        issues.append(
            Issue(
                code="invalid_price",
                severity="fail",
                detail=f"non-positive or non-finite price(s): {prices}",
                symbol=bar.symbol,
                session=bar.session,
            )
        )
        return

    if bar.high < bar.low:
        issues.append(
            Issue(
                code="ohlc_inconsistent",
                severity="fail",
                detail=f"high {bar.high} < low {bar.low}",
                symbol=bar.symbol,
                session=bar.session,
            )
        )
    elif bar.high < max(bar.open, bar.close) or bar.low > min(bar.open, bar.close):
        issues.append(
            Issue(
                code="ohlc_inconsistent",
                severity="fail",
                detail=(
                    f"OHLC containment violated: open={bar.open}, high={bar.high}, "
                    f"low={bar.low}, close={bar.close}"
                ),
                symbol=bar.symbol,
                session=bar.session,
            )
        )

    if bar.volume <= 0:
        issues.append(
            Issue(
                code="zero_volume",
                severity="warn",
                detail=f"volume is {bar.volume}",
                symbol=bar.symbol,
                session=bar.session,
            )
        )

    if as_of is not None and bar.session > as_of:
        issues.append(
            Issue(
                code="future_session",
                severity="warn",
                detail=f"session {bar.session} is after as_of {as_of}",
                symbol=bar.symbol,
                session=bar.session,
            )
        )


def validate_dataset(
    dataset: Dataset,
    *,
    as_of: date | None = None,
    max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS,
) -> ValidationReport:
    issues: list[Issue] = []
    bars: Sequence[Bar] = dataset.bars

    if not bars:
        issues.append(
            Issue(code="empty_dataset", severity="fail", detail="dataset contains no bars")
        )
        return ValidationReport(tuple(issues))

    for bar in bars:
        _validate_bar(bar, issues, as_of)

    grouped = dataset.grouped()

    # Duplicate observations for the same instrument and session.
    for symbol, rows in grouped.items():
        seen: set[date] = set()
        for bar in rows:
            if bar.session in seen:
                issues.append(
                    Issue(
                        code="duplicate_bar",
                        severity="fail",
                        detail=f"duplicate bar for {symbol} on {bar.session}",
                        symbol=symbol,
                        session=bar.session,
                    )
                )
            seen.add(bar.session)

    # Missing sessions: any session present elsewhere in the dataset but absent
    # for a symbol is surfaced as a warning (listings/holidays can legitimately
    # differ). Decision logic may later treat this as a reason to abstain.
    all_sessions = sorted({bar.session for bar in bars})
    if len(all_sessions) > 1:
        expected = set(all_sessions)
        for symbol, rows in grouped.items():
            present = {bar.session for bar in rows}
            missing = sorted(expected - present)
            if missing:
                preview = ", ".join(session.isoformat() for session in missing[:3])
                suffix = "..." if len(missing) > 3 else ""
                issues.append(
                    Issue(
                        code="missing_session",
                        severity="warn",
                        detail=f"{symbol} missing {len(missing)} session(s): {preview}{suffix}",
                        symbol=symbol,
                    )
                )

    # Volume outliers relative to each instrument's own median.
    for symbol, rows in grouped.items():
        positive = [bar.volume for bar in rows if bar.volume > 0]
        if len(positive) < 5:
            continue
        ordered = sorted(positive)
        median = ordered[len(ordered) // 2]
        if median <= 0:
            continue
        for bar in rows:
            if bar.volume > median * VOLUME_OUTLIER_FACTOR:
                issues.append(
                    Issue(
                        code="volume_outlier",
                        severity="warn",
                        detail=f"volume {bar.volume} exceeds {VOLUME_OUTLIER_FACTOR:.0f}x median {median}",
                        symbol=symbol,
                        session=bar.session,
                    )
                )

    # Staleness relative to the research date.
    latest = max(all_sessions)
    if as_of is not None and latest <= as_of:
        age_days = (as_of - latest).days
        if age_days > max_staleness_days:
            issues.append(
                Issue(
                    code="stale_data",
                    severity="fail",
                    detail=(
                        f"latest session {latest} is {age_days} calendar day(s) before "
                        f"as_of {as_of} (limit {max_staleness_days})"
                    ),
                )
            )

    return ValidationReport(tuple(issues))
