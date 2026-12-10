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
