"""Explicitly fictional fixture provider.

Fixtures exist only for tests and reproducible sample runs. To prevent a fixture
ever being mistaken for real market data, the file name MUST contain the marker
"FICTIONAL" (case-insensitive) or loading fails.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from swr0503.data.base import DataFormatError
from swr0503.data.csv_source import load_bars
from swr0503.domain import Dataset, Exchange

FIXTURE_MARKER = "FICTIONAL"


class FixtureDataSource:
    def __init__(
        self,
        path: str | Path,
        *,
        exchange: Exchange = Exchange.NSE,
        retrieved_at: datetime | None = None,
    ) -> None:
        self._path = Path(path)
        self._exchange = exchange
        self._retrieved_at = retrieved_at

    def load(self) -> Dataset:
        path = self._path
        if FIXTURE_MARKER not in path.name.upper():
            raise DataFormatError(
                f"refusing to load {path.name!r} as a fixture: the file name must "
                f"contain {FIXTURE_MARKER!r} so synthetic data is never mistaken for real data"
            )
        return load_bars(
            path,
            exchange=self._exchange,
            source_id=f"FIXTURE:{path.stem}",
            kind="fixture",
            description=f"fictional fixture: {path.name}",
            retrieved_at=self._retrieved_at,
        )
