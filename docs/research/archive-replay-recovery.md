# M5 — Deterministic raw-archive replay

## Recovery contract
`replay_feed` reconstructs one provider/feed's in-memory market state from the raw-first SQLite archive. It is intended to run against a fresh `OneSecondAggregator` before live processing resumes. Replay uses the exact original payload bytes, verifies SHA-256, checks approved rights metadata, decodes and normalizes the quote, and verifies provider/feed/instrument and receive-time identity before aggregation.

## Ordering
Replay traverses monotonically increasing archive `event_id` (append order), not provider timestamps or receive-time sort order. This preserves the actual observation/delivery sequence so out-of-order receive/source timestamps remain visible to the aggregator. Provider source time and local receive time remain distinct.

## Failure behavior
Malformed JSON, checksum mismatches, revoked/unapproved rights, normalizer errors and identity/timestamp mismatches are reported by event ID and excluded from reconstructed state. Original rows are never modified or deleted. Replay continues to inspect later events; an operator must resolve rejected IDs before treating the recovered feed as complete.

## Important limitations
This is deterministic reconstruction, not yet a durable queue/checkpoint protocol. A caller must supply a fresh aggregator; replaying into a previously populated aggregator can duplicate observations. This PR does not yet gate live ingestion during recovery, persist a replay watermark, make archive append and processing atomic, or provide process-crash exactly-once semantics. SQLite remains a local research prototype, not a production high-throughput store. No real feed or broker is connected.
