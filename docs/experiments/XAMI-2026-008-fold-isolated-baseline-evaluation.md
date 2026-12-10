# Experiment XAMI-2026-008 — Fold-isolated baseline evaluation

**Milestone:** M4 integration of transparent baselines with purged walk-forward partitions  
**Instrument:** XAUUSD only  
**Status:** Synthetic mechanics tests; no empirical market-performance result

## Objective
Connect the independent short-duration and longer-horizon baseline generators to the quote-count and elapsed-time purged walk-forward plans without leaking test or holdout information across folds.

## Method
For each fold, XAMI replays the baseline over the available historical prefix through that fold's test end. The baseline may use pre-test quotes for causal warm-up, but emits target-position changes only for the fold's own half-open test interval. The cost-aware evaluator receives only that fold's test quotes and locally re-indexed intents.

The holdout path is separate and explicit. It replays the baseline using quotes only up to the holdout end, emits intents only inside the reserved holdout interval, and evaluates the holdout exactly when the caller requests it. It is not automatically run during fold evaluation.

## Leakage boundaries
- Walk-forward plans supply disjoint ordered test ranges.
- The integration validates plan observation count, XAUUSD provider isolation, chronology and test range bounds.
- The baseline decision at quote i uses no quote after i.
- Training history is used only as causal feature warm-up; no fitting or tuning occurs.
- The plan's purge/embargo settings remain caller-declared and must match the maximum forward-label horizon of any fitted or supervised component. These simple baselines do not fit labels.

## Costs
The existing evaluator applies bid/ask execution, minimum quote latency, spread rejection, slippage, commissions, financing and end-of-window liquidation attempts. Its current assumptions remain generic and are not broker-specific.

## Tests and limitations
Synthetic tests cover quote-count and elapsed-time plan integration, fold-local results, explicit holdout behavior and mismatched data rejection. They do not establish profitability, statistical significance or robustness. The baselines retain arbitrary fixed tick-count thresholds and no licensed historical XAUUSD bid/ask dataset is included.

## Next
Add per-fold stability and uncertainty summaries; then validate both baselines against licensed historical data with source-specific costs and untouched holdout discipline.
