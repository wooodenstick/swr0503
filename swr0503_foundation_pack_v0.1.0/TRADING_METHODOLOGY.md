# SWR0503 — Trading Methodology
Version: 0.1.0  
Status: Initial methodology framework — strategies and parameters are not yet validated

---

## 1. Purpose and scope

This methodology governs how SWR0503 discovers, evaluates, recommends and reviews Indian equity swing trades.

Scope:
- NSE and BSE listed individual equities.
- Equity index ETFs.
- Sectoral equity ETFs.
- Other eligible equity ETFs after instrument and liquidity checks.
- Swing trading only.
- Maximum holding period: five trading sessions.
- No intraday trading.
- No futures, options, derivatives or leveraged instruments.
- No forced trade frequency.

This document is a research framework, not a proven profitable strategy. No setup should be described as having an edge until it has passed robust validation.

## 2. Decision philosophy

The system should not search for reasons to buy. It should test whether a trade is justified.

A valid candidate needs:
1. A defined market context.
2. A measurable setup.
3. A plausible catalyst or price/volume rationale.
4. Adequate liquidity.
5. A defensible invalidation level.
6. Positive expected value after realistic costs, supported by evidence.
7. A position size that passes the risk engine.
8. A holding period compatible with five sessions.

Failure on a mandatory criterion means WAIT, REJECT or NO TRADE.

## 3. Research universe

Begin with a transparent, reproducible universe:
- Eligible NSE/BSE equities and ETFs.
- Exclude suspended, illiquid, restricted or data-deficient instruments.
- Exclude instruments whose price history is materially distorted or unavailable.
- Apply liquidity filters based on verified turnover/spread data.
- Document every inclusion and exclusion.

Do not claim full-market coverage unless the pipeline has actually processed the complete declared universe.

## 4. Market regime

Before analysing individual securities, evaluate:
- Nifty 50 and relevant broad-market indices.
- Nifty 500 or another broad universe benchmark, if reliable data is available.
- Sector indices relevant to candidates.
- Advance/decline breadth.
- Volatility regime.
- Market gaps and major event calendar.
- Relative performance of defensive and cyclical sectors where relevant.

Classify the environment descriptively, for example:
- Broadly supportive.
- Mixed/selective.
- Defensive/weak.
- Disorderly/high-volatility.
- Data insufficient.

Do not turn a regime label into a deterministic forecast.

## 5. Opportunity discovery

Candidate discovery can use several independent routes:

### A. Price/volume route
- Breakout or range expansion.
- Pullback within an established trend.
- Relative-strength acceleration.
- Volume expansion or contraction patterns.
- Reclaim or rejection of significant levels.
- Volatility contraction followed by expansion.

### B. Sector/relative-strength route
- Sector outperforming the broad market.
- Stock outperforming its sector and broad benchmark.
- Evidence of sustained participation rather than a single isolated candle.

### C. Event/catalyst route
- Company announcements.
- Earnings or guidance.
- Orders, contracts, approvals or regulatory decisions.
- Sector policy or commodity changes.
- Macro developments with a clear company/sector transmission path.

### D. ETF route
- Broad-market or sector ETF trend and liquidity.
- Underlying index/sector context.
- Tracking error, expense ratio and liquidity where relevant.
- Avoid assuming ETF price movement is identical to index movement.

Discovery creates a watchlist, not an automatic recommendation.

## 6. Candidate investigation

For each candidate:
1. Verify security identity and exchange.
2. Retrieve current and historical price/volume data.
3. Check liquidity and spread.
4. Review relevant corporate disclosures.
5. Identify scheduled events within the holding window.
6. Review sector and market context.
7. Check news and global transmission where relevant.
8. Find counterarguments and alternative explanations.
9. Check whether the catalyst is already priced in.
10. Record data limitations.

## 7. Technical analysis framework

Use a small, justified set of measurements. Do not accumulate indicators merely to create an appearance of certainty.

Potential measurements:
- Trend structure and swing highs/lows.
- Moving averages, with declared periods.
- RSI, with declared period and interpretation.
- ATR or realised volatility for risk context.
- Volume relative to a defined baseline.
- Relative strength versus benchmark and sector.
- Support/resistance zones derived from price history.
- Gap and opening volatility.
- Liquidity, turnover and spread.

Rules:
- Explain what each measurement contributes.
- Identify correlated indicators.
- Avoid treating multiple indicators based on the same price data as independent confirmations.
- Do not rely on one indicator in isolation.
- Use adjusted data where required.
- Show calculation timestamps and parameters.

## 8. Fundamental and event context

For a five-session horizon, fundamentals are contextual unless a near-term event creates a measurable catalyst.

Assess:
- What was announced?
- Is the announcement official?
- Is it material to the company?
- What is the financial or operational transmission?
- Is the impact immediate, delayed or speculative?
- What does the market already appear to expect?
- What evidence would invalidate the interpretation?

Do not turn a long-term company-quality assessment into a short-term trade signal without a near-term mechanism.

## 9. Global event analysis

For each global development:
- Establish the verified event.
- Identify the transmission mechanism into India.
- Identify exposed sectors and companies.
- Quantify exposure where data allows.
- Check currency, commodity, rates, demand or flow implications.
- Compare the event timestamp with market reaction.
- Evaluate whether the information is already priced in.
- Identify confirming and falsifying evidence.

A broad geopolitical or macro headline without a credible transmission channel is not sufficient.

## 10. Trade setup and plan

A trade plan must specify:
- Instrument, symbol and exchange.
- Setup type.
- Thesis.
- Evidence.
- Entry trigger or range.
- Invalidation/stop level.
- Target scenario(s).
- Estimated reward/risk after costs.
- Expected holding period.
- Five-session exit deadline.
- Liquidity and gap-risk notes.
- Portfolio impact.
- Required user action.

The entry must not be presented as actionable if the price is stale or the trigger is already missed. If the price gaps beyond the acceptable entry, reassess rather than chase.

## 11. Risk qualification

The deterministic risk engine checks every candidate against the Risk Constitution.

It must validate:
- Approved per-trade risk.
- Aggregate open risk.
- Portfolio drawdown.
- Single-stock allocation.
- Sector exposure.
- Correlated positions.
- Liquidity and exit capacity.
- Costs and slippage.
- Five-session deadline.

Until the required hard limits are approved, position sizing is hypothetical and the system is not live-money ready.

## 12. Candidate ranking

Ranking is allowed only after mandatory filters pass.

Possible comparison dimensions:
- Evidence quality.
- Setup clarity.
- Relative strength.
- Liquidity.
- Catalyst relevance and timing.
- Expected net reward/risk.
- Volatility and gap risk.
- Portfolio diversification/concentration impact.
- Data completeness.

Do not use an arbitrary weighted score until weights are documented and validated. Display the component measurements and the reasons for ranking. A rank is relative to the current candidate set, not a guarantee of return.

## 13. Decision labels

- BUY CANDIDATE: passes required checks; human approval and execution remain necessary.
- WAIT: promising but trigger/confirmation is absent.
- HOLD: review an existing user-reported position.
- EXIT / REDUCE: existing position's thesis or risk condition requires action.
- REJECT: fails scope, evidence, liquidity, risk or timing.
- NO TRADE: no sufficiently qualified opportunity.

## 14. Monitoring

Monitor only actionable conditions:
- Entry trigger reached.
- Price invalidates thesis.
- Stop or target condition approached/reached.
- Relevant disclosure changes thesis.
- Sector/market context materially changes.
- Liquidity deteriorates.
- Data source becomes stale or fails.
- Five-session exit deadline approaches.

Do not send repetitive alerts without a change in state or a useful action.

## 15. Backtesting protocol

A strategy is not approved because it looks good on a chart.

Required safeguards:
- Point-in-time universe where possible.
- Corporate-action adjustments.
- Delisted securities where data is available.
- No look-ahead bias.
- No survivorship bias.
- No data leakage.
- Realistic entry/exit timing.
- Slippage, spread, brokerage and statutory costs.
- Correct exchange calendar.
- No use of information before its actual publication time.
- Separate in-sample, validation and out-of-sample periods.
- Walk-forward testing where appropriate.
- Sensitivity analysis across parameters and market regimes.
- Comparison against simple baselines and cash.

Report:
- Number of trades.
- Win rate.
- Average win and average loss.
- Expectancy per trade.
- Profit factor.
- Maximum drawdown.
- Time in market.
- Turnover and cost burden.
- Exposure concentration.
- Tail losses.
- Results by market regime.
- Confidence intervals or uncertainty where feasible.

Do not select a strategy solely because of its best historical return. Prefer robust behaviour across reasonable assumptions.

## 16. Forward paper trading

Paper trading should record:
- Signal timestamp.
- Tradable price available at that time.
- Whether entry trigger was actually reachable.
- Simulated fill assumptions.
- Slippage and costs.
- Stop/target handling.
- Gap handling.
- Exit timing.
- All original evidence and model outputs.

Paper trading must not assume perfect fills at a candle's high/low or use prices that would not have been available in real time.

Initial forward validation target: at least 6–8 weeks as a starting observation window, not a guarantee of statistical sufficiency. Review trade count, regime diversity and confidence intervals before drawing conclusions.

## 17. Performance learning

Review both process and outcome.

Process questions:
- Was the evidence accurate and timely?
- Was the thesis coherent?
- Was the entry rule followed?
- Was the stop defensible?
- Was the risk engine correct?
- Were costs realistic?
- Was the trade within scope?

Outcome questions:
- Was the trade profitable after costs?
- What was maximum favourable excursion?
- What was maximum adverse excursion?
- Did the thesis play out?
- Did the exit rule work?
- Did the strategy outperform its baseline?

A good process can lose; a bad process can win. Keep these evaluations separate.

## 18. Strategy changes

Any change to:
- Entry logic.
- Exit logic.
- Indicators or parameters.
- Universe filters.
- Ranking weights.
- Risk limits.
- Holding-period rules.

Must be versioned, justified and tested against untouched data or forward paper observations. Never silently tune a strategy to recent losses or wins.

## 19. Daily operating cycle

### Pre-market
- Check overnight global developments.
- Review scheduled events.
- Review existing positions and risk.
- Identify watchlist candidates.
- Note data freshness and known gaps.

### During market hours
- Monitor existing positions and pre-defined triggers.
- Do not conduct intraday trading.
- Avoid noisy repeated scans unless a relevant event occurs.
- Do not imply real-time monitoring unless the feed actually supports it.

### Post-market
- Run the full declared universe scan.
- Review sector and relative strength.
- Investigate new candidates.
- Update existing position reviews.
- Record recommendations and evidence.
- Explain deployed and unutilised capital.

### On demand
- Investigate a user-named stock, sector, event or candidate.
- Apply the same evidence and risk standards.
- State what is missing if a complete analysis cannot be performed.

## 20. Minimum output

Start with:
- Decision.
- One-sentence reason.
- Exact next action.

Then provide:
- Market context.
- Thesis and evidence.
- Counterargument.
- Entry/stop/target.
- Risk and position sizing status.
- Data freshness.
- Five-session deadline.
- What would change the decision.
