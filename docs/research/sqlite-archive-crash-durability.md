# M5 — SQLite archive crash durability

## Purpose
Strengthen the local research archive's behavior across abrupt process termination. This is a durability improvement to the SQLite prototype, not a claim that SQLite on arbitrary storage is a production-grade market-data platform.

## SQLite configuration
- WAL journal mode is enabled and verified at archive initialization.
- Each connection sets `synchronous=FULL`, a 30-second busy timeout, and foreign-key enforcement.
- A committed append returns only after SQLite's transaction context commits.
- `durability_status()` reports effective journal/synchronous/busy-timeout settings.
- `integrity_check()` exposes SQLite's full integrity check.
- `checkpoint_wal()` allows explicit PASSIVE/FULL/RESTART/TRUNCATE checkpoint requests; mode is allow-listed.

## Crash tests
1. A child process commits an event and terminates with `os._exit`; a new process opens the archive, verifies the exact bytes/checksum, and runs integrity_check.
2. A child process begins a transaction, modifies an existing event payload, and exits without commit; reopening verifies the uncommitted mutation was rolled back and the original checksum remains valid.
3. A separate stream-restart test commits a provider event, terminates the writer process, creates a fresh coordinator/aggregator, runs recovery, and verifies the restored quote appears in the market snapshot.

## Operational boundaries
- SQLite WAL and FULL synchronous mode improve local crash durability but cannot override filesystem, storage-controller, virtualized-volume, or hardware guarantees.
- WAL mode has deployment constraints on network filesystems and requires correct backup/checkpoint procedures.
- No replication, multi-host failover, durable distributed queue, cross-process consumer lease, atomic aggregator+checkpoint transaction, or exactly-once delivery is provided.
- No real provider adapter, broker connection, trading order, or deployment is included.
- The source archive remains the recovery authority; a fresh aggregator is reconstructed by replaying its archived feed.

## Acceptance criteria
- Effective SQLite settings are observable and validated.
- A committed append survives abrupt writer-process termination.
- An uncommitted transaction is rolled back after abrupt termination.
- SQLite integrity_check reports `ok` after both scenarios.
- A new stream process reconstructs its market state from the surviving archive.
