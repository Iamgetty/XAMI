# M5 — Millisecond-resolution event ingestion

## Decision
XAMI preserves every approved provider event at the provider's actual delivered cadence. Millisecond timestamps are a minimum practical requirement for feeds that expose them; the normalized Python datetime contract retains microsecond precision. No artificial one-millisecond timer or synthetic quote generation is used.

## Event-driven path
`RawFirstQuoteIngestor` receives original payload bytes and transport metadata. It appends the exact bytes to the rights-gated raw archive before JSON decoding, schema validation or normalization. Only after the raw append succeeds does it decode the message, call the provider adapter's normalizer, validate provider/feed/instrument identity and receive time, and pass the normalized quote to the event aggregator.

Malformed JSON and invalid normalized messages remain in the raw archive for diagnosis, but they are not admitted to market intelligence. Provider/feed identity comes from the transport configuration, not an untrusted payload field.

## Time semantics
- Keep provider source time and local receive time separate.
- Preserve the full precision supplied by the provider; do not round timestamps to seconds.
- Use receive time for operational freshness and ingestion ordering.
- Use source time for market chronology, latency diagnostics and out-of-order detection.
- A timestamp with millisecond precision does not prove that the provider supplies every market update.
- Do not generate a quote for a millisecond in which no provider event arrived.

## Snapshot relationship
The existing one-second aggregator remains a derived summary layer. It must not throttle, replace or delay raw event ingestion. Event-driven features can be recomputed on every accepted quote; one-second snapshots provide a stable periodic reporting surface. Model-weight updates remain offline and versioned unless a separately reviewed online-learning design is approved.

## Rights and failure behaviour
The raw archive still requires approved research/commercial rights and an evidence reference. If the rights gate fails, the event is not stored or processed. If raw storage succeeds but parsing/normalization fails, the original bytes remain stored and the invalid quote is excluded from the aggregator.

## Scope and limitations
This is an offline integration primitive, not a provider transport or production stream service. No real provider is connected; no credentials, network client, scheduler, order routing or live execution are included. The raw archive is a local SQLite prototype. Bounded-memory stream processing, retention controls, reconnect handling, durable high-throughput storage, clock synchronization and operational monitoring remain separate engineering requirements. Synthetic tests validate ordering and failure semantics only, not real feed latency, coverage or predictive value.
