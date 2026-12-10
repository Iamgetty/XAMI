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
- app/: API, validated market data contracts, baseline state estimator, veto layer and paper decision log.
- docs/research/: research questions, hypotheses and validation protocol.
- docs/experiments/: experiment template and reporting rules.
- tests/: automated tests.
- .github/workflows/: CI checks.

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
- M2 — Data: licensed historical tick data, provenance, quality checks, storage and replay.
- M3 — Market behaviour: event-based movement, volatility regime, false-breakout and reversal hypotheses.
- M4 — Evaluation: cost-aware event-driven backtester, walk-forward tests and benchmark comparisons.
- M5 — Live paper trading: monitored feed adapter, latency/data-quality controls and operational kill switches.
- M6 — Broker integration research: broker-specific execution model and independent safety review. Live execution requires explicit approval and is not enabled by this foundation.

See docs/research/research-plan.md and docs/experiments/README.md.
