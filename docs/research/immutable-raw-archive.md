# M5 — Enforce append-only raw archive records

## Purpose
Make the archive's write-once contract enforceable by SQLite itself, not merely by convention in the Python API.

## Implementation
- Initialization creates `BEFORE UPDATE` and `BEFORE DELETE` triggers on `raw_provider_events`.
- Both triggers abort the statement with an explicit append-only integrity error.
- `CREATE TRIGGER IF NOT EXISTS` repairs a missing guard when an existing archive is reopened.
- Normal appends and explicit provider source-event idempotency remain unchanged.
- Checksum verification remains an independent integrity control.

## Tests
- Attempt direct SQL UPDATE and DELETE and assert both are rejected.
- Deliberately drop the update trigger to simulate external/file-level tampering, alter bytes, and assert SHA-256 verification detects it.
- Drop an immutability trigger, reopen the archive, and assert initialization restores the guard.

## Boundaries
SQLite triggers prevent ordinary SQL mutation through the database connection. They are not a cryptographic defense against an actor who can alter the database file, drop triggers, or replace the database. Hash verification and independent backup/retention controls remain necessary. This is not a tamper-proof or production archive claim.
