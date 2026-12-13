"""Build the canonical report document from a decision bundle.

This module owns the mapping from internal value objects to the versioned JSON
Schema. `build_report` validates the finished document against the schema before
returning it, so an invalid report cannot leave this layer.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from swr0503.decision.models import DecisionBundle
from swr0503.domain import (
    SCHEMA_VERSION,
    TOOL_VERSION,
    Candidate,
    EvidenceItem,
    Mode,
)
from swr0503.report.schema_validate import validate_report

REPORT_ID_PATTERN = re.compile(r"^SWR-RPT-(\d{8})-(\d{4})$")
INPUT_HASH_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


@dataclass(frozen=True)
class RunMeta:
    started_at: datetime
    completed_at: datetime
    as_of: date
    input_hash: str
    universe_id: str
    timezone: str = "Asia/Kolkata"
    mode: Mode = Mode.RESEARCH


def make_report_id(as_of: date, sequence: int) -> str:
    if not 1 <= sequence <= 9999:
        raise ValueError("report sequence must be between 1 and 9999")
    return f"SWR-RPT-{as_of.strftime('%Y%m%d')}-{sequence:04d}"


def next_report_id(out_dir: str | Path, as_of: date) -> str:
    """Return the next unused report ID for `as_of` in `out_dir`."""
    directory = Path(out_dir)
    prefix = f"SWR-RPT-{as_of.strftime('%Y%m%d')}-"
    used: list[int] = []
    if directory.is_dir():
        for path in directory.iterdir():
            if not path.is_file() or not path.name.startswith(prefix):
                continue
            suffix = path.stem[len(prefix) :]
            if suffix.isdigit() and len(suffix) == 4:
                used.append(int(suffix))
    sequence = (max(used) + 1) if used else 1
    if sequence > 9999:
        raise ValueError("no report IDs remain for this date")
    return make_report_id(as_of, sequence)


def _check_run_meta(run: RunMeta, report_id: str) -> None:
    if run.started_at.tzinfo is None or run.completed_at.tzinfo is None:
        raise ValueError("run timestamps must be timezone-aware")
    if run.completed_at < run.started_at:
        raise ValueError("completed_at cannot be earlier than started_at")
    if not INPUT_HASH_PATTERN.match(run.input_hash):
        raise ValueError("input_hash must look like sha256:<64 lowercase hex characters>")
    if not run.timezone.strip():
        raise ValueError("run timezone must not be empty")
    match = REPORT_ID_PATTERN.match(report_id)
    if match is None:
        raise ValueError("report_id must look like SWR-RPT-YYYYMMDD-NNNN")
    if match.group(1) != run.as_of.strftime("%Y%m%d"):
        raise ValueError("report_id date does not match run.as_of")


def _candidate(candidate: Candidate) -> dict[str, Any]:
    return {
        "candidate_id": candidate.candidate_id,
        "symbol": candidate.symbol,
        "exchange": candidate.exchange.value,
        "reference_price": {
            "value": candidate.reference_close,
            "currency": "INR",
            "as_of": candidate.session.isoformat(),
            "source_id": candidate.source_id,
        },
        "setup": {"type": candidate.setup.value},
        "measurements": [
            {
                "name": measurement.name,
                "value": measurement.value,
                "kind": measurement.kind,
                "method": measurement.method,
            }
            for measurement in candidate.measurements
        ],
        "thesis": candidate.thesis,
        "counterarguments": list(candidate.counterarguments),
        "entry": {
            "trigger": candidate.entry_trigger,
            "range": {"low": candidate.entry_low, "high": candidate.entry_high},
        },
        "invalidation": {
            "stop": candidate.stop,
            "rationale": candidate.stop_rationale,
        },
        "targets": [
            {
                "label": target.label,
                "price": target.price,
                "scenario": target.scenario,
            }
            for target in candidate.targets
        ],
        "costs": {
            "assumptions": candidate.costs.assumptions,
            "effective_date": candidate.costs.effective_date,
            "total_est": candidate.costs.total_pct,
        },
        "net_reward_risk": {
            "value": candidate.net_reward_risk,
            "basis": (
                "Net of estimated round-trip costs using the first target scenario; "
                "not a forecast."
            ),
        },
        "holding": {
            "max_sessions": candidate.holding.max_sessions,
            "exit_deadline": candidate.holding.exit_deadline.isoformat(),
        },
        "evidence_refs": list(candidate.evidence_refs),
        "status": candidate.status.value,
        "limitations": list(candidate.limitations),
    }


def _evidence(item: EvidenceItem) -> dict[str, Any]:
    return {
        "evidence_id": item.evidence_id,
        "claim": item.claim,
        "claim_type": item.claim_type.value,
        "source_class": item.source_class.value,
        "source_title": item.source_title,
        "publisher": item.publisher,
        "url": item.url,
        "published_at": item.published_at,
        "retrieved_at": item.retrieved_at.isoformat(),
        "verification_status": item.verification_status.value,
        "limitations": list(item.limitations),
    }


def build_report(
    bundle: DecisionBundle,
    *,
    run: RunMeta,
    report_id: str,
) -> dict[str, Any]:
    """Map a bundle to the canonical schema and validate it before returning."""
    _check_run_meta(run, report_id)

    known_evidence = {item.evidence_id for item in bundle.evidence}
    for candidate in bundle.opportunities:
        missing = set(candidate.evidence_refs) - known_evidence
        if missing:
            raise ValueError(
                f"candidate {candidate.candidate_id} references unknown evidence: "
                + ", ".join(sorted(missing))
            )

    document: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "report_id": report_id,
        "run": {
            "started_at": run.started_at.isoformat(),
            "completed_at": run.completed_at.isoformat(),
            "as_of": run.as_of.isoformat(),
            "timezone": run.timezone,
            "tool_version": TOOL_VERSION,
            "mode": run.mode.value,
            "input_hash": run.input_hash,
            "universe": {
                "id": run.universe_id,
                "declared": bundle.declared_symbols,
                "evaluated": bundle.evaluated_symbols,
                "excluded": [
                    {"symbol": exclusion.symbol, "reason": exclusion.reason}
                    for exclusion in bundle.excluded
                ],
            },
        },
        "market_assessment": {
            "regime": bundle.market.regime.value,
            "breadth": {
                "advances": bundle.market.advances,
                "declines": bundle.market.declines,
                "basis": bundle.market.basis,
            },
            "benchmarks": [
                {
                    "symbol": reading.symbol,
                    "return_pct": reading.return_pct,
                    "measurement": {
                        "name": "return",
                        "lookback_sessions": reading.lookback_sessions,
                        "method": reading.measurement,
                    },
                }
                for reading in bundle.market.benchmarks
            ],
            "notes": bundle.market.notes,
        },
        "decision": {
            "overall": bundle.decision.overall.value,
            "summary": bundle.decision.summary,
            "next_action": bundle.decision.next_action,
            "confidence": bundle.decision.confidence.value,
            "capital_authorized": bundle.decision.capital_authorized,
            "reason_codes": list(bundle.decision.reason_codes),
        },
        "opportunities": [_candidate(candidate) for candidate in bundle.opportunities],
        "rejected": [
            {
                "symbol": rejection.symbol,
                "stage": rejection.stage.value,
                "reason_codes": list(rejection.reason_codes),
                "detail": rejection.detail,
            }
            for rejection in bundle.rejected
        ],
        "trade_plans": [
            {
                "plan_id": plan.plan_id,
                "candidate_id": plan.candidate_id,
                "authorized": plan.authorized,
                "position_size": plan.position_size,
                "withheld_reason": plan.withheld_reason,
                "planned_loss_inr": plan.planned_loss_inr,
                "entry": plan.entry,
                "stop": plan.stop,
                "targets": list(plan.targets),
                "risk_report": {
                    "checks": [
                        {
                            "rule": check.rule,
                            "result": check.result.value,
                            "detail": check.detail,
                        }
                        for check in plan.checks
                    ]
                },
            }
            for plan in bundle.trade_plans
        ],
        "risk": {
            "limits_status": bundle.risk.limits_status,
            "vetoes": [
                {"code": code, "scope": scope} for code, scope in bundle.risk.vetoes
            ],
            "portfolio": {
                "capital_inr": bundle.risk.capital_inr,
                "deployed_inr": bundle.risk.deployed_inr,
                "open_risk_inr": bundle.risk.open_risk_inr,
                "note": bundle.risk.note,
            },
            "sizing_status": bundle.risk.sizing_status,
        },
        "evidence": [_evidence(item) for item in bundle.evidence],
        "contradictions": list(bundle.contradictions),
        "uncertainties": list(bundle.uncertainties),
        "data_quality": {
            "sources": [
                {
                    "source_id": source.source_id,
                    "kind": source.kind,
                    "freshness": source.freshness.value,
                    "last_session": (
                        source.last_session.isoformat() if source.last_session else None
                    ),
                    "row_count": source.row_count,
                    "validation": source.validation.value,
                    "warnings": list(source.warnings),
                }
                for source in bundle.data_quality.sources
            ],
            "overall": bundle.data_quality.overall.value,
        },
        "next_actions": list(bundle.next_actions),
    }

    validate_report(document)
    return document


def render_json(document: dict[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"
