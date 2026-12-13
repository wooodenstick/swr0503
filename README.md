# SWR0503 — Foundation Pack

This archive contains the initial four foundational documents for SWR0503, an open-source Indian equity swing-trading intelligence project.

## Contents

1. `SWR0503_MASTER_PROMPT.md` — Governing identity, mission, evidence protocol, operating workflow and response contract.
2. `RISK_CONSTITUTION.md` — Capital preservation rules and the risk controls that must be approved before live-money use.
3. `DATA_AND_EVIDENCE_ARCHITECTURE.md` — Candidate data sources, evidence hierarchy, validation, provenance and licensing requirements.
4. `TRADING_METHODOLOGY.md` — Opportunity discovery, analysis, qualification, recommendation, backtesting and learning.
5. `STARTING_AGENT_CONFIGURATION.json` — The user's supplied starting configuration, preserved as machine-readable JSON.
6. `NOMENCLATURE_THEORY_REFERENCE.txt` — The supplied Ikaiva nomenclature theory, included as the classification reference.

## Important status

These documents are a foundational specification, not a functioning trading system. They do not provide live market data, guarantee returns, authorise live-money trading or replace deterministic risk controls.

The initial configuration leaves per-trade loss and portfolio drawdown limits unset. These must be explicitly approved before live-money position sizing or deployment.

## Suggested next steps

1. Review and approve the mission and boundaries in the master prompt.
2. Finalise numeric hard risk limits in the Risk Constitution.
3. Audit the terms, licences, access methods and reliability of each data source.
4. Select a narrow, liquid initial universe.
5. Implement deterministic data validation and risk calculations.
6. Backtest with realistic costs and no look-ahead bias.
7. Run forward paper trading before considering any real capital.

## Open-source policy

Use open-source software wherever viable, but do not assume that market data, news articles, APIs, model weights or hosted services are unrestricted. Record software licences and data-use terms separately.
