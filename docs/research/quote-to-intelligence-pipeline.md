# Rights-gated quote-to-intelligence pipeline

## What is connected
`QuoteIntelligencePipeline` joins three existing components into one provider-neutral vertical slice:

1. The exact original provider event bytes are appended to the rights-gated raw archive.
2. Source and receive timestamps are assessed by the provider/feed health monitor.
3. A normalized XAUUSD quote is passed to the causal paper decision engine.

The pipeline is instantiated for one provider/feed and rejects identity mismatches. It requires an explicit receive timestamp and approved data rights. It returns the raw archive event ID, feed-health snapshot and decision snapshot.

## Fail-closed behavior
Directional BUY/SELL output is overridden to NO_TRADE when feed health is degraded, stale, disconnected or recovering, or when measured delivery latency exceeds the configured decision limit. The raw event remains archived for diagnosis. A source timestamp that violates the decision engine's chronology is rejected after the raw event has been preserved.

## Boundaries
- No provider adapter, socket, polling loop, broker SDK, credential or external network access is included.
- The caller must supply original payload bytes; the pipeline does not re-serialize parsed JSON and claim it is the original event.
- Provider timestamps and receive timestamps remain distinct.
- A healthy single feed is not a representation of the entire OTC XAUUSD market.
- Decisions remain paper/research only. No order construction or execution.
- The local SQLite raw archive is not a tamper-proof production data lake.

## Validation
Synthetic tests verify exact-byte archival, paper decision flow, latency veto, provider/feed isolation and receive-timestamp requirements. These tests establish mechanics only; they do not validate a live provider, data licence, strategy edge or profitability.


## Source-clock alignment is mandatory for latency claims

The feed-health monitor no longer interprets raw `received_at - source_timestamp` as delivery latency unless the caller supplies an independently established `source_clock_offset` (defined as local clock minus provider source clock). Without that calibration, delivery latency remains unknown; the feed monitor does not falsely label a future-dated provider timestamp as a negative network delay. The paper decision pipeline fails closed to `NO_TRADE` while the source clock is unaligned, even if quote chronology and feed freshness otherwise look healthy.

A supplied offset is an explicit calibration input, not something inferred from a single quote. XAMI must establish and document the provider clock's alignment and uncertainty against a trusted time reference before enabling latency-sensitive decisions. The user's successful Exness probe showed the source timestamp ahead of the local observation timestamp, so no offset is currently approved. Synthetic tests exercise both calibrated and uncalibrated paths; they do not calibrate the live broker clock.
