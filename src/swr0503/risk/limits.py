"""Load and represent risk limits.

A limit is only 'approved' when the document says so AND every required numeric
field is present AND an approver/timestamp is recorded. The loader never fills
in defaults for missing limits: the engine must DEFER instead.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_FIELDS: tuple[str, ...] = (
    "max_planned_loss_per_trade_inr",
    "max_aggregate_open_risk_inr",
    "max_portfolio_drawdown_inr",
    "max_portfolio_drawdown_pct",
    "max_single_stock_allocation_inr",
    "max_sector_allocation_inr",
    "max_correlated_exposure_inr",
    "min_daily_turnover_inr",
    "max_participation_pct",
    "loss_pause_daily_inr",
    "loss_pause_weekly_inr",
)


class RiskLimitsError(ValueError):
    """Raised when a risk-limits document is malformed."""


@dataclass(frozen=True)
class RiskLimits:
    version: str
    status: str
    approved_by: str | None
    approved_at: str | None
    capital_total_inr: float
    max_deployment_inr: float
    max_planned_loss_per_trade_inr: float | None
    max_aggregate_open_risk_inr: float | None
    max_portfolio_drawdown_inr: float | None
    max_portfolio_drawdown_pct: float | None
    max_single_stock_allocation_inr: float | None
    max_sector_allocation_inr: float | None
    max_correlated_exposure_inr: float | None
    min_daily_turnover_inr: float | None
    max_participation_pct: float | None
    loss_pause_daily_inr: float | None
    loss_pause_weekly_inr: float | None
    max_holding_sessions: int = 5

    def missing_required(self) -> tuple[str, ...]:
        return tuple(
            name for name in REQUIRED_FIELDS if getattr(self, name) is None
        )

    @property
    def is_approved(self) -> bool:
        return (
            self.status == "approved"
            and not self.missing_required()
            and bool(self.approved_by)
            and bool(self.approved_at)
        )


def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RiskLimitsError(f"'{field}' must be an object")
    return value


def _number(value: Any, field: str, *, allow_none: bool = False) -> float | None:
    if value is None:
        if allow_none:
            return None
        raise RiskLimitsError(f"'{field}' must be a number, not null")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RiskLimitsError(f"'{field}' must be a number")
    return float(value)


def _text(value: Any, field: str, *, allow_none: bool = False) -> str | None:
    if value is None:
        if allow_none:
            return None
        raise RiskLimitsError(f"'{field}' must be a string")
    if not isinstance(value, str):
        raise RiskLimitsError(f"'{field}' must be a string")
    return value


def load_risk_limits(path: str | Path) -> RiskLimits:
    path = Path(path)
    if not path.is_file():
        raise RiskLimitsError(f"risk limits file not found: {path}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RiskLimitsError(f"invalid JSON in {path.name}: {exc}") from exc

    document = _require_mapping(document, "document")
    version = _text(document.get("version"), "version")
    status = _text(document.get("status"), "status")
    if status not in {"approved", "unapproved"}:
        raise RiskLimitsError(f"'status' must be 'approved' or 'unapproved', got {status!r}")

    approved_by = _text(document.get("approved_by"), "approved_by", allow_none=True)
    approved_at = _text(document.get("approved_at"), "approved_at", allow_none=True)

    capital = _require_mapping(document.get("capital"), "capital")
    limits = _require_mapping(document.get("limits"), "limits")

    total = _number(capital.get("total_inr"), "capital.total_inr")
    max_deployment = _number(capital.get("max_deployment_inr"), "capital.max_deployment_inr")
    if total is None or total <= 0:
        raise RiskLimitsError("capital.total_inr must be positive")
    if max_deployment is None or max_deployment <= 0:
        raise RiskLimitsError("capital.max_deployment_inr must be positive")
    if max_deployment > total:
        raise RiskLimitsError("capital.max_deployment_inr cannot exceed capital.total_inr")

    values = {
        name: _number(limits.get(name), f"limits.{name}", allow_none=True)
        for name in REQUIRED_FIELDS
    }

    holding_raw = limits.get("max_holding_sessions", 5)
    if isinstance(holding_raw, bool) or not isinstance(holding_raw, int) or holding_raw <= 0:
        raise RiskLimitsError("limits.max_holding_sessions must be a positive integer")

    return RiskLimits(
        version=version or "",
        status=status,
        approved_by=approved_by,
        approved_at=approved_at,
        capital_total_inr=total,
        max_deployment_inr=max_deployment,
        max_holding_sessions=holding_raw,
        **values,
    )
