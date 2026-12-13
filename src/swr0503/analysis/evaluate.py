"""Candidate evaluation: turn a discovered setup into a bounded trade plan.

This stage decides whether a setup is *analysis-qualified*: it computes an entry
range, a structurally justified stop, target scenarios, estimated costs and net
reward/risk. It does NOT authorise capital deployment; the deterministic risk
gate runs later and the hard limits are unapproved.

Every number is either an observed fact, a documented calculation, or an
explicit assumption. Nothing is optimised to manufacture a better ratio:
if the stop is too wide or the net reward/risk is too low, the candidate is
rejected with a reason code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from hashlib import sha256

from swr0503.analysis.discovery import DiscoveredSetup, DiscoveryResult
from swr0503.analysis.indicators import atr
from swr0503.domain import (
    Bar,
    Candidate,
    CandidateRejection,
    CandidateStatus,
    ClaimType,
    CostEstimate,
    Dataset,
    EvidenceItem,
    HoldingPlan,
    Measurement,
    SetupType,
    SourceClass,
    TargetScenario,
    VerificationStatus,
)
from swr0503.util.calendar import add_trading_sessions


@dataclass(frozen=True)
class CostModel:
    """Placeholder Indian equity delivery cost model.

    These rates are illustrative and MUST be verified against the broker,
    exchange and current statute before any real use. They are percentages.
    """

    brokerage_pct: float = 0.03
    exchange_pct: float = 0.00325
    sebi_pct: float = 0.0001
    stt_sell_pct: float = 0.1
    stamp_buy_pct: float = 0.003
    gst_pct: float = 18.0
    slippage_pct: float = 0.05
    effective_date: str = "2025-01-01 placeholder (unverified)"

    def round_trip_pct(self) -> float:
        """Estimated round-trip cost as a percentage of traded value."""
        per_side_base = self.brokerage_pct + self.exchange_pct + self.sebi_pct
        brokerage_and_fees = 2.0 * per_side_base
        gst = 2.0 * per_side_base * (self.gst_pct / 100.0)
        return (
            brokerage_and_fees
            + gst
            + self.stt_sell_pct
            + self.stamp_buy_pct
            + 2.0 * self.slippage_pct
        )

    @property
    def assumptions(self) -> str:
        return (
            "Placeholder cost model (percentages): "
            f"brokerage {self.brokerage_pct}% per side, "
            f"exchange {self.exchange_pct}% per side, "
            f"SEBI {self.sebi_pct}% per side, "
            f"STT {self.stt_sell_pct}% on sell, "
            f"stamp {self.stamp_buy_pct}% on buy, "
            f"GST {self.gst_pct}% on brokerage+exchange+SEBI, "
            f"slippage {self.slippage_pct}% per side. "
            "Verify current rates before any real use."
        )


@dataclass(frozen=True)
class EvaluationConfig:
    atr_period: int = 14
    stop_atr_multiple: float = 1.5
    structure_buffer_atr: float = 0.25
    breakout_buffer_atr: float = 0.5
    entry_band_atr: float = 0.25
    max_stop_atr: float = 3.0
    target_r_multiples: tuple[float, ...] = (2.5, 3.5)
    min_net_reward_risk: float = 1.5
    max_holding_sessions: int = 5
    structure_lookback: int = 5
    holidays: frozenset[date] = field(default_factory=frozenset)
    costs: CostModel = field(default_factory=CostModel)


DEFAULT_CONFIG = EvaluationConfig()


@dataclass(frozen=True)
class EvaluationResult:
    candidates: tuple[Candidate, ...]
    rejected: tuple[CandidateRejection, ...]
    evidence: tuple[EvidenceItem, ...]
    considered: int


@dataclass(frozen=True)
class _Outcome:
    candidate: Candidate | None
    evidence: tuple[EvidenceItem, ...]
    reason_codes: tuple[str, ...]
    detail: str


def _token(*parts: object) -> str:
    payload = "|".join(str(part) for part in parts)
    return sha256(payload.encode("utf-8")).hexdigest()[:12].upper()


def _evidence_id(claim: str, symbol: str, session: date, kind: str) -> str:
    return "EVD-" + _token(kind, symbol, session.isoformat(), claim)


def _prior_high(setup: DiscoveredSetup) -> float | None:
    for measurement in setup.measurements:
        if (
            measurement.name.startswith("prior_")
            and measurement.name.endswith("_session_high")
            and measurement.value is not None
        ):
            return measurement.value
    return None


def _counterarguments(setup: SetupType) -> tuple[str, ...]:
    common = (
        "A stop-loss does not guarantee the realised loss: gaps, halts and illiquidity can produce a worse exit.",
        "Costs, STT and slippage are estimates and reduce net reward/risk further if underestimated.",
        "The five-session horizon may expire before the thesis resolves; the position must not be carried beyond it.",
    )
    specific = {
        SetupType.TREND_PULLBACK: (
            "A pullback can continue into a full trend reversal; moving-average support is not a guarantee.",
            "RSI can remain weak for longer than the holding window.",
        ),
        SetupType.BREAKOUT: (
            "Breakouts frequently fail (false breakout); a single high-volume session can be misleading.",
            "The breakout may already be extended, making the structural stop wide.",
        ),
        SetupType.RELATIVE_STRENGTH: (
            "Relative outperformance can mean-revert within days.",
            "Benchmark alignment and freshness directly affect the relative-strength measurement.",
        ),
        SetupType.EVENT: (
            "Event interpretation can be wrong or already priced in.",
        ),
    }
    return specific[setup] + common


def evaluate(
    dataset: Dataset,
    discovery: DiscoveryResult,
    *,
    retrieved_at: datetime,
    config: EvaluationConfig = DEFAULT_CONFIG,
) -> EvaluationResult:
    """Evaluate every discovered setup deterministically."""
    grouped = dataset.grouped()
    candidates: list[Candidate] = []
    rejected: list[CandidateRejection] = []
    evidence_by_id: dict[str, EvidenceItem] = {}

    for setup in discovery.setups:
        rows = sorted(grouped[setup.symbol], key=lambda bar: bar.session)
        outcome = _evaluate_setup(dataset, setup, rows, retrieved_at, config)
        if outcome.candidate is not None:
            candidates.append(outcome.candidate)
            for item in outcome.evidence:
                evidence_by_id[item.evidence_id] = item
        else:
            rejected.append(
                CandidateRejection(
                    symbol=setup.symbol,
                    setup=setup.setup,
                    reason_codes=outcome.reason_codes,
                    detail=outcome.detail,
                )
            )

    candidates.sort(key=lambda item: (item.symbol, item.setup.value))
    rejected.sort(key=lambda item: (item.symbol, item.setup.value))
    return EvaluationResult(
        candidates=tuple(candidates),
        rejected=tuple(rejected),
        evidence=tuple(sorted(evidence_by_id.values(), key=lambda item: item.evidence_id)),
        considered=len(discovery.setups),
    )


def _reject(*reason_codes: str, detail: str) -> _Outcome:
    return _Outcome(candidate=None, evidence=(), reason_codes=reason_codes, detail=detail)


def _evaluate_setup(
    dataset: Dataset,
    setup: DiscoveredSetup,
    rows: list[Bar],
    retrieved_at: datetime,
    config: EvaluationConfig,
) -> _Outcome:
    if not rows:
        return _reject("no_bars", detail=f"no bars available for {setup.symbol}")

    latest = rows[-1]
    close = latest.close
    volatility = atr(rows, config.atr_period)
    if volatility is None or volatility <= 0:
        return _reject(
            "atr_unavailable",
            detail=f"ATR({config.atr_period}) unavailable or non-positive for {setup.symbol}",
        )

    # Structurally justified stop.
    if setup.setup is SetupType.BREAKOUT:
        level = _prior_high(setup)
        if level is None:
            return _reject(
                "breakout_level_unavailable",
                detail="breakout prior-session high missing from measurements",
            )
        stop = level - config.breakout_buffer_atr * volatility
        stop_basis = (
            f"breakout level {level:.2f} minus {config.breakout_buffer_atr:.2f} x ATR "
            f"({volatility:.2f})"
        )
    else:
        structure_low = min(
            bar.low for bar in rows[-config.structure_lookback :]
        )
        stop = structure_low - config.structure_buffer_atr * volatility
        stop_basis = (
            f"{config.structure_lookback}-session low {structure_low:.2f} minus "
            f"{config.structure_buffer_atr:.2f} x ATR ({volatility:.2f})"
        )

    if stop <= 0 or stop >= close:
        return _reject(
            "invalid_stop",
            detail=f"stop {stop:.2f} is not below reference close {close:.2f}",
        )

    risk_per_share = close - stop
    if risk_per_share > config.max_stop_atr * volatility:
        return _reject(
            "stop_too_wide",
            detail=(
                f"stop distance {risk_per_share:.2f} exceeds "
                f"{config.max_stop_atr:.1f} x ATR ({config.max_stop_atr * volatility:.2f})"
            ),
        )

    # Entry range.
    if setup.setup is SetupType.BREAKOUT:
        entry_low = level  # must not chase far below the breakout level
        entry_high = close + config.entry_band_atr * volatility
        entry_trigger = (
            f"Only enter on a next-session trade in {entry_low:.2f}-{entry_high:.2f}; "
            "do not chase beyond the upper bound."
        )
    else:
        entry_low = close - config.entry_band_atr * volatility
        entry_high = close + config.entry_band_atr * volatility
        entry_trigger = (
            f"Enter within {entry_low:.2f}-{entry_high:.2f} only while the setup holds at "
            "the next session."
        )
    if entry_low <= 0:
        return _reject("invalid_entry", detail=f"entry lower bound {entry_low:.2f} is not positive")

    # Target scenarios (multiples of structural risk, before costs).
    targets = tuple(
        TargetScenario(
            label=f"T{index + 1}",
            price=close + multiple * risk_per_share,
            scenario=(
                f"{multiple:.1f}R from reference close {close:.2f}; "
                "a scenario, not a forecast or promise"
            ),
        )
        for index, multiple in enumerate(config.target_r_multiples)
    )

    # Costs and net reward/risk using the first target.
    cost_pct = config.costs.round_trip_pct()
    cost_per_share = close * cost_pct / 100.0
    net_risk = risk_per_share + cost_per_share
    first_target = targets[0].price
    net_reward = (first_target - close) - cost_per_share
    net_rr = net_reward / net_risk if net_risk > 0 else 0.0
    if net_rr < config.min_net_reward_risk:
        return _reject(
            "insufficient_net_reward_risk",
            detail=(
                f"net reward/risk {net_rr:.2f} is below the minimum "
                f"{config.min_net_reward_risk:.2f} after estimated costs"
            ),
        )

    costs = CostEstimate(
        assumptions=config.costs.assumptions,
        effective_date=config.costs.effective_date,
        total_pct=cost_pct,
        per_share=cost_per_share,
    )

    # Holding window.
    exit_deadline = add_trading_sessions(
        latest.session, config.max_holding_sessions, config.holidays
    )
    holiday_note = (
        f"{len(config.holidays)} holiday(s) supplied"
        if config.holidays
        else "no exchange holiday calendar supplied; counts weekdays only"
    )
    holding = HoldingPlan(
        max_sessions=config.max_holding_sessions,
        exit_deadline=exit_deadline,
        note=f"Exit no later than the {config.max_holding_sessions}th trading session ({holiday_note}).",
    )

    limitations = [
        "Stop-loss does not guarantee the realised loss; gaps and halts can exceed it.",
        "Cost assumptions are placeholders and must be verified against current rates.",
        holding.note,
    ]
    if dataset.source.kind == "fixture":
        limitations.insert(0, "Synthetic fixture data; not a real market observation.")

    thesis = (
        f"{setup.rationale} Plan: reference close {close:.2f}, entry "
        f"{entry_low:.2f}-{entry_high:.2f}, structural stop {stop:.2f} "
        f"({stop_basis}), first target {first_target:.2f} after estimated costs."
    )

    retrieved = dataset.source.retrieved_at or retrieved_at
    evidence: list[EvidenceItem] = []

    def add(
        claim: str,
        claim_type: ClaimType,
        kind: str,
        source_title: str,
        extra: tuple[str, ...] = (),
    ) -> str:
        evidence_id = _evidence_id(claim, setup.symbol, latest.session, kind)
        item = EvidenceItem(
            evidence_id=evidence_id,
            claim=claim,
            claim_type=claim_type,
            source_class=SourceClass.MARKET_DATA,
            source_title=source_title,
            publisher=None,
            url=None,
            published_at=None,
            retrieved_at=retrieved,
            verification_status=VerificationStatus.VERIFIED,
            limitations=limitations + list(extra),
        )
        evidence.append(item)
        return evidence_id

    market_id = add(
        (
            f"{setup.symbol} closed at {close:.2f} on {latest.session.isoformat()} "
            f"with volume {latest.volume}."
        ),
        ClaimType.FACT,
        "fact",
        f"{dataset.source.source_id} OHLCV",
    )

    calc_ids: list[str] = []
    for measurement in setup.measurements:
        if measurement.kind != "calculation" or measurement.value is None:
            continue
        calc_ids.append(
            add(
                f"{measurement.name} = {measurement.value:.4f} ({measurement.method}).",
                ClaimType.CALCULATION,
                "calc:" + measurement.name,
                "SWR0503 deterministic calculation",
            )
        )

    plan_id = add(
        (
            f"Plan for {setup.symbol}: entry {entry_low:.2f}-{entry_high:.2f}, "
            f"stop {stop:.2f} ({stop_basis}), targets "
            + ", ".join(f"{target.label}={target.price:.2f}" for target in targets)
            + f", net reward/risk {net_rr:.2f} after estimated costs."
        ),
        ClaimType.CALCULATION,
        "plan",
        "SWR0503 deterministic calculation",
    )

    cost_id = add(
        (
            f"Estimated round-trip cost {cost_pct:.4f}% of traded value "
            f"({cost_per_share:.2f} per share at reference close) using "
            f"{config.costs.effective_date}."
        ),
        ClaimType.CALCULATION,
        "costs",
        "SWR0503 deterministic calculation",
    )

    evidence_refs = tuple(sorted({market_id, plan_id, cost_id, *calc_ids}))
    candidate_id = "CAND-" + _token(
        setup.setup.value,
        setup.symbol,
        latest.session.isoformat(),
        f"{close:.4f}",
    )

    candidate = Candidate(
        candidate_id=candidate_id,
        symbol=setup.symbol,
        exchange=setup.exchange,
        setup=setup.setup,
        session=latest.session,
        reference_close=close,
        source_id=dataset.source.source_id,
        thesis=thesis,
        counterarguments=_counterarguments(setup.setup),
        entry_low=entry_low,
        entry_high=entry_high,
        entry_trigger=entry_trigger,
        stop=stop,
        stop_rationale=stop_basis,
        targets=targets,
        costs=costs,
        net_reward_risk=net_rr,
        net_risk_per_share=net_risk,
        net_reward_per_share=net_reward,
        holding=holding,
        measurements=setup.measurements,
        evidence_refs=evidence_refs,
        status=CandidateStatus.QUALIFIED,
        limitations=tuple(limitations),
    )
    return _Outcome(
        candidate=candidate,
        evidence=tuple(evidence),
        reason_codes=(),
        detail="",
    )
