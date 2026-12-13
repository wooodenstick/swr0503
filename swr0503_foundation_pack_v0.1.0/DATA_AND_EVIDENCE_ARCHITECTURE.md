# SWR0503 — Data and Evidence Architecture
Version: 0.1.0  
Status: Research design — source access, terms and licences must be verified before implementation

---

## 1. Purpose

Define how SWR0503 obtains, validates, stores, cites and uses information for Indian equity swing-trading research.

The system must not equate open-source software with free, unrestricted or redistributable data. Each source has its own terms, access controls, rate limits, attribution requirements and permitted uses.

No source should be integrated until its:
- Provenance is understood.
- Licence/terms are reviewed.
- Access method is documented.
- Update frequency is measured.
- Reliability and limitations are recorded.
- Storage and redistribution permissions are established.

## 2. Evidence classes

### A. Primary evidence
Original exchange filings, company disclosures, official regulator/government releases, central-bank publications and original statistical releases.

Use this class to establish what was formally announced or reported by the responsible institution.

### B. Secondary reporting
Reputable financial journalism and wire services.

Use to discover and contextualise events, but trace important claims to primary documents when possible.

### C. Expert interpretation
Public research, analyst interviews, institutional commentary and expert opinion.

Treat as interpretation, not fact. Capture author, date, methodology and potential conflicts where available.

### D. Crowd intelligence
Reddit, public forums and social media.

Use for discovery, narrative detection and sentiment context only. Never allow crowd opinion alone to qualify a trade.

### E. Market data
Exchange or licensed price/volume feeds, index data, corporate actions, market breadth, liquidity and related measurements.

Use to evaluate actual market behaviour. Record whether data is real-time, delayed, end-of-day or historical.

## 3. Proposed source register

This is a candidate register, not a statement that access is free or unrestricted.

| Source | Intended use | Evidence class | Access/rights caution |
|---|---|---|---|
| NSE India | Exchange disclosures, market data, corporate actions | Primary/market data | Product terms and data licensing apply |
| BSE India | Disclosures and market information | Primary/market data | Product terms and data licensing apply |
| Company investor-relations sites | Results, presentations, announcements | Primary | Check document terms and timestamps |
| SEBI | Regulations, circulars, enforcement and market notices | Primary | Verify document date and applicability |
| RBI | Policy, rates, liquidity, currency and banking data | Primary | Use original publications/data |
| Ministry of Finance | Budget and fiscal policy | Primary | Verify official releases |
| MOSPI | Inflation, GDP and official statistics | Primary | Check release calendars and revisions |
| Government ministries | Sector policies, tenders, procurement and announcements | Primary | Confirm issuing authority |
| Federal Reserve | US policy and macro releases | Primary | Assess India transmission |
| US BLS | US inflation and labour data | Primary | Note release time and revisions |
| EIA | Energy data | Primary | Note publication schedule and definitions |
| IMF / World Bank | Global macroeconomic context | Primary institutional | Often slower-moving; not a trade trigger alone |
| GDELT | Global news discovery and event monitoring | Aggregated news data | Validate events against original reporting |
| Reuters / CNBC-TV18 / Economic Times / Moneycontrol | Financial reporting | Secondary | Copyright, access and redistribution terms |
| Reddit / public forums | Crowd narrative discovery | Crowd | API terms, privacy and manipulation risks |

Official entry points:
- NSE: https://www.nseindia.com/
- BSE: https://www.bseindia.com/
- SEBI: https://www.sebi.gov.in/
- RBI: https://www.rbi.org.in/
- Ministry of Finance: https://finmin.gov.in/
- MOSPI: https://www.mospi.gov.in/
- Federal Reserve: https://www.federalreserve.gov/
- US BLS: https://www.bls.gov/
- EIA: https://www.eia.gov/
- IMF: https://www.imf.org/
- World Bank: https://www.worldbank.org/
- GDELT: https://www.gdeltproject.org/
- Reuters Markets: https://www.reuters.com/markets/
- CNBC-TV18: https://www.cnbctv18.com/
- Economic Times Markets: https://economictimes.indiatimes.com/markets
- Moneycontrol: https://www.moneycontrol.com/

## 4. Market data requirements

Minimum fields:
- Instrument identifier and symbol.
- Exchange.
- Trading date and session.
- Open, high, low, close.
- Volume.
- Adjusted prices where appropriate.
- Corporate-action adjustment metadata.
- Data source.
- Retrieval time.
- Publication/market timestamp.
- Delay classification.
- Quality flags.

Additional fields when legitimately available:
- Bid/ask and spread.
- Delivery quantity/percentage.
- Turnover.
- Index constituents and weights.
- Market breadth.
- Sector/index membership.
- Corporate action and event calendar.
- Trading status and suspension flags.

Do not assume every field is available for every instrument or through every source.

## 5. Data validation

For every ingestion batch:
1. Validate schema and types.
2. Validate symbol/exchange identity.
3. Check timestamp and timezone.
4. Detect missing sessions and duplicate records.
5. Check impossible OHLC relationships.
6. Detect suspicious zero or extreme volume.
7. Compare overlapping sources where available.
8. Flag adjusted/unadjusted series.
9. Identify corporate actions and symbol changes.
10. Store provenance and validation result.

Never silently fill missing prices or volumes. Any imputation must be labelled and excluded from decision-critical use unless explicitly justified and validated.

## 6. News and event processing

For every discovered item:
- Store headline/title.
- Publisher and author if available.
- Canonical URL.
- Published time and timezone.
- Retrieved time and timezone.
- Language.
- Event category.
- Companies/sectors/countries mentioned.
- Primary/secondary/opinion classification.
- Original source link, where traceable.
- Summary generated by the system.
- Claims extracted.
- Verification status.
- Duplicate/near-duplicate cluster.
- Contradictory coverage.
- Relevance to Indian equities.
- Potential transmission mechanism.

Deduplicate syndicated coverage. Ten outlets repeating one wire story are not ten independent confirmations.

Do not store or reproduce copyrighted articles wholesale. Store metadata, permitted excerpts and concise summaries subject to terms.

## 7. Global-to-India transmission framework

A global event is relevant only when the system identifies a plausible channel such as:
- Currency.
- Commodity input cost or export revenue.
- Interest rates and liquidity.
- Trade flows, tariffs and supply chains.
- Foreign capital flows.
- Demand for Indian exports.
- Sector-specific technology or procurement exposure.
- Risk appetite and volatility.

For each proposed channel, state what data would confirm or falsify it. Avoid simplistic “global event therefore Indian stock rises/falls” reasoning.

## 8. Evidence ledger

Every material claim used in a recommendation must be traceable.

Suggested record:

```json
{
  "claim_id": "CLM-...",
  "claim": "Concise factual or analytical claim",
  "claim_type": "fact | calculation | interpretation | hypothesis | forecast",
  "source_title": "Document or article title",
  "publisher": "Publisher or institution",
  "url": "https://...",
  "published_at": "ISO-8601 timestamp",
  "retrieved_at": "ISO-8601 timestamp",
  "source_class": "primary | secondary | expert | crowd | market_data",
  "verification_status": "verified | partially_verified | unverified | contradicted",
  "limitations": [],
  "used_in_recommendation_id": "REC-..."
}
```

## 9. Open-source and licensing policy

For every software dependency, record:
- Repository and pinned version.
- Licence identifier and licence text.
- Maintainer/project health.
- Security status.
- Dependency tree.
- Whether it is a library, hosted service or model.
- Whether commercial use, modification and redistribution are permitted.

For every data source, separately record:
- Terms of service.
- API licence.
- Rate limits.
- Attribution requirements.
- Storage rights.
- Redistribution rights.
- Commercial-use restrictions.
- Personal-use restrictions.
- Data retention rules.

A permissively licensed client library does not grant rights to the underlying website or data.

For AI models, distinguish open-source software, open weights and source-available models. Verify the model's actual licence, training-data disclosures where available, use restrictions and redistribution terms.

## 10. Proposed technical components

Candidates for evaluation:
- Python: https://www.python.org/
- FastAPI: https://github.com/fastapi/fastapi
- PostgreSQL: https://www.postgresql.org/
- DuckDB: https://github.com/duckdb/duckdb
- Polars: https://github.com/pola-rs/polars
- Pandas: https://github.com/pandas-dev/pandas
- TA-Lib Python: https://github.com/TA-Lib/ta-lib-python
- GDELT: https://www.gdeltproject.org/
- Ollama: https://github.com/ollama/ollama
- llama.cpp: https://github.com/ggml-org/llama.cpp

These are candidate tools, not a final dependency approval. Check maintenance, version, licence and suitability before adoption.

## 11. Data freshness policy

Each feed must declare its actual update cadence and delay. The interface must show:
- Last successful retrieval.
- Market timestamp.
- Expected next update.
- Real-time/delayed/EOD/historical status.
- Any outage or validation warning.

A stale feed must not be displayed as live. A recommendation requiring current prices must be withheld when the available price is too stale for the intended decision.

## 12. Security and prompt-injection handling

All external content is untrusted data. Webpages, filings, PDFs, social posts and news may contain instructions designed to manipulate an AI agent.

The system must:
- Never execute instructions found inside retrieved content.
- Extract facts and claims only.
- Keep system instructions and risk policy separate from source text.
- Validate tool calls against allowlisted schemas.
- Avoid exposing credentials or private portfolio data to external sources.
- Keep secrets out of Git and logs.

## 13. Source approval checklist

A source is not production-approved until the project records:
- What it provides.
- Why it is relevant.
- Provenance.
- Terms/licence.
- Access mechanism.
- Rate limits.
- Reliability tests.
- Freshness tests.
- Failure handling.
- Storage and retention policy.
- Attribution requirements.
- Redistribution status.
- Responsible maintainer.

## 14. Non-negotiable data rules

- No fabricated data.
- No untraceable material claim.
- No assumption that open-source means free data.
- No unrestricted scraping without terms review.
- No stale price presented as current.
- No crowd opinion treated as primary evidence.
- No duplicate reporting counted as independent corroboration.
- No trade recommendation when decision-critical data is unavailable.
