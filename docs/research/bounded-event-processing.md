# M5 — Bounded event processing and backpressure

## Problem
A high-rate provider feed can produce quotes faster than downstream market intelligence can process them. An unbounded in-memory queue risks memory exhaustion; silently dropping the oldest or newest quote would corrupt replay and market-state continuity.

## Design
`BoundedQuoteProcessor` is a bounded FIFO handoff between raw-first ingestion and the existing market intelligence aggregator. Its capacity is explicit and validated. It accepts a quote only while capacity remains. When full, it raises `EventQueueFull`; it never evicts an already accepted quote and never pretends the rejected quote was processed.

The processor exposes bounded operational counters: capacity, pending count, accepted count, processed count and full-queue rejection count. A deterministic pull consumer processes one quote or drains a specified maximum. If downstream aggregation raises, the queue head remains pending for retry.

## Raw archive interaction
When configured on `RawFirstQuoteIngestor`, the processor is called only after the original payload has been appended to the rights-gated raw archive and the quote has been decoded and validated. If the queue is full, the ingestion call raises after archival. The event is therefore preserved and can be recovered through raw-event replay; it is not silently lost or added to market intelligence.

## Timestamp integrity
The ingestor compares normalized receive time with the transport receive timestamp as an exact timezone-aware UTC datetime. It does not compare floating-point epoch values, which can lose sub-millisecond precision.

## Scope and limitations
This is a synchronous bounded handoff with concurrent producer admission and serialized consumer processing, not a production stream service. Queue admission uses a short-held lock; downstream aggregation runs outside that lock while the in-flight head remains counted as pending. A separate consumer lock prevents two consumers from processing the same head concurrently. The existing aggregator still retains its accepted historical events and per-feed metadata in memory; a separately designed retention/window policy is required before long-running deployment. The SQLite raw archive is a local research prototype, not a high-throughput production event store. Its replay iterator now uses bounded `fetchmany` batches (configurable batch size) rather than materializing an entire provider/feed history in memory, and closes its database connection when iteration ends. There is no provider transport, scheduler, reconnect manager, dead-letter service, durable queue, real feed or broker integration. The queue is still in-memory; process-crash recovery must rebuild state from the raw archive and is not made atomic by this lock separation.

The queue capacity is a configurable engineering limit, not a claim about a provider's maximum event rate. Production sizing requires measured feed bursts, consumer throughput, payload sizes, recovery objectives and storage performance. When full, operators must pause/backpressure the source where supported or replay archived events after draining; never fabricate missing quotes.
