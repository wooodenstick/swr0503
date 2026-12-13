# SWR0503 — Risk Constitution
Version: 0.1.0  
Status: Draft — numeric limits require explicit user approval  
Capital base: ₹9,00,000  
Primary objective: Long-term capital preservation

---

## 1. Authority and precedence

This document defines the risk rules that constrain every SWR0503 research output and proposed trade.

Precedence:
1. Applicable law, exchange rules, instrument eligibility and data licence restrictions.
2. This approved Risk Constitution.
3. User's initial agent configuration.
4. Trading methodology and strategy rules.
5. AI-generated analysis or recommendation.

The research agent cannot override the risk engine. The risk engine must be deterministic, testable and independently auditable. The AI may propose a trade; it cannot waive a failed risk check.

## 2. Starting capital and objectives

- Total capital: ₹9,00,000.
- Maximum deployment: ₹9,00,000.
- Deployment policy: Dynamic.
- Maximum holding period: five trading sessions.
- Monthly profit aspiration: ₹30,000–₹50,000, not guaranteed and not a quota.
- Primary objective: preserve capital and pursue positive risk-adjusted returns after costs.
- No forced trades.
- Unutilised capital is acceptable and may be optimal.

Monthly target arithmetic:
- ₹30,000 / ₹9,00,000 = 3.33% per month before costs/taxes.
- ₹50,000 / ₹9,00,000 = 5.56% per month before costs/taxes.

The target must never cause risk limits to be relaxed.

## 3. Hard limits: approval required

The initial configuration leaves the following fields null. They are unresolved and must remain unresolved until the user explicitly approves values:

| Control | Current status | Required before live trading |
|---|---|---|
| Maximum planned loss per trade | Not set | Yes |
| Maximum aggregate open risk | Not set | Yes |
| Maximum portfolio drawdown | Not set | Yes |
| Maximum sector concentration | Not set | Yes |
| Maximum single-stock allocation | Not set | Yes |
| Minimum liquidity / turnover | Not set | Yes |
| Maximum correlated exposure | Not set | Yes |
| Daily/weekly loss pause rule | Not set | Yes |

No AI-generated number becomes an approved hard limit by default.

Before approval, the system may:
- Conduct research.
- Generate hypothetical trade plans.
- Backtest strategies.
- Paper trade with clearly labelled experimental limits.

Before approval, the system must not:
- Claim live-money readiness.
- Produce an authorised live position size.
- Recommend deploying capital based on a self-invented risk budget.

## 4. Position sizing framework

Once the user approves a maximum rupee risk per trade, position size is calculated mechanically.

For an equity position:

Risk per share = |planned entry price − stop price|  
Estimated per-share total cost = brokerage and statutory charges + expected slippage/spread allocation  
Risk per share including costs = stop distance + estimated per-share costs  
Maximum quantity = floor(approved rupee risk / risk per share including costs)

Then apply additional constraints:
- Maximum single-stock allocation.
- Available capital.
- Liquidity/participation constraints.
- Aggregate portfolio risk.
- Sector and correlation limits.
- Instrument-specific lot or unit constraints.

The smallest applicable constraint determines the final allowable quantity. Round down, never up.

A stop-loss does not guarantee the realised loss. Gaps, halts, illiquidity and execution slippage can produce a worse exit. The risk engine must disclose this residual risk.

## 5. Portfolio-level controls

For every proposed trade, calculate:
- Current gross deployed capital.
- Proposed additional capital.
- Remaining unutilised capital.
- Current open risk at stop levels.
- Proposed open risk after entry.
- Exposure by sector and industry.
- Correlated or overlapping exposures.
- Liquidity and exit capacity.
- Worst plausible gap/overnight scenario, where it can be estimated.

Do not treat different stock symbols as independent risks when their exposures are materially correlated.

The risk engine must reject a proposal that breaches any approved hard limit. It must also reject if a necessary value is unavailable.

## 6. Stop-loss and invalidation

A stop must be based on a defensible thesis invalidation or market-structure level, not chosen solely to fit a desired position size.

If the stop is too wide:
- Reduce quantity if permitted.
- Wait for a better entry if the setup remains valid.
- Reject the trade if risk/reward or portfolio constraints fail.

Never widen a stop merely to avoid recognising a loss. Any change to a stop must be explained and must not breach approved risk limits.

A target is a scenario, not a promise. The system must avoid presenting a reward/risk ratio without including realistic costs and plausible execution assumptions.

## 7. Five-session time stop

Every position must have:
- Entry date/session.
- Session count.
- Latest valid thesis review.
- Exit deadline no later than the fifth trading session after entry, under the project's counting convention.

The exact counting convention must be fixed in implementation and tested against exchange holidays. If the thesis expires earlier, exit/reassess earlier. The system must not silently convert a swing trade into a longer-term investment.

## 8. Capital deployment and idle capital

Dynamic deployment is permitted only inside approved limits.

Every report must explain:
- Why the proposed amount is deployed.
- Why the balance remains unutilised.
- Whether lack of deployment reflects poor market conditions, weak setups, excessive risk, insufficient evidence, or data limitations.

Cash is a valid position. Unutilised capital is not a performance failure.

## 9. Trading pauses and circuit breakers

The implementation must support:
- Pause new recommendations after an approved drawdown threshold is reached.
- Pause after repeated data-integrity failures.
- Pause if price feeds are stale or inconsistent.
- Pause if the risk engine is unavailable.
- Pause if a position breaches an approved exposure or loss limit.
- Manual kill switch that disables new trade recommendations.

Numeric triggers require user approval. A pause should not prevent the system from providing factual monitoring or explaining the reason for the pause.

## 10. Costs and taxes

Net outcome calculations must account for applicable:
- Brokerage.
- Exchange transaction charges.
- Securities Transaction Tax (STT).
- GST.
- Stamp duty.
- SEBI charges and other applicable levies.
- Bid/ask spread.
- Slippage.
- Applicable taxes where relevant to the user's reporting context.

Rates vary by instrument, broker, exchange, date and regulatory changes. Retrieve or configure current rates from authoritative sources and record the effective date. Do not hardcode stale assumptions.

## 11. Risk report required for every candidate

| Field | Required output |
|---|---|
| Entry | Trigger/range and timestamp |
| Invalidation | Stop and structural reason |
| Quantity | Only after limits approved |
| Capital required | INR |
| Planned loss | INR including estimated costs |
| Target scenarios | Price and net return assumptions |
| Reward/risk | Net of estimated costs |
| Holding deadline | Trading session/date |
| Portfolio impact | Exposure and aggregate risk |
| Gap/slippage caveat | Explicit |
| Decision | Pass / fail / wait |
| Reason | Exact failed or satisfied rules |

## 12. Approval record

Before live-money use, record the user's explicit approval of:
- Per-trade risk limit.
- Aggregate open risk limit.
- Portfolio drawdown limit.
- Single-stock allocation limit.
- Sector concentration limit.
- Liquidity thresholds.
- Loss-pause rules.
- Counting convention for the five-session holding period.

Approval must be versioned with date and document version. A later change requires a new approval record.

## 13. Non-negotiable rules

- Capital preservation outranks the monthly target.
- No forced trades.
- No derivatives or leverage.
- No intraday trading.
- No trade execution or capital movement by the agent.
- No unapproved risk-limit changes.
- No live position sizing while required hard limits remain unset.
- No hiding of gap risk, liquidity risk or uncertainty.
- When uncertain, reduce exposure or abstain.
