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


## Causal breakout-state integration
The integrated decision engine now consumes the existing `CausalBehaviourEngine` on each XAUUSD quote rather than maintaining a second, parallel set of acceleration/volatility/structure calculations. Decision snapshots expose breakout state and level. Directional signals abstain while a breakout is only a candidate, after a rejected breakout, or when an accepted breakout conflicts with the candidate direction. The behaviour window, minimum observations, acceptance count and breakout buffer are explicit configuration fields and are included in checkpoint configuration identity. This is a conservative confirmation gate; it may delay or suppress valid trends and is not a predictive guarantee. Synthetic tests cover candidate waiting and false-breakout abstention.


## Breakout state checkpoint continuity
The causal behaviour engine now exports and validates its own versioned checkpoint, including its rolling quote window, provider/cursor identity, pending breakout confirmation counter and last breakout status. The integrated decision-engine checkpoint now uses version 2 and includes this complete behaviour state, so older version-1 decision checkpoints are rejected rather than silently losing breakout context. Restore reconstructs the current behaviour snapshot without synthesizing a new market observation. Tests cover pending-breakout restart continuity and malformed pending state.

## Breakout rejection recovery
A rejected breakout is now exposed for the rejection observation only. On the next quote, the causal behaviour engine clears that transient rejection and evaluates the new quote against the prior rolling range. This prevents one failed breakout from leaving the integrated decision engine permanently vetoed. A subsequent attempt must still pass the normal candidate/acceptance process. The change does not treat the next quote as proof of a valid breakout and does not alter directional thresholds. A deterministic regression test verifies the rejection state clears on the following observation.

## Volatility-shock abstention
The integrated decision engine now abstains when the latest quote-to-quote move is both larger than a configurable absolute basis-point floor and unusually large relative to prior absolute returns in the causal behaviour window. This is a same-direction spike guard as well as protection against abrupt moves; it prevents a directional signal from being emitted on an exceptional single observation. Defaults are research heuristics, not calibrated thresholds. The measure is observation-cadence dependent and does not identify news, liquidity events or executable prices. A deterministic synthetic regression test covers a large same-direction price jump. No real-data performance claim is made.

### Multi-observation reversal confirmation
The integrated decision engine now adds a separate sustained-counter-move abstention gate. After the long horizon is available, it checks the configured number of immediately preceding quote-to-quote returns. It emits `NO_TRADE` / `CONFIRMED_REVERSAL` only when every return opposes the established long-horizon direction and the cumulative move meets a minimum basis-point threshold. A single small pullback does not satisfy this gate; the existing single-observation exhaustion and acceleration guards remain separate. Defaults are three consecutive observations and 2.0 cumulative bps. These are uncalibrated, cadence-dependent research defaults, not a predictive guarantee. Synthetic tests cover a transient pullback and a sustained counter-move. Licensed real-data evaluation is still required.
