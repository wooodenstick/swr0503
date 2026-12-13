"""Data-source abstraction and shared error type."""

from __future__ import annotations

from typing import Protocol

from swr0503.domain import Dataset


class DataFormatError(ValueError):
    """Raised when an input file cannot be parsed as documented OHLCV."""


class DataSource(Protocol):
    """A replaceable provider of OHLCV bars.

    Implementations must return a Dataset whose `source` metadata is accurate.
    Phase 1 ships CSV and fixture providers; a live feed can implement the same
    protocol without touching the rest of the pipeline.
    """

    def load(self) -> Dataset: ...
