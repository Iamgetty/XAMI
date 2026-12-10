# Experiment XAMI-2026-004 — Chronological walk-forward and holdout governance

**Milestone:** M4 follow-up  
**Status:** Implementation CI passed on code commit `ab29ee822c7e0ab5a2d6c10daf189e88d3476a5b`; no strategy-performance result  
**Instrument:** XAUUSD only  
**Branch:** `xami/walk-forward-m4`

## Research question

Can XAMI create deterministic chronological evaluation folds with expanding training windows, non-overlapping test windows, embargo gaps and a reserved trailing holdout that is excluded from walk-forward evaluation?

## Implementation

- `build_walk_forward_plan` accepts observation counts and returns half-open index ranges.
- Training windows expand from the beginning of the dataset.
- An optional embargo separates the training end from the test start.
- Test windows are disjoint; step size must be at least the test size.
- An optional trailing holdout is reserved before folds are generated and cannot overlap any fold test.
- `evaluate_walk_forward` replays only the test slice for each fold and maps globally indexed intents into local test indexes.
- `evaluate_untouched_holdout` is a separate explicit operation and rejects intent indexes outside the reserved holdout.
- Both evaluation paths reuse the M4 bid/ask-aware cost evaluator and retain its provider and chronological integrity checks.

## Leakage and interpretation safeguards

This code creates partition boundaries; it cannot prove that a strategy's intent generator is causal. The caller must fit or calibrate using only the fold's training range, calculate features without future observations, and create test intents using only information available at each test timestamp. Offline future labels must never be supplied as live features.

The trailing holdout is an organizational safeguard, not a cryptographic or access-control boundary. It can still be inspected by a researcher; after inspection it is no longer untouched and must not be used repeatedly for tuning. Record a holdout access event and freeze the strategy/configuration before its first evaluation.

All sizes are quote-observation counts, not elapsed-time durations. Tick counts vary with provider activity and market conditions. This experiment does not yet implement time-based folds, session-aware splits, purge windows based on label horizon, model fitting, parameter search or automatic baselines.

## Test plan

Synthetic unit tests verify expanding windows, disjoint test periods, embargo separation, holdout exclusion, index mapping, intent restrictions and invalid configurations. Tests establish partition mechanics only, not profitability or market validity.

## Acceptance criteria

1. No test fold overlaps its training observations or the reserved holdout.
2. Embargo gaps are explicit and deterministic.
3. Walk-forward evaluation executes only test-window intents.
4. Holdout evaluation is separate and accepts only holdout-indexed intents.
5. The same cost-aware evaluator is used for fold and holdout execution.
6. CI passes on the exact final PR head. Implementation commit `ab29ee822c7e0ab5a2d6c10daf189e88d3476a5b` passed GitHub Actions run `48554498339`.

## Data and empirical status

No licensed historical XAUUSD bid/ask dataset is included. No performance numbers are claimed. Before empirical use, document the provider license, symbol mapping, timestamp precision/time zone, quote coverage, outages, bid/ask quality and contract conventions. Choose fold sizes using elapsed time and data coverage, not arbitrary tick counts alone.

## Pending

- Wall-clock/time-duration partitions and session calendar.
- Purge/embargo based on maximum feature/label horizon.
- Baseline strategy definitions and fair comparisons.
- Walk-forward stability, confidence intervals and untouched holdout reporting.
- Licensed historical data and realistic provider/broker cost assumptions.
