# XAMI SQLite archive backup and restoration

## Scope

The raw-event SQLite archive now has explicit local backup and restoration helpers.
They use SQLite's online backup API rather than copying a database file while WAL
may contain committed records. The online API captures a consistent database
snapshot while writers continue, subject to SQLite's locking and storage behavior.

## Operations

- `verify_archive(path)` runs SQLite integrity and foreign-key checks, validates
  the required raw-event schema and append-only triggers, and checks every stored
  payload against its SHA-256 digest. It also returns a deterministic digest over
  ordered event IDs and payload hashes.
- `backup_archive(store, destination)` creates a new destination exclusively,
  takes an online backup, switches the destination to DELETE journal mode for a
  standalone single-file copy, then verifies it. Existing destinations are never
  overwritten; failed backup attempts remove their partial destination.
- `restore_archive(backup, destination)` verifies the backup first, restores to
  a new destination using the online backup API, enables WAL/FULL synchronous
  settings for the restored working archive, and compares event count and archive
  digest with the source backup. The source backup is never modified.

## Validation and limitations

Tests cover WAL-resident committed events, a concurrent writer, standalone
backup verification, restoration to a separate archive, append-only trigger
preservation, checksum corruption, incomplete databases, and overwrite refusal.

This is a local SQLite recovery capability, not off-site backup, replication,
immutable storage, disaster recovery, multi-host failover, or a production
retention policy. A backup on the same disk/device as the source does not protect
against device loss. Operators must copy verified backups to independently
controlled storage and test recovery procedures before production use. SQLite
filesystem and hardware durability guarantees still apply. No provider transport,
broker, order execution, or deployment is introduced.
