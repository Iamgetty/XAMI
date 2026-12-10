# Experiment XAMI-2026-003 — Cost-aware evaluation engine

**Milestone:** M4 foundation  
**Status:** Implementation and CI passed on code commit `28dcf7120b8a6937a4bd6d99625fee11f2520424`; no market-performance result  
**Instrument:** XAUUSD only  
**Code branch:** `xami/cost-aware-evaluation-m4`  
**Parent milestone:** M3 causal behaviour descriptors

## Research question

Can XAMI replay externally generated position intents against chronological XAUUSD bid/ask quotes while applying explicit execution costs and realistic timing constraints?

This experiment validates evaluation mechanics, not a trading strategy. It does not generate signals, establish an edge, or demonstrate profitability.

## Scope and design

- Deterministic event-driven replay over one provider-labelled XAUUSD stream.
- Intent values are signed target units: positive long, negative short, zero flat.
- Minimum one-quote latency prevents same-observation execution.
- Long entries execute against ask; long exits against bid. Short entries execute against bid; short covers against ask.
- Adverse slippage is configurable in basis points.
- Commission is charged per unit on every fill.
- Financing is modeled per unit per 24-hour holding period and charged on close.
- A maximum spread can reject an intent.
- A maximum fill size supports partial fills; unfinished target quantity remains pending until a later quote or replacement intent.
- Open positions are marked to the liquidation side of the quote. End-of-data liquidation is attempted by default; any residual units are explicitly reported and marked to market if a fill cap or spread rejection prevents full closure.
- Provider mixing, non-XAUUSD instruments, nonchronological quotes, invalid intent indexes and non-finite target quantities are rejected.

## Accounting conventions and limitations

- Prices and quantities use the units represented by the supplied feed; contract multipliers and currency conversion are not inferred. A future broker adapter must supply verified contract specifications.
- Spread cost is embedded in bid/ask execution prices; it is not double-counted as a separate fee.
- Slippage is an adverse price adjustment, not a fitted estimate.
- Commission and financing are configurable assumptions, not broker quotes.
- Latency is measured in quote observations, not milliseconds.
- Rejected intents are canceled rather than silently retried; partial fills remain pending.
- The engine uses a single net position with weighted-average entry accounting.
- No market impact, queue priority, depth, true venue volume, swap schedule, margin, liquidation or broker-specific fill semantics are modeled.
- The evaluator does not create a strategy or select parameters. The caller must generate intents causally and preserve a separate untouched holdout.

## Test plan

Automated tests cover bid/ask side correctness for long and short trades, latency, commission, slippage, financing, partial fills, spread rejection, provider isolation, chronological order and intent validation.

GitHub Actions run `48508022261` completed successfully for code commit `28dcf7120b8a6937a4bd6d99625fee11f2520424` (test job passed). Synthetic fixtures validate code behaviour only; they are not evidence of XAUUSD strategy performance.

## Acceptance criteria for this foundation

1. No same-tick execution of an intent.
2. Correct bid/ask-side execution for long and short positions.
3. Explicit configurable spread rejection, slippage, commission, financing and latency.
4. Partial-fill handling with deterministic replay.
5. Provider and chronological integrity checks.
6. Reproducible metrics and equity curve.
7. Tests pass on the exact PR head.

## Not completed

- Licensed historical XAUUSD bid/ask dataset acquisition and provenance review.
- Wall-clock latency simulation.
- Broker-specific contract multiplier, commissions, swaps and margin.
- Walk-forward partition orchestration and untouched holdout governance.
- Strategy baselines, confidence intervals and empirical conclusions.
- Any broker connection or live execution.
