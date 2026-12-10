# M5 — Provider-neutral quote contract

## Purpose
Define a stable internal boundary for future provider adapters without connecting
to any provider. This is a schema and validation milestone, not a feed integration.

## Normalized observation
The NormalizedQuote model carries provider and feed identifiers, exact instrument
identity, source timestamp normalized to UTC, optional receive timestamp, bid/ask
as validated decimal values, optional sequence/event identifier, optional bid/ask
size fields with required semantics, and optional provider payload metadata.

Conversion to the existing Tick model is explicit and keeps the composite
provider/feed identity in Tick.source. The existing SQLite schema remains
unchanged; it is not yet a raw-event archive and does not persist all metadata.

## Design constraints
1. Do not merge provider streams. Provider plus feed ID is the source key.
2. Do not coerce futures, other CFD contract identities or benchmarks into XAUUSD.
3. Preserve source time and receive time separately to measure delivery latency.
4. Do not label size fields as traded volume. Require provider-defined semantics.
5. Preserve original source files/events separately in a future immutable raw store,
   with its own schema, rights gate and checksum.
6. Adapters must map provider fields explicitly; never invent missing metadata.
7. Invalid, crossed, non-finite and timezone-naive observations fail closed.
8. No network clients, credentials, broker SDKs, database migration or order
   execution are part of this milestone.

## Not yet implemented
- OANDA, IBKR, FXCM Pro, Saxo or vendor adapters.
- Streaming/reconnect logic, rate-limit handling or authentication.
- Immutable raw event storage and schema evolution.
- Provider session calendars, clock-drift diagnostics and cross-feed comparison.
- Live paper feed service.

## Validation
Unit tests cover exact instrument identity, decimal preservation, UTC conversion,
source/receive timestamp distinction, price validation, size semantics and
conversion into the existing provider-scoped Tick contract. These are synthetic
contract tests only; they say nothing about real provider coverage or feed quality.
