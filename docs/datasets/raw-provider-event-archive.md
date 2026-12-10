# M5 — Raw provider-event archive

## Purpose
Preserve the exact original event bytes before normalization, so later parsing,
adapter changes and research can be reproduced against the original input.

## Store contract
`app.data.raw_event_store.RawEventStore` is a local SQLite prototype. It records:
- provider and feed identifiers separately;
- exact instrument identity and a market-type label;
- optional source timestamp and required receive timestamp, both timezone-aware
  and normalized to UTC;
- content type and the exact original payload bytes;
- SHA-256 of those exact bytes;
- optional provider event/sequence identity;
- rights status and a reference to the evidence authorizing storage.

No parsed/re-serialized JSON is accepted as a substitute for the original bytes.
The caller must capture the provider's raw bytes at the boundary.

## Rights gate
Append accepts only `research_approved` or `commercial_approved`. Pending and
rejected datasets are blocked. The evidence reference must point to the reviewed
licence, contract or written authorization recorded by the dataset-rights process.
This check is an explicit API guard, not a substitute for legal review or access
control around the database file.

## Identity and duplicates
Events are deduplicated only when the provider supplies an explicit
`source_event_id`. A repeated ID with identical bytes returns the original row;
the same ID with different bytes is rejected. Identical bytes without a provider
event ID are retained as separate events because two distinct quote events can
legitimately have identical values.

## Integrity and limitations
SHA-256 is checked by `verify_event` against the stored payload. This detects
accidental or direct payload modification when the stored digest is unchanged.
It is not tamper-proof storage: an actor able to modify both payload and digest
can rewrite the database. Protect the database with OS permissions, backups and
independent signed manifests before relying on it for regulated evidence.

The store API exposes append and read operations but no update/delete method.
Database administrators can still alter or delete rows. A governed retention and
deletion procedure is required for contractual deletion rights and privacy laws;
do not add immutable database triggers that prevent legally required deletion.

The initial implementation is for small-to-medium local research events, with a
configurable payload size ceiling. It is not a high-throughput production market
data lake, and no compression, partitioning, encryption-at-rest, replication,
retention scheduler or provider transport is included.

## Explicit exclusions
No provider connections, credentials, ingestion clients, broker SDKs, raw data
downloads, schema migration of the existing normalized tick table, order routing
or live execution.

## Tests
Synthetic tests verify byte preservation, SHA-256 integrity detection, source
isolation, explicit event-ID idempotency, rights gating, UTC timestamps, size
limits and instrument restrictions. These do not validate real provider feeds.
