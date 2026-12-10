# M5 — Coordinated continuous XAUUSD pipeline

## Purpose
Connect the existing raw-first event archive, feed-health monitor, bounded quote processor and one-second aggregator behind one explicit feed-registration and ingestion boundary.

## Runtime composition
`ContinuousXAUUSDStream` coordinates:
1. Explicit provider/feed registration with a provider-specific normalizer and approved data-rights metadata.
2. Raw-first archive append of the original payload bytes.
3. JSON decoding, normalization and exact provider/feed, XAUUSD and receive-time validation.
4. Feed-health observation using source and receive timestamps.
5. Bounded FIFO queue submission.
6. Explicit deterministic queue draining into the one-second aggregator.
7. Feed health, queue statistics and one-second snapshot access.

The shared queue is bounded globally; aggregator state remains isolated by provider/feed. A configurable global feed count prevents unbounded coordinator/health registry growth. The coordinator does not silently evict registered feeds.

## Backpressure and failure ordering
The original payload is archived before parsing and before queue submission. If parsing, normalization or identity validation fails, the raw bytes remain in the archive and no quote is queued. If the queue is full, the raw event remains archived, the provider observation is still reflected in feed-health counters, and `EventQueueFull` is raised. No accepted pending event is evicted.

Feed health observes only successfully normalized and identity-validated observations; malformed payloads are archived but do not count as valid feed observations.

## Deliberate operating model
The coordinator now exposes an optional `start_worker`, `stop_worker` and `worker_snapshot` lifecycle around the bounded processor. The worker is created lazily, uses the existing wake-on-submit queue, and drains bounded batches. Manual `process_pending` is rejected while the owned worker thread is active, preventing two consumers from racing. `stop_worker(drain=True)` drains pending work; `drain=False` preserves it for restart. An external transport must still push original provider bytes and receive timestamps. No network client, provider SDK, reconnect loop, heartbeat, scheduler or failover is started here.

The existing SQLite raw archive and in-memory bounded queue/aggregator remain research-stage components. Durable replay/checkpoints can reconstruct the current volatile aggregator after restart, but this coordinator does not automatically start replay or claim atomic exactly-once processing.

## Rights and market scope
Only rights-approved archive statuses are accepted by the existing raw store. The instrument remains exactly XAUUSD. Each provider/feed remains a distinct observation source; this system does not imply a consolidated global OTC gold tape. Broker-specific quote sizes are not global traded volume.

## Tests
Synthetic integration tests cover archive-before-normalize behavior, queue draining, feed isolation, health updates, full-queue backpressure with raw retention, invalid-instrument retention without queue admission, registration caps and explicit disconnect reporting.

## Limitations / next work
- No provider adapters or real feed connections.
- The worker is an in-process thread only; no process-level supervisor, provider transport, reconnect, heartbeat, timer-driven health checks or automatic replay-before-live orchestration.
- No automatic replay scheduling after restart.
- No persistent health-state store or operational alerting.
- No production-grade archive/database throughput or retention service.
- No empirical feed-latency calibration, predictive validation or profitability evidence.
- No broker, order routing or live trading.

Next engineering step: make restart recovery automatic and safe by coordinating raw-archive replay/checkpoints before accepting new live events, with fault-injection tests around crashes between archive append, queue admission and aggregation. Then add a provider adapter only after written data rights and exact XAUUSD coverage are approved.
