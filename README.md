# SWR0503

**An output-first Indian equity swing-trading research engine.** One command reads
end-of-day OHLCV data, validates it, finds baseline setups, evaluates candidates,
applies a deterministic risk gate, and writes a schema-validated decision report.

> **Decision-support only.** SWR0503 never places orders, connects to a broker,
> or moves capital. `BUY_CANDIDATE` means "risk-approved for human review", not
> "buy". `NO_TRADE` is a normal, successful outcome.

Phase 1 is **research mode**: offline, deterministic, and deliberately narrow.
Swing horizon only (maximum 5 sessions), cash equity only, no derivatives, no
intraday, no leverage, no shorting.

## Current status

- Risk limits in `config/risk_limits.json` are **unapproved**. Against that file
  the risk gate defers every candidate: the report says `WAIT` and withholds any
  position size.
- `capital_authorized` is **always `false`** in Phase 1, even when test-only
  approved limits are supplied.
- The default configuration runs on **explicitly fictional fixture data** so the
  pipeline is testable without buying data. Fixture reports carry a
  `SYNTHETIC FIXTURE DATA` banner and must never be traded.
- No network access and no paid data are required.

## Quick start

Requires Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# One command: reads the example fixture config and writes a report pair.
python -m swr0503 run --now 2025-04-10T18:00:00+05:30
```

Expected terminal summary:

```text
Report SWR-RPT-20250410-0001
Decision: WAIT (confidence: low)
Capital authorised: no
Data quality: pass
Reason codes: risk_deferred, risk_limits_unapproved, synthetic_fixture
SYNTHETIC FIXTURE DATA - Wait: 1 analysis-qualified candidate(s) were deferred ...
JSON: runs\SWR-RPT-20250410-0001.json
Markdown: runs\SWR-RPT-20250410-0001.md
```

After installation, `swr0503 run` is equivalent to `python -m swr0503 run`.

## Why it says WAIT

The risk gate cannot size a position without approved numeric limits. This is
intentional: missing limits are never filled with defaults. The report still
shows the analysis, the candidate, the proposed stop/targets and every risk
check, but `position_size` is `null` and `sizing_status` is `withheld`.

See `RISK_CONSTITUTION.md` in `swr0503_foundation_pack_v0.1.0/`. Approving limits
is a deliberate human action; Phase 1 still does not execute anything.

## Inputs

### Run configuration

Default: `config/run.example.json`.

```json
{
  "schema_version": "1.0.0",
  "universe_id": "demo-fixture-3-symbols",
  "data_file": "data/fixtures/ohlcv_FICTIONAL_demo_2025.csv",
  "benchmark_file": null,
  "risk_limits": "config/risk_limits.json",
  "max_staleness_days": 4,
  "instruments": {
    "AAA": {
      "sector": "Capital Goods",
      "correlation_group": "industrials",
      "avg_daily_turnover_inr": 50000000
    }
  }
}
```

| Field | Required | Meaning |
|---|---|---|
| `data_file` | yes | OHLCV CSV for the research universe. |
| `risk_limits` | yes | Risk-limits JSON; must exist. |
| `benchmark_file` | no | Optional benchmark/index CSV. |
| `universe_id` | no | Label used in the report; defaults to the data file stem. |
| `max_staleness_days` | no | Calendar-day staleness limit; default `4`. |
| `instruments` | no | Optional sector, correlation group and turnover metadata. |

Relative paths are resolved from the current working directory. Unknown fields
are rejected rather than ignored. If instrument metadata is omitted, turnover is
estimated from recent close × volume and the report discloses that sector and
correlation checks used `Unknown`.

Fixture files must contain `FICTIONAL` in their name; the fixture loader refuses
any other file. Real bhavcopy files belong in gitignored `data/incoming/`.

### CSV format

Canonical columns are `symbol,date,open,high,low,close,volume` (plus optional
`exchange` and `series`). Common NSE bhavcopy header aliases are accepted. Dates
may be `YYYY-MM-DD`, `DD-MM-YYYY`, `DD/MM/YYYY`, `DD-Mon-YYYY`, or an ISO
datetime. Full details: [`data/README.md`](data/README.md).

### Optional: free NSE EOD importer

`scripts/import_nse_bhavcopy.py` is a separate, network-using helper. It downloads
official NSE UDiFF cash-market bhavcopies, filters the current NIFTY 50, adjusts
bonus/split events inside the window, and writes one canonical CSV. The engine
itself still makes no network calls.

```powershell
python scripts/import_nse_bhavcopy.py --end 2026-12-11 --sessions 72 `
  --out data/incoming/nifty50_20261211.csv
```

It requires no API key and no paid data. The generated CSV and provenance sidecar
stay in gitignored `data/incoming/`. Current index membership is applied across
the whole window, so the history is not point-in-time constituent data.

## One command

```powershell
python -m swr0503 run [options]
```

| Option | Default | Purpose |
|---|---|---|
| `--config PATH` | `config/run.example.json` | Run configuration JSON. |
| `--data-file PATH` | from config | Override the OHLCV input. |
| `--benchmark-file PATH` | from config | Set or override the benchmark. |
| `--risk-limits PATH` | from config | Override the risk-limits file. |
| `--as-of YYYY-MM-DD` | latest session | Research date; later bars are excluded. |
| `--now ISO-8601` | system clock | Freeze time for reproducible runs. |
| `--out DIR` | `runs` | Output directory. |
| `--mode research\|paper` | `research` | Recorded in the report. |

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Report written; the decision is valid (including `NO_TRADE`). |
| `2` | Usage or run-configuration error. |
| `4` | Market/risk input could not be loaded, or data validation failed. |
| `5` | Report failed the canonical schema and was not written. |

Exit code `4` from a data-validation failure still writes a `NO_TRADE` abstention
report so the failure is documented. A missing or unparseable input writes
nothing and explains the error on stderr.

## Output

Every run writes two files sharing a report ID:

```text
runs/SWR-RPT-YYYYMMDD-NNNN.json   # canonical, schema-validated document
runs/SWR-RPT-YYYYMMDD-NNNN.md     # decision-first human report
```

The Markdown order is deliberate: decision, confidence, capital status and next
action first; then market context, opportunities, risk gate, rejections, data
quality, evidence, contradictions, uncertainties and next actions.

The JSON is validated against
[`src/swr0503/schema/report.schema.json`](src/swr0503/schema/report.schema.json)
inside the builder and again immediately before writing. Invalid documents
cannot be persisted.

### Decision policy

1. **Data validation failure** → `NO_TRADE`, confidence `unavailable`; analysis
   and the risk gate are skipped.
2. **Market context missing or disorderly** → `NO_TRADE`; observed setups are
   shown as `watch`, with no trade plan.
3. **No analysis-qualified setup** → `NO_TRADE`.
4. Otherwise the risk gate decides:
   - any candidate passes → `BUY_CANDIDATE`
   - any candidate defers → `WAIT`
   - all candidates fail → `NO_TRADE`

Confidence is never `high` in Phase 1. It is capped at `moderate` and is usually
`low`.

## Reproducibility

- `--as-of` removes later bars **before** indicators, discovery or evaluation, so
  the run cannot see the future.
- `--now` freezes all timestamps. With the same inputs, configuration, `--as-of`
  and `--now`, the decision payload is byte-identical.
- `run.input_hash` is a `sha256:` digest over the input data, risk limits and
  configuration.
- Report IDs are sequential by date (`0001`, `0002`, ...). Rerunning into the
  same directory therefore changes only the report ID and timestamps; use a
  separate `--out` directory or a frozen clock when comparing byte-for-byte.

## Tests

```powershell
$env:PYTHONPATH="src"
python -m pytest -q
```

The suite covers the schema gate, CSV/bhavcopy parsing and validation,
indicators, discovery, evaluation, the risk engine, decision assembly, report
building/rendering/writing, and end-to-end CLI reproducibility and abstention.

## Project layout

```text
src/swr0503/
  cli.py              terminal entry point and exit codes
  pipeline.py         one-command orchestration, config loading, as-of truncation
  domain.py           enums and immutable value objects
  data/               CSV/fixture providers and deterministic validation
  analysis/           indicators, setup discovery, candidate evaluation
  risk/               strict limits loader and deterministic veto/sizing gate
  decision/           decision policy, market assessment, evidence assembly
  report/             schema builder, Markdown renderer, atomic writer
  schema/             canonical versioned JSON Schema
config/               example run config and risk limits
data/                 CSV format docs, fictional fixtures, gitignored incoming data
tests/                unit, integration and fixture tests
```

The governing specification is preserved in
[`swr0503_foundation_pack_v0.1.0/`](swr0503_foundation_pack_v0.1.0/).

## Known limitations (Phase 1)

- Market regime is **breadth-only** (advance/decline). Volatility regime, sector
  indices, gaps and the event calendar are not assessed.
- Cost rates are placeholders and must be verified before any real use.
- Exchange holidays are not bundled; the 5-session holding deadline counts
  weekdays only.
- Setup detection is a small, transparent baseline; it is not optimised and has
  not been backtested with live data here.
- No live feed, broker, order placement, portfolio persistence or alerting.
- No paid data, no network calls, no derived/index data bundled.

These limitations are repeated in every report under `uncertainties` so a reader
cannot mistake the scope.
