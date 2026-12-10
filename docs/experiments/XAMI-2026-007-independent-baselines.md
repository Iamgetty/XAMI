# Experiment XAMI-2026-007 — Independent movement-following baselines

**Milestone:** M4 strategy baseline foundation  
**Instrument:** XAUUSD only  
**Status:** Transparent rule definitions and synthetic mechanics tests; no empirical performance result

## Objective
Establish two simple, independently parameterized references before developing more complex intelligence:
1. Short-duration momentum/persistence baseline.
2. Longer-horizon trend/persistence baseline.

These are comparison anchors, not claims of novelty, profitability or optimal parameterization.

## Rules

Both strategies calculate mid-price movement over a fixed tick-count lookback, directional persistence as the signed balance of positive and negative quote-to-quote returns, and current spread in basis points. A long target is emitted only when positive momentum and positive persistence clear their thresholds and spread is acceptable. A short target is symmetric. Otherwise the target is flat. Intents are emitted only when the target changes.

| Baseline | Lookback | Minimum absolute momentum | Minimum directional persistence |
|---|---:|---:|---:|
| Short-duration momentum | 8 quotes | 2 bps | 0.625 |
| Longer-term trend | 60 quotes | 8 bps | 0.60 |

Both use a 20 bps maximum spread and a one-unit target by default. These are explicit initial research settings, not tuned values or broker sizing recommendations.

## Causality and evaluation
- A decision at quote index i uses only quotes up to and including i.
- When evaluated on a fold, the generator can consume pre-test training history for warm-up but emits intents only within the requested test interval.
- Future quotes after the requested end index are not inspected.
- Signals are target-position changes, not executable orders. The existing evaluator applies quote latency, bid/ask execution, spread rejection, slippage, commissions and financing.
- Each fold should instantiate/replay the baseline from its available historical prefix and evaluate only its disjoint test interval.
- No parameter fitting or optimization is performed here.

## Limitations
Tick-count horizons are provider-activity dependent and are not wall-clock durations. Mid-price signals do not imply global gold order flow. The rules do not model market impact, venue depth, broker-specific contract sizes or margin. Fixed thresholds are arbitrary starting points and must be assessed across independent data, regimes, costs and holdout periods. The two baselines are not directly comparable in trade frequency without reporting their distinct horizons and exposures.

## Synthetic test coverage
Direction symmetry, longer warm-up, future-data invariance, fold-local emitted intent indexes, wide-spread flat behavior, provider isolation and invalid settings.

## Data and empirical status
No licensed historical XAUUSD bid/ask dataset is included. Synthetic tests validate software behavior only. No profitability, win-rate or robustness claim is made.

## Next
Integrate fold-specific baseline generation with purged walk-forward evaluation, then add stability/uncertainty summaries and source-qualified historical data.
