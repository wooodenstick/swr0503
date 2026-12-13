"""Validate a report document against the canonical JSON Schema.

This is a hard gate: a report that does not validate against the versioned
schema must never be written to disk or shown to the user.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "report.schema.json"


class SchemaValidationError(ValueError):
    """Raised when a report document violates the canonical schema."""


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def make_validator() -> Draft202012Validator:
    return Draft202012Validator(load_schema())


def validate_report(document: dict[str, Any]) -> None:
    """Raise SchemaValidationError if `document` is not a valid SWR0503 report."""
    errors = sorted(
        make_validator().iter_errors(document),
        key=lambda err: [str(part) for part in err.path],
    )
    if not errors:
        return
    first = errors[0]
    location = "/".join(str(part) for part in first.path) or "<root>"
    raise SchemaValidationError(
        f"{len(errors)} schema error(s); first at {location}: {first.message}"
    )
