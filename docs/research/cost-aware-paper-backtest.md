# Cost-aware paper backtest

The integrated decision engine can be replayed against chronological XAUUSD bid/ask
quotes using `app.intelligence.cost_aware_backtest.run_backtest`.

## Execution assumptions

- A decision made on quote **i** cannot fill until quote **i+1**.
- BUY enters at ask and exits at bid; SELL enters at bid and exits at ask.
- Additional commission and slippage are charged per side; financing is charged
  per held quote observation.
- Only one position may be open. Positions use a fixed quote-count holding horizon.
- A position without a complete exit horizon at end-of-data is reported as open
  and excluded from closed-trade performance. It is not force-closed at a fabricated
  price.
- No partial fills, order-book depth, market impact, stop execution, broker rejection,
  latency queueing or variable financing schedule is modelled.

## Reported metrics

Closed trades, directional signals, win rate, net expectancy in basis points,
profit factor, compounded return, maximum drawdown, costs and average holding
observations. These metrics are descriptive for the supplied sample only.

## Current limitations / launch gate

This is a deterministic paper evaluator, not a broker simulator or proof of a
profitable strategy. The engine thresholds remain uncalibrated. Before interpreting
results, use a research-approved dataset manifest, verify its hash and provenance,
then run chronological walk-forward experiments with frozen configurations and an
untouched holdout. A tick-count holding horizon is not a fixed time horizon: observed
feed cadence must be measured and documented. No dataset is approved for XAMI
research ingestion at the time this module is introduced.
