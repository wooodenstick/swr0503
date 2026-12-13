# Run and risk configuration

## `run.example.json`

The run configuration points at one OHLCV file, one risk-limits file, and
optionally a benchmark. Relative paths resolve from the directory you run the
command in (normally the repository root).

```powershell
python -m swr0503 run --config config/run.example.json
```

To use a real bhavcopy instead of the demo fixture, copy the example and change
`data_file` (and set `universe_id` and `instruments` for your universe):

```json
{
  "data_file": "data/incoming/bhavcopy_2025-04-10.csv",
  "risk_limits": "config/risk_limits.json",
  "universe_id": "nifty50-2025-04-10"
}
```

Unknown fields are rejected. `schema_version`, if present, must be `1.0.0`.

## `risk_limits.json`

This shipped file is **unapproved** and leaves every numeric limit `null` on
purpose. The risk engine treats that as a veto: candidates are deferred and no
position size is produced.

Approving limits is a human decision governed by
`swr0503_foundation_pack_v0.1.0/RISK_CONSTITUTION.md`. Approval requires all of:

1. `"status": "approved"`;
2. every required numeric limit set to a reviewed positive value;
3. `approved_by` and `approved_at` filled in.

Even with those set, Phase 1 still reports `capital_authorized: false` and never
places an order. Do not copy `tests/fixtures/risk_limits_approved_test.json` into
real use: its values are synthetic test data, not a recommendation.

Required limits:

- `max_planned_loss_per_trade_inr`
- `max_aggregate_open_risk_inr`
- `max_portfolio_drawdown_inr`
- `max_portfolio_drawdown_pct`
- `max_single_stock_allocation_inr`
- `max_sector_allocation_inr`
- `max_correlated_exposure_inr`
- `min_daily_turnover_inr`
- `max_participation_pct`
- `loss_pause_daily_inr`
- `loss_pause_weekly_inr`
- `max_holding_sessions` (default `5`)
