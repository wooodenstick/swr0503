# Fictional fixtures

Every file here is **synthetic**. Tickers (`AAA`, `BBB`, `CCC`) and all prices
and volumes are invented. These files exist only to test the pipeline and to
produce reproducible sample runs.

Rules:

- File names must contain `FICTIONAL` (case-insensitive); the fixture loader
  rejects any file that does not.
- Fixture output must never be presented as a live recommendation.
- Do not put real market data here; that belongs in `data/incoming/`
  (gitignored) and is loaded with the CSV source, not the fixture source.
