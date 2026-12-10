# M5 — Deterministic one-second XAUUSD snapshots

## Implementation
`app/data/one_second_aggregator.py` implements an in-memory deterministic aggregator over `NormalizedQuote`. It buckets events by UTC receive-time second, preserving provider/feed isolation. Source timestamps remain separate and are checked for regressions. It reports event counts, first/last bid/ask, midpoint and spread extrema/mean, source/receive timestamps, maximum delivery latency, sequence IDs and quality flags.

## Semantics
- A snapshot interval is a whole UTC second [start, start + 1 second).
- Snapshot creation is only allowed after the interval closes.
- The caller supplies the creation time and per-feed staleness threshold; this module does not run a clock or scheduler.
- `OK` means the interval had quotes and the feed's most recently received event is within the configured threshold.
- `STALE` means the interval had quotes but the feed's latest received event is too old.
- `EMPTY` means no quote arrived in that interval. It carries no synthetic or forward-filled price; a separate stale flag indicates whether the feed has also gone stale.
- Duplicate sequence IDs and out-of-order source/receive timestamps are flagged; events are not silently discarded.
- Negative receive-minus-source latency is flagged as likely clock skew; it is not rewritten.
- Quote counts and optional provider quote sizes are not traded volume.

## Limitations
This is a deterministic in-memory primitive, not a production stream processor. It has no transport, scheduler, persistence, retention policy, watermark/reordering buffer, bounded-memory eviction, reconnect manager, clock synchronization or alerting. Sequence-ID tracking is process-lifetime and requires a bounded strategy before long-running deployment. Raw-event persistence must occur before normalization/aggregation. Provider sampling semantics and data rights remain provider-specific.

## Validation
Synthetic tests cover multiple events in a second, empty intervals, stale intervals, freshness threshold, provider/feed isolation, out-of-order source and receive timestamps, duplicate sequence IDs, clock-skew flags, missing receive timestamps and interval validation. These tests validate mechanics only, not real feed coverage, latency, prediction quality or profitability.
