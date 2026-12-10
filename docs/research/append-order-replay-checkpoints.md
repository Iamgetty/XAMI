# M5 — Append-order replay cursors and checkpoints

## Ordering contract
The raw archive assigns a monotonic SQLite `event_id` at append time. This is the durable observation order for a provider/feed. Provider source and receive timestamps remain market metadata and may move backwards; they must never determine the replay cursor.

## Implementation
- `RawEventStore.iter_events_after_id` streams bounded rows with `event_id > cursor`, ordered by `event_id ASC`.
- `RawEventReplayService` tracks its in-process cursor by event ID and replays in append order.
- `ReplayCheckpointStore` rejects a lower event ID even if its timestamp is later, and accepts a higher event ID even if its receive timestamp is earlier.
- The checkpoint's receive timestamp is retained as provenance for the event at that append position, not as the ordering key.

## Recovery semantics
A new replay-service instance still rebuilds the volatile aggregator from the beginning; a durable checkpoint is not permission to skip history when the downstream state is not durable. Within one process, a successful event advances the cursor/checkpoint. A crash between aggregation and checkpoint save can replay the event, so semantics remain at-least-once. Consumers must tolerate replay and idempotency is not claimed.

## Why this matters
Sorting or resuming by receive timestamp can skip a later-appended quote whose provider clock or delivery timestamp is older than the previous observation. Append-ID ordering preserves the actual archived event sequence and makes out-of-order timestamps visible to the market-quality layer.

## Limits
SQLite is still a research prototype. This does not provide cross-process exclusive consumer leases, transactional archive+aggregation+checkpoint commits, durable aggregator snapshots, exactly-once delivery, or production storage guarantees.
