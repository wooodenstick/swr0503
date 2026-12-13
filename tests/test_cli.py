"""Stage 9: command-line integration tests."""

from __future__ import annotations

import json
from pathlib import Path

from swr0503.cli import (
    EXIT_DATA_INVALID,
    EXIT_OK,
    EXIT_SCHEMA_INVALID,
    EXIT_USAGE,
    main,
)
from swr0503.report.schema_validate import SchemaValidationError, validate_report

REPO = Path(__file__).resolve().parents[1]
APPROVED_FIXTURE = REPO / "tests" / "fixtures" / "risk_limits_approved_test.json"
REAL_CONFIG = REPO / "config" / "risk_limits.json"
NOW = "2025-04-10T18:00:00+05:30"


def run_cli(monkeypatch, tmp_path, *arguments: str):
    monkeypatch.chdir(REPO)
    return main(["run", "--out", str(tmp_path), "--now", NOW, *arguments])


def test_default_config_runs_from_the_repository(monkeypatch, tmp_path, capsys):
    code = run_cli(monkeypatch, tmp_path)
    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "Decision: WAIT" in captured.out
    assert "Capital authorised: no" in captured.out
    report = tmp_path / "SWR-RPT-20250410-0001.json"
    markdown = tmp_path / "SWR-RPT-20250410-0001.md"
    assert report.is_file() and markdown.is_file()
    document = json.loads(report.read_text(encoding="utf-8"))
    validate_report(document)
    assert document["run"]["mode"] == "research"
    assert document["decision"]["capital_authorized"] is False


def test_cli_is_reproducible_with_a_frozen_clock(monkeypatch, tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    assert run_cli(monkeypatch, first) == EXIT_OK
    assert run_cli(monkeypatch, second) == EXIT_OK
    left = (first / "SWR-RPT-20250410-0001.json").read_text(encoding="utf-8")
    right = (second / "SWR-RPT-20250410-0001.json").read_text(encoding="utf-8")
    assert left == right


def test_cli_confines_analysis_to_as_of(monkeypatch, tmp_path, capsys):
    code = run_cli(monkeypatch, tmp_path, "--as-of", "2025-03-01")
    assert code == EXIT_OK
    document = json.loads(
        (tmp_path / "SWR-RPT-20250301-0001.json").read_text(encoding="utf-8")
    )
    assert document["run"]["as_of"] == "2025-03-01"
    assert document["data_quality"]["sources"][0]["last_session"] <= "2025-03-01"


def test_approved_test_limits_cli_reports_buy_candidate_without_capital(
    monkeypatch, tmp_path, capsys
):
    code = run_cli(monkeypatch, tmp_path, "--risk-limits", str(APPROVED_FIXTURE))
    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "Decision: BUY_CANDIDATE" in captured.out
    assert "Capital authorised: no" in captured.out
    document = json.loads(
        (tmp_path / "SWR-RPT-20250410-0001.json").read_text(encoding="utf-8")
    )
    assert document["trade_plans"][0]["position_size"] > 0
    assert document["decision"]["capital_authorized"] is False


def test_invalid_data_writes_abstention_report_and_exits_4(monkeypatch, tmp_path, capsys):
    data = tmp_path / "ohlcv_bad.csv"
    data.write_text(
        "symbol,exchange,date,open,high,low,close,volume\n"
        "AAA,NSE,2025-01-01,100,101,99,-100,1000\n",
        encoding="utf-8",
    )
    config = {
        "data_file": str(data),
        "risk_limits": str(REAL_CONFIG),
        "universe_id": "bad-data-test",
    }
    config_path = tmp_path / "bad-run.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    monkeypatch.chdir(REPO)
    code = main(
        [
            "run",
            "--config",
            str(config_path),
            "--as-of",
            "2025-01-01",
            "--now",
            NOW,
            "--out",
            str(tmp_path / "out"),
        ]
    )
    captured = capsys.readouterr()
    assert code == EXIT_DATA_INVALID
    assert "Data validation failed" in captured.err
    document = json.loads(
        (tmp_path / "out" / "SWR-RPT-20250101-0001.json").read_text(encoding="utf-8")
    )
    validate_report(document)
    assert document["decision"]["overall"] == "NO_TRADE"
    assert document["decision"]["confidence"] == "unavailable"
    assert document["trade_plans"] == []


def test_missing_config_is_a_usage_error(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(REPO)
    code = main(["run", "--config", str(tmp_path / "absent.json")])
    assert code == EXIT_USAGE
    assert "not found" in capsys.readouterr().err


def test_bad_as_of_is_a_usage_error(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(REPO)
    code = main(["run", "--as-of", "10-04-2025", "--out", str(tmp_path)])
    assert code == EXIT_USAGE
    assert "--as-of" in capsys.readouterr().err


def test_bad_now_is_a_usage_error(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(REPO)
    code = main(["run", "--now", "yesterday", "--out", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert "Invalid" in captured.err or "timezone" in captured.err


def test_missing_data_file_exits_4(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(REPO)
    code = main(
        [
            "run",
            "--data-file",
            str(tmp_path / "absent.csv"),
            "--out",
            str(tmp_path),
        ]
    )
    assert code == EXIT_DATA_INVALID
    assert "not found" in capsys.readouterr().err


def test_schema_failure_exits_5_and_writes_nothing(monkeypatch, tmp_path, capsys):
    def explode(*args, **kwargs):
        raise SchemaValidationError("forced failure")

    monkeypatch.setattr("swr0503.cli.execute", explode)
    monkeypatch.chdir(REPO)
    code = main(["run", "--out", str(tmp_path)])
    assert code == EXIT_SCHEMA_INVALID
    assert "schema validation" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_no_command_prints_help_and_exits_2(capsys):
    assert main([]) == EXIT_USAGE
    assert "usage:" in capsys.readouterr().out.lower()


def test_version_flag_exits_cleanly(capsys):
    assert main(["--version"]) == EXIT_OK
    assert "swr0503" in capsys.readouterr().out
