# XAMI M2 — Data Pipeline and Feature Contract

## Scope
M2 establishes provider-labelled XAUUSD quote ingestion, local research storage, deterministic replay, data-quality diagnostics and causal multi-horizon tick features. It does not include a market dataset and makes no claim about predictive accuracy or trading profitability.

## Canonical quote schema
CSV header:
~~~csv
timestamp,bid,ask,symbol,source
2026-01-05T08:00:00.123Z,2638.41,2638.53,XAUUSD,provider-demo
~~~

- timestamp: ISO-8601 with timezone; normalized to UTC.
- bid / ask: positive numeric prices, ask >= bid.
- symbol: XAUUSD only.
- source: explicit broker/feed/provider identifier; never merge provider streams without retaining source.
- Midpoint and spread are derived values, not substitutes for the raw quote.

## Streaming CSV import
The CLI streams rows and writes accepted quotes to SQLite in bounded batches; it does not load a multi-million-row file into memory.

~~~bash
python -m app.data.csv_ingest ./sample-xauusd.csv --db ./research/xami_ticks.sqlite3 --batch-size 5000
# Or specify a source when the file has no source column:
python -m app.data.csv_ingest ./sample-xauusd.csv --source broker-demo --db ./research/xami_ticks.sqlite3
~~~

The importer reports accepted, rejected, inserted and duplicate-skipped row counts. Keep the original file and record its provider, licence, date range and checksum alongside each research run.

## Quality diagnostics
The quality monitor reports exact duplicates, out-of-order observations, long timestamp gaps, large adjacent price jumps and wide spreads. Thresholds are configurable research heuristics, not universal market truths.

Important: flagged observations are not silently deleted or corrected. Preserve the raw source file, report, and an explicit downstream inclusion/exclusion decision.

## Storage and replay
SQLite is used as a lightweight local research store. Rows are idempotent on source + timestamp + bid + ask. Replay is source-scoped and chronological. It is not a production multi-user data service.

## Feature contract
The initial feature engine computes tick-count returns over 1, 5, 20 and 60 prior ticks, current spread in basis points, and rolling standard deviation of the last 20 one-tick returns.

All features are causal: a snapshot at time t uses only the current quote and observations at or before t. Tick-count horizons are not fixed wall-clock durations; their elapsed time changes with provider update frequency and market activity. Later experiments must test time-based horizons separately.

## Data limitations
- No real historical market dataset is included in this milestone; synthetic fixtures test code paths only.
- One provider stream is not the global OTC gold market.
- Tick counts are provider-feed update counts, not centralized trade volume.
- A large price jump flag may represent a real event, not bad data.
- A quote is not proof of an executable fill.
- Historical bid/ask data must be legally obtained and its licence/provenance recorded.

## Next experiments
1. Compare provider quote frequency and spread by session.
2. Compare tick-count horizons with elapsed-time horizons.
3. Quantify duplicate, gap and outlier rates by source.
4. Replay high-volatility and quiet periods with source metadata intact.
5. Freeze a first labelled event dataset before training any classifier.
