# Experiment XAMI-2026-010 — Execution-cost sensitivity analysis

**Milestone:** M4 evaluation robustness  
**Instrument:** XAUUSD only  
**Status:** Implementation and synthetic mechanics tests; no empirical market result

## Research question

How sensitive are the same causal strategy intents to explicit alternative assumptions for adverse slippage, per-unit commission, per-unit-per-day financing and maximum accepted spread?

## Method

`run_cost_sensitivity` takes one chronological provider-labelled XAUUSD quote sequence, one fixed mapping of externally generated target-position intents, a base evaluation configuration and optional lists of cost assumptions. It replays the exact same quotes and intents across the Cartesian product of the requested settings.

Each result records the four assumptions and net P&L, return, maximum drawdown, closed-trade count, rejected intents, partial fills, fill count, paid commission/financing and residual open exposure/unrealized P&L. Unspecified dimensions retain their base configuration values. Scenario ordering is deterministic and the grid is capped to prevent accidental excessive runs.

## Interpretation and limitations

- This is controlled sensitivity analysis, not strategy optimization. The intent stream is not regenerated or selected separately for each scenario.
- Changing maximum spread can change whether fills are rejected; this is an execution feasibility effect, not just an accounting adjustment.
- Costs are user-supplied hypothetical assumptions until calibrated to a named broker/provider contract. They are not represented as current market facts.
- The evaluator's existing conventions remain: bid/ask execution, quote-count latency, adverse slippage, per-unit commission and simple per-unit-per-day financing.
- Contract multipliers, currency conversion, market impact, depth, margin, liquidation and broker-specific financing schedules remain unmodeled.
- Results on synthetic fixtures validate mechanics only. No empirical profitability or robustness conclusion follows.
- Run each baseline and each walk-forward fold separately on licensed historical XAUUSD data. Keep the untouched holdout separate and do not repeatedly inspect it.

## Validation

Tests verify deterministic grid size, identical-intent cost comparisons, financing effects, spread-rejection effects, invalid assumptions and scenario-count limits. CI evidence must be tied to the exact PR head.

## Next

Apply sensitivity scenarios separately to both baselines across historical walk-forward folds. Document the provenance and calibration of each provider/broker cost assumption before any empirical conclusion.
