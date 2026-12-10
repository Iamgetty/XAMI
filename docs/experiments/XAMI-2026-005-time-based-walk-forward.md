# Experiment XAMI-2026-005 — Time-based walk-forward and session boundaries

**Milestone:** M4 follow-up  
**Status:** Implementation and automated tests submitted for CI; no market-performance result  
**Instrument:** XAUUSD only  
**Branch:** `xami/time-based-evaluation-m4`

## Research question
Can chronological evaluation use elapsed UTC durations rather than quote counts, while allowing folds to align to explicitly supplied provider/session boundaries?

## Implementation
- `app/evaluation/time_windows.py` adds expanding time-based training windows, test windows, optional elapsed-time embargo and a separately reserved trailing holdout.
- Requested boundaries map to the first quote at or after the boundary. Returned quote-index ranges are half-open.
- Optional session boundaries are supplied by the caller and normalized to UTC. Every split snaps forward to the next supplied boundary.
- Without a session calendar, splits snap to the first quote at or after the requested elapsed-time boundary.
- Fold and holdout evaluation reuse the existing bid/ask-aware cost evaluator and accept only globally indexed intents within their respective ranges.
- Both UTC boundaries and quote indexes are recorded so actual durations and data coverage can be audited.

## Session-calendar integrity
XAMI does not hard-code a universal XAUUSD session schedule. Spot-gold hours and feed availability vary by provider, holiday calendar and daylight-saving convention. A caller requiring session-aligned folds must supply a complete, authoritative list of session opening boundaries for the dataset period, converted from the provider's documented timezone/calendar. Missing boundaries can cause a split to move forward to a later available boundary; calendar completeness must be validated before empirical use.

The implementation does not infer London/New York/Asia sessions, holidays, daylight-saving transitions or broker-specific trading breaks. It does not merge provider feeds.

## Leakage and interpretation safeguards
- Train/test/holdout ranges remain chronological and disjoint.
- Durations are elapsed UTC durations, not tick counts or local wall-clock durations.
- Boundary snapping can make actual windows longer than requested; recorded timestamps expose this.
- The caller remains responsible for causal features and fold-specific model fitting.
- Session alignment is only as reliable as the supplied calendar.
- The holdout is an organizational safeguard, not access control.

## Test plan
Synthetic unit tests cover elapsed-time boundaries on variable quote cadence, explicit session-boundary snapping, test-only intent mapping, separate holdout evaluation, invalid timezone/boundary order and invalid duration settings. These tests validate mechanics only.

## Acceptance criteria
1. Durations use timezone-aware UTC timestamps.
2. Training, embargo, test and holdout ranges are chronological and non-overlapping.
3. Session-aligned splits use only caller-supplied ordered, timezone-aware boundaries.
4. Evaluation executes only intents inside each test or holdout range.
5. The existing cost-aware evaluator remains the execution/cost model.
6. CI passes on the exact final PR head.

## Data and empirical status
No licensed historical XAUUSD bid/ask dataset is included. No profitability or strategy-performance claim is made. Before empirical use, document provider license, symbol mapping, timestamp precision/time zone, quote coverage, outages, bid/ask quality, contract conventions, and session-calendar source/version.

## Pending
- Purging/embargo based on maximum feature/label horizon.
- Independent short-duration and longer-term baselines.
- Stability analysis and confidence intervals.
- Licensed historical data and realistic provider/broker cost assumptions.
