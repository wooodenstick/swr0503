"""Stage 3: CSV and fixture data sources parse strictly and track provenance."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from swr0503.data.base import DataFormatError
from swr0503.data.csv_source import load_bars, parse_session
from swr0503.data.fixture_source import FixtureDataSource
from swr0503.domain import Exchange

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_CSV = REPO_ROOT / "data" / "fixtures" / "ohlcv_FICTIONAL_2025-01.csv"
HEADER = "symbol,exchange,date,open,high,low,close,volume"


def write_csv(tmp_path: Path, body: str, *, header: str = HEADER) -> Path:
    path = tmp_path / "input.csv"
    path.write_text(header + "\n" + body, encoding="utf-8")
    return path


def test_loads_fixture_with_metadata():
    dataset = FixtureDataSource(FIXTURE_CSV).load()
    assert dataset.source.kind == "fixture"
    assert dataset.source.source_id.startswith("FIXTURE:")
    assert dataset.source.row_count == 18
    assert dataset.source.first_session == date(2025, 1, 6)
    assert dataset.source.last_session == date(2025, 1, 13)
    assert set(dataset.symbols()) == {"AAA", "BBB", "CCC"}


def test_bars_are_sorted_and_typed():
    dataset = FixtureDataSource(FIXTURE_CSV).load()
    keys = [(bar.symbol, bar.session) for bar in dataset.bars]
    assert keys == sorted(keys)
    first = dataset.bars[0]
    assert (first.symbol, first.session) == ("AAA", date(2025, 1, 6))
    assert isinstance(first.volume, int)
    assert first.exchange is Exchange.NSE


def test_accepts_nse_bhavcopy_aliases(tmp_path):
    path = tmp_path / "bhav.csv"
    path.write_text(
        "TckrSymb,TradDt,OpnPric,HghPric,LwPric,ClsPric,TtlTrdVol\n"
        "X,2025-01-06,10,11,9.5,10.5,\"1,000\"\n",
        encoding="utf-8",
    )
    dataset = load_bars(path)
    bar = dataset.bars[0]
    assert (bar.symbol, bar.open, bar.close, bar.volume) == ("X", 10.0, 10.5, 1000)


def test_comment_and_blank_lines_are_ignored(tmp_path):
    path = tmp_path / "input.csv"
    path.write_text(
        "# a comment\n\n"
        + HEADER
        + "\nX,NSE,2025-01-06,10,11,9,10,1000\n\n# trailing\n",
        encoding="utf-8",
    )
    dataset = load_bars(path)
    assert len(dataset.bars) == 1


def test_missing_required_column_raises(tmp_path):
    path = write_csv(
        tmp_path,
        "X,NSE,2025-01-06,10,11,9,10\n",
        header="symbol,exchange,date,open,high,low,close",
    )
    with pytest.raises(DataFormatError, match="missing required column"):
        load_bars(path)


def test_bad_numeric_value_raises(tmp_path):
    path = write_csv(tmp_path, "X,NSE,2025-01-06,10,11,9,10,abc\n")
    with pytest.raises(DataFormatError, match="invalid volume"):
        load_bars(path)


def test_bad_date_value_raises(tmp_path):
    path = write_csv(tmp_path, "X,NSE,not-a-date,10,11,9,10,1000\n")
    with pytest.raises(DataFormatError, match="unrecognised date"):
        load_bars(path)


def test_empty_symbol_raises(tmp_path):
    path = write_csv(tmp_path, ",NSE,2025-01-06,10,11,9,10,1000\n")
    with pytest.raises(DataFormatError, match="empty symbol"):
        load_bars(path)


def test_unsupported_exchange_raises(tmp_path):
    path = write_csv(tmp_path, "X,NYSE,2025-01-06,10,11,9,10,1000\n")
    with pytest.raises(DataFormatError, match="unsupported exchange"):
        load_bars(path)


def test_fixture_marker_is_enforced(tmp_path):
    path = tmp_path / "ohlcv_2025-01.csv"
    path.write_text(HEADER + "\nX,NSE,2025-01-06,10,11,9,10,1000\n", encoding="utf-8")
    with pytest.raises(DataFormatError, match="FICTIONAL"):
        FixtureDataSource(path).load()


def test_parse_session_formats():
    assert parse_session("2025-01-15", 1) == date(2025, 1, 15)
    assert parse_session("15-01-2025", 1) == date(2025, 1, 15)
    assert parse_session("15/01/2025", 1) == date(2025, 1, 15)
    assert parse_session("15-Jan-2025", 1) == date(2025, 1, 15)
    assert parse_session("2025-01-15T15:30:00+05:30", 1) == date(2025, 1, 15)
