# M5 — Continuous XAUUSD market-learning architecture

## Objective
XAMI must continuously observe the XAUUSD market while it is open. The target user experience is a market-state refresh at least once per second, while preserving every provider event received between refreshes. This is a data and inference architecture requirement, not permission to connect a broker or place orders.

## Two distinct cadences
1. **Event cadence (source truth):** ingest each quote/trade event delivered by an approved provider, at the provider's actual delivery frequency. Do not throttle the raw archive to one event per second.
2. **One-second learning snapshot cadence:** derive a timestamped snapshot every UTC second from the events received for that provider/feed. A snapshot may be marked empty, stale, incomplete or delayed; never fabricate a quote to fill a gap.

A provider advertising a stream does not necessarily provide every market tick. Record the feed's documented sampling, aggregation, throttling and delay characteristics. The one-second cadence is XAMI's processing cadence, not a claim that the provider emits one event each second or that every feed is a complete view of OTC gold.

## Provider separation
Keep each provider/feed as an independent stream. Do not silently blend OANDA, IBKR, Saxo, FXCM Pro or specialist-vendor observations into a synthetic "global XAUUSD" quote. Cross-feed comparison is a separate feature that reports divergence, availability and freshness without overwriting provider observations.

## Snapshot contents
Each per-feed one-second snapshot should retain:
- UTC interval start/end and snapshot creation time;
- provider, feed ID, exact instrument and market type;
- event count and source sequence range where supplied;
- first/last bid and ask, last midpoint and spread;
- bid/ask/mid high-low and spread min/max/mean over the interval;
- source-time and receive-time freshness/latency diagnostics;
- gap, stale, out-of-order, duplicate, crossed-quote and abnormal-spread flags;
- explicit no-event status when no valid quote arrived.

All price calculations must use decimal-safe arithmetic at the ingestion/aggregation boundary. Do not infer traded volume from quote counts or broker quote-size fields. Quote-size semantics remain provider-specific.

## Learning versus model updates
The live system may recompute causal features and market-state estimates on every incoming event, and publish a one-second state snapshot. This is **not** the same as updating model weights every second. Online weight updates can amplify bad data, feedback loops and transient market noise. Initially, persist observations and labels, run shadow/inference evaluation, and retrain only through versioned, reproducible offline experiments with walk-forward and untouched holdout controls. Any future online-learning mode requires a separately reviewed design, drift safeguards, rollback and explicit authorization.

## Freshness and fail-closed behaviour
- Track source timestamp separately from local receive timestamp.
- Use receive time for operational freshness; use source time for market chronology and provider clock diagnostics.
- Configure freshness thresholds per feed based on documented update cadence; do not assume one universal threshold.
- If the feed disconnects, stops updating, becomes stale, crosses quotes, changes instrument identity or produces invalid timestamps, mark the feed unhealthy and prevent its state from being treated as current.
- A one-second timer must not turn an old quote into a fresh observation.
- Reconnects must record gaps and session boundaries; never silently backfill live state with future data.
- Keep raw payloads before normalization, subject to the validated rights authorization process.

## Provider qualification
Before enabling a provider adapter, document and verify:
- exact XAUUSD instrument/market definition and legal entity;
- streaming transport, actual update semantics, sampling/throttling and latency;
- source and receive timestamps, sequence/event IDs and reconnect behaviour;
- historical coverage and whether historical data matches the live feed;
- quote size/depth meaning, if present;
- storage, internal research, model-training and commercial-use rights;
- retention, deletion, attribution, redistribution and API limits.

OANDA, IBKR, Saxo, FXCM Pro and specialist data vendors remain candidates, not approved live inputs. Their exact gold instrument coverage, stream semantics and rights must be checked against the relevant account and contract. IBKR's standard watchlist stream is snapshot-based; its tick-by-tick API and licensing have separate conditions. Saxo documents WebSocket streaming, but this alone does not prove the required XAUUSD instrument or data rights. No provider is selected by this architecture note.

## Proposed processing flow
Provider transport adapter -> raw event archive -> validation/normalization -> per-feed event-time and receive-time diagnostics -> causal feature engine -> per-feed one-second snapshot -> market-state inference -> risk/abstention layer -> paper-only decision log.

The raw event archive remains distinct from derived snapshots. Derived snapshots must carry the exact provider/feed identity and references to the contributing raw event IDs or a reproducible event range.

## Acceptance criteria for implementation
- Deterministic one-second bucket boundaries in UTC.
- Per-provider/feed isolation.
- Event-time ordering and explicit late/out-of-order event handling.
- Empty and stale intervals represented explicitly, never forward-filled as fresh.
- Exact event count and contributing event references.
- Reproducible calculations with decimal-safe prices.
- Tests for boundary timestamps, multiple events per second, no-event seconds, stale feeds, out-of-order events, duplicate events, provider isolation, reconnect gaps and invalid quotes.
- No provider network client, credential, live broker connection, model-weight update, order routing or deployment in this milestone.

## Research limitation
Until licensed live and historical XAUUSD bid/ask data are acquired, synthetic tests can validate processing mechanics only. They cannot establish prediction quality, market coverage, profitability or real-world latency.
