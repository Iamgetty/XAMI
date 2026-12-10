# XAMI historical dataset acquisition and provenance gate

## Objective
Acquire a legally usable, provider-identified historical XAUUSD bid/ask dataset for research. This is not a broker integration and does not authorize live trading.

## Non-negotiable acceptance gates
1. Instrument is spot XAUUSD; do not substitute COMEX GC futures or LBMA benchmark fixes.
2. Preserve raw bid and ask observations, source timestamps and provider/feed identity.
3. Normalize timestamps to UTC without losing original precision or source timezone metadata.
4. Obtain the actual license/agreement and record permitted research, model training, commercial use, attribution, storage and redistribution rights.
5. Record provider, feed identifier, collection/redistribution chain, coverage, file format, bid/ask fields, timestamp precision and SHA-256 for every original file.
6. Validate quote ordering, duplicates, crossed/locked quotes, zero/negative prices, spread distribution, gaps, daily coverage and provider session breaks. Flag; never silently repair source data.
7. Keep provider streams separate. One broker/OTC feed is not a consolidated global gold tape.
8. Keep raw files immutable and out of Git unless the license explicitly permits committing and redistribution. Store manifests and derived audit reports in Git.

## Free-source investigation — 2026-12-10

### Candidate C: Dukascopy public XAUUSD history via dukascopy-node
- Discovery page: https://www.dukascopy-node.app/instrument/xauusd
- The downloader documents free XAUUSD tick and OHLC history, with tick and intraday bars from 2003-05-05; the interface supports bid/ask selection and UTC date ranges.
- The downloader explicitly says it is an independent, unaffiliated tool using Dukascopy's publicly available APIs; it is not endorsed or vetted by Dukascopy Bank SA.
- Status: **technical acquisition lead; rights pending**. Before ingesting, inspect the applicable Dukascopy terms and confirm that the intended internal research, model-training and any future commercial use are permitted. The downloader's MIT licence applies to the downloader software, not the market data.
- This is currently the best first technical pilot candidate because it provides direct date-range selection and tick resolution, but it is not yet a legally approved dataset.

### Candidate D: Touhid-HZ packaged Dukascopy-derived tick archives
- 2025: https://github.com/Touhid-HZ/xauusd-tick-data-2025
- 2026: https://github.com/Touhid-HZ/xauusd-tick-data-2026
- The repositories describe weekly compressed CSVs with UTC millisecond timestamps, bid/ask, and per-side volume, sourced from Dukascopy's public feed. The 2026 repository reports approximately 90.4 million rows through early December; the 2025 repository reports approximately 71.4 million rows.
- The repositories distinguish the MIT licence for code/packaging from the underlying data, which they say belongs to its original source and is redistributed for research purposes.
- Status: **not approved**. Do not infer that MIT grants data rights. Verify the original source terms and the redistributor's authority before use. The 2026 archive is still updated, so record a fixed snapshot and checksum if it is later approved.

### Candidate E: CarlosSilva1 DataFeedPrice / Hugging Face XAUUSD ticks
- Repository: https://github.com/CarlosSilva1/DataFeedPrice/tree/main/XAUUSD
- Dataset: https://huggingface.co/datasets/CarlosSilva1/xauusd-ticks
- The repository describes approximately 286.8 million XAUUSD bid/ask observations from 2021-05-24 through 2026-05-24, millisecond UTC timestamps and Parquet partitions. The dataset page labels it CC BY 4.0 and the README describes an aggregated feed reconstructed from broker data for personal backtesting.
- Status: **rights and upstream authority pending**. The public CC BY label is a claim to verify against the actual upstream broker/feed rights and the uploader's authority to grant it. The similarly named Arpanbh listing appears to mirror the same dataset and is not independent corroboration.

### Candidate F: goldprice.dev free historical bars
- Documentation: https://goldprice.dev/docs/historical
- The free tier documents daily XAU/USD bars for the most recent 30 days, not historical tick-level bid/ask data.
- Status: **supplementary only**. It cannot substitute for the tick-level bid/ask pilot required for XAMI's execution-aware evaluation.

## Candidate research — 2026-12-10

### Candidate A: Hugging Face CarlosSilva1/xauusd-ticks
Dataset page: https://huggingface.co/datasets/CarlosSilva1/xauusd-ticks

Published metadata states CC BY 4.0, approximately 287 million rows, millisecond timestamps, bid/ask and volume fields, with displayed coverage from 2021-05-24 through 2026-05-22. The card needs inspection for original feed source, collection process, data rights and attribution obligations. The platform license label is not proof that the uploader had authority to relicense underlying broker data. Treat as pending review, not approved research input. The Arpanbh listing appears to have the same row count/schema and is not independent corroboration.

### Candidate B: Tick Data Download XAUUSD
Product page: https://tickdatadownload.com/en/forex-xauusd.html

Vendor advertises bid/ask tick history from 2003-05-05, daily UTC files, CSV export and paid access. Before purchase, obtain written confirmation of named upstream source(s), feed identity, internal research/model-training/commercial rights, derived model/result rights, storage/team access/redistribution restrictions, correction policy, gaps, update policy, timestamp precision, session/holiday/DST calendar, quote semantics and volume meaning. Advertised price is not a substitute for contract review.

## Decision
Neither candidate is approved for empirical XAMI research. Do not ingest, train on or publish data until rights review is recorded. If approved, create a completed manifest per file/partition and verify SHA-256 before ingestion.

## First empirical protocol after approval
1. Start with one recent complete month as a pilot, not the full multi-year archive.
2. Run source integrity and coverage diagnostics; publish counts and exclusions with reasons.
3. Compare session coverage, spread distribution and update cadence; do not call tick counts market volume.
4. Freeze data period, provider, baseline settings, cost assumptions, label horizons and acceptance criteria before evaluating the untouched holdout.
5. Run short and long baselines separately through purged walk-forward folds and pre-registered cost scenarios.
6. Report results with sample sizes, uncertainty, provenance and limitations.

## Manifest
Use docs/datasets/manifest.template.json. Rights status must remain pending_review until license and upstream authority are checked. Research ingestion requires research_approved or commercial_approved, recorded evidence and a matching file checksum.

## Source notes
Candidate descriptions are based on pages reviewed on 2026-12-10. These are discovery leads, not endorsements or legal conclusions.


## Critical rights finding — Dukascopy terms review

Official terms: https://www.dukascopy.com/swiss/english/legal-pages/terms-of-use/

The official terms state that website use and downloaded material are limited to the user's own personal, non-commercial use absent a written agreement. They also prohibit automated scraping/bot/data-mining access without prior express written consent and prohibit using the website information to construct a database. This conflicts with the proposed automated historical-download and research-database workflow for XAMI.

**Decision: Dukascopy is not an approved XAMI source under the standard published terms. Do not download via dukascopy-node, mirror packaged archives derived from that feed, or use them in XAMI's research database unless written permission or a separate applicable data licence is obtained.** A public endpoint, free download, or third-party MIT packaging licence does not override the source provider's terms.

The Touhid-HZ 2025/2026 archives explicitly describe their data as Dukascopy-derived and for research/education/personal use; their MIT language is limited to code/packaging and does not establish rights to the underlying quotes. Treat them as blocked by the same upstream rights issue pending written authorization.

The CarlosSilva1 dataset remains a possible independent candidate only if the uploader can document the original broker/feed, collection authority, and permission to grant CC BY 4.0 over the actual data. Its own description says the feed was reconstructed from broker data for personal backtesting; the public licence badge alone is insufficient evidence.

The Crystal Ball Markets daily XAUUSD series is a central-bank reference/mid-rate, not executable OTC spot bid/ask. It may be useful as a coarse contextual cross-check if its attribution/link conditions are followed, but it is not eligible for the core bid/ask execution evaluator.
