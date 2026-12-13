"""Decision assembly: turn analysis into one explicit, defensible decision.

Policy (Phase 1):

1. A failing data validation blocks everything: NO_TRADE, confidence unavailable.
2. A missing or disorderly market context blocks price-specific action: NO_TRADE.
   Observed setups may still be shown as WATCH; no trade plan is produced.
3. With no discovered setups the answer is NO_TRADE ("no qualified opportunity").
4. With setups, the risk engine assesses each one, in order:
   - any risk PASS + approved limits  -> BUY_CANDIDATE
   - any risk DEFER                   -> WAIT
   - all risk FAIL                    -> NO_TRADE
5. `capital_authorized` is ALWAYS false. Even a BUY_CANDIDATE requires human
   approval and manual execution; SWR0503 never places orders or moves capital.

Confidence is never "high" in Phase 1: there is no validated edge, and the risk
limits are unapproved until the user records them.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Mapping, Sequence

from swr0503.analysis.discovery import DiscoveryResult
from swr0503.analysis.evaluate import EvaluationResult
from swr0503.analysis.indicators import pct_return
from swr0503.data.validation import ValidationReport, validate_dataset
from swr0503.decision.models import (
    BenchmarkReading,
    DataQuality,
    DecisionBundle,
    DecisionResult,
    Exclusion,
    MarketAssessment,
    Rejection,
    RiskSummary,
    SourceQuality,
    TradePlan,
)
from swr0503.domain import (
    Candidate,
    CandidateRejection,
    CandidateStatus,
    Confidence,
    DataValidation,
    Dataset,
    Decision,
    Freshness,
    Regime,
    RejectionStage,
    RiskCheckResult,
)
from swr0503.risk.engine import (
    InstrumentContext,
    PortfolioState,
    RiskAssessment,
    RiskConfig,
    assess,
)
from swr0503.risk.limits import RiskLimits


@dataclass(frozen=True)
class DecisionConfig:
    """Explicit, documented thresholds. No hidden scoring."""

    supportive_ratio: float = 2.0
    defensive_ratio: float = 1.5
    disorderly_ratio: float = 3.0
    disorderly_min_declines: int = 5
    min_breadth_sample: int = 5
    benchmark_lookback: int = 20
    max_staleness_days: int = 4
    blocking_regimes: frozenset[Regime] = field(
        default_factory=lambda: frozenset({Regime.DISORDERLY, Regime.INSUFFICIENT_DATA})
    )


DEFAULT_CONFIG = DecisionConfig()


# --- market context -----------------------------------------------------------


def _breadth(dataset: Dataset) -> tuple[int, int, int]:
    """Count close-to-close advances/declines among symbols with 2 sessions."""
    advances = 0
    declines = 0
    comparable = 0
    for rows in dataset.grouped().values():
        ordered = sorted(rows, key=lambda bar: bar.session)
        if len(ordered) < 2:
            continue
        comparable += 1
        previous_close = ordered[-2].close
        latest_close = ordered[-1].close
        if latest_close > previous_close:
            advances += 1
        elif latest_close < previous_close:
            declines += 1
    return advances, declines, comparable


def _classify_regime(
    advances: int, declines: int, config: DecisionConfig
) -> Regime:
    total = advances + declines
    if total == 0:
        return Regime.INSUFFICIENT_DATA
    if (
        declines >= config.disorderly_min_declines
        and declines >= config.disorderly_ratio * advances
    ):
        return Regime.DISORDERLY
    if (
        total >= config.min_breadth_sample
        and advances >= config.supportive_ratio * declines
    ):
        return Regime.SUPPORTIVE
    if declines >= config.defensive_ratio * advances:
        return Regime.DEFENSIVE
    return Regime.MIXED


def _benchmark_reading(
    benchmark: Dataset | None, config: DecisionConfig
) -> BenchmarkReading | None:
    if benchmark is None:
        return None
    rows = sorted(benchmark.bars, key=lambda bar: bar.session)
    closes = [bar.close for bar in rows]
    symbol = rows[-1].symbol if rows else "benchmark"

    lookback: int | None = None
    for candidate in (config.benchmark_lookback, 1):
        if len(closes) >= candidate + 1:
            lookback = candidate
            break

    if lookback is None:
        return BenchmarkReading(
            symbol=symbol,
            return_pct=None,
            lookback_sessions=None,
            measurement="unavailable (fewer than two benchmark sessions)",
        )

    return BenchmarkReading(
        symbol=symbol,
        return_pct=pct_return(closes, lookback),
        lookback_sessions=lookback,
        measurement=f"percentage change over the last {lookback} benchmark sessions",
    )


def assess_market(
    dataset: Dataset,
    *,
    benchmark: Dataset | None = None,
    config: DecisionConfig = DEFAULT_CONFIG,
) -> MarketAssessment:
    """Describe the market regime using only measurements actually available."""
    advances, declines, comparable = _breadth(dataset)
    regime = _classify_regime(advances, declines, config)
    basis = (
        f"close-versus-prior-close breadth across {advances + declines} of "
        f"{len(dataset.grouped())} declared symbols with comparable sessions "
        f"({comparable} had at least two sessions)"
    )

    reading = _benchmark_reading(benchmark, config)
    benchmarks = (reading,) if reading is not None else ()
    benchmark_note = (
        f"Benchmark {reading.symbol} return {reading.return_pct:.2f}% over "
        f"{reading.lookback_sessions} sessions."
        if reading is not None and reading.return_pct is not None
        else "No usable benchmark return was available."
    )
    notes = (
        f"Regime is descriptive, not a forecast. {benchmark_note} "
        "Phase 1 does not assess volatility regime, sector indices, market gaps "
        "or the event calendar, so this context is breadth-only."
    )
    return MarketAssessment(
        regime=regime,
        advances=advances,
        declines=declines,
        basis=basis,
        benchmarks=benchmarks,
        notes=notes,
    )


# --- data quality -------------------------------------------------------------


def _freshness(
    dataset: Dataset, report: ValidationReport, as_of: date, config: DecisionConfig
) -> Freshness:
    last_session = dataset.source.last_session
    if last_session is None:
        return Freshness.UNKNOWN
    age = (as_of - last_session).days
    return Freshness.STALE if age > config.max_staleness_days else Freshness.CURRENT


def _source_quality(
    dataset: Dataset,
    report: ValidationReport,
    as_of: date,
    config: DecisionConfig,
) -> SourceQuality:
    return SourceQuality(
        source_id=dataset.source.source_id,
        kind=dataset.source.kind,
        freshness=_freshness(dataset, report, as_of, config),
        last_session=dataset.source.last_session,
        row_count=dataset.source.row_count,
        validation=report.status,
        warnings=tuple(
            f"{issue.code}: {issue.detail}" for issue in report.warnings
        ),
    )


def build_data_quality(
    dataset: Dataset,
    report: ValidationReport,
    *,
    benchmark: Dataset | None = None,
    benchmark_report: ValidationReport | None = None,
    as_of: date,
    config: DecisionConfig = DEFAULT_CONFIG,
) -> DataQuality:
    sources = [_source_quality(dataset, report, as_of, config)]
    if benchmark is not None:
        if benchmark_report is None:
            benchmark_report = validate_dataset(
                benchmark, as_of=as_of, max_staleness_days=config.max_staleness_days
            )
        sources.append(_source_quality(benchmark, benchmark_report, as_of, config))

    statuses = {source.validation for source in sources}
    if DataValidation.FAIL in statuses:
        overall = DataValidation.FAIL
    elif DataValidation.WARN in statuses:
        overall = DataValidation.WARN
    else:
        overall = DataValidation.PASS
    return DataQuality(sources=tuple(sources), overall=overall)


# --- risk helpers -------------------------------------------------------------


def _derive_instrument(rows: Sequence) -> InstrumentContext:
    """Estimate turnover from OHLCV when no verified metadata is supplied."""
    recent = list(rows)[-20:]
    if not recent:
        return InstrumentContext(
            symbol="",
            sector="Unknown",
            correlation_group="Unknown",
            avg_daily_turnover_inr=0.0,
        )
    average = sum(bar.close * bar.volume for bar in recent) / len(recent)
    return InstrumentContext(
        symbol=recent[-1].symbol,
        sector="Unknown",
        correlation_group="Unknown",
        avg_daily_turnover_inr=average,
    )


def _plan_id(candidate_id: str, outcome: RiskCheckResult) -> str:
    payload = f"{candidate_id}|{outcome.value}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16].upper()
    return "PLAN-" + digest


def _withheld_reason(assessment: RiskAssessment) -> str:
    codes = ", ".join(assessment.veto_codes) or "unspecified"
    if assessment.outcome is RiskCheckResult.DEFER:
        if "risk_limits_unapproved" in assessment.veto_codes:
            return (
                "Risk limits are unapproved; position sizing is withheld by design "
                f"({codes})."
            )
        return f"Risk assessment deferred; position sizing is withheld ({codes})."
    return f"Risk veto ({codes}); no position is authorised."


def _trade_plan(candidate: Candidate, assessment: RiskAssessment) -> TradePlan:
    entry = (candidate.entry_low + candidate.entry_high) / 2.0
    return TradePlan(
        plan_id=_plan_id(candidate.candidate_id, assessment.outcome),
        candidate_id=candidate.candidate_id,
        authorized=assessment.authorized,
        position_size=assessment.position_size,
        withheld_reason=None if assessment.authorized else _withheld_reason(assessment),
        planned_loss_inr=assessment.planned_loss_inr,
        entry=entry,
        stop=candidate.stop,
        targets=tuple(target.price for target in candidate.targets),
        checks=assessment.checks,
        risk_outcome=assessment.outcome,
        sizing_status=assessment.sizing_status,
    )


def _risk_rejection(candidate: Candidate, assessment: RiskAssessment) -> Rejection:
    failures = [
        f"{check.rule}: {check.detail}"
        for check in assessment.checks
        if check.result is not RiskCheckResult.PASS
    ]
    return Rejection(
        symbol=candidate.symbol,
        stage=RejectionStage.RISK,
        reason_codes=assessment.veto_codes,
        detail="; ".join(failures) or "risk assessment did not pass",
    )


def _evaluation_rejection(rejection: CandidateRejection) -> Rejection:
    return Rejection(
        symbol=rejection.symbol,
        stage=RejectionStage.EVALUATE,
        reason_codes=rejection.reason_codes,
        detail=rejection.detail,
    )


def _exclusions(discovery: DiscoveryResult) -> tuple[Exclusion, ...]:
    return tuple(
        Exclusion(
            symbol=skip.symbol,
            reason=f"{skip.reason_code}: {skip.detail}",
        )
        for skip in discovery.skipped
    )


# --- assembly -----------------------------------------------------------------


def _uncertainties(
    dataset: Dataset,
    discovery: DiscoveryResult,
    benchmark: Dataset | None,
    data_quality: DataQuality,
    limits: RiskLimits,
    fallback_symbols: Sequence[str],
    market: MarketAssessment,
) -> tuple[str, ...]:
    notes: list[str] = [
        "Exchange holidays are not bundled; the five-session holding deadline counts weekdays only.",
        "Cost rates are placeholders and must be verified before any real use.",
        "Phase 1 does not assess volatility regime, sector indices, market gaps or the event calendar; "
        "the regime label is breadth-only.",
    ]
    if dataset.source.kind == "fixture":
        notes.insert(
            0,
            "Input is synthetic fixture data. It exercises the pipeline and is not a real market observation.",
        )
    if benchmark is None:
        notes.append(
            "No benchmark dataset was supplied; relative-strength discovery was unavailable and "
            "market context is breadth-only."
        )
    if fallback_symbols:
        notes.append(
            "Sector and correlation metadata were not supplied for "
            + ", ".join(sorted(fallback_symbols))
            + "; concentration checks treated them as 'Unknown'."
        )
    if discovery.coverage_pct < 100.0:
        skipped = ", ".join(
            f"{skip.symbol} ({skip.reason_code})" for skip in discovery.skipped
        )
        notes.append(
            f"Evaluation coverage was {discovery.coverage_pct:.1f}% "
            f"({discovery.evaluated_symbols} of {discovery.declared_symbols} symbols); "
            + (f"skipped: {skipped}." if skipped else "no skipped symbols were recorded.")
        )
    if market.advances + market.declines < DEFAULT_CONFIG.min_breadth_sample:
        notes.append(
            f"Breadth sample is small ({market.advances + market.declines} symbols); "
            "the regime label is weak evidence."
        )
    for warning in data_quality.sources:
        for message in warning.warnings:
            notes.append(f"Data warning ({warning.source_id}): {message}")
    if not limits.is_approved:
        notes.append(
            "Numeric risk limits are unapproved; every candidate is deferred and no position size "
            "is produced."
        )
    return tuple(dict.fromkeys(notes))


def _contradictions(
    market: MarketAssessment,
    data_quality: DataQuality,
    candidates: Sequence[Candidate],
    authorized: int,
) -> tuple[str, ...]:
    items: list[str] = []
    if candidates and data_quality.overall is DataValidation.WARN:
        items.append(
            "Data validation raised warnings while candidates were still evaluated; "
            "treat the result as provisional."
        )
    if authorized and market.regime is Regime.DEFENSIVE:
        items.append(
            "A candidate passed the risk gate while breadth was defensive; "
            "the market context is a headwind, not support."
        )
    return tuple(items)


def _base_reason_codes(dataset: Dataset, market: MarketAssessment) -> set[str]:
    codes: set[str] = set()
    if dataset.source.kind == "fixture":
        codes.add("synthetic_fixture")
    if market.regime is Regime.DEFENSIVE:
        codes.add("market_regime_defensive")
    return codes


def _no_trade(
    *,
    summary: str,
    next_action: str,
    reason_codes: Sequence[str],
    confidence: Confidence = Confidence.LOW,
) -> DecisionResult:
    return DecisionResult(
        overall=Decision.NO_TRADE,
        summary=summary,
        next_action=next_action,
        confidence=confidence,
        capital_authorized=False,
        reason_codes=tuple(sorted(set(reason_codes))),
    )


def _empty_risk_summary(
    limits: RiskLimits, portfolio: PortfolioState, *, reason: str
) -> RiskSummary:
    return RiskSummary(
        limits_status=limits.status,
        vetoes=(),
        capital_inr=portfolio.capital_inr,
        deployed_inr=portfolio.deployed_inr,
        open_risk_inr=None,
        note=reason,
        sizing_status="withheld",
    )


def assemble(
    dataset: Dataset,
    validation: ValidationReport,
    discovery: DiscoveryResult,
    evaluation: EvaluationResult,
    *,
    limits: RiskLimits,
    as_of: date,
    portfolio: PortfolioState | None = None,
    instruments: Mapping[str, InstrumentContext] | None = None,
    benchmark: Dataset | None = None,
    benchmark_validation: ValidationReport | None = None,
    config: DecisionConfig = DEFAULT_CONFIG,
    risk_config: RiskConfig = RiskConfig(),
) -> DecisionBundle:
    """Assemble the final decision from validated, already-computed analysis."""
    portfolio = portfolio or PortfolioState(capital_inr=limits.capital_total_inr)
    data_quality = build_data_quality(
        dataset,
        validation,
        benchmark=benchmark,
        benchmark_report=benchmark_validation,
        as_of=as_of,
        config=config,
    )
    market = assess_market(dataset, benchmark=benchmark, config=config)
    base_codes = _base_reason_codes(dataset, market)
    contradictions = list(_contradictions(market, data_quality, evaluation.candidates, 0))
    fallback_symbols: list[str] = []

    # 1. Data failure: abstain before any risk work.
    if data_quality.overall is DataValidation.FAIL:
        failure_codes = sorted({issue.code for issue in validation.failures})
        if benchmark_validation is not None:
            failure_codes += sorted(
                {issue.code for issue in benchmark_validation.failures}
            )
        reason_codes = base_codes | {"data_validation_failed", *failure_codes}
        decision = _no_trade(
            summary=(
                "No trade: decision-critical data failed validation ("
                + ", ".join(sorted(set(failure_codes)))
                + "). No candidate was evaluated for action."
            ),
            next_action="Repair or replace the data source, then re-run the research pipeline.",
            reason_codes=sorted(reason_codes),
            confidence=Confidence.UNAVAILABLE,
        )
        uncertainties = _uncertainties(
            dataset,
            discovery,
            benchmark,
            data_quality,
            limits,
            fallback_symbols,
            market,
        )
        return DecisionBundle(
            market=market,
            decision=decision,
            opportunities=(),
            rejected=tuple(
                _evaluation_rejection(item) for item in evaluation.rejected
            ),
            trade_plans=(),
            risk=_empty_risk_summary(
                limits,
                portfolio,
                reason="Data validation failed; the risk gate was not run.",
            ),
            evidence=evaluation.evidence,
            contradictions=tuple(contradictions),
            uncertainties=uncertainties,
            data_quality=data_quality,
            next_actions=(
                "Fix the data source; do not act on this run.",
                "SWR0503 is decision-support only and never executes trades.",
            ),
            excluded=_exclusions(discovery),
            declared_symbols=discovery.declared_symbols,
            evaluated_symbols=discovery.evaluated_symbols,
            coverage_pct=discovery.coverage_pct,
        )

    # 2. Market context unavailable or disorderly: no price-specific action.
    if market.regime in config.blocking_regimes:
        reason = (
            "market_context_unavailable"
            if market.regime is Regime.INSUFFICIENT_DATA
            else "market_regime_disorderly"
        )
        decision = _no_trade(
            summary=(
                f"No trade: market context is {market.regime.value.replace('_', ' ')}; "
                "no price-specific recommendation is justified."
            ),
            next_action=(
                "Wait for a defined, non-disorderly market context and re-run with more complete data."
            ),
            reason_codes=sorted(base_codes | {reason}),
        )
        watch = tuple(
            replace(candidate, status=CandidateStatus.WATCH)
            for candidate in evaluation.candidates
        )
        uncertainties = _uncertainties(
            dataset,
            discovery,
            benchmark,
            data_quality,
            limits,
            fallback_symbols,
            market,
        )
        return DecisionBundle(
            market=market,
            decision=decision,
            opportunities=watch,
            rejected=tuple(
                _evaluation_rejection(item) for item in evaluation.rejected
            ),
            trade_plans=(),
            risk=_empty_risk_summary(
                limits,
                portfolio,
                reason="Market context blocked action; the risk gate was not run.",
            ),
            evidence=evaluation.evidence,
            contradictions=tuple(contradictions),
            uncertainties=uncertainties,
            data_quality=data_quality,
            next_actions=(
                "Take no action on this run.",
                "Supplying a usable benchmark and a broader universe improves the market context.",
            ),
            excluded=_exclusions(discovery),
            declared_symbols=discovery.declared_symbols,
            evaluated_symbols=discovery.evaluated_symbols,
            coverage_pct=discovery.coverage_pct,
        )

    # 3. No discovered setups.
    if not evaluation.candidates:
        detail = (
            f"{discovery.evaluated_symbols} symbol(s) were evaluated; no setup met the "
            "baseline discovery criteria."
        )
        decision = _no_trade(
            summary=f"No trade: {detail}",
            next_action="Take no action; re-run when new sessions produce a valid setup.",
            reason_codes=sorted(base_codes | {"no_qualified_opportunity"}),
        )
        uncertainties = _uncertainties(
            dataset,
            discovery,
            benchmark,
            data_quality,
            limits,
            fallback_symbols,
            market,
        )
        return DecisionBundle(
            market=market,
            decision=decision,
            opportunities=(),
            rejected=tuple(
                _evaluation_rejection(item) for item in evaluation.rejected
            ),
            trade_plans=(),
            risk=_empty_risk_summary(
                limits,
                portfolio,
                reason="No candidate reached the risk gate.",
            ),
            evidence=evaluation.evidence,
            contradictions=tuple(contradictions),
            uncertainties=uncertainties,
            data_quality=data_quality,
            next_actions=(
                "Take no action on this run.",
                "Monitor the declared universe for a new baseline setup.",
            ),
            excluded=_exclusions(discovery),
            declared_symbols=discovery.declared_symbols,
            evaluated_symbols=discovery.evaluated_symbols,
            coverage_pct=discovery.coverage_pct,
        )

    # 4. Run the risk gate for every evaluated candidate.
    grouped = dataset.grouped()
    provided = instruments or {}
    assessments: list[tuple[Candidate, RiskAssessment]] = []
    for candidate in evaluation.candidates:
        instrument = provided.get(candidate.symbol)
        if instrument is None:
            instrument = _derive_instrument(
                sorted(grouped[candidate.symbol], key=lambda bar: bar.session)
            )
            fallback_symbols.append(candidate.symbol)
        assessment = assess(
            candidate,
            limits,
            portfolio,
            instrument,
            risk_config,
        )
        assessments.append((candidate, assessment))

    passed = [(c, a) for c, a in assessments if a.outcome is RiskCheckResult.PASS]
    deferred = [(c, a) for c, a in assessments if a.outcome is RiskCheckResult.DEFER]
    failed = [(c, a) for c, a in assessments if a.outcome is RiskCheckResult.FAIL]

    opportunities = tuple(
        replace(
            candidate,
            status=(
                CandidateStatus.QUALIFIED
                if assessment.outcome is RiskCheckResult.PASS
                else CandidateStatus.DEFERRED
            ),
        )
        for candidate, assessment in (*passed, *deferred)
    )
    trade_plans = tuple(
        _trade_plan(candidate, assessment) for candidate, assessment in assessments
    )
    rejected = [_evaluation_rejection(item) for item in evaluation.rejected]
    rejected.extend(_risk_rejection(candidate, assessment) for candidate, assessment in failed)

    vetoes: list[tuple[str, str]] = []
    for _, assessment in assessments:
        for check in assessment.checks:
            if check.result is not RiskCheckResult.PASS:
                vetoes.append((check.rule, assessment.candidate_id))
    vetoes = sorted(set(vetoes), key=lambda item: (item[1], item[0]))

    sizing_status = (
        "computed"
        if any(assessment.sizing_status == "computed" for _, assessment in assessments)
        else "withheld"
    )
    risk_note = (
        f"Risk limits version {limits.version} approved by {limits.approved_by} at "
        f"{limits.approved_at}. Sizes are risk-approved for human review, not execution."
        if limits.is_approved
        else "Risk limits are unapproved; every candidate is deferred and sizing is withheld."
    )
    risk = RiskSummary(
        limits_status=limits.status,
        vetoes=tuple(vetoes),
        capital_inr=portfolio.capital_inr,
        deployed_inr=portfolio.deployed_inr,
        open_risk_inr=portfolio.open_risk_inr,
        note=risk_note,
        sizing_status=sizing_status,
    )

    uncertainties = _uncertainties(
        dataset,
        discovery,
        benchmark,
        data_quality,
        limits,
        fallback_symbols,
        market,
    )
    contradictions = list(
        _contradictions(market, data_quality, evaluation.candidates, len(passed))
    )

    if passed:
        codes = base_codes | {"risk_approved"}
        summary = (
            f"Buy candidate: {len(passed)} of {len(assessments)} evaluated candidate(s) "
            "passed the risk gate. Human approval and manual execution remain necessary; "
            "SWR0503 places no orders."
        )
        next_action = (
            "Review the risk-approved plan. Any order must be placed manually after human approval."
        )
        confidence = _moderate_or_low(
            dataset, data_quality, benchmark, market, coverage=discovery.coverage_pct
        )
        decision = DecisionResult(
            overall=Decision.BUY_CANDIDATE,
            summary=summary,
            next_action=next_action,
            confidence=confidence,
            capital_authorized=False,
            reason_codes=tuple(sorted(codes)),
        )
    elif deferred:
        codes = base_codes | {"risk_deferred"}
        for _, assessment in deferred:
            codes.update(assessment.veto_codes)
        decision = DecisionResult(
            overall=Decision.WAIT,
            summary=(
                f"Wait: {len(deferred)} analysis-qualified candidate(s) were deferred by the "
                "risk gate, so no position size is authorised."
            ),
            next_action=(
                "Approve numeric risk limits and record the approver and timestamp before any "
                "sizing; otherwise wait."
            ),
            confidence=Confidence.LOW,
            capital_authorized=False,
            reason_codes=tuple(sorted(codes)),
        )
    else:
        codes = base_codes | {"risk_vetoed_all"}
        for _, assessment in failed:
            codes.update(assessment.veto_codes)
        decision = _no_trade(
            summary=(
                f"No trade: all {len(failed)} evaluated candidate(s) were vetoed by the risk gate."
            ),
            next_action="Do not trade; review the veto reasons before re-running.",
            reason_codes=sorted(codes),
        )

    if dataset.source.kind == "fixture":
        decision = replace(
            decision,
            summary="SYNTHETIC FIXTURE DATA - " + decision.summary,
        )

    next_actions = [
        decision.next_action,
        "SWR0503 is decision-support only; it never executes trades or moves capital.",
    ]
    if not limits.is_approved:
        next_actions.append(
            "Risk limits remain unapproved; no live position sizing is permitted."
        )
    if benchmark is None:
        next_actions.append(
            "Supply a benchmark dataset to enable relative-strength discovery and richer context."
        )

    return DecisionBundle(
        market=market,
        decision=decision,
        opportunities=opportunities,
        rejected=tuple(sorted(rejected, key=lambda item: (item.symbol, item.stage.value))),
        trade_plans=trade_plans,
        risk=risk,
        evidence=evaluation.evidence,
        contradictions=tuple(contradictions),
        uncertainties=uncertainties,
        data_quality=data_quality,
        next_actions=tuple(next_actions),
        excluded=_exclusions(discovery),
        declared_symbols=discovery.declared_symbols,
        evaluated_symbols=discovery.evaluated_symbols,
        coverage_pct=discovery.coverage_pct,
    )


def _moderate_or_low(
    dataset: Dataset,
    data_quality: DataQuality,
    benchmark: Dataset | None,
    market: MarketAssessment,
    *,
    coverage: float,
) -> Confidence:
    """High confidence is not available in Phase 1 by policy."""
    if (
        dataset.source.kind == "fixture"
        or data_quality.overall is not DataValidation.PASS
        or benchmark is None
        or coverage < 100.0
        or market.advances + market.declines < DEFAULT_CONFIG.min_breadth_sample
    ):
        return Confidence.LOW
    return Confidence.MODERATE
