# Data sources and CSV format

SWR0503 Phase 1 is **offline-first**. It reads end-of-day OHLCV from a documented
CSV. No network calls are made by the pipeline.

## Why offline CSV

- **Free**: NSE publishes end-of-day "bhavcopy" files for download at no cost.
- **Reproducible**: the same file always yields the same decision payload.
- **Replaceable**: `CsvDataSource` implements the `DataSource` protocol; a live
  provider can be added later without changing analysis, risk or reporting.

Respect the data provider's terms of use. Do not redistribute licensed or
provider-specific data; keep it in `data/incoming/` (gitignored).

## Canonical CSV format

Header names are matched case-insensitively and ignoring spaces/underscores/
hyphens. Comment lines starting with `#` and blank lines are ignored.

Required columns:

| Column | Meaning | Example |
|---|---|---|
| `symbol` | Instrument identifier | `RELIANCE` |
| `date` | Trading session (`YYYY-MM-DD`, `DD-MM-YYYY`, `DD/MM/YYYY`, `DD-Mon-YYYY`, ISO datetime) | `2025-01-06` |
| `open` | Session open | `1250.50` |
| `high` | Session high | `1275.00` |
| `low` | Session low | `1240.10` |
| `close` | Session close | `1268.75` |
| `volume` | Traded quantity (integer, non-negative) | `3500000` |

Optional columns: `exchange` (`NSE`/`BSE`, defaults to the loader's exchange)
and `series` (for example `EQ`).

Example:

```csv
symbol,exchange,date,open,high,low,close,volume,series
RELIANCE,NSE,2025-01-06,1250.50,1275.00,1240.10,1268.75,3500000,EQ
```

## NSE bhavcopy compatibility

The loader accepts common NSE bhavcopy header aliases, so a free end-of-day file
can be dropped in without rewriting it:

| Canonical | Accepted aliases |
|---|---|
| `symbol` | `TckrSymb`, `ticker`, `nsecode` |
| `date` | `TradDt`, `BizDt`, `DATE1`, `timestamp` |
| `open` | `OpnPric`, `OPEN_PRICE` |
| `high` | `HghPric`, `HIGH_PRICE` |
| `low` | `LwPric`, `LOW_PRICE` |
| `close` | `ClsPric`, `CLOSE_PRICE` |
| `volume` | `TtlTrdVol`, `TTL_TRD_QNTY`, `TtlTradgVol` |
| `series` | `SctySrs`, `SERIES` |

If a bhavcopy variant is not recognised, add its header to `_ALIASES` in
`src/swr0503/data/csv_source.py` and record it here.

## Validation

`validate_dataset` returns structured issues instead of repairing data:

- **fail**: invalid prices, inconsistent OHLC, duplicate bars, stale data.
- **warn**: zero volume, missing sessions, volume outliers, future sessions.

A dataset with any `fail` issue is not usable for a decision; the pipeline must
abstain. Staleness is measured in calendar days between the latest session and
the research date (default limit: 4 days).

## Fixtures

`data/fixtures/` holds **explicitly fictional** data for tests and sample runs.
Fixture file names must contain `FICTIONAL`; the loader refuses otherwise, so a
synthetic file can never be mistaken for real market data.

The default `config/run.example.json` uses
`data/fixtures/ohlcv_FICTIONAL_demo_2025.csv`, so a fresh checkout can run the
whole pipeline without buying data.

## Optional free NSE bhavcopy importer

`scripts/import_nse_bhavcopy.py` downloads official NSE UDiFF cash-market files
and writes a canonical CSV for the current NIFTY 50. It is outside the offline
engine, needs no API key, and applies bonus/split adjustments for events inside
the requested window.

```powershell
python scripts/import_nse_bhavcopy.py --end 2026-12-11 --sessions 72 `
  --out data/incoming/nifty50_20261211.csv
```

The resulting CSV and its `_provenance.json` sidecar are gitignored. Current index
membership is used for the whole history, so this is not point-in-time data.

## Running with your own CSV

Keep the file in `data/incoming/` (gitignored), point the run configuration at
it, and pass a research date:

```powershell
python -m swr0503 run --data-file data/incoming/bhavcopy.csv --as-of 2025-04-10
```

Use `--risk-limits PATH` to select a different limits file and `--now` to freeze
the clock for a reproducible report. See the top-level `README.md` for all
options and exit codes.
