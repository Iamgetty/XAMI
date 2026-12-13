# Continuous multi-market gold intelligence and XAUUSD learning architecture

## Objective
XAMI must continuously observe the XAUUSD execution market and the wider gold ecosystem while each source is open. Its intelligence universe includes independently identified gold CFDs across approved brokers, spot gold, COMEX gold futures, gold ETFs and relevant cross-market drivers. The target user experience is event-driven state/feature updates with at least one-second derived snapshots where appropriate, while preserving every approved provider event received between refreshes. This is a data, inference and learning architecture requirement, not permission to connect a new provider or place live orders.

## Two distinct cadences
1. **Event cadence (source truth):** ingest each quote/trade event delivered by an approved provider, at the provider's actual delivery frequency. Do not throttle the raw archive to one event per second.
2. **One-second learning snapshot cadence:** derive a timestamped snapshot every UTC second from the events received for that provider/feed. A snapshot may be marked empty, stale, incomplete or delayed; never fabricate a quote to fill a gap.

A provider advertising a stream does not necessarily provide every market tick. Record the feed's documented sampling, aggregation, throttling and delay characteristics. The one-second cadence is XAMI's processing cadence, not a claim that the provider emits one event each second or that every feed is a complete view of OTC gold.

## Provider separation
Keep each provider/feed/instrument as an independent stream. This includes broker-specific CFDs, spot/OTC XAUUSD, COMEX GC/MGC futures, gold ETFs and related drivers such as DXY, US yields/real yields and silver. Never silently blend observations into a synthetic "global XAUUSD" quote. Cross-market comparison is a separate feature that reports divergence, availability, freshness, session and relationship context without overwriting native observations. Normalize units, currencies, contract multipliers, futures expiry/rolls and trading calendars before calculating relationships.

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
The live system should recompute causal features, market-state estimates, cross-market relationships and uncertainty diagnostics as approved events arrive, and publish configured live snapshots. It must also support continuous improvement from accumulated observations and verified outcomes. Live feature/state adaptation and model-weight updates are distinct capabilities. Candidate models may be refreshed continuously, but online weight adaptation must be isolated from the active model and gated by data-quality checks, drift monitoring, shadow/canary evaluation, versioning, audit trails, promotion thresholds and rollback. Do not let every tick blindly rewrite live model weights or allow unverified outcomes to contaminate learning. Offline walk-forward and untouched-holdout evaluation remain mandatory before promoting a candidate.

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
Provider transport adapter -> rights/provenance gate -> source-specific raw event archive -> validation and instrument-aware normalization -> event-time/receive-time and session diagnostics -> per-source feature engine -> cross-market time alignment and relationship features -> live market-state inference -> candidate-learning/shadow evaluation -> risk/abstention layer -> paper decision log; after separate authorization and safety validation, the XAUUSD execution path adds sizing -> order lifecycle -> position management -> broker reconciliation.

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


## Gold-market source taxonomy and normalization

The execution instrument remains XAUUSD. Other gold-market instruments are context sources, not interchangeable execution prices:

| Source class | Examples | Required native metadata |
|---|---|---|
| Gold CFDs | XAUUSD and broker-specific suffixes across providers | Broker, exact symbol, contract size, digits, point/tick, bid/ask, trading hours, financing and execution terms |
| Spot / OTC gold | Provider-specific XAU/USD spot quotes | Provider/feed, bid/ask, quote convention, source time, session and sampling semantics |
| Gold futures | COMEX GC and MGC | Contract month, expiry, roll mapping, tick size/value, multiplier, exchange session, bid/ask and volume/open interest provenance |
| Gold ETFs | GLD, IAU | Exchange, currency, session, price/volume, corporate-action and fund metadata |
| Cross-market drivers | DXY, US Treasury yields/real yields, silver and macro events | Native instrument, units, currency, event/release time, source and revision semantics |

A correlation or lead/lag feature must be calculated from time-aligned observations and must account for different sessions, holidays, stale periods, futures rolls, ETF trading hours and publication/revision times. Never forward-fill a closed market as if it were live, or infer causality from correlation alone.

## Continuous-learning lifecycle

1. **Observe:** ingest approved events and retain exact source identity, timestamps and provenance.
2. **Adapt live state:** update causal features, regimes, cross-market context and confidence/uncertainty as observations arrive.
3. **Record outcomes:** associate predictions with later observed movement and, once paper/live execution is separately available, actual fills, costs and position outcomes.
4. **Generate candidates:** periodically or continuously train/update isolated candidate models using only rights-approved, quality-screened data and labels.
5. **Shadow and validate:** compare candidates with the active model on chronological walk-forward windows and untouched holdout data; monitor drift, calibration, tail risk and execution-cost sensitivity.
6. **Promote or reject:** require explicit versioned promotion criteria; preserve model/data/config lineage and a fast rollback path.
7. **Audit:** record which source observations and model version contributed to every decision.

Online learning is a target capability, not a claim that the current repository already updates model weights. No model may learn from an unapproved feed, contaminated future label, unverified synthetic outcome or data whose licence excludes retention/model development.


## Implemented offline foundation: independent gold-market context streams

`app/intelligence/cross_market.py` now provides a bounded in-memory context primitive for approved broker-CFD, spot/OTC, gold-futures and gold-ETF observations. Each stream is keyed by provider, feed, exact instrument, market type and (for futures) contract month. Observations require source/receive timestamps, currency, quote units and approved rights evidence. The snapshot reports each stream's own return, spread and source/receive age; stale streams expose no current return. It never compares absolute prices between different instruments or silently joins futures rolls.

This is not yet live multi-provider ingestion, durable storage, cross-market decision integration or continuous model-weight learning. It deliberately contains no network adapters and no live execution. The next steps are a rights-aware generalized raw-event archive, event-time alignment and causal cross-market feature integration, followed by candidate-model evaluation.


## Implemented: durable cross-market raw-event archive

`app/data/cross_market_event_store.py` adds an append-only SQLite archive for approved broker-CFD, spot/OTC, gold-futures and gold-ETF observations. It stores provider/feed/instrument/market identity, exact futures contract month, source and receive timestamps, bid/ask, currency, quote unit, rights status/evidence, content type and the original payload bytes with SHA-256 verification.

The new table shares a SQLite database file safely with the legacy `RawEventStore` while leaving its XAUUSD-only schema and API unchanged. Each record can be recovered after process restart in immutable archive append order using an event-ID cursor. Explicit provider event IDs are idempotent only when the complete stored event identity and payload agree; conflicting reuse fails. Events without provider IDs remain distinct even when their bytes match.

The archive intentionally retains late/out-of-order arrivals in append order rather than silently sorting them. A later event-time synchronizer must detect chronology violations and decide eligibility for causal features. The archive does not itself establish licence validity: callers must supply an approved observation only after independent rights review. It does not connect a vendor, feed the decision engine, or enable online learning or execution.


## Event-time versus availability-time alignment

The in-memory context snapshot now accepts independent `as_of` (market/source event-time cutoff) and optional `received_as_of` (decision availability-time cutoff). When replaying an XAUUSD decision, use the anchor quote's source timestamp for `as_of` and its receive timestamp for `received_as_of`. This excludes both observations from the future market timeline and observations that had not yet arrived when the decision was made. Source age is measured against the event-time cutoff; receive age is measured against the availability-time cutoff. Omitting `received_as_of` preserves the previous single-cutoff behavior.

This is a causal alignment primitive, not yet an archive-to-context replay service. It does not correct source clock offsets, infer missing events, normalize futures/ETF returns into spot prices, or guarantee that independent feeds have synchronized clocks. Clock-quality and source-specific session/freshness policies remain required before cross-market features can influence XAUUSD decisions.
