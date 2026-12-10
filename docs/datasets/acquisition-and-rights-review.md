# XAMI historical dataset acquisition and provenance gate

## Objective
Find a legally usable, provider-identified historical XAUUSD bid/ask dataset for research. This work does not authorize broker integration or live trading.

## Non-negotiable acceptance gates
1. Spot XAUUSD only; do not substitute COMEX GC futures or LBMA benchmark fixes.
2. Preserve raw bid/ask observations, original timestamps and provider/feed identity.
3. Normalize timestamps to UTC without losing original precision or source timezone metadata.
4. Record the actual licence/agreement and permitted internal research, model training, commercial use, attribution, storage and redistribution rights.
5. Record provider, feed identifier, collection/redistribution chain, coverage, file format, schema, timestamp precision and SHA-256 for every original file.
6. Audit ordering, duplicates, crossed/locked quotes, invalid prices, spreads, gaps, daily coverage and provider session breaks. Flag anomalies; never silently repair raw data.
7. Keep provider streams separate. One broker feed is not a consolidated global OTC gold tape.
8. Keep raw files immutable and out of Git unless redistribution is expressly permitted. Commit manifests and derived audit reports instead.

## Free-source investigation — 2026-12-10

### Candidate 1 — CarlosSilva1 DataFeedPrice / Hugging Face
- GitHub: https://github.com/CarlosSilva1/DataFeedPrice/tree/main/XAUUSD
- Dataset: https://huggingface.co/datasets/CarlosSilva1/xauusd-ticks
- Dataset README advertises approximately 286.8 million tick observations from 2021-05-24 to 2026-05-24, UTC millisecond timestamps, bid/ask prices, bid/ask volume fields and Parquet partitions.
- Dataset README describes the source only as an “aggregated tick feed reconstructed from broker data for personal backtesting research”. It does not identify the broker(s), upstream feed(s), account/venue, collection authorization, aggregation methodology, or permission chain.
- The README declares CC BY 4.0 and says commercial use is permitted with attribution. That declaration is not independently verified.
- Creative Commons explains that a licensor must be authorized to grant the relevant rights, and CC licences only grant rights the licensor has authority to license. A CC badge therefore does not prove that upstream broker/database rights were cleared.
- **Status: best remaining technical candidate, but NOT RIGHTS-APPROVED. Do not download or ingest until the uploader supplies verifiable upstream source and rights evidence.**

### Candidate 2 — Dukascopy public XAUUSD history via dukascopy-node
- Discovery page: https://www.dukascopy-node.app/instrument/xauusd
- The independent downloader advertises free tick and OHLC history, but it is not endorsed by Dukascopy.
- Official terms: https://www.dukascopy.com/swiss/english/legal-pages/terms-of-use/
- The terms restrict website/downloaded material to personal, non-commercial use absent written agreement, prohibit automated scraping/data-mining without prior express written consent, and prohibit constructing a database from website information.
- **Status: BLOCKED for XAMI's automated research database under standard published terms unless written permission or a separate applicable licence is obtained. Do not download via the tool under the current evidence.**

### Candidate 3 — Touhid-HZ Dukascopy-derived archives
- 2025: https://github.com/Touhid-HZ/xauusd-tick-data-2025
- 2026: https://github.com/Touhid-HZ/xauusd-tick-data-2026
- These repositories identify Dukascopy as the upstream feed and provide weekly compressed bid/ask tick files.
- Their MIT licence covers code/packaging, not automatically the underlying market data. The upstream Dukascopy terms issue remains.
- **Status: BLOCKED pending written upstream authorization or a separate applicable licence.**

### Candidate 4 — goldprice.dev
- Documentation: https://goldprice.dev/docs/historical
- Free tier advertises only recent daily XAU/USD bars (30-day window); longer daily history and intraday bars require paid tiers.
- **Status: supplementary only; not a historical tick-level bid/ask substitute.**

### Candidate 5 — EV Trading Labs
- Catalogue: https://evtradelabs.com/data
- Advertises free XAUUSD OHLC bars derived from Dukascopy ticks, with several timeframes and years.
- As the stated upstream source is Dukascopy, the same upstream rights issue must be resolved. OHLC bars also do not replace raw tick bid/ask data for the core execution evaluator.
- **Status: blocked/pending upstream rights; supplementary only even if rights are cleared.**

## Detailed review: CarlosSilva1 rights and provenance gate
The dataset is technically attractive because its declared schema matches XAMI's bid/ask evaluator and its five-year period could support chronological folds. However, the public card leaves critical questions unanswered:
1. What exact broker(s), feed(s), legal entity and instrument contract supplied the observations?
2. Was the data collected by the uploader under an agreement that permits extraction, aggregation, publication and downstream commercial reuse?
3. Does the upstream agreement permit granting CC BY 4.0, including database rights where applicable?
4. Are any third-party rights, database rights, contractual restrictions or confidentiality obligations excluded from the declaration?
5. What does bid_volume/ask_volume represent in the original feed? Are these quote sizes, broker-specific liquidity indicators, or something else? Do not treat them as centralized traded volume.
6. How were feeds aggregated, deduplicated and timestamped? Were provider streams combined? Were missing intervals or outliers removed?
7. Can the uploader provide a source statement, sample provenance, licence evidence and an immutable version/snapshot identifier?

Acceptance requires a written, attributable answer and supporting licence/permission evidence. If upstream source identity cannot be disclosed publicly, it must at least be independently verifiable under appropriate confidentiality. A public CC BY declaration alone is insufficient for XAMI's risk standard.

## Acquisition decision
No candidate is currently approved for core empirical XAMI research. Do not download, ingest, train on, or publish any candidate data until rights approval is recorded. The provenance manifest must be completed per immutable file/partition and SHA-256 verified before ingestion.

## Pilot protocol after approval
1. Acquire one recent complete month first, not the full archive.
2. Preserve the original files and record immutable source revision, file size, SHA-256 and acquisition timestamp.
3. Audit schema, chronology, duplicates, crossed quotes, invalid prices, spread distribution, gaps, daily/session coverage and timestamp precision.
4. Report counts and exclusions with reasons; never silently repair.
5. Keep short- and long-horizon baselines separate.
6. Freeze provider, date range, costs, baseline settings, label horizons and acceptance criteria before the untouched holdout.
7. Run purged walk-forward folds and pre-registered execution-cost scenarios; report sample sizes and uncertainty.
8. Keep raw data out of Git unless redistribution is expressly permitted.

## Manifest
Use `docs/datasets/manifest.template.json`. Rights status remains `pending_review` until upstream authority and applicable terms are verified. Research ingestion requires `research_approved` or `commercial_approved`, recorded evidence and matching checksums.

## Source notes
Candidate claims are source-page descriptions, not independent verification, endorsement or legal advice. Recheck terms at acquisition time.