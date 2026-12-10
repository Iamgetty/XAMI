# XAMI — XAUUSD Autonomous Market Intelligence

XAMI is an independent research and engineering project for understanding and paper-trading movements in XAUUSD (gold priced in US dollars).

> XAMI is research software, not a promise of returns. No trading system can guarantee zero losses. Live trading is deliberately out of scope for the initial milestones.

## Scope
- Instrument: **XAUUSD only**.
- Trading styles under research: short-duration movement capture and longer-duration trend following.
- Research: market-state estimation, movement continuation, false-breakout detection, reversal detection, execution costs and risk vetoes.
- Initial mode: historical research and paper-trading only.
- No martingale, grid recovery, uncontrolled averaging down, or automatic risk escalation.

## Repository map
- app/: API, validated market contracts, market-state baseline, risk veto and paper decision log.
- app/data/: provider-aware CSV ingestion, quality diagnostics, SQLite storage, chronological replay and causal tick features.
- app/behavior/: causal market-behaviour descriptors, breakout state machine and offline-only outcome labels.
- docs/research/: research questions, data contracts and validation protocols.
- docs/experiments/: experiment template and registry.
- tests/: automated tests.
- .github/workflows/: GitHub Actions CI.

## Local setup
Python 3.11 or newer.

~~~bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
uvicorn app.api:app --reload
~~~

Open http://127.0.0.1:8000/docs for local API documentation.

## Historical tick import
The M2 importer streams a provider-labelled CSV into a local SQLite database in batches:

~~~bash
python -m app.data.csv_ingest ./sample-xauusd.csv --db ./research/xami_ticks.sqlite3 --batch-size 5000
~~~

Required CSV columns: timestamp, bid, ask. Optional columns: symbol, source. If source is omitted, pass --source provider-name. Timestamps must include a timezone. Only XAUUSD is accepted.

## API
- GET /health
- POST /v1/market/tick — ingest one timezone-aware XAUUSD bid/ask tick.
- GET /v1/market/state — latest estimated market state.
- GET /v1/signals/latest — latest paper-only signal decision.
- GET /v1/paper/events — recent recorded decisions.

The API rejects symbols other than XAUUSD. It does not connect to a broker, submit orders, or simulate fills in M1.

## Research integrity
1. No look-ahead leakage: a feature at time t may use only data available at or before t.
2. Chronological train/validation/test splits; no random shuffling of time series.
3. Walk-forward evaluation and a final untouched holdout period.
4. Include bid/ask spread, commission, slippage, financing where applicable, latency and rejected fills.
5. Report trade count, net expectancy, drawdown, tail loss, turnover, exposure and uncertainty—not win rate alone.
6. Compare against simple baselines and include ablation studies.
7. Record failed experiments and freeze experiment configurations/seeds.
8. Never describe a backtest or paper result as a guarantee of future performance.

## Milestones
- M1 — Foundation: repository structure, validated tick contract, baseline state estimator, veto layer, paper decision log and CI.
- M2 — Data pipeline: provider-aware CSV import, quality diagnostics, local storage, chronological replay and causal tick features. Licensed real-market dataset acquisition remains outstanding.
- M3 — Market behaviour: causal movement descriptors, breakout candidate/acceptance/rejection states, offline outcome labels and leakage tests. Empirical validation remains outstanding.
- M4 — Evaluation: cost-aware event-driven backtester, walk-forward tests and benchmark comparisons.
- M5 — Live paper trading: monitored feed adapter, latency/data-quality controls and operational kill switches.
- M6 — Broker integration research: broker-specific execution model and independent safety review. Live execution requires explicit approval and is not enabled by this foundation.

See docs/research/research-plan.md, docs/research/data-pipeline-and-feature-contract.md and docs/research/market-behaviour-hypotheses.md.
