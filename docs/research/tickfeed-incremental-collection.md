# TickFeed incremental collection and latency contract

## Provider capabilities verified against the current TickFeed developer guide

- TickFeed documents REST endpoints, not a WebSocket/push stream.
- `GET /v1/ticks/XAUUSD` returns individual recorded bid/ask changes, oldest first, with millisecond UTC timestamps.
- Multiple distinct ticks can share one millisecond. There is no sub-millisecond timestamp, sequence number or tick ID.
- When a page is truncated, the next page must use the exact provider-supplied `next_start_time`; deriving a cursor from the last tick timestamp can repeat or skip same-millisecond records.
- The documented account limit is 120 requests per minute across the account. A single tick-history request is billed per started 1,000 returned ticks, not per 1,000 requests.
- `GET /v1/price/XAUUSD` is a latest-quote snapshot, not a stream. It has a distinct wider spread basis from historical ticks. Never substitute it for historical bid/ask or Exness execution costs.
- The provider documents a freshness label on the price endpoint. Cached/stale values must never be treated as live.

Official reference: https://tickfeed.pro/developer-guide

## Collector added

`app/data/tickfeed_collector.py` adds a caller-driven `TickFeedIncrementalCollector`:

- Polls the historical tick endpoint over a bounded overlapping source-time window.
- Follows `next_start_time` exactly across every truncated page.
- Keeps same-millisecond distinct quote updates.
- Suppresses already-observed overlap events using timestamp/bid/ask multiplicities rather than timestamp-only or set-based deduplication.
- Has a configurable rolling-minute request budget capped at the provider's documented 120/min; default is 90/min to leave capacity for health/diagnostic calls.
- Exposes fetched/emitted/overlap counts, request count and source-time window.
- Does not create its own timer, thread or background worker. The runtime scheduler must call it at a measured cadence and monitor the remaining provider request budget.

## Important limits

1. This is REST polling, not millisecond push delivery. A caller can schedule polls no faster than the provider's rate limit and actual request latency permits.
2. Tick timestamps have millisecond precision, not sub-millisecond sequence precision. Exact identical same-millisecond events that arrive late cannot be perfectly distinguished from replay because the provider exposes no unique tick ID.
3. The collector cursor and overlap ledger are currently in memory. Restart-safe ingestion must recover its start point from the durable archive/checkpoint before starting the provider transport.
4. The adapter preserves the original response bytes for provenance. Each event in a page currently carries the same page-level response payload; event-level raw payload decomposition is not claimed.
5. No supplier request has been made by this code change. API key, approved exact feed identity/evidence, rights scope and authorized account sample are still needed before real ingestion.
6. TickFeed is intelligence input only. Exness MT5 `XAUUSDm` remains the sole intended execution venue; TickFeed's price/spread is not the execution quote.

## Validation

Synthetic unit tests are in `tests/test_tickfeed_collector.py`. They cover provider pagination, multiple same-millisecond ticks, repeated overlap polls, cursor progression across quiet periods and rate-budget fail-closed behavior. These tests do not prove live supplier latency, continuity, data completeness or trading performance.


## Restart recovery and archive acknowledgement

`app/data/tickfeed_checkpoint.py` adds an atomic SQLite checkpoint keyed by exact provider, feed and instrument. It persists:
- source-time cursor and initial lower bound;
- overlap signature multiplicities (millisecond timestamp, bid, ask);
- rolling-minute request reservation timestamps.

The collector accepts `checkpoint_store=TickFeedCheckpointStore(path)`. When enabled, a poll result remains pending until the caller has successfully archived all of its returned events and calls `collector.acknowledge_archived(result)`. A second poll is blocked while a result is pending. Each outbound request reservation is persisted before the HTTP request, so process restarts do not reset the rolling-minute budget.

This is deliberately at-least-once, not exactly-once. If the process crashes after archive writes but before checkpoint acknowledgement, the prior cursor is recovered and overlap may be archived again. If archival fails, do not acknowledge; retry the same `collector.pending_result` before polling again. TickFeed supplies no unique event ID, so perfect duplicate identity cannot be established for identical same-millisecond ticks. The caller must not acknowledge until every event has passed the approved-source ingestion/archive path.


## Rights-gated archive pipeline

`app/data/tickfeed_archive_pipeline.py` connects the collector to `ApprovedSourceIngestionService`. It requires a collector with a durable checkpoint store, reuses an unacknowledged pending result after an archive failure, archives each event through the exact provider/feed/instrument/purpose grant, and acknowledges the checkpoint only after every returned event is accepted.

This does not make the event inserts and checkpoint write one atomic database transaction. If a multi-event batch partially archives and then fails, retry can create duplicate archive rows for events already inserted. The behavior is explicitly at-least-once; downstream replay/feature construction must be able to detect/reconcile duplicate observations. No event is silently skipped by advancing the cursor on a failed archive.

## Account credential preflight

`app.data.tickfeed_preflight` provides a credential-safe first connection check. Copy `.env.example` to a local `.env` (the repository `.gitignore` excludes `.env`) and set `TICKFEED_API_KEY` locally, or export it through the deployment secret manager. Do not commit or paste the key into chat.

Run the free account/authentication checks first:

```powershell
$env:TICKFEED_API_KEY = "<your-key>"
C:\Python313\python.exe -m app.data.tickfeed_preflight
```

This checks `/v1/usage` and `/v1/symbols` and reports whether XAUUSD is listed. It does not make a billable tick request or archive data. Only after confirming the account and balance, explicitly request one sample:

```powershell
C:\Python313\python.exe -m app.data.tickfeed_preflight --sample-tick
```

The sample flag makes one billable historical tick request (TickFeed charges per started 1,000 ticks; the one-tick sample is one unit). The key is never printed. Do not put the actual key in shell history on a shared machine; prefer a protected local environment/secret store. The adapter feed ID `tickfeed-rest-ticks` is XAMI's internal source identifier, while the provider instrument is `XAUUSD`.

## HTTP authentication diagnostics

The official developer guide distinguishes the common failure classes: HTTP 401 `unauthorized` (missing, wrong or revoked key), HTTP 402 `insufficient_balance`, and HTTP 403 `two_factor_required` or `account_inactive`. It also notes that the edge may reject generic default User-Agent values; XAMI's adapter and preflight send a descriptive XAMI User-Agent.

The TickFeed adapter and preflight now expose only a small allowlisted provider error code alongside the HTTP status. They never print the response body, provider message, URL query, headers or API key. This makes a 401 diagnostically distinguishable from a 403 two-factor requirement without leaking credentials. If the authenticated usage/symbol endpoints and live-price endpoint succeed but historical ticks still return `401 unauthorized`, that is an endpoint-specific access failure to investigate with TickFeed's API status/support; it is not fixed by changing XAMI's supplier-approval record. No key should be pasted into chat or committed to source control.

Official reference: https://tickfeed.pro/developer-guide
