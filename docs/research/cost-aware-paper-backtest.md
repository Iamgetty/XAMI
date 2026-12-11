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

## Running from an approved manifest

From the repository root:

```powershell
python -m app.intelligence.cost_aware_backtest .\research\dataset\manifest.json --holding-ticks 10 --commission-bps-per-side 0.5 --slippage-bps-per-side 0.5 --financing-bps-per-tick 0
```

The command verifies research approval, the dataset SHA-256, provider/feed identity
and manifest UTC coverage before streaming the CSV. It fails closed on malformed
rows, mixed feeds or out-of-coverage timestamps. The manifest and dataset must sit
under the manifest directory. The output is JSON and marked paper-only.

## Full causal walk-forward evaluation

For an approved dataset, use the integrated engine runner. It verifies the manifest
and hash, partitions the data chronologically, warms a fresh decision engine on
pre-test observations for each fold, applies the bid/ask-aware execution evaluator,
and reports the reserved holdout separately.

```powershell
python -m app.evaluation.approved_walk_forward .\research\dataset\manifest.json --initial-train-size 50000 --test-size 10000 --step-size 10000 --holdout-size 20000 --purge-ticks 60 --embargo-ticks 5 --max-spread 0.50 --slippage-bps 1.0
```

Partition sizes and spread limits above are examples, not recommended calibrated
settings. Choose them from measured feed cadence, the intended signal horizon,
and documented broker execution costs. The report includes the exact dataset hash,
provider/feed identity, fold boundaries, execution assumptions, fold metrics and
separate untouched-holdout metrics. Do not tune thresholds using the holdout.
