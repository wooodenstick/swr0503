"""Decision-layer value objects.

The decision layer is where separate analysis results become a single, explicit
recommendation. These types are deliberately plain so the report builder can
serialise them without hidden logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from swr0503.domain import (
    Candidate,
    Confidence,
    DataValidation,
    Decision,
    EvidenceItem,
    Freshness,
    Regime,
    RejectionStage,
    RiskCheckResult,
)
from swr0503.risk.engine import RiskCheck


@dataclass(frozen=True)
class BenchmarkReading:
    symbol: str
    return_pct: float | None
    lookback_sessions: int | None
    measurement: str


@dataclass(frozen=True)
class MarketAssessment:
    regime: Regime
    advances: int
    declines: int
    basis: str
    benchmarks: tuple[BenchmarkReading, ...]
    notes: str


@dataclass(frozen=True)
class Rejection:
    symbol: str
    stage: RejectionStage
    reason_codes: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class Exclusion:
    symbol: str
    reason: str


@dataclass(frozen=True)
class TradePlan:
    plan_id: str
    candidate_id: str
    authorized: bool
    position_size: int | None
    withheld_reason: str | None
    planned_loss_inr: float | None
    entry: float | None
    stop: float | None
    targets: tuple[float, ...]
    checks: tuple[RiskCheck, ...]
    risk_outcome: RiskCheckResult
    sizing_status: str


@dataclass(frozen=True)
class RiskSummary:
    limits_status: str
    vetoes: tuple[tuple[str, str], ...]  # (code, scope)
    capital_inr: float
    deployed_inr: float
    open_risk_inr: float | None
    note: str
    sizing_status: str


@dataclass(frozen=True)
class SourceQuality:
    source_id: str
    kind: str
    freshness: Freshness
    last_session: date | None
    row_count: int
    validation: DataValidation
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class DataQuality:
    sources: tuple[SourceQuality, ...]
    overall: DataValidation


@dataclass(frozen=True)
class DecisionResult:
    overall: Decision
    summary: str
    next_action: str
    confidence: Confidence
    capital_authorized: bool
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class DecisionBundle:
    market: MarketAssessment
    decision: DecisionResult
    opportunities: tuple[Candidate, ...]
    rejected: tuple[Rejection, ...]
    trade_plans: tuple[TradePlan, ...]
    risk: RiskSummary
    evidence: tuple[EvidenceItem, ...]
    contradictions: tuple[str, ...]
    uncertainties: tuple[str, ...]
    data_quality: DataQuality
    next_actions: tuple[str, ...]
    excluded: tuple[Exclusion, ...]
    declared_symbols: int
    evaluated_symbols: int
    coverage_pct: float
