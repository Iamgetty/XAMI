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
