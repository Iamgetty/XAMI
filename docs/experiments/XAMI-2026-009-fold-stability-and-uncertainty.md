# Experiment XAMI-2026-009 — Fold stability and uncertainty summaries

**Milestone:** M4 statistical stability analysis  
**Instrument:** XAUUSD only  
**Status:** Implementation and synthetic mechanics tests; no empirical market result

## Objective

Summarize fold-level performance dispersion and trade-outcome concentration without treating individual trades as independent observations or repeatedly inspecting the reserved holdout.

## Method

The stability report accepts ordered, disjoint fold results for one baseline and reports fold count, total net P&L, mean and median fold return, positive-fold fraction, best and worst fold return, maximum within-fold drawdown, trade count, mean/best/worst closed-trade net P&L, longest consecutive losing streak, and the best closed trade as a share of gross positive closed-trade P&L.

A percentile interval for mean fold return uses a moving-block bootstrap over the chronological fold-return sequence. Contiguous blocks retain some adjacent-fold dependence. Block length is explicit; length one is the ordinary fold bootstrap. A deterministic seed makes results reproducible. At least two folds are required for an interval.

## Interpretation and limitations

- The interval describes resampling uncertainty under the selected fold/block scheme. It is not a p-value, proof of significance, or a guarantee of future performance.
- Few folds make bootstrap estimates unstable; always report fold count and block length.
- Non-overlapping test windows do not guarantee independent outcomes; regimes can persist.
- Trade-level statistics are descriptive. Individual trades are not bootstrapped as independent samples.
- Best-trade share is a concentration warning, not a formal outlier test.
- Maximum drawdown is the worst within-fold drawdown, not a continuous portfolio drawdown across folds.
- Fold returns are equally weighted; this is not a capital-weighted stitched equity curve.
- The function consumes fold results only and does not read or tune on the untouched holdout.

## Validation

Synthetic fixtures test summaries, deterministic intervals, single-fold behavior, strategy isolation, range ordering and invalid bootstrap settings. These validate mechanics only. Licensed historical XAUUSD bid/ask data, provider-specific cost calibration and empirical stability remain outstanding.

## Next

Apply the report separately to short-duration and long-trend baselines on licensed historical data. Add sensitivity analysis for spread, slippage, commission and financing before drawing performance conclusions.
