# XAUUSD provider selection gate

**Status: no provider is approved for XAMI ingestion yet.** This is a technical and licensing gate, not a statement that a vendor is unusable forever.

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
