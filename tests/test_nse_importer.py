"""Unit tests for the optional free NSE bhavcopy importer."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import import_nse_bhavcopy as importer  # noqa: E402


def row(symbol: str, session: str, close: float, volume: int = 1000) -> dict:
    return {
        "symbol": symbol,
        "exchange": "NSE",
        "date": session,
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": volume,
        "series": "EQ",
    }


def test_bonus_parser():
    assert importer._parse_corporate_action("Bonus 1:1") == (0.5, "bonus")
    factor, kind = importer._parse_corporate_action("Bonus 1:2")
    assert kind == "bonus"
    assert factor == pytest.approx(2 / 3)


def test_split_parser():
    factor, kind = importer._parse_corporate_action(
        "Face Value Split From Rs 10 To Rs 5"
    )
    assert kind == "split"
    assert factor == pytest.approx(0.5)


def test_dividend_is_not_a_price_adjustment():
    assert importer._parse_corporate_action("Interim Dividend - Rs 5.75 Per Share") is None


def test_adjustment_applies_only_before_the_ex_date():
    rows = [
        row("TECHM", "2026-11-27", 100.0, 1000),
        row("TECHM", "2026-11-30", 200.0, 3000),
    ]
    actions = {
        "TECHM": [
            {"exDate": "30-Nov-2026", "subject": "Bonus 1:1"},
            {"exDate": "01-Dec-2026", "subject": "Interim Dividend - Rs 15"},
        ]
    }
    applied = importer.apply_corporate_actions(
        rows, actions, [date(2026, 11, 27), date(2026, 11, 30)]
    )
    assert applied == [
        {
            "symbol": "TECHM",
            "ex_date": "2026-11-30",
            "subject": "Bonus 1:1",
            "kind": "bonus",
            "price_factor": 0.5,
        }
    ]
    assert rows[0]["close"] == 50.0
    assert rows[0]["volume"] == 2000
    assert rows[1]["close"] == 200.0
    assert rows[1]["volume"] == 3000


def test_unhandled_scheme_stops_the_import():
    rows = [row("AAA", "2026-01-01", 100.0), row("AAA", "2026-01-02", 50.0)]
    actions = {"AAA": [{"exDate": "02-Jan-2026", "subject": "Demerger of X"}]}
    with pytest.raises(SystemExit, match="unhandled corporate action"):
        importer.apply_corporate_actions(
            rows, actions, [date(2026, 1, 1), date(2026, 1, 2)]
        )
