"""Deterministic risk gate.

Authority: the risk engine has veto power. It cannot be overridden by analysis
or by the report layer. It never invents limits:

- If limits are unapproved or incomplete, every candidate is DEFERRED and no
  position size is produced.
- If an approved hard limit is breached, the candidate FAILS.
- Only when limits are approved and every check passes is a size computed.

"authorized" here means risk-approved for human review. It never means executed:
SWR0503 does not place orders or move capital.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping

from swr0503.domain import Candidate, RiskCheckResult
from swr0503.risk.limits import RiskLimits


@dataclass(frozen=True)
class PortfolioState:
    capital_inr: float = 900000.0
    deployed_inr: float = 0.0
    open_risk_inr: float = 0.0
    drawdown_inr: float = 0.0
    drawdown_pct: float = 0.0
    daily_realized_loss_inr: float = 0.0
    weekly_realized_loss_inr: float = 0.0
    sector_exposure: Mapping[str, float] = field(default_factory=dict)
    correlated_exposure: Mapping[str, float] = field(default_factory=dict)

    def sector_used(self, sector: str) -> float:
        return float(self.sector_exposure.get(sector, 0.0))

    def correlated_used(self, group: str) -> float:
        return float(self.correlated_exposure.get(group, 0.0))


@dataclass(frozen=True)
class InstrumentContext:
    symbol: str
    sector: str
    correlation_group: str
    avg_daily_turnover_inr: float


@dataclass(frozen=True)
class RiskCheck:
    rule: str
    result: RiskCheckResult
    detail: str


@dataclass(frozen=True)
class RiskAssessment:
    candidate_id: str
    outcome: RiskCheckResult
    checks: tuple[RiskCheck, ...]
    authorized: bool
    position_size: int | None
    capital_required_inr: float | None
    planned_loss_inr: float | None
    total_open_risk_after_inr: float | None
    sizing_status: str  # "withheld" | "computed"
    veto_codes: tuple[str, ...]


@dataclass(frozen=True)
class RiskConfig:
    lot_size: int = 1
    max_holding_sessions: int = 5


DEFAULT_CONFIG = RiskConfig()


def _qty(numerator: float, price: float) -> int:
    if price <= 0 or numerator <= 0:
        return 0
    return int(math.floor(numerator / price))


def assess(
    candidate: Candidate,
    limits: RiskLimits,
    portfolio: PortfolioState,
    instrument: InstrumentContext,
    config: RiskConfig = DEFAULT_CONFIG,
) -> RiskAssessment:
    checks: list[RiskCheck] = []

    def add(rule: str, result: RiskCheckResult, detail: str) -> None:
        checks.append(RiskCheck(rule, result, detail))

    def veto_codes() -> tuple[str, ...]:
        return tuple(
            check.rule for check in checks if check.result is not RiskCheckResult.PASS
        )

    def finish(
        outcome: RiskCheckResult,
        *,
        authorized: bool = False,
        position_size: int | None = None,
        capital_required: float | None = None,
        planned_loss: float | None = None,
        total_open_risk: float | None = None,
        sizing_status: str = "withheld",
    ) -> RiskAssessment:
        return RiskAssessment(
            candidate_id=candidate.candidate_id,
            outcome=outcome,
            checks=tuple(checks),
            authorized=authorized,
            position_size=position_size,
            capital_required_inr=capital_required,
            planned_loss_inr=planned_loss,
            total_open_risk_after_inr=total_open_risk,
            sizing_status=sizing_status,
            veto_codes=veto_codes(),
        )

    # 1. Limits must be approved and complete. Otherwise defer; do not size.
    if not limits.is_approved:
        missing = limits.missing_required()
        if limits.status != "approved":
            add(
                "risk_limits_unapproved",
                RiskCheckResult.DEFER,
                "risk limits are unapproved; no position size may be produced",
            )
        elif missing:
            add(
                "risk_limits_incomplete",
                RiskCheckResult.DEFER,
                "status is approved but required limits are missing: " + ", ".join(missing),
            )
        else:
            add(
                "risk_limits_approval_record_missing",
                RiskCheckResult.DEFER,
                "status is approved but approver or approval timestamp is missing",
            )
        return finish(RiskCheckResult.DEFER)

    add(
        "limits_approved",
        RiskCheckResult.PASS,
        f"version {limits.version}, approved by {limits.approved_by} at {limits.approved_at}",
    )

    # 2. Portfolio drawdown and loss-pause circuit breakers.
    drawdown_limit = float(limits.max_portfolio_drawdown_inr)
    if portfolio.drawdown_inr > drawdown_limit:
        add(
            "drawdown_limit_breached",
            RiskCheckResult.FAIL,
            f"drawdown {portfolio.drawdown_inr:.2f} exceeds limit {drawdown_limit:.2f}",
        )
        return finish(RiskCheckResult.FAIL)
    add(
        "drawdown_amount",
        RiskCheckResult.PASS,
        f"drawdown {portfolio.drawdown_inr:.2f} within {drawdown_limit:.2f}",
    )

    drawdown_pct_limit = float(limits.max_portfolio_drawdown_pct)
    if portfolio.drawdown_pct > drawdown_pct_limit:
        add(
            "drawdown_pct_limit_breached",
            RiskCheckResult.FAIL,
            f"drawdown {portfolio.drawdown_pct:.2f}% exceeds limit {drawdown_pct_limit:.2f}%",
        )
        return finish(RiskCheckResult.FAIL)
    add(
        "drawdown_percent",
        RiskCheckResult.PASS,
        f"drawdown {portfolio.drawdown_pct:.2f}% within {drawdown_pct_limit:.2f}%",
    )

    daily_pause = float(limits.loss_pause_daily_inr)
    if portfolio.daily_realized_loss_inr >= daily_pause:
        add(
            "daily_loss_pause",
            RiskCheckResult.FAIL,
            f"daily realised loss {portfolio.daily_realized_loss_inr:.2f} reached pause threshold {daily_pause:.2f}",
        )
        return finish(RiskCheckResult.FAIL)
    add("daily_loss_pause", RiskCheckResult.PASS, "daily loss pause not triggered")

    weekly_pause = float(limits.loss_pause_weekly_inr)
    if portfolio.weekly_realized_loss_inr >= weekly_pause:
        add(
            "weekly_loss_pause",
            RiskCheckResult.FAIL,
            f"weekly realised loss {portfolio.weekly_realized_loss_inr:.2f} reached pause threshold {weekly_pause:.2f}",
        )
        return finish(RiskCheckResult.FAIL)
    add("weekly_loss_pause", RiskCheckResult.PASS, "weekly loss pause not triggered")

    # 3. Holding window must fit the constitution.
    if candidate.holding.max_sessions > config.max_holding_sessions:
        add(
            "holding_period_exceeded",
            RiskCheckResult.FAIL,
            f"holding {candidate.holding.max_sessions} sessions exceeds {config.max_holding_sessions}",
        )
        return finish(RiskCheckResult.FAIL)
    add(
        "holding_period",
        RiskCheckResult.PASS,
        f"{candidate.holding.max_sessions} session(s) within the limit",
    )

    # 4. Minimum liquidity.
    minimum_turnover = float(limits.min_daily_turnover_inr)
    if instrument.avg_daily_turnover_inr < minimum_turnover:
        add(
            "liquidity_minimum",
            RiskCheckResult.FAIL,
            f"average daily turnover {instrument.avg_daily_turnover_inr:.0f} is below the minimum {minimum_turnover:.0f}",
        )
        return finish(RiskCheckResult.FAIL)
    add(
        "liquidity_minimum",
        RiskCheckResult.PASS,
        f"average daily turnover {instrument.avg_daily_turnover_inr:.0f} meets the minimum",
    )

    # 5. Size the position under the smallest applicable constraint.
    entry = candidate.reference_close
    stop_distance = entry - candidate.stop
    cost_per_share = candidate.costs.per_share
    risk_per_share = stop_distance + cost_per_share
    if risk_per_share <= 0:
        add(
            "invalid_risk_per_share",
            RiskCheckResult.FAIL,
            f"risk per share {risk_per_share:.4f} is not positive",
        )
        return finish(RiskCheckResult.FAIL)

    per_trade_limit = float(limits.max_planned_loss_per_trade_inr)
    stock_limit = float(limits.max_single_stock_allocation_inr)
    sector_limit = float(limits.max_sector_allocation_inr)
    correlated_limit = float(limits.max_correlated_exposure_inr)
    aggregate_limit = float(limits.max_aggregate_open_risk_inr)
    participation = float(limits.max_participation_pct)

    capital_available = min(portfolio.capital_inr, limits.max_deployment_inr) - portfolio.deployed_inr
    sector_available = sector_limit - portfolio.sector_used(instrument.sector)
    correlated_available = correlated_limit - portfolio.correlated_used(instrument.correlation_group)
    aggregate_available = aggregate_limit - portfolio.open_risk_inr
    liquidity_value = instrument.avg_daily_turnover_inr * participation / 100.0

    qty_by_risk = _qty(per_trade_limit, risk_per_share)
    qty_by_stock = _qty(stock_limit, entry)
    qty_by_capital = _qty(capital_available, entry)
    qty_by_liquidity = _qty(liquidity_value, entry)
    qty_by_sector = _qty(sector_available, entry)
    qty_by_correlated = _qty(correlated_available, entry)
    qty_by_aggregate = _qty(aggregate_available, risk_per_share)

    capacity = (
        ("per_trade_risk_limit", qty_by_risk, per_trade_limit, "rupee risk per trade"),
        ("single_stock_limit", qty_by_stock, stock_limit, "single-stock allocation"),
        ("insufficient_capital", qty_by_capital, capital_available, "available capital"),
        ("participation_limit", qty_by_liquidity, liquidity_value, "daily participation value"),
        ("sector_limit", qty_by_sector, sector_available, "remaining sector allocation"),
        ("correlated_limit", qty_by_correlated, correlated_available, "remaining correlated exposure"),
        ("aggregate_risk_limit", qty_by_aggregate, aggregate_available, "remaining aggregate risk"),
    )

    for rule, quantity, budget, label in capacity:
        if quantity < 1:
            add(
                rule,
                RiskCheckResult.FAIL,
                f"no capacity under {label}: budget {budget:.2f} at price {entry:.2f}",
            )
            return finish(RiskCheckResult.FAIL)
        add(rule, RiskCheckResult.PASS, f"capacity under {label}: quantity {quantity}")

    quantity = min(quantity for _, quantity, _, _ in capacity)
    if config.lot_size > 1:
        quantity = (quantity // config.lot_size) * config.lot_size
    if quantity < 1:
        add(
            "no_position_capacity",
            RiskCheckResult.FAIL,
            f"smallest constraint yields quantity {quantity}",
        )
        return finish(RiskCheckResult.FAIL)
    add(
        "position_size_positive",
        RiskCheckResult.PASS,
        f"final quantity {quantity} (lot size {config.lot_size})",
    )

    capital_required = quantity * entry
    planned_loss = quantity * risk_per_share
    total_open_risk = portfolio.open_risk_inr + planned_loss

    if capital_required > capital_available:
        add(
            "capital_limit",
            RiskCheckResult.FAIL,
            f"required capital {capital_required:.2f} exceeds available {capital_available:.2f}",
        )
        return finish(RiskCheckResult.FAIL)

    if planned_loss > per_trade_limit:
        add(
            "per_trade_risk_limit",
            RiskCheckResult.FAIL,
            f"planned loss {planned_loss:.2f} exceeds per-trade limit {per_trade_limit:.2f}",
        )
        return finish(RiskCheckResult.FAIL)

    if total_open_risk > aggregate_limit:
        add(
            "aggregate_risk_limit",
            RiskCheckResult.FAIL,
            f"total open risk {total_open_risk:.2f} would exceed limit {aggregate_limit:.2f}",
        )
        return finish(RiskCheckResult.FAIL)

    add(
        "final_risk",
        RiskCheckResult.PASS,
        f"capital required {capital_required:.2f}, planned loss {planned_loss:.2f}, "
        f"total open risk after {total_open_risk:.2f}",
    )

    return finish(
        RiskCheckResult.PASS,
        authorized=True,
        position_size=quantity,
        capital_required=capital_required,
        planned_loss=planned_loss,
        total_open_risk=total_open_risk,
        sizing_status="computed",
    )
