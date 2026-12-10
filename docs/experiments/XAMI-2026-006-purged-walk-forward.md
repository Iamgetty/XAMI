# Experiment XAMI-2026-006 — Purged walk-forward evaluation

**Milestone:** M4 research-integrity follow-up  
**Instrument:** XAUUSD only  
**Status:** Implementation submitted for CI; no market-performance result

## Research question
Can XAMI prevent training labels from reaching into the subsequent test period by explicitly excluding the maximum forward-label horizon from each training window?

## Implementation
- Quote-count walk-forward accepts `purge_ticks`, interpreted as the maximum forward label horizon in quote observations.
- Time-based walk-forward accepts `purge_duration`, interpreted as the maximum forward label horizon in elapsed UTC time.
- Both planners expose separate half-open purge and embargo intervals.
- The retained training set ends early enough that the final training label's last observation is strictly before the raw training cutoff.
- The embargo remains a separate gap between the raw training cutoff and test start.
- Defaults are zero to preserve existing partition behavior until a strategy declares its actual maximum label horizon.
- A strategy with multiple labels/horizons must pass the maximum applicable horizon; this is a caller contract, not automatically inferred from strategy code.

## Important distinction
The purge horizon protects against overlap from future-dependent training labels. Historical feature lookback is not automatically purged: using past observations to calculate a feature at a later test timestamp is normally causal and legitimate. If a feature pipeline has non-causal smoothing, centered windows, delayed publication or other cross-boundary dependencies, those require their own explicit treatment and must not be hidden inside this label purge parameter.

Quote-count horizons are provider-activity dependent. Time horizons use UTC elapsed duration. The caller must choose the unit and maximum horizon that match the actual label-generation contract.

## Test plan
Synthetic tests cover exact purge boundaries, separate embargo intervals, zero-purge backward compatibility, too-short training rejection and test-only intent evaluation. They validate partition mechanics, not trading performance.

## Data and empirical status
No licensed historical XAUUSD bid/ask data is included. No profitability claim is made. The purge parameter is only as correct as the horizon declared by the experiment author.

## Pending
- Independent short-duration and longer-term baselines.
- Stability analysis and confidence intervals.
- Licensed historical bid/ask data, provider calendar and realistic costs.
- Empirical walk-forward and untouched-holdout evaluation.
