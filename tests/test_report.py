"""Stage 8: schema-valid reports and decision-first Markdown."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import pytest

from swr0503.analysis.discovery import discover
from swr0503.analysis.evaluate import evaluate
from swr0503.data.validation import validate_dataset
from swr0503.decision.assemble import assemble
from swr0503.domain import Bar, Dataset, Exchange, SourceMeta
from swr0503.report.build import (
    RunMeta,
    build_report,
    make_report_id,
    next_report_id,
    render_json,
)
from swr0503.report.markdown import render_markdown
from swr0503.report.schema_validate import SchemaValidationError, validate_report
from swr0503.report.writer import write_report
from swr0503.risk.engine import InstrumentContext
from swr0503.risk.limits import load_risk_limits

REPO = Path(__file__).resolve().parents[1]
APPROVED_FIXTURE = REPO / "tests" / "fixtures" / "risk_limits_approved_test.json"
REAL_CONFIG = REPO / "config" / "risk_limits.json"

AS_OF = date(2025, 3, 13)
STARTED = datetime(2025, 3, 13, 18, 0, tzinfo=timezone.utc)
COMPLETED = datetime(2025, 3, 13, 18, 0, 2, tzinfo=timezone.utc)
INPUT_HASH = "sha256:" + "0" * 64
INSTRUMENT = InstrumentContext(
    symbol="AAA",
    sector="Capital Goods",
    correlation_group="industrials",
    avg_daily_turnover_inr=50_000_000.0,
)


def make_bars(
    symbol: str,
    closes: Sequence[float],
    *,
    volumes: Sequence[int] | None = None,
    start: date = date(2025, 1, 1),
) -> list[Bar]:
    bars: list[Bar] = []
    for index, close in enumerate(closes):
        volume = 1000 if volumes is None else volumes[index]
        bars.append(
            Bar(
                symbol=symbol,
                exchange=Exchange.NSE,
                session=start + timedelta(days=index),
                open=close,
                high=close * 1.005,
                low=close * 0.995,
                close=close,
                volume=volume,
            )
        )
    return bars


def make_dataset(bars: Sequence[Bar]) -> Dataset:
    sessions = [bar.session for bar in bars]
    meta = SourceMeta(
        source_id="TEST",
        kind="fixture",
        description="unit-test dataset",
        retrieved_at=None,
        first_session=min(sessions) if sessions else None,
        last_session=max(sessions) if sessions else None,
        row_count=len(bars),
    )
    return Dataset(source=meta, bars=tuple(bars))


def pullback_bars(symbol: str = "AAA") -> list[Bar]:
    rise = [100.0 + index for index in range(60)]
    pullback = [
        158.0,
        157.0,
        156.0,
        155.0,
        154.0,
        153.0,
        152.0,
        151.0,
        150.0,
        149.0,
        148.0,
        147.0,
    ]
    return make_bars(symbol, rise + pullback)


def healthy_dataset(extra_short: bool = False) -> Dataset:
    bars = pullback_bars()
    for index in range(5):
        bars += make_bars(f"UP{index}", [100.0 + item for item in range(72)])
    if extra_short:
        bars += make_bars("SHORT", [100.0] * 5)
    return make_dataset(bars)


def no_setup_dataset() -> Dataset:
    bars: list[Bar] = []
    for index in range(3):
        bars += make_bars(f"UP{index}", [100.0 + item for item in range(72)])
    for index in range(2):
        bars += make_bars(f"DOWN{index}", [300.0 - item for item in range(72)])
    return make_dataset(bars)


def bundle_for(dataset: Dataset, limits_path: Path, *, instruments=None):
    validation = validate_dataset(dataset, as_of=dataset.source.last_session or AS_OF)
    discovery = discover(dataset)
    evaluation = evaluate(
        dataset,
        discovery,
        retrieved_at=datetime(2025, 3, 13, 18, 0, tzinfo=timezone.utc),
    )
    return assemble(
        dataset,
        validation,
        discovery,
        evaluation,
        limits=load_risk_limits(limits_path),
        as_of=dataset.source.last_session or AS_OF,
        instruments=instruments,
    )


def wait_bundle():
    return bundle_for(healthy_dataset(), REAL_CONFIG)


def buy_bundle():
    return bundle_for(
        healthy_dataset(), APPROVED_FIXTURE, instruments={"AAA": INSTRUMENT}
    )


def no_trade_bundle():
    return bundle_for(no_setup_dataset(), REAL_CONFIG)


def run_meta(as_of: date = AS_OF) -> RunMeta:
    return RunMeta(
        started_at=STARTED,
        completed_at=COMPLETED,
        as_of=as_of,
        input_hash=INPUT_HASH,
        universe_id="test-universe",
    )


def make_report(bundle, sequence: int = 1):
    return build_report(
        bundle,
        run=run_meta(),
        report_id=make_report_id(AS_OF, sequence),
    )


# --- report identity ----------------------------------------------------------


def test_report_id_format():
    assert make_report_id(AS_OF, 1) == "SWR-RPT-20250313-0001"
    assert make_report_id(AS_OF, 42) == "SWR-RPT-20250313-0042"


def test_report_id_rejects_out_of_range_sequence():
    with pytest.raises(ValueError):
        make_report_id(AS_OF, 0)
    with pytest.raises(ValueError):
        make_report_id(AS_OF, 10000)


def test_next_report_id_starts_at_one_and_increments(tmp_path):
    assert next_report_id(tmp_path, AS_OF) == make_report_id(AS_OF, 1)
    (tmp_path / f"{make_report_id(AS_OF, 1)}.json").write_text("{}", encoding="utf-8")
    assert next_report_id(tmp_path, AS_OF) == make_report_id(AS_OF, 2)
    (tmp_path / f"{make_report_id(AS_OF, 7)}.md").write_text("", encoding="utf-8")
    assert next_report_id(tmp_path, AS_OF) == make_report_id(AS_OF, 8)


def test_report_id_date_must_match_run_date():
    bundle = wait_bundle()
    with pytest.raises(ValueError, match="does not match"):
        build_report(
            bundle,
            run=run_meta(),
            report_id="SWR-RPT-20250101-0001",
        )


# --- schema-valid documents ---------------------------------------------------


def test_wait_report_is_schema_valid_and_explicit():
    document = make_report(wait_bundle())
    validate_report(document)
    assert document["schema_version"] == "1.0.0"
    assert document["decision"]["overall"] == "WAIT"
    assert document["decision"]["capital_authorized"] is False
    assert document["risk"]["sizing_status"] == "withheld"
    assert document["trade_plans"][0]["position_size"] is None
    assert document["run"]["universe"]["declared"] == 6
    assert document["run"]["universe"]["evaluated"] == 6


def test_buy_report_is_schema_valid_but_never_authorizes_capital():
    document = make_report(buy_bundle())
    validate_report(document)
    assert document["decision"]["overall"] == "BUY_CANDIDATE"
    assert document["decision"]["capital_authorized"] is False
    plan = document["trade_plans"][0]
    assert plan["authorized"] is True
    assert plan["position_size"] is not None and plan["position_size"] > 0
    assert plan["withheld_reason"] is None


def test_no_trade_report_is_schema_valid():
    document = make_report(no_trade_bundle())
    validate_report(document)
    assert document["decision"]["overall"] == "NO_TRADE"
    assert document["trade_plans"] == []
    assert any("no_qualified_opportunity" == code for code in document["decision"]["reason_codes"])


def test_candidate_evidence_references_all_resolve():
    document = make_report(wait_bundle())
    known = {item["evidence_id"] for item in document["evidence"]}
    assert document["opportunities"]
    for candidate in document["opportunities"]:
        assert set(candidate["evidence_refs"]) <= known


def test_universe_exclusions_are_reported():
    bundle = bundle_for(healthy_dataset(extra_short=True), REAL_CONFIG)
    document = make_report(bundle)
    validate_report(document)
    excluded = document["run"]["universe"]["excluded"]
    assert [item["symbol"] for item in excluded] == ["SHORT"]
    assert "insufficient_history" in excluded[0]["reason"]
    assert document["run"]["universe"]["declared"] == 7
    assert document["run"]["universe"]["evaluated"] == 6


def test_report_building_is_deterministic():
    bundle = wait_bundle()
    assert make_report(bundle) == make_report(bundle)


def test_all_measurements_keep_fact_vs_calculation_kind():
    document = make_report(wait_bundle())
    kinds = {
        measurement["kind"]
        for candidate in document["opportunities"]
        for measurement in candidate["measurements"]
    }
    assert kinds == {"fact", "calculation"}


# --- run metadata integrity ---------------------------------------------------


def test_builder_rejects_naive_timestamps():
    with pytest.raises(ValueError, match="timezone-aware"):
        build_report(
            wait_bundle(),
            run=replace(run_meta(), started_at=datetime(2025, 3, 13, 18, 0)),
            report_id=make_report_id(AS_OF, 1),
        )


def test_builder_rejects_completion_before_start():
    with pytest.raises(ValueError, match="completed_at"):
        build_report(
            wait_bundle(),
            run=replace(run_meta(), completed_at=STARTED - timedelta(seconds=1)),
            report_id=make_report_id(AS_OF, 1),
        )


def test_builder_rejects_bad_input_hash():
    with pytest.raises(ValueError, match="input_hash"):
        build_report(
            wait_bundle(),
            run=replace(run_meta(), input_hash="sha256:abc"),
            report_id=make_report_id(AS_OF, 1),
        )


# --- Markdown -----------------------------------------------------------------


def test_markdown_is_decision_first_and_labels_fixtures():
    markdown = render_markdown(make_report(wait_bundle()))
    assert markdown.startswith("# SWR0503 Decision Report")
    assert "## Decision: WAIT" in markdown
    assert "SYNTHETIC FIXTURE DATA" in markdown
    assert markdown.index("## Decision") < markdown.index("## Market context")
    assert markdown.index("## Market context") < markdown.index("## Opportunities")
    assert markdown.index("## Opportunities") < markdown.index("## Risk gate")
    assert markdown.index("## Risk gate") < markdown.index("## Evidence")


def test_markdown_shows_withheld_sizing_and_vetoes():
    markdown = render_markdown(make_report(wait_bundle()))
    assert "Position size: withheld" in markdown
    assert "risk_limits_unapproved" in markdown
    assert "DEFER" in markdown
    assert "Capital authorised:** No" in markdown


def test_markdown_shows_risk_approved_plan_but_not_execution():
    markdown = render_markdown(make_report(buy_bundle()))
    assert "BUY CANDIDATE" in markdown
    assert "risk-approved for human review" in markdown
    assert "Capital authorised:** No" in markdown
    assert "never executes trades" in markdown


def test_markdown_no_trade_has_no_plan():
    markdown = render_markdown(make_report(no_trade_bundle()))
    assert "NO TRADE" in markdown
    assert "No trade plan was produced." in markdown


def test_markdown_renders_targets_and_measurements():
    markdown = render_markdown(make_report(wait_bundle()))
    assert "Target scenarios" in markdown
    assert "Measurements" in markdown
    assert "Wilder RSI" in markdown


def test_renderer_escapes_table_pipes():
    document = make_report(wait_bundle())
    document["opportunities"][0]["entry"]["trigger"] = "a | b"
    markdown = render_markdown(document)
    assert "a \\| b" in markdown


# --- writer -------------------------------------------------------------------


def test_writer_writes_both_files(tmp_path):
    bundle = wait_bundle()
    document = build_report(
        bundle, run=run_meta(), report_id=make_report_id(AS_OF, 1)
    )
    markdown = render_markdown(document)
    json_path, md_path = write_report(document, markdown, tmp_path)
    assert json_path.name == "SWR-RPT-20250313-0001.json"
    assert md_path.name == "SWR-RPT-20250313-0001.md"
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    validate_report(parsed)
    assert parsed["report_id"] == document["report_id"]
    assert md_path.read_text(encoding="utf-8").startswith("# SWR0503 Decision Report")
    assert not list(tmp_path.glob("*.tmp"))


def test_writer_refuses_an_invalid_document(tmp_path):
    bundle = wait_bundle()
    document = build_report(
        bundle, run=run_meta(), report_id=make_report_id(AS_OF, 1)
    )
    document["decision"]["overall"] = "MAYBE"
    out_dir = tmp_path / "runs"
    with pytest.raises(SchemaValidationError):
        write_report(document, "# bad", out_dir)
    assert not out_dir.exists() or not list(out_dir.iterdir())


def test_json_rendering_is_stable_and_newline_terminated():
    document = make_report(wait_bundle())
    rendered = render_json(document)
    assert rendered.endswith("\n")
    assert json.loads(rendered) == document
