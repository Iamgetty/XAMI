# XAUUSD provider selection gate

**Status (superseding the historical review below): Exness and TickFeed supplier approvals have been confirmed by the user for XAMI. TickFeed retention is approved indefinitely. Their remaining gates are technical qualification and secure access, not obtaining the same supplier approvals again. Other vendors below remain subject to their own stated status and evidence.

## AllTick — technically interesting, not approved for trading research

Official AllTick developer materials advertise spot gold coverage, best bid/ask quote snapshots, tick data, historical time series and WebSocket streaming. The developer page describes millisecond-push streaming and long-range historical replay. Its FAQ says commodity update frequency varies and is dependent on market activity, source and platform performance; the stated average delay is not a per-event latency guarantee.

However, AllTick's official documentation, developer page and pricing page carry a site-wide restriction: data is informational only, not intended for trading or investing, and must not be redistributed. Its Terms of Service also reserve data/IP rights to AllTick and prohibit copying, disseminating, selling or exploiting content without explicit written consent. A free plan includes a Gold demo product and one WebSocket connection, but that does not override the use restriction or grant a right to train/develop a trading system.

**Decision:** do not ingest AllTick data into XAMI's strategy training, backtest or live decision path unless AllTick provides explicit written permission covering automated trading-system research/development, retention, derived features, backtesting, and any later commercial use. Do not interpret a free API key or a demo symbol as a data licence.

References:
- https://alltick.io/documentation
- https://alltick.io/developers
- https://alltick.io/terms
- https://alltick.io/pricing
- https://alltick.io/faqs

## Interactive Brokers — promising broker-feed candidate, access still unverified

IBKR's official materials identify XAUUSD/XAGUSD as unallocated gold/silver for qualifying UK and Ireland customers. Its USGOLD product is restricted to US legal residents. IBKR also lists XAUUSD as a supported commodity contract pattern in TWS API documentation, and states that live API market data generally requires the applicable market-data entitlement. TWS API supports streaming and tick-by-tick data, subject to product, subscription and contract limitations.

This does **not** yet prove that a particular XAMI operator can obtain the required XAUUSD bid/ask stream or historical tick-by-tick observations through an API from their jurisdiction/account. The account region, product eligibility, API contract resolution, market-data entitlement, history depth, timestamp precision, and retention/derived-use permissions must all be confirmed. Do not silently substitute COMEX GC/MGC futures or a CFD for the intended spot/OTC XAUUSD feed.

**Decision:** prioritize a read-only IBKR feasibility check if an eligible account and permissions are available. Before writing a vendor adapter, obtain an API contract-details response and a small authorized sample showing bid, ask, source timestamps, receive timestamps, sequence behavior and history availability. Confirm terms for storing raw events and using derived signals for a trading system.

References:
- https://www.interactivebrokers.com/support/faq/content/trade-metals-through-interactive-brokers-35791970
- https://www.interactivebrokers.com/support/faq/content/obtain-real-time-data-via-95554814
- https://www.interactivebrokers.com/docs/tws-api/contracts/commodities
- https://www.interactivebrokers.com/support/faq/content/idealpro-35783809
- https://www.interactivebrokers.com/support/faq/content/tickers-gold-silver-cfds-38437534

## Adapter acceptance checklist

No adapter should be considered production-ready until all are evidenced:

1. Exact instrument is spot/unallocated XAUUSD or a clearly labelled broker-specific XAUUSD quote; no futures/CFD coercion.
2. Provider and feed identity are stable and present on every observation.
3. Bid and ask are both supplied; crossed, zero, stale and invalid observations are rejected.
4. Source event timestamp and local receive timestamp are both preserved; source precision and timezone are documented.
5. Observed update cadence and latency are measured from a sustained sample. Do not fabricate millisecond events or infer missing updates.
6. API entitlement, jurisdiction, data retention, research, model-development and trading-use rights are documented in writing.
7. Historical depth, pagination, gaps, corrections, duplicate semantics and rate limits are tested.
8. A real sample passes the provenance manifest, immutable raw archive, feed-health and replay paths before strategy evaluation.

Until those conditions are met, XAMI remains on synthetic tests and approved offline datasets only. No credentials, live feed or order route are assumed.


## Licensing re-check — IBKR API is not an approved XAMI secondary feed (2026-12-11)
A current IBKR Market Data API FAQ adds material restrictions that narrow the earlier feasibility assessment. IBKR says API market data may be used only for trading-related purposes connected to the subscriber's own IBKR brokerage account(s); it is not a general market-data feed. The FAQ also says derived works/models based on API data may not be created or distributed, including models trained on the data and outputs sold or distributed to others. Local storage is limited to the subscriber's own trading-related use, and data may not be uploaded into a third-party-accessible system.

**Updated decision:** do not select IBKR as XAMI's shared/product research data source on the standard API licence. It may be reconsidered only if IBKR and relevant upstream vendors grant written permissions specifically covering XAMI's intended use, model development, storage and any downstream distribution. This is a material change from the earlier preliminary candidate status.

Official references:
- https://www.interactivebrokers.com/docs/market-data/faq
- https://www.interactivebrokers.com/support/faq/content/may-use-market-data-accessed-1698661862
- https://www.interactivebrokers.com/support/faq/content/store-save-market-data-locally-1698661958

## Other source leads — not yet approved
- A public Hugging Face dataset named `CarlosSilva1/xauusd-ticks` states CC-BY-4.0 and describes 286M+ XAU/USD tick rows, but also describes the feed as reconstructed from broker data for personal backtesting. The uploader's authority to relicense upstream broker observations, full bid/ask semantics, completeness, event timestamps and provenance have not been independently established. Treat it as an audit lead only; do not ingest or rely on it until provenance and rights are independently verified.
- CommodityPriceAPI's current terms distinguish internal-use plans from commercial-product and distribution licences. Its product may be useful for slower commodity-price cross-checks, but the present review has not established tick-level XAUUSD bid/ask or millisecond cadence. Do not use it as the primary high-frequency feed without a documented endpoint/sample and the appropriate licence.
- LSEG's market-data licensing materials explain that derived-data and AI usage may require additional non-display/derived-data permissions, depending on upstream content and use case. This is a potential enterprise procurement route, not an assumed entitlement.

References:
- https://huggingface.co/datasets/CarlosSilva1/xauusd-ticks
- https://www.commoditypriceapi.com/terms
- https://www.lseg.com/content/dam/lseg/learning-centre/documents/how-to-optimise-financial-data-for-ai-presentation-slides.pdf

No secondary source is approved by this review. The requirement remains a written grant for XAMI's exact research/model-development, retention, derived-feature, backtesting and downstream-use scope.


## TickFeed — supplier-approved; technical qualification in progress (2026-12-11 review, status corrected 2026-12-12)

Official product materials advertise XAUUSD bid/ask quotes, quote age/freshness, millisecond source timestamps, and paginated historical tick data described as raw tick history covering approximately six rolling months. The provider describes its upstream as a professional OTC dealing feed but does not publish the upstream provider identity. It warns that observations can be delayed, incomplete, revised or inaccurate and says users should not rely on TickFeed as their only source for trading decisions. Its public integration materials list REST and an MCP server; they do not establish a dedicated push WebSocket stream or guarantee millisecond arrival cadence. Millisecond timestamp precision must not be confused with millisecond delivery frequency.

The current Terms of Service (published 9 November 2026) grant a non-exclusive, non-transferable, revocable licence to use received data within one's own software, trading systems, research, analysis and AI applications, and to display data or derived charts/results incidentally within one's own application. They prohibit resale, sublicensing, redistribution or publication of the raw data as a feed/API/file/dataset without written permission. This is materially more compatible with XAMI's research and trading-system use than AllTick's published restriction.

**Decision:** advance TickFeed to vendor clarification and controlled technical evaluation; do not mark it approved or build an adapter yet. The public terms do not explicitly settle the precise retention period and archival rights, model training/parameter fitting, derived-feature retention, cloud processing/subprocessors, multi-user access inside a hosted XAMI service, or future commercial deployment of model outputs. Obtain written confirmation that these activities are permitted for the specific XAMI use case, including use of the feed alongside Exness, and clarify whether upstream rights permit the promised use. Also obtain an authorized sample and verify exact quote schema, source timestamp semantics, transport/poll limits, rate limits, pagination, corrections, gaps, duplicate behavior, historical retention and observed delivery cadence. Do not treat TickFeed as an independent venue-wide consolidated gold tape; OTC spot quotes are provider-specific.

Official references:
- Product and XAUUSD capabilities: https://tickfeed.pro/
- Terms of Service, especially sections 5 and 8: https://tickfeed.pro/terms

No TickFeed account, API key, paid credit, dataset download or integration has been created. No secondary source is approved yet.


## TickFeed technical and licence re-check (2026-12-11)
The current official developer guide adds the following technical details:
- XAUUSD REST tick-history pages return up to 10,000 observations, oldest-first, with millisecond UTC timestamps; multiple quotes may share one millisecond and there is no sub-millisecond timestamp, sequence number or tick ID. Preserve response order and row position; do not deduplicate solely by timestamp.
- The provider describes this as every bid/ask change in its own upstream-recorded history, with roughly six rolling months available. It is a provider-specific OTC quote stream, not a consolidated tape.
- The guide describes its tick clock as an upstream trading-server clock converted from UTC+2/UTC+3, with the API server NTP-synchronized. Its age_seconds is calculated from API server time; this is useful clock metadata but still requires empirical comparison against XAMI's local receive clock and independent clock synchronization.
- REST/MCP are documented; a dedicated push/WebSocket tick stream is not established. The latest-price endpoint labels quotes fresh up to 120 seconds, which is not a millisecond live-delivery guarantee.
- Rate limit is 120 requests/minute/account; tick history costs one billing unit per started 1,000 returned ticks. The current guide lists $0.002 per unit, but prices can change.

The Terms of Service licence use within the customer's own software, trading systems, research, analysis and AI applications, and incidental display of derived charts/results. They prohibit raw-data redistribution and competing data services without written permission. They do not explicitly resolve raw-data retention duration, model training/parameter fitting, cloud/subprocessor processing, multi-user hosted access, or use of the resulting model in a commercial XAMI service. Upstream source identity is not published in the developer guide.

**Decision (superseded):** user-confirmed supplier approval and indefinite TickFeed retention are accepted project decisions. Do not request them again. Remaining technical work is to configure the existing credential securely, resolve the endpoint-specific HTTP 401, archive a bounded authorized sample, and validate same-millisecond ordering, pagination, corrections, gaps, freshness, clock behavior and actual cadence. Supplier approval does not prove endpoint availability or grant unrestricted raw redistribution; preserve the approved scope and applicable terms.

Official references: https://tickfeed.pro/terms and https://tickfeed.pro/developer-guide.

TickFeed's documented metals session schedule is Sunday 18:00 to Friday 17:00 America/New_York, with a daily 17:00–18:00 New York break. XAMI now has a DST-aware calendar implementation for this schedule. The provider states exchange holidays are not modelled, so the calendar is a documented baseline only and must not be treated as complete holiday/session truth.
