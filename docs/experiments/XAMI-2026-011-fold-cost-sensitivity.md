# Experiment XAMI-2026-011 — Fold-level baseline cost sensitivity

**Milestone:** M4 evaluation robustness  
**Instrument:** XAUUSD only  
**Status:** Implementation and synthetic mechanics tests; no empirical market result

## Research question

How do execution-cost assumptions affect each movement-following baseline across chronological walk-forward test folds, without changing the strategy's target intents between scenarios?

## Method

`run_baseline_fold_cost_sensitivity` accepts one provider-labelled XAUUSD quote stream, a quote-count or elapsed-time walk-forward plan, and one baseline configuration. For each fold it generates causal target-position intents once, using only the available prefix through that fold's test end. It then replays that exact local intent map across a deterministic Cartesian grid of slippage, commission, financing and maximum-spread assumptions.

The returned summaries are scenario-specific and include fold-level outcomes plus total net P&L, equally weighted mean/median fold return, positive-fold fraction, worst fold return, worst within-fold drawdown, trades, rejected intents, partial fills and paid costs. Run the function separately for the short-duration and long-trend baselines; their results must not be pooled.

## Holdout and integrity safeguards

- Only each plan's walk-forward test windows are evaluated. The trailing holdout boundaries are never read or evaluated.
- Fold test windows must be valid, chronological and non-overlapping.
- Quotes must form one strictly chronological XAUUSD provider stream.
- Intents are generated once per fold and reused across all cost scenarios.
- Cost scenarios do not optimize or regenerate strategy parameters/signals.
- Fold returns are equally weighted; summed P&L is descriptive across isolated test slices, not a stitched capital curve.

## Interpretation and limitations

- Cost assumptions remain hypothetical until tied to a named provider/broker contract and documented fee schedule.
- The existing evaluator models bid/ask, quote-count latency, adverse slippage, per-unit commission and simplified per-unit-per-day financing.
- Contract multipliers, currency conversion, market impact, order-book depth, margin and broker-specific financing calendars remain outside scope.
- Synthetic fixtures validate software mechanics only. They do not demonstrate profitability or robust real-market performance.
- The untouched holdout must remain unopened until all research choices and acceptance criteria are frozen.

## Validation

Synthetic tests cover both baseline horizons, paired scenario ordering, fold boundaries, holdout exclusion, and invalid data/plan handling. CI must be recorded against the exact final PR head.

## Next

Acquire licensed historical XAUUSD bid/ask data with documented provider, timestamp, session, coverage and license metadata. Then apply the same pre-registered scenario grid to each baseline's walk-forward folds. Do not inspect the holdout until the full protocol is frozen.
