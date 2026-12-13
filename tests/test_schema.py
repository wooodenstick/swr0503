"""Stage 2: the canonical report schema is pinned and enforced."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from swr0503.domain import SCHEMA_VERSION
from swr0503.report.schema_validate import (
    SchemaValidationError,
    load_schema,
    make_validator,
    validate_report,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load_valid_sample() -> dict:
    return json.loads((FIXTURES / "sample_report_valid.json").read_text(encoding="utf-8"))


def test_schema_version_constant_matches_schema():
    schema = load_schema()
    assert schema["properties"]["schema_version"]["const"] == SCHEMA_VERSION


def test_schema_is_a_valid_draft_2020_12_schema():
    make_validator().check_schema(load_schema())


def test_valid_sample_passes():
    validate_report(load_valid_sample())


def test_unknown_decision_label_is_rejected():
    document = copy.deepcopy(load_valid_sample())
    document["decision"]["overall"] = "MAYBE"
    with pytest.raises(SchemaValidationError):
        validate_report(document)


def test_missing_required_section_is_rejected():
    document = copy.deepcopy(load_valid_sample())
    del document["risk"]
    with pytest.raises(SchemaValidationError):
        validate_report(document)


def test_unexpected_top_level_field_is_rejected():
    document = copy.deepcopy(load_valid_sample())
    document["surprise"] = True
    with pytest.raises(SchemaValidationError):
        validate_report(document)


def test_unauthorized_trade_plan_without_withheld_reason_is_allowed_shape():
    """A trade plan may have no withheld_reason only if authorized is true.

    Schema allows null withheld_reason structurally; this documents the current
    contract boundary: semantic checks (authorized => size present) belong to the
    risk engine, not the JSON Schema.
    """
    document = copy.deepcopy(load_valid_sample())
    document["trade_plans"].append(
        {
            "plan_id": "PLAN-001",
            "candidate_id": "CAND-001",
            "authorized": False,
            "position_size": None,
            "withheld_reason": "risk limits unapproved",
            "planned_loss_inr": None,
            "entry": 100.0,
            "stop": 95.0,
            "targets": [110.0],
            "risk_report": {
                "checks": [
                    {"rule": "max_planned_loss_per_trade", "result": "defer", "detail": "unapproved"}
                ]
            },
        }
    )
    validate_report(document)
