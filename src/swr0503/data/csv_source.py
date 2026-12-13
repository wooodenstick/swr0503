"""CSV OHLCV provider.

Reads a documented canonical CSV, and also accepts common NSE bhavcopy header
aliases so a free end-of-day bhavcopy file can be used directly. Parsing is
strict: malformed rows raise DataFormatError rather than being silently fixed.

Canonical columns (case/underscore/space-insensitive):
    symbol, exchange, date, open, high, low, close, volume, [series]

Accepted aliases are listed in _ALIASES. Comment lines beginning with '#' and
blank lines are ignored. Prices may contain thousands separators.
"""

from __future__ import annotations

import csv
import math
from datetime import date, datetime
from pathlib import Path

from swr0503.data.base import DataFormatError
from swr0503.domain import Bar, Dataset, Exchange, SourceMeta

_REQUIRED = ("symbol", "date", "open", "high", "low", "close", "volume")

_ALIASES: dict[str, set[str]] = {
    "symbol": {"symbol", "tckrsymb", "ticker", "nsecode"},
    "exchange": {"exchange", "exch"},
    "date": {"date", "traddt", "bizdt", "date1", "timestamp"},
    "open": {"open", "openprice", "opnpric"},
    "high": {"high", "highprice", "hghpric"},
    "low": {"low", "lowprice", "lwpric"},
    "close": {"close", "closeprice", "clspric"},
    "volume": {"volume", "ttltrdvol", "ttltrdqnty", "ttltradgvol"},
    "series": {"series", "sctysrs"},
}

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%Y/%m/%d",
)


def _normalize(name: str) -> str:
    return "".join(ch for ch in name.strip().lower() if ch.isalnum())


def _read_table(path: Path) -> tuple[list[str], list[tuple[int, list[str]]]]:
    if not path.is_file():
        raise DataFormatError(f"file not found: {path}")

    kept: list[tuple[int, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for lineno, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            kept.append((lineno, line))

    if not kept:
        raise DataFormatError(f"no data rows in {path.name}")

    try:
        rows = list(csv.reader([line for _, line in kept]))
    except csv.Error as exc:  # pragma: no cover - csv rarely raises here
        raise DataFormatError(f"malformed CSV in {path.name}: {exc}") from exc

    header = [cell.strip() for cell in rows[0]]
    body: list[tuple[int, list[str]]] = []
    for offset, row in enumerate(rows[1:], start=1):
        if not any(cell.strip() for cell in row):
            continue
        body.append((kept[offset][0], row))
    return header, body


def _resolve_columns(header: list[str]) -> dict[str, int]:
    normalized = [_normalize(name) for name in header]
    index: dict[str, int] = {}
    for canonical, aliases in _ALIASES.items():
        wanted = {_normalize(alias) for alias in aliases}
        for position, name in enumerate(normalized):
            if name in wanted:
                index[canonical] = position
                break
    missing = [name for name in _REQUIRED if name not in index]
    if missing:
        raise DataFormatError(
            "missing required column(s): " + ", ".join(missing) + f"; header={header}"
        )
    return index


def parse_session(value: str, lineno: int) -> date:
    text = value.strip()
    if not text:
        raise DataFormatError(f"line {lineno}: empty date")
    # Tolerate a full ISO datetime by taking the date component.
    if "T" in text:
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise DataFormatError(f"line {lineno}: unrecognised date {value!r}")


def _parse_float(value: str, field: str, lineno: int, symbol: str) -> float:
    text = value.strip().replace(",", "")
    if text in {"", "-", "NA", "N/A", "null", "None"}:
        raise DataFormatError(f"line {lineno} ({symbol}): missing {field}")
    try:
        number = float(text)
    except ValueError as exc:
        raise DataFormatError(f"line {lineno} ({symbol}): invalid {field} {value!r}") from exc
    if not math.isfinite(number):
        raise DataFormatError(f"line {lineno} ({symbol}): non-finite {field} {value!r}")
    return number


def _parse_int(value: str, field: str, lineno: int, symbol: str) -> int:
    number = _parse_float(value, field, lineno, symbol)
    if number != int(number):
        raise DataFormatError(f"line {lineno} ({symbol}): non-integer {field} {value!r}")
    if number < 0:
        raise DataFormatError(f"line {lineno} ({symbol}): negative {field} {value!r}")
    return int(number)


def load_bars(
    path: str | Path,
    *,
    exchange: Exchange = Exchange.NSE,
    source_id: str | None = None,
    kind: str = "csv",
    description: str = "",
    retrieved_at: datetime | None = None,
) -> Dataset:
    path = Path(path)
    header, body = _read_table(path)
    cols = _resolve_columns(header)

    def cell(row: list[str], key: str) -> str:
        position = cols.get(key)
        if position is None or position >= len(row):
            return ""
        return row[position].strip()

    bars: list[Bar] = []
    for lineno, row in body:
        symbol = cell(row, "symbol")
        if not symbol:
            raise DataFormatError(f"line {lineno}: empty symbol")
        session = parse_session(cell(row, "date"), lineno)
        open_ = _parse_float(cell(row, "open"), "open", lineno, symbol)
        high = _parse_float(cell(row, "high"), "high", lineno, symbol)
        low = _parse_float(cell(row, "low"), "low", lineno, symbol)
        close = _parse_float(cell(row, "close"), "close", lineno, symbol)
        volume = _parse_int(cell(row, "volume"), "volume", lineno, symbol)

        exchange_text = cell(row, "exchange")
        if exchange_text:
            try:
                bar_exchange = Exchange(exchange_text.upper())
            except ValueError as exc:
                raise DataFormatError(
                    f"line {lineno} ({symbol}): unsupported exchange {exchange_text!r}"
                ) from exc
        else:
            bar_exchange = exchange

        series = cell(row, "series") or None
        bars.append(
            Bar(
                symbol=symbol,
                exchange=bar_exchange,
                session=session,
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=volume,
                series=series,
            )
        )

    bars.sort(key=lambda bar: (bar.symbol, bar.session))
    sessions = [bar.session for bar in bars]
    meta = SourceMeta(
        source_id=source_id or path.stem,
        kind=kind,
        description=description or str(path),
        retrieved_at=retrieved_at,
        first_session=min(sessions) if sessions else None,
        last_session=max(sessions) if sessions else None,
        row_count=len(bars),
    )
    return Dataset(source=meta, bars=tuple(bars))


class CsvDataSource:
    """Replaceable DataSource implementation backed by a documented CSV."""

    def __init__(
        self,
        path: str | Path,
        *,
        exchange: Exchange = Exchange.NSE,
        source_id: str | None = None,
        retrieved_at: datetime | None = None,
    ) -> None:
        self._path = Path(path)
        self._exchange = exchange
        self._source_id = source_id
        self._retrieved_at = retrieved_at

    def load(self) -> Dataset:
        return load_bars(
            self._path,
            exchange=self._exchange,
            source_id=self._source_id,
            kind="csv",
            retrieved_at=self._retrieved_at,
        )
