# M5 — Recovery-gated stream activation

## Startup sequence
A new `ContinuousXAUUSDStream` begins in `RECOVERY_REQUIRED`. Register every provider/feed and its provider-specific normalizer first. Call `recover()` before starting the worker or accepting any live quote. Recovery replays each registered feed's original raw events in archive append order into the stream's fresh aggregator. Only when every feed reports zero rejected events does the coordinator enter `READY`.

## Fail-closed behavior
Live ingestion, worker start and manual queue processing are blocked until `READY`. If any event is malformed, tampered, rights-ineligible, identity-invalid or cannot be aggregated, recovery enters `RECOVERY_FAILED`; the exception carries per-feed reports and rejected event IDs. That stream instance cannot be activated by retrying recovery. Investigate the source and construct a fresh coordinator/aggregator after the archive issue is resolved.

## Concurrency
Recovery holds the coordinator lifecycle lock for the full replay. An ingest call cannot pass the readiness gate during recovery. The first live ingest is admitted only after the recovery transition to `READY`. Feed registration is closed after recovery begins.

## Delivery and durability limits
This reconstructs volatile aggregator state from the raw archive before live processing. It is not exactly-once processing and does not make raw archive append, queue admission and aggregation one atomic transaction. A crash after raw append but before queue admission is repaired on next startup by replaying the archive. The SQLite raw store remains a research prototype; filesystem/database durability, backup, corruption recovery, concurrent writers and production throughput still require engineering and validation.

## Operational preconditions
The caller must create a fresh stream and fresh aggregator for recovery. Do not inject a previously populated aggregator. All feeds that will be used must be registered before calling `recover()`. The provider transport must remain stopped until recovery returns successfully. This coordinator does not own or start network transports.
