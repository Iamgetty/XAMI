# XAMI market-behaviour hypotheses (M3)

## Scope and status
This milestone implements transparent, causal descriptive features for XAUUSD only. It does not establish a profitable strategy, identify actual order-book liquidity, or create trade instructions. The current implementation is a research baseline requiring validation on licensed, timestamped bid/ask data.

## Operational hypotheses
1. **Directional persistence:** short-window signed returns describe recent directional persistence. It is measured as the net count of positive versus negative tick returns divided by the number of returns.
2. **Movement acceleration:** the difference between the latest return and preceding return may flag a change in movement intensity. It is noisy and sensitive to tick arrival patterns.
3. **Range expansion:** latest absolute return relative to preceding mean absolute return may indicate local expansion.
4. **Breakout candidate:** a mid-price crossing beyond the maximum/minimum of a prior rolling window plus a configurable buffer is only a candidate, not proof of a structural break or stop run.
5. **Acceptance/rejection:** subsequent observations remaining beyond the prior boundary increment an acceptance counter; a return to/inside the boundary marks rejection. These states become knowable only when subsequent ticks arrive.
6. **Reversal risk:** opposing acceleration relative to the current net move is a weak warning feature, not a reversal prediction.

## Leakage safeguards
- Online features use only the current tick and earlier observations.
- The prior range is calculated before adding the current tick.
- Offline future-horizon labels are separate and must never be imported into online signal or execution code.
- Any future pivot annotation must be timestamped at confirmation time, not retrospectively at its origin.
- Dataset splits must be chronological and provider-scoped.

## Known limitations
- Tick-count windows are not fixed wall-clock horizons; feed activity changes elapsed duration.
- Mid-price ignores executable bid/ask side; costs and fills belong in M4.
- One provider stream is not the global OTC gold market. A breakout in one feed is feed-specific evidence.
- The rolling range is not a verified support/resistance level.
- “Liquidity sweep” is not asserted: quote ticks do not reveal hidden stops or complete market-wide order flow.
- No real historical dataset has yet been validated in this milestone.

## Validation plan
Use licensed historical bid/ask ticks with provider metadata. Report event frequency, time-to-acceptance/rejection, forward return distributions, adverse excursion, spread-conditioned results, and confidence intervals. Compare against naive momentum and no-trade baselines. Repeat across chronological walk-forward folds and a final untouched holdout. Preserve failed experiments.
