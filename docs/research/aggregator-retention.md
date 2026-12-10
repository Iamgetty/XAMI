# M5 — Bounded aggregator retention and explicit history completeness

## Purpose
Bound the in-memory state used to construct per-provider/feed one-second XAUUSD snapshots. A long-running process must not retain every quote, timestamp and sequence ID indefinitely.

## Retention policy
`OneSecondAggregator` now accepts:
- `retention`: maximum receive-time history window (default 10 minutes);
- `max_events_per_feed`: hard cap on retained quote events per provider/feed (default 100,000);
- `max_sequence_ids_per_feed`: bounded duplicate-detection history per provider/feed (default 50,000).

When a newer event advances the feed's receive-time watermark, buckets whose complete one-second interval is older than the retention cutoff are pruned. Per-feed event counts are decremented accordingly. Receive-time history is pruned but retains one predecessor timestamp as an anchor for stale-state calculations inside the retained window.

Sequence identifiers use a bounded FIFO/set pair. Once older identifiers are evicted, snapshots expose `sequence_history_truncated`; duplicate detection is therefore explicitly windowed, not claimed to be lifetime-complete.

## Capacity and out-of-order behavior
If the retained per-feed event budget is full, ingestion raises `AggregatorCapacityError` without evicting a still-retained quote. If a quote arrives older than the current retention cutoff, ingestion raises `QuoteOutsideRetentionWindow`. In the raw-first pipeline, its original bytes have already been archived and can be replayed after capacity/window conditions permit. The bounded processor retains its queue head when aggregation raises.

## Snapshot completeness
A request for an interval earlier than the retained boundary returns status `INCOMPLETE`, with no price statistics and flag `retention_window_expired`. It must never be represented as `EMPTY`, because the system no longer has enough retained data to prove that the interval had no events. Current retained intervals continue to return `OK`, `STALE` or `EMPTY` according to existing rules.

## Tests
Synthetic tests cover pruning, explicit incomplete status, preserved current snapshots, hard event capacity without silent eviction, too-old out-of-order rejection, sequence-history truncation visibility and invalid configuration.

## Limitations
This bounds event, bucket, receive-history and sequence-ID growth per feed. The number of distinct provider/feed identities is not globally capped yet; production configuration must bound feed registrations. This remains an in-memory aggregator, not a durable stream processor. Raw archive replay remains the recovery source. No live provider, network service, broker, orders or deployment is added.