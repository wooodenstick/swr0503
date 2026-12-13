"""Render the canonical report document as a decision-first Markdown report.

The Markdown is derived only from the schema-valid document. Nothing is looked up
or invented here: if a field is null, the renderer says so.
"""

from __future__ import annotations

from typing import Any

DECISION_LABELS = {
    "BUY_CANDIDATE": "BUY CANDIDATE",
    "WAIT": "WAIT",
    "HOLD": "HOLD",
    "EXIT_REDUCE": "EXIT / REDUCE",
    "REJECT": "REJECT",
    "NO_TRADE": "NO TRADE",
}


def _cell(value: Any) -> str:
    text = "n/a" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):,.{digits}f}"


def _money(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"INR {float(value):,.2f}"


def _pct(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.2f}%"


def _label(value: str) -> str:
    return value.replace("_", " ").upper()


def _bullet_list(items: list[str], *, empty: str = "None recorded.") -> list[str]:
    if not items:
        return [f"_{empty}_"]
    return [f"- {item}" for item in items]


def _is_fixture(document: dict[str, Any]) -> bool:
    sources = document["data_quality"]["sources"]
    return any(source["kind"] == "fixture" for source in sources)


def render_markdown(document: dict[str, Any]) -> str:
    run = document["run"]
    decision = document["decision"]
    market = document["market_assessment"]
    risk = document["risk"]
    lines: list[str] = []

    # --- header ---------------------------------------------------------------
    lines += [
        "# SWR0503 Decision Report",
        "",
        f"**Report ID:** `{document['report_id']}`  ",
        f"**As of:** {run['as_of']}  ",
        f"**Mode:** {run['mode']}  ",
        f"**Tool version:** {run['tool_version']}  ",
        f"**Time zone:** {run['timezone']}",
        "",
        "> Decision-support only. SWR0503 never executes trades or moves capital.",
        "",
    ]
    if _is_fixture(document):
        lines += [
            "> **SYNTHETIC FIXTURE DATA.** This run uses fabricated prices for pipeline "
            "testing. It is **not** a live recommendation and must not be traded.",
            "",
        ]

    # --- decision first -------------------------------------------------------
    label = DECISION_LABELS.get(decision["overall"], decision["overall"])
    authorised = "No" if not decision["capital_authorized"] else "Yes (human approval still required)"
    lines += [
        f"## Decision: {label}",
        "",
        f"**Confidence:** {_label(decision['confidence'])}  ",
        f"**Capital authorised:** {authorised}  ",
        f"**Next action:** {decision['next_action']}",
        "",
        decision["summary"],
        "",
    ]
    if decision["reason_codes"]:
        codes = ", ".join(f"`{code}`" for code in decision["reason_codes"])
        lines += [f"**Reason codes:** {codes}", ""]

    # --- market context -------------------------------------------------------
    lines += [
        "## Market context",
        "",
        "| Measure | Reading |",
        "|---|---|",
        f"| Regime | {_label(market['regime'])} |",
        f"| Advances / declines | {market['breadth']['advances']} / {market['breadth']['declines']} |",
        f"| Breadth basis | {_cell(market['breadth']['basis'])} |",
        "",
    ]
    if market["benchmarks"]:
        lines += ["**Benchmarks**", ""]
        for benchmark in market["benchmarks"]:
            lookback = benchmark["measurement"].get("lookback_sessions")
            window = f" over {lookback} sessions" if lookback else ""
            lines.append(
                f"- {benchmark['symbol']}: {_pct(benchmark['return_pct'])}{window} "
                f"({_cell(benchmark['measurement'].get('method'))})."
            )
        lines.append("")
    else:
        lines += ["_No benchmark dataset was supplied._", ""]
    lines += [market["notes"], ""]

    # --- opportunities --------------------------------------------------------
    opportunities = document["opportunities"]
    lines += [f"## Opportunities ({len(opportunities)})", ""]
    if not opportunities:
        lines += ["_No analysis-qualified candidate in this run._", ""]
    for candidate in opportunities:
        setup = _label(candidate["setup"]["type"])
        lines += [
            f"### {candidate['symbol']} - {setup} ({_label(candidate['status'])})",
            "",
            "| Field | Value |",
            "|---|---|",
            f"| Candidate ID | `{candidate['candidate_id']}` |",
            f"| Reference close | {_money(candidate['reference_price']['value'])} "
            f"on {candidate['reference_price']['as_of']} |",
            f"| Entry range | {_num(candidate['entry']['range']['low'])} - "
            f"{_num(candidate['entry']['range']['high'])} |",
            f"| Entry trigger | {_cell(candidate['entry']['trigger'])} |",
            f"| Stop | {_num(candidate['invalidation']['stop'])} |",
            f"| Net reward/risk | {_num(candidate['net_reward_risk']['value'])} "
            f"({_cell(candidate['net_reward_risk']['basis'])}) |",
            f"| Holding limit | {candidate['holding']['max_sessions']} sessions; "
            f"exit by {candidate['holding']['exit_deadline']} |",
            f"| Estimated round-trip cost | {_pct(candidate['costs']['total_est'])} |",
            f"| Cost assumptions | {_cell(candidate['costs']['assumptions'])} |",
            "",
            f"**Thesis:** {candidate['thesis']}",
            "",
            "**Counterarguments:**",
            "",
            *_bullet_list(candidate["counterarguments"]),
            "",
        ]

        if candidate["targets"]:
            lines += [
                "**Target scenarios**",
                "",
                "| Target | Price | Scenario |",
                "|---|---|---|",
                *[
                    f"| {_cell(target['label'])} | {_num(target['price'])} | "
                    f"{_cell(target['scenario'])} |"
                    for target in candidate["targets"]
                ],
                "",
            ]

        if candidate["measurements"]:
            lines += [
                "**Measurements**",
                "",
                "| Name | Value | Kind | Method |",
                "|---|---|---|---|",
                *[
                    f"| {_cell(item['name'])} | {_num(item['value'], 4)} | "
                    f"{_cell(item['kind'])} | {_cell(item['method'])} |"
                    for item in candidate["measurements"]
                ],
                "",
            ]

        lines += [
            "**Limitations:**",
            "",
            *_bullet_list(candidate["limitations"]),
            "",
        ]
        if candidate["evidence_refs"]:
            refs = ", ".join(f"`{ref}`" for ref in candidate["evidence_refs"])
            lines += [f"**Evidence references:** {refs}", ""]

    # --- risk -----------------------------------------------------------------
    lines += [
        "## Risk gate",
        "",
        f"**Limits status:** {_label(risk['limits_status'])}  ",
        f"**Sizing status:** {_label(risk['sizing_status'])}",
        "",
        risk["portfolio"]["note"],
        "",
        "| Portfolio measure | Value |",
        "|---|---|",
        f"| Capital | {_money(risk['portfolio']['capital_inr'])} |",
        f"| Deployed | {_money(risk['portfolio']['deployed_inr'])} |",
        f"| Open risk | {_money(risk['portfolio']['open_risk_inr'])} |",
        "",
    ]
    if risk["vetoes"]:
        lines += [
            "**Vetoes**",
            "",
            "| Code | Scope |",
            "|---|---|",
            *[
                f"| {_cell(veto['code'])} | {_cell(veto['scope'])} |"
                for veto in risk["vetoes"]
            ],
            "",
        ]
    else:
        lines += ["_No risk vetoes recorded._", ""]

    plans = document["trade_plans"]
    lines += [f"### Trade plans ({len(plans)})", ""]
    if not plans:
        lines += ["_No trade plan was produced._", ""]
    for plan in plans:
        approved = "Yes - risk-approved for human review" if plan["authorized"] else "No"
        size = (
            f"{plan['position_size']} shares"
            if plan["position_size"] is not None
            else "withheld"
        )
        lines += [
            f"#### `{plan['plan_id']}`",
            "",
            f"- Candidate: `{plan['candidate_id']}`",
            f"- Risk-approved: {approved}",
            f"- Position size: {size}",
            f"- Withheld reason: {plan['withheld_reason'] or 'n/a'}",
            f"- Planned loss: {_money(plan['planned_loss_inr'])}",
            f"- Entry (midpoint): {_num(plan['entry'])}",
            f"- Stop: {_num(plan['stop'])}",
            f"- Targets: {', '.join(_num(price) for price in plan['targets']) or 'n/a'}",
            "",
            "| Risk check | Result | Detail |",
            "|---|---|---|",
            *[
                f"| {_cell(check['rule'])} | {_label(check['result'])} | "
                f"{_cell(check['detail'])} |"
                for check in plan["risk_report"]["checks"]
            ],
            "",
        ]

    # --- rejections -----------------------------------------------------------
    rejected = document["rejected"]
    lines += [f"## Rejected ({len(rejected)})", ""]
    if not rejected:
        lines += ["_No candidates were rejected._", ""]
    else:
        lines += [
            "| Symbol | Stage | Reason codes | Detail |",
            "|---|---|---|---|",
            *[
                f"| {_cell(item['symbol'])} | {_cell(item['stage'])} | "
                f"{_cell(', '.join(item['reason_codes']))} | {_cell(item['detail'])} |"
                for item in rejected
            ],
            "",
        ]

    # --- data quality ---------------------------------------------------------
    quality = document["data_quality"]
    lines += [
        "## Data quality",
        "",
        f"**Overall:** {_label(quality['overall'])}",
        "",
        "| Source | Kind | Freshness | Last session | Rows | Validation |",
        "|---|---|---|---|---|---|",
        *[
            f"| {_cell(source['source_id'])} | {_cell(source['kind'])} | "
            f"{_cell(source['freshness'])} | {_cell(source['last_session'])} | "
            f"{source['row_count']} | {_cell(source['validation'])} |"
            for source in quality["sources"]
        ],
        "",
    ]
    for source in quality["sources"]:
        if source["warnings"]:
            lines += [f"**Warnings from {source['source_id']}:**", ""]
            lines += [f"- {warning}" for warning in source["warnings"]]
            lines.append("")

    # --- evidence -------------------------------------------------------------
    evidence = document["evidence"]
    lines += [f"## Evidence ({len(evidence)})", ""]
    if not evidence:
        lines += ["_No evidence items were recorded._", ""]
    else:
        lines += [
            "| ID | Type | Claim | Source | Verification |",
            "|---|---|---|---|---|",
            *[
                f"| `{item['evidence_id']}` | {_cell(item['claim_type'])} | "
                f"{_cell(item['claim'])} | {_cell(item['source_title'])} | "
                f"{_cell(item['verification_status'])} |"
                for item in evidence
            ],
            "",
        ]

    # --- caveats --------------------------------------------------------------
    lines += ["## Contradictions", ""]
    lines += _bullet_list(document["contradictions"])
    lines += ["", "## Uncertainties", ""]
    lines += _bullet_list(document["uncertainties"])
    lines += [""]

    lines += ["## Next actions", ""]
    if document["next_actions"]:
        lines += [f"- {action}" for action in document["next_actions"]]
    else:
        lines += ["_None recorded._"]
    lines += [""]

    lines += [
        "---",
        "",
        f"_Generated by SWR0503 {run['tool_version']} under schema "
        f"{document['schema_version']}. Input hash: `{run['input_hash']}`. "
        "Report is decision-support only; no order was placed._",
        "",
    ]
    return "\n".join(lines)
