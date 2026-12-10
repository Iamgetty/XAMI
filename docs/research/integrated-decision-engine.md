# Integrated XAUUSD decision engine

## Purpose
This milestone moves XAMI from disconnected research components toward one usable, causal decision pipeline. The first engine combines short-horizon movement confirmation, longer-horizon trend confirmation, spread vetoes, provider isolation and strict timestamp ordering.

## Decision policy
- Warm up until both configured horizons are available.
- Require short-horizon momentum and directional persistence.
- Require long-horizon momentum and persistence in the same direction.
- Abstain when horizons conflict, movement is weak, or spread exceeds the configured ceiling.
- Abstain when the latest quote move sharply opposes the candidate direction.
- Emit BUY/SELL only after all gates pass; otherwise emit NO_TRADE.

The score is a transparent heuristic for ranking signal strength. It is not a calibrated probability, expected return, or evidence of profitability. Thresholds are inherited as research defaults and are not optimized.

## Boundaries
- XAUUSD only; one engine instance per provider/feed.
- Strictly chronological observations; no future data is read.
- Paper/research decisions only. No order construction, broker API, credentials, capital sizing or live execution.
- This is an initial integrated baseline, not the final XAMI intelligence. It does not yet model news, venue depth, global OTC liquidity, or a trained adaptive model.

## Validation
Tests cover warm-up, aligned trends, horizon disagreement, spread veto, feed isolation, timestamp ordering and configuration validation. Synthetic fixtures establish code mechanics only. Real-data validation is blocked on a licensed XAUUSD bid/ask dataset and provider connection.


## Causal acceleration and reversal-risk veto
The integrated engine now calculates acceleration (the change between the latest two quote-to-quote returns), rolling return volatility, latest-move expansion versus prior average absolute moves, and simple higher/lower/range structure using only observations already received. A directional candidate is vetoed when acceleration materially opposes the established long-window movement. The configured acceleration threshold is measured in basis points per observation, so its meaning depends on actual feed cadence; it is a conservative research heuristic, not a calibrated reversal predictor. The descriptors are included in every decision snapshot, including NO_TRADE snapshots. Synthetic tests verify a reversal-shaped sequence is vetoed despite otherwise aligned positive momentum. No profitability or loss-prevention guarantee is implied.
