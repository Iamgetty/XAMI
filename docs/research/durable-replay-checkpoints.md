# M5 — Durable raw-event replay checkpoints

## Purpose
Resume processing from a rights-approved XAUUSD raw event archive with bounded memory, explicit feed isolation and durable progress evidence. This milestone adds replay mechanics only; it does not connect a provider or own a network stream.

## Components
- `RawEventStore.iter_events_after` pages a single provider/feed after a composite `(received_at, event_id)` cursor using bounded SQLite fetch batches.
- Raw receive/source timestamps are serialized as UTC ISO-8601 strings with fixed six-digit microsecond precision. This makes lexical ordering consistent for events with zero and non-zero fractional seconds.
- `ReplayCheckpointStore` persists the last successfully processed cursor for each consumer/provider/feed identity. Updates are transactional and monotonic; a checkpoint cannot move backwards.
- `RawEventReplayService` verifies raw payload SHA-256, validates rights and feed identity, decodes and normalizes the event, validates exact XAUUSD and receive-time identity, updates the aggregator, and only then advances the checkpoint.

## Delivery and restart semantics
Delivery is **at-least-once**, not exactly-once. A process interruption between downstream ingestion and checkpoint commit can cause the same event to be presented again.

The current market-state aggregator is in-memory and is not transactionally coupled to the checkpoint database. Therefore a newly constructed replay-service instance deliberately rebuilds volatile aggregator state from the beginning of the raw archive instead of skipping directly to the durable checkpoint. Within one running instance, a process-local cursor prevents reprocessing already completed events. This avoids starting a fresh in-memory aggregator with only post-checkpoint observations.

A future consumer with durable, transactionally committed downstream state may use the durable checkpoint as its resume cursor, but that behavior must be implemented and tested together with that consumer's transaction boundary. Do not claim exactly-once delivery.

## Failure behavior
Malformed JSON, checksum mismatch, rights failure, identity mismatch, timestamp mismatch or downstream aggregation failure stops that feed's replay. The checkpoint does not advance past the failing event. This deliberately requires explicit investigation rather than silently skipping an observation. Operational dead-letter/quarantine policy remains future work.

## Tests
Synthetic tests cover checkpoint isolation, monotonic updates, bounded cursor pagination, same-timestamp event ordering, fixed microsecond timestamp encoding, partial replay, restart reconstruction, no checkpoint advancement on invalid input and max-event validation.

## Limitations
This is an offline SQLite replay/checkpoint primitive. The checkpoint database and raw archive are separate stores, not a single atomic transaction. The current aggregator is volatile; restart requires replaying its history. There is no scheduler, asynchronous worker, network/provider adapter, reconnect manager, health monitor, dead-letter UI, real data feed, broker, order routing or deployment. Provider/feed identity cardinality and production storage throughput still require operational limits and measurement.
