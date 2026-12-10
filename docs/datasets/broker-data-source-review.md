# XAMI broker and commercial data-source review

**Review date:** 2026-12-10  
**Instrument scope:** XAUUSD spot/OTC gold only  
**Status:** Candidate investigation; no provider approved, no credentials requested, no data downloaded, no connection established.

## Decision

Add broker-originated feeds and specialist data vendors to the XAMI acquisition programme. Treat every provider as an independent feed with its own symbol definition, pricing methodology, session calendar, quote precision, latency, coverage and contractual rights. Never merge streams into a fictitious global XAUUSD tape.

A broker API that exposes prices for trading does not automatically grant rights to bulk historical extraction, long-term storage, model training, redistribution, resale or commercial deployment. Obtain written confirmation of each intended use before acquisition and ingestion.

## Candidate review

### 1. OANDA v20 — priority broker/API enquiry

Official documentation:
- API guide: https://help.oanda.com/us/en/faqs/api-user-guide.htm
- Developer introduction: https://developer.oanda.com/rest-live-v20/introduction/
- API product overview: https://www.oanda.com/sg-en/platforms/rest-api/

Documented capabilities:
- v20 REST API and streaming pricing interfaces.
- Historical pricing access advertised back to 2005.
- Historical candle endpoint supports bid, ask and midpoint price components.
- API access requires an eligible v20 account and API token; account/division availability varies.

Unverified for XAMI:
- Whether XAU_USD is available to the specific OANDA legal entity/account division that can onboard us.
- Whether historical endpoint coverage for XAU_USD includes the granularity and depth needed.
- Whether raw historical tick-level bid/ask history is available (the cited candle endpoint is not proof of historical tick access).
- Whether API terms permit bulk research storage, feature/model training and commercial use in a future XAMI service.
- Rate limits, retention limits, redistribution restrictions, costs and institutional arrangements.

**Status: high-priority enquiry, not approved.** First request a written XAU_USD instrument/coverage confirmation, sample schema, historical granularity and data-use licence. Do not confuse permission to trade through the API with permission to build a commercial research dataset.

### 2. FXCM / FXCM Pro — institutional feed enquiry

Official materials:
- FXCM Pro APIs: https://www.fxcm.com/pro/market-data/api/
- FXCM Pro price feed: https://www.fxcm.com/pro/market-data/fx-price-feed/
- Public FXCM tick-data repository: https://github.com/fxcm/MarketData

Documented capabilities:
- FXCM Pro advertises live feeds, historical prices and APIs (Java, FIX and ForexConnect); its market-data pages are directed at institutional/professional clients.
- FXCM Pro describes a best-bid/best-offer aggregation process across liquidity providers.
- The Pro price-feed page advertises historical tick/price data for its FX symbols, plus downloadable minute/hour/day data.

Important limitation:
- The public FXCM tick-data repository's listed instrument set does not include XAUUSD.
- The cited FXCM Pro pages do not, by themselves, establish that XAUUSD historical tick bid/ask is included in a package available to XAMI.

**Status: conditional institutional enquiry.** Ask FXCM Pro specifically whether its CFD feed includes spot-metal XAUUSD, whether historical tick bid/ask can be licensed, the underlying price/venue definition, and whether internal research/model training/commercial use are allowed. Do not infer gold coverage from FX coverage or from a separate volume product.

### 3. Specialist historical tick-data vendor — commercial alternative

Candidate:
- TickDataDownload XAUUSD page: https://tickdatadownload.com/en/forex-xauusd.html

The vendor advertises historical XAUUSD bid/ask tick records from 2003 onward and a daily-updated dataset. This is a vendor claim, not an independently audited coverage or provenance result.

Before purchase, obtain:
- The actual upstream broker/feed(s), account type and collection chain.
- Whether the feed is one broker's OTC CFD pricing, a composite, or another instrument.
- Exact coverage, gaps, timestamp precision, corrections and quote-size field definitions.
- Contractual rights for internal storage, research, model training, commercial use and redistribution.
- A representative sample and immutable file checksum.
- Written confirmation that the vendor can grant every right it purports to grant.

**Status: candidate for a small licensed pilot only after written rights/provenance review.** Do not treat a low advertised price or a vendor download page as sufficient legal clearance.

### 4. Additional vendors and broker feeds

Continue discovery for provider-identified XAUUSD historical bid/ask and streaming feeds. Require the same provenance and rights checklist. A broker feed may be useful even when it is not globally representative; preserve it as its own source.

## Required provider questionnaire

1. What legal entity supplies the feed, and what is the exact instrument definition (spot OTC XAUUSD, CFD, futures, or other)?
2. Is the quote stream single-provider, liquidity-provider aggregated, or composite? Identify the upstream source where contractually disclosable.
3. Is historical tick-by-tick bid and ask available? State coverage dates, granularity, timestamp precision/timezone, schema and known gaps.
4. Is live streaming available, and what are the rate limits, latency characteristics, maintenance windows and session calendar?
5. What do volume/size fields mean? Are they quote sizes, broker-specific liquidity, executed volume, or something else?
6. May XAMI store raw data, create derived features, replay it, backtest, train models and retain trained model parameters?
7. Are internal research and future commercial operation permitted? Is a separate commercial/institutional licence required?
8. May derived statistics be published? May raw data or derived datasets be redistributed? What attribution is required?
9. What are the fees, minimum commitments, usage caps, retention limits and termination/deletion obligations?
10. Can the provider supply the governing agreement, API/data licence, sample file and a written statement of rights?

## XAMI integration and research gates

No provider adapter should be connected until the acquisition is approved. Once approved, implement one adapter per provider behind a common normalized quote contract while preserving the original payload and provider-specific metadata.

Minimum normalized observation:
- provider and feed identifier;
- instrument as supplied and normalized XAUUSD mapping;
- source timestamp and UTC-normalized timestamp;
- bid and ask with original precision;
- optional quote size fields with documented semantics;
- source sequence/event identifier when supplied;
- receive timestamp and ingestion latency;
- market/session status and source metadata.

Quality controls:
- preserve raw observations immutably;
- reject malformed, non-positive or crossed quotes from feature/replay use while retaining an audit record;
- detect duplicates, out-of-order events, gaps, stale data, spread outliers and clock drift;
- record reconnects and sequence gaps;
- never interpolate or silently repair raw prices;
- keep provider streams separate for evaluation and report provider-specific results;
- compare overlapping feeds for disagreement and regime sensitivity without declaring one a global truth.

## Current blockers and next steps

1. Request provider documentation and written rights answers; no contact has been sent by this project.
2. Confirm XAU_USD access and historical tick availability with OANDA.
3. Confirm spot-metal XAUUSD coverage and institutional terms with FXCM Pro.
4. Request provenance, sample and commercial research licence from specialist vendors before buying.
5. Compare providers on coverage, quote quality, latency, cost and contractual scope.
6. Only after approval, acquire a small pilot sample, checksum it, register its manifest and run ingestion/quality diagnostics.

No broker credentials, account tokens, raw market data, broker connections, orders or live execution are authorized by this review.


## Additional provider/API findings — 2026-12-10

This section records further official-documentation checks. It narrows the difference between a live price stream, a historical bar endpoint and a true historical bid/ask tick archive.

### OANDA v20 — important live-stream sampling limitation

Official endpoint reference: https://developer.oanda.com/rest-live-v20/pricing-ep/

The documented pricing stream sends **at most four prices per second per instrument (one per 250 ms window)**. If multiple prices are created during a window, only the price in effect at the end of that window is sent. OANDA explicitly notes that subscribers may therefore miss intermediate prices during rapid movement and may observe different samples depending on stream-window alignment.

Implications:
- Do not call this a complete tick-by-tick tape.
- It may be useful for a lower-frequency live context feed and broker-specific execution quote observation.
- It is not sufficient by itself to reconstruct every quote change or validate microstructure features that depend on all quote events.
- Historical bid/ask candle components are not historical tick records.

Official user guide also documents historical candle requests with bid/ask/mid components and a maximum 5,000 candles per request: https://help.oanda.com/us/en/faqs/api-user-guide.htm.

**Revised status:** high-priority candidate for live sampled quotes and historical bid/ask bars; raw tick completeness remains unproven and must be confirmed.

### FXCM public tick archive — explicit personal-use restriction

Official public repository: https://github.com/fxcm/MarketData

The README lists its supported instruments (major/minor FX pairs) and does not list XAUUSD. It states timestamps are UTC, data points are indicative and based on lowest spreads available exclusively on Active Trader accounts, and the data is for personal use under its EULA.

Implications:
- The public archive is not a usable XAUUSD data source based on its published instrument list.
- Its personal-use statement is not sufficient permission for XAMI commercial model development.
- FXCM Pro remains a separate institutional enquiry; obtain explicit confirmation of XAUUSD spot-metal/CFD coverage and commercial research rights.

Official FXCM Pro API page describes APIs with live feeds and historical prices and states the information is intended for institutional/professional clients: https://www.fxcm.com/pro/market-data/api/. Its historical-price page advertises tick-level history for its FX symbols, not proof of gold coverage.

**Revised status:** public archive excluded for XAMI XAUUSD research; FXCM Pro only as a conditional institutional enquiry.

### Interactive Brokers — historical bid/ask tick API candidate

Official TWS API reference: https://www.interactivebrokers.com/docs/tws-api/doc/md/historical-ticks

The API documents `reqHistoricalTicks` with `whatToShow="BID_ASK"`, a maximum of 1,000 data points per request, a three-year historical-tick availability limit, and a Level 1 Top of Book market-data subscription requirement.

Unverified for XAMI:
- Whether an eligible IBKR account and contract definition exposes the exact XAUUSD spot/CFD instrument required, rather than a gold future or another metal product.
- Whether the relevant contract has historical bid/ask ticks available for the required periods.
- Whether the market-data agreement permits the intended raw-data storage, model training and commercial use.
- Any account permissions, subscriptions, pacing limits, API availability and regional restrictions.

**Status: conditional technical candidate.** The API supports historical bid/ask tick requests in principle, but that alone does not prove XAUUSD contract availability or commercial rights. Keep futures and spot/CFD instruments strictly separate.

### Saxo OpenAPI — bid/ask historical chart candidate, not tick evidence

Official API overview: https://www.home.saxo/platforms/api  
Historical price documentation: https://openapi.help.saxo/hc/en-us/articles/4405260778653-How-can-I-get-historical-prices  
Current chart endpoint note: https://openapi.help.saxo/hc/en-us/articles/4417053702801-How-can-I-get-historical-daily-closing-prices

Saxo documents streaming quotes and historical chart data. Its historical FX examples return bid/ask OHLC fields. The current daily-price help article notes Chart v1 is retired and uses Chart v3.

Unverified for XAMI:
- Whether XAUUSD is exposed to the relevant Saxo account as the precise instrument/asset type we need.
- Available historical depth and minimum chart horizon for that instrument.
- Whether raw bid/ask tick history is available (bar OHLC examples do not establish this).
- Commercial rights for storage, model training and onward commercial use.

**Status: candidate for historical bid/ask bars and live quote enquiry; tick-level suitability not established.**

## Updated capability matrix

| Provider | Live quote evidence | Historical evidence | XAUUSD tick status | Commercial rights |
|---|---|---|---|---|
| OANDA v20 | Stream documented; max 4 price updates/sec/instrument, intermediate changes may be omitted | Bid/ask candles documented | Not proven; stream is sampled, not complete tick tape | Must confirm |
| FXCM public archive | Public archive is historical files, not live feed | Tick archive for listed FX pairs | XAUUSD absent from published instrument list | Personal-use EULA statement; unsuitable for assumed commercial use |
| FXCM Pro | Institutional live feed/API advertised | Tick-level history advertised for FX symbols | XAUUSD not proven | Must negotiate/confirm |
| Interactive Brokers | Live market data/API exists; instrument-specific access to verify | Historical `BID_ASK` ticks API; last 3 years; Level 1 subscription | Contract-specific XAUUSD availability unverified | Must confirm |
| Saxo OpenAPI | Streaming quotes documented | Historical bid/ask OHLC for FX examples | Raw XAUUSD ticks unproven | Must confirm |
| TickDataDownload | Not established by cited page | Advertised historical XAUUSD bid/ask ticks | Vendor claims; provenance/sample pending | Must verify contract and rights |

## Revised acquisition priorities

1. **OANDA:** ask first about XAUUSD instrument access, historical tick completeness beyond sampled stream, historical bid/ask depth, and rights for storing/training/commercial use.
2. **Interactive Brokers:** request confirmation of exact spot/CFD XAUUSD contract availability, historical BID_ASK tick permissions and three-year limit, plus data-use rights.
3. **FXCM Pro:** ask whether spot-metal XAUUSD is available in the institutional CFD feed and in historical tick packages.
4. **Saxo:** verify the XAUUSD instrument/asset type, chart history and whether tick-level access exists; do not treat FX OHLC examples as proof of gold coverage.
5. **TickDataDownload:** request source provenance, sample, coverage/gap report and signed rights terms before any purchase.
6. Keep FXCM's public archive out of the XAUUSD candidate pool unless its instrument coverage or licence changes.

No provider has been contacted, no account has been opened or connected, and no data has been acquired.


### Additional IBKR and Saxo access constraints

Further official documentation checks:
- IBKR says historical API data has the same subscription requirements as live top-of-book data; its API may not return historical data where the instrument/data type is unavailable in TWS charts. General historical access therefore needs instrument-specific subscription verification: https://www.interactivebrokers.com/docs/tws-api/historical_data.html.
- IBKR says real-time API data typically requires a paid market-data subscription; forex and cryptocurrency are stated exceptions, but that does not establish the subscription rule for a gold CFD/metal contract: https://www.interactivebrokers.com/support/faq/content/obtain-real-time-data-via-95554814.
- IBKR tick-by-tick API documentation notes request limits, including no more than one tick-by-tick request for the same instrument within 15 seconds: https://interactivebrokers.github.io/tws-api/tick_data.html. This must be considered in adapter design and is not evidence of unlimited event delivery.
- Saxo says non-Forex instrument market data is disabled by default in the live environment until enabled, and simulation provides delayed market data: https://openapi.help.saxo/hc/en-us/articles/4418427366289-How-do-I-enable-market-data.
- Saxo OpenAPI distinguishes streaming Prices from lighter InfoPrices snapshots/streams; this is a delivery-interface distinction, not proof that every underlying quote event is exposed: https://developer.saxobank.com/openapi/learn/trade.

These constraints further reduce assumptions: contract availability, account entitlement, market-data subscription, API pacing, and asset-specific permissions must all be checked before ranking a provider as operationally suitable.
