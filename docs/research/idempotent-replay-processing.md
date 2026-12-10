# M5 — Idempotent replay processing by archive identity

## Failure window addressed
A replay worker can successfully mutate its in-memory aggregator and then fail while persisting the progress checkpoint. If the same worker retries, the same archived event must not be counted twice.

## Contract
- Every archived event has a stable archive-assigned `event_id`.
- `OneSecondAggregator.ingest_archived(event_id, quote)` records the event identity only after normal ingestion succeeds.
- Repeating the same event ID with identical normalized quote content while it remains in the rolling identity window returns `False` and does not mutate the aggregate again.
- Reusing an event ID with different normalized content raises an integrity error.
- Different archive IDs remain different observations even when their payloads and quote values are identical.
- The identity ledger is in-memory and bounded by a rolling per-feed window of at most the aggregator's configured per-feed event capacity. Older IDs are evicted as newer archive events arrive; this is a retry guard, not a permanent deduplication ledger.

## Restart behavior
A process restart creates a fresh aggregator and rebuilds it from the complete raw archive. The in-memory event identity ledger is not a durable processing ledger. This is intentional: it prevents duplicate mutation during same-process retries, while full replay reconstructs fresh volatile state after a crash.

## Delivery semantics
The system remains at-least-once. This change does not make aggregator mutation and checkpoint persistence one atomic transaction, and it does not claim exactly-once delivery. If checkpoint storage is unavailable, progress remains uncommitted and the event can be retried safely within the same aggregator lifetime.

## Tests
- Inject checkpoint persistence failure after aggregation, retry, and assert one snapshot observation.
- Assert distinct event IDs with identical quote payloads are both retained.
- Assert conflicting content under one archive event ID fails closed.
