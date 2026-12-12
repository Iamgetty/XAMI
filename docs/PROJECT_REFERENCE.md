# XAMI — Canonical Project Reference

> **This is the durable source of truth for XAMI.** Read this document before planning, coding, researching, reviewing, or continuing work. Update it whenever an agreed project decision, milestone, architecture, research result, test result, or limitation changes.

**Repository:** https://github.com/Iamgetty/XAMI  
**Project name:** XAMI  
**Execution instrument:** XAUUSD only (initial Exness MT5 broker symbol `XAUUSDm`).  
**Intelligence universe:** XAUUSD CFDs across approved providers, spot gold, gold futures, gold ETFs and relevant cross-market/macro drivers; each instrument/feed remains separately identified and rights-gated.  
**Document status:** Living project charter and continuity record  
**Last updated:** 2026-12-12


## Current status override — 2026-12-12

This section supersedes older historical entries below wherever they conflict with the current confirmed status.

- **Supplier approvals:** the user confirmed that Exness and TickFeed supplier approvals for XAMI have already been obtained. Do not ask the user to obtain these same approvals again or list supplier approval acquisition as an open gate.
- **TickFeed retention:** the user confirmed indefinite retention approval. Represent this as `retention_days=None` / no retention expiry for the approved TickFeed raw-data grant. Do not treat retention approval as a missing permission.
- **Rights scope:** respect the approved provider terms and exact grant. TickFeed's published terms permit use within the customer's own software, trading systems, research, analysis and AI applications, and incidental derived display; raw-data redistribution/resale is restricted absent written permission. Do not infer unrestricted raw redistribution, sublicensing or any broader downstream rights.
- **Technical onboarding:** adapters, collector, secure-environment credential lookup, rights-gated archive pipeline and persistent checkpoints exist. Remaining work is technical: configure credentials through a secure local/secret-manager path, resolve the TickFeed historical-ticks endpoint's observed HTTP 401, obtain a bounded real sample, and validate source timestamps, pagination, same-millisecond ordering, gaps, duplicates, freshness, clock behavior and restart recovery. No verified TickFeed sample is currently archived. The adapter and preflight now surface only allowlisted HTTP error codes (without response bodies or secrets), to distinguish unauthorized-key, balance and two-factor/account failures.
- **Exness:** Exness remains the intended initial execution route for exact MT5 symbol `XAUUSDm`. The read-only probe/collector foundation exists; authenticated sustained continuity/history/restart qualification and current contract/session verification remain external technical gates. No live orders are enabled.
- **Cross-market replay:** the unified causal archive bundle, domain-separated feature builder and end-to-end research pipeline now exist. Exact-head CI run #784 passed on 2026-12-12: **610 passed, 1 existing dependency deprecation warning** (https://github.com/Iamgetty/XAMI/actions/runs/48986015898). Outputs remain diagnostic-only and are not connected to BUY/SELL/NO_TRADE or order execution.
- **PR stack:** PR #40 remains open, draft and unmerged; it depends on the preceding M5 branch stack. Do not merge or deploy without explicit authorization.
- **Stage 1:** remains open until real supplier data and Exness continuity qualification pass, trusted clocks/calendars are validated, and integrated features undergo real-data ablation and untouched chronological out-of-sample evaluation. Synthetic CI does not establish predictive edge.

## 1. Original vision
Build XAMI as an autonomous, continuously learning gold-market intelligence and trading system. Its execution focus is XAUUSD, initially through Exness MT5 XAUUSDm; its intelligence must extend beyond one broker/feed to relevant gold CFDs, spot gold, COMEX gold futures, gold ETFs and cross-market drivers. Correlate these sources without treating their prices, sessions, liquidity or contract structures as interchangeable. Study price movement, continuation, false moves, reversals and multi-market context; independently decide BUY, SELL or NO_TRADE; calculate risk; and ultimately execute and manage trades autonomously after the required validation and explicit live-trading authorization. Zero losses cannot be guaranteed; design for risk control, uncertainty detection, abstention, continuous evaluation and rollback.

## 2. Non-negotiable scope
1. XAUUSD only unless explicitly changed.
2. Movement-following first; continuation and trend following are central.
3. Research short and long horizons separately.
4. Historical research, replay, backtesting and paper trading before execution.
5. No broker connection, credentials, live orders or production execution without explicit approval and safety review.
6. Never fabricate data, results, profitability, fills or tests.
7. No martingale, grid recovery, uncontrolled averaging down or automatic risk escalation.
8. Preserve provider, instrument and market-type identity; one broker feed is not the global OTC gold market and tick count is not global traded volume. Gold CFDs, spot, futures and ETFs are distinct instruments, not interchangeable quotes.
9. Record implementation, research, failures and limitations in GitHub.
10. No silent changes to scope, risk policy or execution permissions.

## 3. Market intelligence research
Study regimes, direction, persistence, momentum, acceleration, trend structure, breakouts, acceptance/rejection, false breakouts, reversal risk, multi-horizon context, feed quality, execution reality and uncertainty. Extend intelligence across independently identified gold CFDs from multiple brokers, spot/OTC XAUUSD, COMEX GC/MGC futures, gold ETFs (for example GLD/IAU), and relevant drivers such as DXY, US Treasury yields/real yields, silver and macroeconomic/geopolitical events. Align observations by event time and session; normalize units, currencies, contract multipliers, futures rolls, ETF trading hours and CFD specifications before computing relationships. Never merge raw prices into a fictitious consolidated gold tape. Claims such as liquidity sweeps or institutional manipulation require suitable order-flow/venue evidence; ordinary quote ticks alone do not prove them.

## 4. Data and research integrity
Use timestamped, rights-approved observations with provider, feed, instrument, market type, venue/broker, units, currency and session metadata at the finest precision supplied; preserve source events before normalization; isolate feeds; enforce chronology; flag duplicates, gaps, jumps, crossed quotes and abnormal spreads without silently rewriting source data. Use licensed data with documented provenance and coverage. Use chronological partitions, walk-forward and untouched holdout. Prevent look-ahead leakage. Keep offline future labels separate from causal live features. Distinguish spot XAUUSD from CFDs, futures and ETFs.

## 5. Evaluation standard
Evaluate net expectancy after costs, drawdown and duration, adverse/favourable excursion, loss tails/streaks, profit factor, turnover, exposure, trade frequency, spread/slippage sensitivity, latency, stale/rejected/partial fills, regime/session splits, sample sizes/uncertainty, baselines, ablations, walk-forward and untouched holdout. Win rate alone is insufficient.

## 6. Safety architecture
Risk veto can block any action. Missing, stale, invalid or conflicting data fails closed. Define exposure, sizing, daily-loss, drawdown and kill-switch limits before execution-capable work. Separate signal, risk, order construction, execution and reconciliation. Keep secrets out of source/logs. The intended end state is autonomous trade execution and position management; current research/paper components do not constitute live execution. No live execution without explicit approval and independent review. Continuous learning must use versioned candidate models, shadow evaluation, drift monitoring, promotion gates and immediate rollback; never let unvalidated updates silently replace the active decision model.

## 7. Architecture
- `app/`: API, market contracts, state baseline, risk veto and paper decision log.
- `app/data/`: provider-aware raw-first event ingestion (millisecond-capable), quality diagnostics, SQLite, replay, causal tick features, derived one-second snapshots and explicit dataset provenance/rights/checksum gates.
- `app/behavior/`: causal descriptors, breakout state machine and offline labels.
- `app/evaluation/`: cost-aware event-driven evaluation, quote-count and elapsed-time/session-aligned partitions, explicit future-label purging, fold-level stability/uncertainty summaries, and fixed-intent execution-cost sensitivity analysis.
- `app/strategies/`: transparent, causal XAUUSD short-duration and longer-horizon movement-following research baselines, plus fold-isolated evaluation and paired execution-cost sensitivity across purged walk-forward plans.
- `docs/research/`, `docs/experiments/`, `tests/`.

## 8. Milestone ledger
### M1 — Foundation
Branch `xami/foundation-m1`; PR https://github.com/Iamgetty/XAMI/pull/1. FastAPI, XAUUSD bid/ask contract, market-state baseline, risk veto, paper decision recorder, research docs and CI. Initial reported local tests: 7 passed.

### M2 — Data intelligence
Branch `xami/data-intelligence-m2`; PR https://github.com/Iamgetty/XAMI/pull/2. Provider-labelled CSV ingestion, XAUUSD validation, SQLite idempotency, chronological/source-scoped replay, data-quality diagnostics and causal tick-count features. Licensed historical data remains outstanding.

### M3 — Market behaviour intelligence
Branch `xami/market-behaviour-m3`; PR https://github.com/Iamgetty/XAMI/pull/3. Causal momentum, acceleration, persistence, volatility, range expansion, structure descriptors, breakout candidate/acceptance/rejection and offline future labels. Head `836f7ec9305ad2ababd95465b514e96ce31847c7`; two CI push runs succeeded. Empirical validation is incomplete.

### M4 — Cost-aware evaluation
Branch `xami/cost-aware-evaluation-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/5 against M3. Bid/ask evaluator, quote latency, spread rejection, slippage, commission, financing, partial fills, liquidation attempts and metrics. Head `024dc963a81c4304a54ba32e52f20132ac212120`; CI run https://github.com/Iamgetty/XAMI/actions/runs/48508343253 passed. Synthetic fixtures validate mechanics only.

### M4 follow-up — Walk-forward and holdout
Branch `xami/walk-forward-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/6 against M4. Expanding chronological folds, disjoint test windows, optional embargo and separate trailing holdout. Head `4bb0390c8e310b99f5b4becc6c21d0cbdc09021f`; CI run `48554629328` passed. Windows are quote-count based.

### M4 follow-up — Time-based windows and session alignment
Branch `xami/time-based-evaluation-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/7 against PR #6. Adds elapsed-UTC-duration folds, elapsed embargo, optional trailing holdout and caller-supplied session-boundary snapping. Session calendars are not hard-coded; caller must supply complete provider-specific boundaries. Synthetic tests validate mechanics only; empirical performance remains untested. Implementation head `5655e323e7b30db790912d29b33926f52225e49d` passed GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48556567432. The subsequent reference-only commit does not change application or test code.

### M4 follow-up — Future-label purging
Branch `xami/label-purging-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/8 against PR #7. Adds `purge_ticks` and `purge_duration` to quote-count and elapsed-time walk-forward planners. Purge and embargo are separate explicit intervals; defaults preserve existing behavior. The caller must declare the maximum forward-label horizon used by its experiment. Historical feature lookback is not automatically purged because causal past-only features may legitimately use earlier quotes. Synthetic mechanics tests only; no empirical market-performance claim. Application/test tree `e025ad36635f896af2c97cd73f8f69454a334e14` passed GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48558524836 (56 tests passed). The final run includes an edge case where a supplied session boundary falls between quote timestamps; training is kept strictly before the raw cutoff.

### M4 follow-up — Independent movement-following baselines
Branch `xami/baseline-strategies-m4`; draft PR against PR #8. Adds separate short-duration momentum/persistence (8-quote lookback) and longer-horizon trend/persistence (60-quote lookback) reference strategies. Both use explicit, unoptimized thresholds, spread filter and target-position changes. Decisions are causal; fold calls may use pre-test history for warm-up while emitting only test-interval intents. Synthetic tests only; no licensed historical data, parameter fitting or profitability claims. Implementation commit `d6d5f941fa070f94b1c7493fcd154fd547bcb512` passed GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48559253176 (63 tests passed).

### M4 follow-up — Fold-isolated baseline evaluation
Branch `xami/baseline-walkforward-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/10 against baseline PR #9. Adds fold-by-fold evaluation for both quote-count and elapsed-time purged plans. Each baseline may use pre-test history for causal warm-up but emits intents only inside that fold's test interval; the cost-aware evaluator receives only the test slice. A separate explicit holdout evaluator prevents automatic holdout reuse. Exact implementation head `b0eab07914b0d47a4efd6f736b7f424cd02995b2` passed CI run https://github.com/Iamgetty/XAMI/actions/runs/48559693267 (67 tests passed). Synthetic orchestration tests only; no empirical market-performance claim.

### M5 — Monitored live paper trading
Only after M4 evidence: feed health, stale/outlier/disconnection handling, paper order lifecycle, monitoring, audit logs, alerts and kill switches. No real capital/live orders.

### M6 — Broker integration research
Only after paper evidence and explicit approval: broker specifications, execution/cost/margin/liquidation rules, security and independent review. Live trading remains disabled without explicit authorization.

### M4 follow-up — Fold stability and uncertainty
Branch `xami/stability-analysis-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/11. Adds fold-level dispersion, trade concentration and losing-streak summaries plus a deterministic moving-block bootstrap interval for mean fold return. The interval is descriptive and depends on fold count/block length; it is not a significance guarantee. Final application/test tree `8ce4aa691ace266a2ab273375a9035b6c4e20bc3` passed CI run https://github.com/Iamgetty/XAMI/actions/runs/48560843731 (73 tests passed). This CI passed for exact implementation/test head `5b616c6e17d04639a5622b27e46a34766f43a549` and tree `8ce4aa691ace266a2ab273375a9035b6c4e20bc3`. Synthetic mechanics tests only; licensed data and empirical validation remain outstanding.

### M4 follow-up — Execution-cost sensitivity analysis
Branch `xami/cost-sensitivity-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/12. Replays fixed XAUUSD target intents across explicit slippage, commission, financing and spread-threshold scenario grids. Reports P&L, drawdown, fill/rejection and residual-exposure outcomes without regenerating signals. Exact implementation/test head `291812c3cfa80014f1b58bd555d68ae15bfdb276` passed GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48561880282 (82 tests passed). Synthetic mechanics tests only; cost assumptions are hypothetical until calibrated to documented provider/broker terms. No empirical market-performance conclusion.

### M4 follow-up — Fold-level baseline cost sensitivity
Branch `xami/fold-cost-sensitivity-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/13. Adds fold-level execution-cost sensitivity for each baseline separately. Target intents are generated once per fold and reused across every cost scenario; only walk-forward test windows are evaluated, never the reserved holdout. Synthetic mechanics tests only; no licensed data or empirical profitability evidence.

### M5 — Historical dataset provenance and free-source rights gate
Branch `xami/dataset-provenance-m5`; draft PR https://github.com/Iamgetty/XAMI/pull/14. Adds validated dataset manifests, rights-status gating and SHA-256 verification. The checksum verifier now rejects absolute paths, parent-directory traversal and symlink escapes outside the configured dataset root; rights flags are type-checked. Exact code/test head `d5085b2fdabad724e4cf0d350ea25fba541d54b6` passed GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48565322325. Free-source review: Dukascopy and derived archives are blocked under standard published terms absent written authorization; CarlosSilva1/Hugging Face is technically promising but upstream broker/feed identity and authority to grant CC BY 4.0 are unverified; goldprice.dev is daily-only on free tier; EV Trading Labs bars are also Dukascopy-derived. No dataset has been downloaded, approved or empirically evaluated. Detailed source review: `docs/datasets/acquisition-and-rights-review.md`.


### M5 follow-up — Broker and commercial data-source review
Branch `xami/broker-data-sources-m5`; draft PR pending, based on the M5 provenance/rights gate. Adds a documented broker/vendor acquisition plan for OANDA v20, FXCM Pro and a specialist XAUUSD tick-data vendor. OANDA documents streaming prices and historical pricing/candles, but XAU_USD availability, historical tick depth and commercial research rights must be confirmed for the applicable legal entity/account. FXCM Pro documents institutional APIs and historical FX prices; cited public instrument lists do not establish XAUUSD tick coverage, so gold availability must be confirmed directly. Specialist vendor tick coverage and advertised licensing remain vendor claims pending provenance and contract review. No contact, account connection, purchase, download or ingestion has occurred. Detailed checklist: `docs/datasets/broker-data-source-review.md`.

## 9. Open dependencies
Acquire licensed historical XAUUSD bid/ask data with source/coverage metadata and provider-specific session calendars, timezone and daylight-saving rules. Calibrate spread, slippage, commission, financing and latency assumptions to documented provider/broker terms. Validate both baselines and the cost-sensitivity/stability reports on real data across regimes and sessions. Define and validate risk/abstention limits. Freeze all research choices before the untouched holdout is evaluated. Tie every CI claim to the exact tested commit/tree.

## 10. Mandatory PR and continuity protocol
Every PR links this reference, states purpose/scope/acceptance criteria, lists files/design decisions, records hypotheses/data provenance/limitations, tests and exact-head CI, completed/partial/blocked work, risks and next steps, and updates this ledger. Keep PRs draft until evidence/review requirements are met. Never merge to main, deploy, connect a broker or enable live execution without explicit approval. At each continuation, reread this document and inspect current repository/PR/CI state. “Continue” does not authorize merges, deployment or live trading.

## 11. Current project truth
XAMI is an XAUUSD-only movement-following market-intelligence research system. Both short and long horizons matter. Zero losses cannot be guaranteed. All work belongs in GitHub. No live broker execution is authorized.


### M5 free-source rights review update
Official Dukascopy website terms restrict downloads to personal, non-commercial use absent written agreement, prohibit automated scraping/data-mining without express written consent, and prohibit constructing a database from website information. Therefore the Dukascopy feed and third-party archives derived from it are **blocked for XAMI's automated research database unless written permission or a separate applicable licence is obtained**. The MIT licence on downloader/packaging code does not grant rights to the underlying data. CarlosSilva1/Hugging Face remains pending upstream broker authority verification; Crystal Ball's daily reference prices are not executable bid/ask quotes. No free dataset is currently approved for core empirical evaluation.


### M5 follow-up — Provider-neutral quote contract
Branch `xami/provider-neutral-quotes-m5`; draft PR pending, stacked on `xami/broker-data-sources-m5`. Adds `app/data/quote_contract.py` with an immutable normalized quote record and adapter protocol. The contract preserves provider/feed identity, exact XAUUSD instrument identity, source and receive timestamps separately, UTC-normalizes aware timestamps, validates decimal bid/ask prices, and requires explicit semantics for optional quote-size fields. It converts explicitly into the existing provider-scoped `Tick` contract. Adds synthetic contract tests and `docs/datasets/provider-neutral-quote-contract.md`.

No provider adapters, network calls, credentials, raw-data downloads, persistence migration, broker connection or execution are included. Existing SQLite storage remains unchanged and does not persist the full normalized metadata. No real market data is present; tests validate schema mechanics only. CI must be checked against the final PR head before any test-pass claim.


### M5 follow-up — Rights-gated raw provider-event archive
Branch `xami/immutable-raw-events-m5`; draft PR pending, stacked on the provider-neutral quote contract branch. Adds `app/data/raw_event_store.py`, `tests/test_raw_event_store.py` and `docs/datasets/raw-provider-event-archive.md`. The local SQLite archive stores exact original payload bytes, SHA-256, provider/feed identity, exact XAUUSD instrument and market type, source/receive timestamps, content type, optional provider event ID, rights status and rights-evidence reference. Appends require `research_approved` or `commercial_approved`; pending/rejected data is blocked. Duplicate handling uses only an explicit provider event ID; identical bytes without an event ID remain distinct events. Checksum verification detects payload changes when the stored digest is unchanged.

Limitations: this is an offline local research prototype, not tamper-proof storage or a production data lake. Database administrators can still alter/delete rows; governed retention/deletion is required. No provider connection, credentials, downloaded data, encryption-at-rest, replication, retention scheduler, or live execution is included. Synthetic tests validate mechanics only. CI must be checked against the exact final PR head.


### M5 follow-up — Continuous market-learning cadence
Branch `xami/continuous-market-learning-m5`; draft PR stacked on `xami/immutable-raw-events-m5`. Adds `docs/research/continuous-market-learning.md` defining event-driven ingestion plus per-provider/feed UTC one-second learning snapshots. Preserve every approved source event at its actual delivered cadence; one-second snapshots are derived summaries and must explicitly represent empty, stale, delayed or unhealthy intervals without forward-filling old quotes as fresh. Keep providers isolated and record documented sampling/throttling semantics. Recompute causal features/state on incoming events, but do not equate one-second inference with automatic model-weight updates; initial learning remains reproducible offline retraining with walk-forward and untouched holdout controls. No live provider adapter, network access, credentials, broker connection, model updates, orders or deployment are included. Synthetic mechanics cannot establish feed coverage, predictive quality or profitability. Implementation and tests are pending.


### M5 follow-up — Deterministic one-second quote snapshots
Branch `xami/one-second-snapshots-m5`; draft PR stacked on the continuous-learning cadence branch. Adds `app/data/one_second_aggregator.py`, `tests/test_one_second_aggregator.py` and `docs/research/one-second-snapshots.md`. The in-memory aggregator buckets normalized XAUUSD quote events by UTC receive-time second and isolates provider/feed streams. It derives bid/ask first/last/high/low, midpoint high/low/last, spread min/max/mean, event count, source/receive timestamps, maximum delivery latency, sequence IDs and quality flags. Empty intervals contain no price values; stale intervals are explicitly marked; duplicate sequence IDs and source/receive chronology regressions are flagged without silently dropping events. Replay snapshots ignore events received after the requested snapshot creation time.

Synthetic tests cover aggregation, empty intervals, stale/fresh status, provider/feed isolation, out-of-order timestamps, duplicate sequence IDs, clock-skew flags, missing receive time, interval validation and exclusion of future events during replay. This is an in-memory deterministic primitive only: no scheduler, transport, persistence integration, bounded-memory policy, reconnect manager, clock synchronization, real feed or CI result is claimed until exact-head checks complete. No provider connections, credentials, broker integration, model-weight updates, orders or deployment.


### M5 follow-up — Millisecond-resolution raw-first event ingestion
Branch `xami/millisecond-event-pipeline-m5`; draft PR stacked on `xami/one-second-snapshots-m5`. Adds `app/data/event_ingestion.py` and `tests/test_event_ingestion.py`. The `RawFirstQuoteIngestor` writes exact provider payload bytes to the rights-gated raw archive before JSON decoding or normalization, then validates provider/feed identity, exact XAUUSD instrument and receive timestamp before admitting the quote to event intelligence. Malformed JSON and invalid normalized events remain archived but are not aggregated. Provider timestamps retain the precision supplied by the feed; Python datetime supports microseconds, so millisecond feeds are preserved without second-level rounding. The one-second aggregator remains a derived summary and does not throttle raw event ingestion.

Synthetic tests cover byte preservation, raw-before-parse ordering, malformed JSON retention, invalid instrument rejection, provider identity mismatch and receive-time mismatch. This is an offline integration primitive only: no provider transport, credentials, scheduler, production stream service, bounded-memory processing, reconnect manager, clock synchronization, model-weight updates, orders or deployment. No real feed or licensed dataset is connected. CI must be checked against the exact final PR head before claiming test success.


### M5 follow-up — Bounded event processing and backpressure
Branch `xami/bounded-event-processing-m5`; draft PR stacked on `xami/millisecond-event-pipeline-m5`. Adds `app/data/bounded_quote_processor.py`, tests and `docs/research/bounded-event-processing.md`. `BoundedQuoteProcessor` provides a fixed-capacity FIFO handoff between raw-first ingestion and the market-intelligence aggregator. When full, it raises `EventQueueFull` without evicting accepted quotes; because ingestion archives raw bytes first, the rejected event remains available for replay. Processing is deterministic and pull-based; if downstream aggregation fails, the queue head remains pending. Queue statistics expose capacity, pending, accepted, processed and rejected-full counts. Ingestion now compares timezone-aware UTC receive timestamps exactly rather than through floating-point epoch values.

Synthetic tests cover capacity enforcement, no silent eviction, FIFO draining, provider/feed isolation, downstream failure retention, invalid capacities/drain limits and raw archive preservation when the queue is full. This is not yet a production stream service: the existing aggregator still retains accepted events and per-feed metadata in memory, and the SQLite archive is not a high-throughput production store. No real feed, async worker, scheduler, reconnect manager, durable queue, broker connection, orders or deployment. CI must be verified on the exact PR head before claiming test success.


### M5 follow-up — Bounded market-state retention
Branch `xami/aggregator-retention-m5`; draft PR stacked on `xami/bounded-event-processing-m5`. Adds configurable per-feed receive-time retention (default 10 minutes), a hard retained-event budget (default 100,000), bounded sequence-ID duplicate history (default 50,000), pruning of expired one-second buckets and receive timestamps, and exact incomplete-history signalling. Snapshots for intervals older than the retained boundary return `INCOMPLETE` with `retention_window_expired`, never `EMPTY`. Capacity exhaustion raises without evicting retained quotes; too-old out-of-order quotes are rejected for recovery from the raw archive. Sequence history eviction is exposed by `sequence_history_truncated`. Synthetic tests cover pruning, incomplete snapshots, capacity rejection, old-event rejection, duplicate-history truncation and invalid configuration. Documentation: `docs/research/aggregator-retention.md`. Exact head `62eaca840b48956cc87b78ebc7828da9376494c5` passed GitHub Actions XAMI CI run https://github.com/Iamgetty/XAMI/actions/runs/48571426880. This bounds per-feed event state but does not globally cap the number of distinct feed identities; production feed registration must be bounded. No real data, provider service, broker, orders or deployment.


### M5 follow-up — Durable raw-event replay checkpoints
Branch `xami/durable-replay-checkpoints-m5`; draft PR stacked on `xami/aggregator-retention-m5`. Adds bounded composite-cursor replay to `RawEventStore`, fixed six-digit UTC microsecond timestamp serialization, a transactional monotonic SQLite `ReplayCheckpointStore`, and `RawEventReplayService` with checksum/rights/feed/instrument/timestamp validation before aggregation and checkpoint advancement. Delivery is explicitly at-least-once. Because the current aggregator is in-memory and not transactionally coupled to the checkpoint database, a new replay-service instance rebuilds aggregator state from the beginning of the raw archive; a process-local cursor resumes incremental work within the same instance. Invalid/tampered/unnormalizable events block feed advancement and require investigation; no silent skip/dead-letter policy is implemented. Synthetic tests cover cursor ordering including same-time events, checkpoint isolation/monotonicity, partial replay, restart reconstruction and failure without checkpoint advancement. Research note: `docs/research/durable-replay-checkpoints.md`. Exact final PR head `bf846e5608466269590bd953d11d0c14af237706` passed GitHub Actions XAMI CI run https://github.com/Iamgetty/XAMI/actions/runs/48572487555. No provider connection, live feed, broker, orders or deployment.


### M5 follow-up — Bounded provider/feed health monitoring
Branch `xami/feed-health-monitor-m5`; draft PR stacked on `xami/durable-replay-checkpoints-m5`. Adds `app/data/feed_health.py`, a constant-memory-per-feed health state machine with a configurable global feed registry cap. Reports UNKNOWN, HEALTHY, DEGRADED, STALE, DISCONNECTED and RECOVERING based on explicit disconnects, silence thresholds, delivery latency, receive-time order and consecutive healthy recovery observations. Provider/feed identities must be registered; no feed state is silently evicted. Synthetic tests cover state transitions, latency violations, negative latency/clock skew, out-of-order receive times, explicit and silence-triggered recovery, capacity and configuration validation. Research note: `docs/research/feed-health-monitor.md`. Thresholds are placeholders until provider-specific latency/freshness is measured. This component does not connect, reconnect, heartbeat, alert or fail over a provider; no real feed, broker, orders or deployment.


### M5 follow-up — Coordinated continuous XAUUSD pipeline
Branch `xami/continuous-pipeline-coordinator-m5`; draft PR stacked on `xami/feed-health-monitor-m5`. Adds `app/data/continuous_stream.py` to coordinate explicit provider/feed registration, raw-first archive ingestion, normalized quote validation, provider/feed health observation, bounded FIFO queueing, explicit processing and one-second snapshot access. `RawFirstQuoteIngestor` can now update feed health after successful normalization but before queue submission, so a full downstream queue does not hide a valid provider observation; raw bytes remain archived and the queue raises explicit backpressure. Synthetic integration tests cover raw retention, queue draining, feed isolation, health updates, queue-full behavior, invalid instruments, registration capacity and disconnect reporting. Research note: `docs/research/continuous-stream-pipeline.md`. This is an event-driven coordinator only: it has no autonomous worker, timer, provider transport, reconnect loop, scheduler, automatic restart replay, broker, order routing or deployment. Implementation/test head `1f470e42e4e1c43406c68f15ed8a2eff1831a47a` passed GitHub Actions XAMI CI run #150: https://github.com/Iamgetty/XAMI/actions/runs/48574398591. The reference-updated head `e1409b5feec0bc5c36a3e5faa7fbe8fb625646c1` also passed exact-head CI run #151: https://github.com/Iamgetty/XAMI/actions/runs/48574503656.


### M5 follow-up — Supervised quote-processing worker
Branch `xami/supervised-stream-worker-m5`; draft PR stacked on `xami/continuous-pipeline-coordinator-m5`. Adds an event-woken `SupervisedQuoteWorker` around the bounded quote processor. It drains configurable bounded batches, exposes CREATED/RUNNING/STOPPING/STOPPED/FAILED states, supports graceful drain-on-stop or stop-with-pending-work-preserved, and retains the queue head when downstream processing fails. The processor now exposes a pending-event wait/wake contract so the worker does not poll continuously and can exit promptly while idle. Synthetic tests cover wakeup, batch limits, graceful shutdown, restart with pending work, failure retention and configuration. Research note: `docs/research/supervised-stream-worker.md`. This is an in-process worker only; no provider transport, reconnect, heartbeat, process-level supervisor, durable queue, automatic restart replay, broker, orders or deployment. Implementation/test head `5153135027ee113ffbe77b5b0ba9bf4da9453fc1` passed GitHub Actions XAMI CI run #161: https://github.com/Iamgetty/XAMI/actions/runs/48575097026. The following reference-only update requires its own exact-head CI check.


### M5 follow-up — Supervised quote-processing worker (exact-head validation update)
The canonical-reference-updated PR #26 head `481170b3fe7afe1c3765685247205268e43729cf` passed exact-head GitHub Actions XAMI CI run #162: https://github.com/Iamgetty/XAMI/actions/runs/48575236841. PR #26 remains draft/open/unmerged. This validates the documentation-updated head; it does not add provider connectivity or process-level recovery.


### M5 follow-up — Coordinator-owned supervised worker lifecycle
Branch `xami/stream-worker-lifecycle-m5`; draft PR stacked on `xami/supervised-stream-worker-m5`. Integrates `SupervisedQuoteWorker` into `ContinuousXAUUSDStream` through explicit `start_worker()`, `stop_worker(drain, timeout)` and `worker_snapshot()` methods. The worker is lazily created and shares the existing bounded processor; manual `process_pending()` is rejected while the worker thread is active to prevent competing consumers. Graceful stop drains in bounded batches; non-draining stop preserves pending quotes for restart. Adds coordinator lifecycle tests covering start/stop, queue preservation/restart, safe stop-before-start and manual-drain exclusion. Updates `docs/research/continuous-stream-pipeline.md`. No provider transport, process-level supervisor, reconnect, persistent queue or automatic replay-before-live orchestration is included. CI pending exact final PR head.

Exact implementation/test head `78247582c0d04f4adc35fcf970ea62370ca22aba` for the coordinator-owned worker lifecycle passed GitHub Actions XAMI CI run #168: https://github.com/Iamgetty/XAMI/actions/runs/48576646366. The test job and complete workflow succeeded. This validates synthetic lifecycle mechanics only; it does not establish process-crash recovery, provider reliability or market performance.


### M5 coordinator-owned worker lifecycle — validation update
The exact implementation/test head `34e9ffd0332c6c862fda986d0a73a31f2a525c7f` passed complete GitHub Actions XAMI CI run #171: https://github.com/Iamgetty/XAMI/actions/runs/48577179322. The run validates the corrected deterministic shutdown/restart test along with the full synthetic test suite. The two preceding test failures were race-prone test arrangements; the final test preloads two quotes, blocks the first downstream call, requests non-draining stop, then verifies the second remains pending and is processed after restart. No production feed, process-crash recovery or profitability claim is established.


### M5 follow-up — Concurrent quote admission and serialized processing
Branch `xami/concurrent-ingestion-queue-m5`; draft PR stacked on `xami/stream-worker-lifecycle-m5`. Refactors `BoundedQuoteProcessor` so producer submissions acquire only the queue lock, while downstream aggregation runs outside that lock. The in-flight FIFO head remains in the pending queue until successful aggregation, preserving retry visibility and capacity accounting. A dedicated consumer lock serializes processing so concurrent consumers cannot process the same head twice. Adds deterministic concurrency tests proving a producer can submit while aggregation is blocked and that only one consumer processes the in-flight head. Updates `docs/research/bounded-event-processing.md`. This removes producer blocking caused by slow downstream aggregation, but does not make the in-memory queue durable or provide process-crash atomicity. Implementation/test head `2a8030a444b6a71cebe956e4feb85a1ffcf086a0` passed GitHub Actions XAMI CI run #182: https://github.com/Iamgetty/XAMI/actions/runs/48582965960. This validates concurrent admission and single-consumer mechanics with synthetic tests only; it does not establish production throughput, crash durability, feed reliability or market performance. No provider connection, real data, broker, orders or deployment.


### M5 follow-up — Deterministic archive replay recovery
Branch `xami/archive-replay-recovery-m5`; draft PR stacked on PR #29. Adds `app/data/archive_replay.py` and `RawEventStore.iter_events_in_append_order()` to rebuild one provider/feed's in-memory quote state from exact archived bytes, verifying SHA-256, rights status, normalized XAUUSD identity and receive timestamp. Replay is in archive append order (monotonic event ID), preserving out-of-order delivery evidence rather than sorting it away by timestamps. Malformed, tampered or invalid rows remain untouched and are surfaced by event ID while later valid events can be restored. Tests cover append-order replay, out-of-order timestamp preservation, malformed events, checksum tampering and identity mismatch. Exact implementation/reference head `5c3410cbb461fe70adc424b5291a32642e6d9437` passed GitHub Actions XAMI CI run #189: https://github.com/Iamgetty/XAMI/actions/runs/48584152388 (224 tests passed, one existing Starlette/httpx deprecation warning). This is a recovery primitive only: caller must provide a fresh aggregator; no live-ingestion gate, durable checkpoint, atomic queue commit or production store yet. No real data or broker connection.


### M5 follow-up — Recovery-gated stream activation
Branch `xami/stream-recovery-gate-m5`; draft PR stacked on deterministic archive replay PR #30. `ContinuousXAUUSDStream` now starts in `RECOVERY_REQUIRED`: register all provider/feed normalizers, then call `recover()` to rebuild each feed from raw archived bytes in append order before live ingestion or worker start is permitted. All feeds must complete with zero rejected events before state becomes `READY`. Any malformed, tampered, rights-ineligible, identity-invalid or unprocessable event causes `RECOVERY_FAILED`; reports expose rejected event IDs and live ingestion remains blocked. Recovery holds the lifecycle lock; feed registration closes after recovery. Tests cover activation gating, restart reconstruction, rejected archive fail-closed behavior, and recovery ordering. Exact implementation/test head `86e6bdeac3bcc9071d02efd94678135336ec8d64` passed GitHub Actions XAMI CI run #199: https://github.com/Iamgetty/XAMI/actions/runs/48586180213 (227 tests passed, one existing Starlette/httpx deprecation warning). Earlier attempts exposed four outdated startup-sequence assumptions in tests; those were corrected, and the exact final implementation/test head is green. Preconditions: fresh coordinator/aggregator, register all feeds first, keep provider transports stopped until successful recovery. Still not atomic archive/queue/aggregation; no production durable store, network transport or exactly-once semantics.


### M5 follow-up — Append-order replay cursors and checkpoints
Branch `xami/append-order-replay-checkpoints-m5`; draft PR stacked on recovery-gated stream PR #31. Corrects a subtle data-loss risk: receive timestamps can move backwards, so they cannot be used as replay cursors or checkpoint monotonicity keys. Adds `RawEventStore.iter_events_after_id()`, makes `RawEventReplayService` resume within a process by archive append ID, and makes `ReplayCheckpointStore` monotonic by event ID while retaining receive time only as metadata. Tests verify that a later-appended event with an earlier receive timestamp is still processed, the checkpoint advances by append ID, and out-of-order delivery remains visible in aggregator flags. Exact implementation/test head `aa42e2940cb5dd2c875f36c2bcd1e517ebab7004` passed GitHub Actions XAMI CI run #208: https://github.com/Iamgetty/XAMI/actions/runs/48586677206 (228 tests passed, one existing deprecation warning). Restart still rebuilds volatile aggregator state from the full archive; delivery remains at-least-once. No exactly-once or production durability claim.


### M5 follow-up — Idempotent replay processing by archive identity
Branch `xami/idempotent-replay-processing-m5`; draft PR stacked on append-order replay PR #32. Adds `OneSecondAggregator.ingest_archived(event_id, quote)` and routes `RawEventReplayService` through it. If aggregation succeeds but checkpoint persistence fails, retrying the same event ID with the same normalized quote does not count it twice. Reusing an event ID with conflicting quote content fails closed. Distinct event IDs remain distinct even for identical payloads/prices. The in-memory identity ledger is a rolling per-feed deduplication window bounded by the aggregator's configured event capacity; older IDs are evicted as newer events arrive, so it is a retry guard rather than permanent deduplication. Tests inject a checkpoint-save failure after aggregation, retry, verify one snapshot observation, preserve distinct identical quotes, and reject conflicting event-ID reuse. Latest implementation/test head `176b675fd22df5d3a368588cbc621cb4595e9c91` passed GitHub Actions XAMI CI run #218: https://github.com/Iamgetty/XAMI/actions/runs/48587773775 (232 tests passed, one existing deprecation warning). This adds an explicit test that the rolling event-ID deduplication window remains bounded. Still at-least-once; no atomic aggregate+checkpoint transaction or exactly-once claim. Full archive replay into a fresh aggregator remains the restart recovery strategy.


### M5 follow-up — SQLite archive crash durability
Branch `xami/sqlite-crash-durability-m5`; draft PR stacked on idempotent replay PR #33. The raw archive now initializes in SQLite WAL mode and applies `synchronous=FULL`, a 30-second busy timeout, and foreign-key enforcement per connection. Adds `durability_status()`, full `integrity_check()`, and allow-listed explicit WAL checkpoint modes. Tests use child processes terminated via `os._exit`: a committed append must survive and retain its checksum; an uncommitted payload mutation must roll back; a fresh stream coordinator must reconstruct its quote from the surviving archive after the writer process exits. This strengthens local SQLite crash behavior but is not production-grade distributed durability. Storage/filesystem guarantees, network-filesystem constraints, backup/checkpoint operations, replication, multi-host failover, cross-process leases, atomic aggregator+checkpoint commits and exactly-once semantics remain unresolved. Exact implementation/test head `0d0e07787d33be053bd29e6b62d7aca1a89d74cd` passed GitHub Actions XAMI CI run #228: https://github.com/Iamgetty/XAMI/actions/runs/48588626633 (237 tests passed, one existing deprecation warning). No provider adapter, broker, order or deployment.


### M5 follow-up — Enforce append-only raw archive records
Branch `xami/immutable-raw-archive-m5`; draft PR stacked on SQLite crash durability PR #34. Adds SQLite `BEFORE UPDATE` and `BEFORE DELETE` triggers to `raw_provider_events`; archive initialization recreates missing guards with `IF NOT EXISTS`. Tests prove direct SQL updates/deletes are rejected, reopening repairs a missing trigger, and deliberate external tampering after guard removal is still detected by SHA-256 verification. This protects against ordinary SQL mutation, not a privileged actor who can alter the database file or drop triggers; the archive is not claimed tamper-proof. Exact implementation/test head `647f0312e4e70ff5835689bdf3ed468b28e495ae` passed GitHub Actions XAMI CI run #236: https://github.com/Iamgetty/XAMI/actions/runs/48589119651 (239 tests passed, one existing deprecation warning). Early CI failures exposed two legacy tests that simulated tampering through ordinary SQL; those fixtures were updated to explicitly remove the guard when simulating out-of-band file-level corruption.


### M5 follow-up — Consistent SQLite archive backup and restoration
Branch `xami/archive-backup-restore-m5`; draft PR stacked on append-only archive PR #35. Adds `app/data/archive_backup.py` with online SQLite backup, archive verification, and safe restoration to a separate destination. Verification checks SQLite integrity, foreign keys, required schema and append-only triggers, then validates every payload SHA-256 and computes a deterministic ordered archive digest. Backups are created exclusively, include committed WAL contents through SQLite's backup API, are converted to standalone DELETE-journal files, and are verified before success. Restoration verifies the source first, never overwrites, restores into a new WAL/FULL-sync working archive, and compares event count and digest. Tests cover concurrent writes, WAL-resident events, standalone backup, restore integrity, checksum corruption, incomplete files and overwrite refusal. This is local recovery support only—not off-site backup, replication, immutable storage, or disaster recovery. No live feed, broker, order execution or deployment.


**Validation update:** Exact final PR head `7612281027907c7d5fd3123330868c1422f66ffd` passed GitHub Actions XAMI CI run #244: https://github.com/Iamgetty/XAMI/actions/runs/48590574616 (246 tests passed, one existing Starlette/httpx deprecation warning). Two initial corruption-test failures were due to fixtures removing the append-only trigger; the tests now simulate external payload tampering while restoring the expected trigger structure. No application-code failure remained in the final run.


**Replay validation update:** The archive backup/restore test suite now also restores a backup into a fresh `RawEventStore`, replays its append-ordered raw events through the existing normalizer and replay service, and verifies the reconstructed one-second XAUUSD snapshot. Application/test head `e735d8aeb6f9a783214aa4243d2b7aa87eede127` passed GitHub Actions XAMI CI run #246: https://github.com/Iamgetty/XAMI/actions/runs/48590908572 (247 tests passed, one existing Starlette/httpx deprecation warning).


### M5 follow-up — Remote archive storage publisher
Branch `xami/remote-archive-storage-m5`; implementation is a draft PR stacked on PR #36. Adds `app/data/remote_archive_storage.py`, an opt-in AWS S3 publisher that creates a verified local online backup, hashes the complete SQLite file, and publishes to a content-addressed key with conditional create, SSE-KMS using a caller-supplied customer-managed key, and per-object S3 Object Lock COMPLIANCE retention. It requires bucket versioning and Object Lock to be enabled. It reads the uploaded object back into a temporary file and verifies byte SHA-256, SQLite integrity/schema/append-only triggers, every raw payload checksum, logical archive digest and event count before reporting success. Existing keys are accepted only when metadata, encryption key, COMPLIANCE mode, retention and downloaded content all match. boto3 is an optional `cloud` extra; credentials are not accepted by the API and must come from the AWS SDK default credential chain or an injected client. Tests use an in-memory fake S3 client only; no AWS account was contacted and no real archive uploaded. This is not an activated schedule, cross-account replication, automatic restore, or demonstrated disaster recovery. Dedicated bucket/IAM/KMS setup and real restore drills remain pending. See `docs/research/remote-archive-storage.md`.


**Remote storage validation:** Exact application/test head `ccb76e3fac5eb6a26f012ebea06c888964754936` passed GitHub Actions XAMI CI run #255: https://github.com/Iamgetty/XAMI/actions/runs/48592106295 (255 tests passed, one existing Starlette/httpx deprecation warning). All remote-storage tests use an in-memory fake S3 client; this validates request policy and read-back behavior in the adapter but is not a real AWS integration test.


**S3 version-pinning hardening:** Publication read-back now requires and downloads the exact VersionId returned by PutObject (or the existing matching object's VersionId), rather than reading whichever version is current at the key. This closes a race where a separate writer could publish another version between upload and read-back. Exact-head CI evidence is recorded in PR #37 after the hardening tests pass.


### M5 follow-up — Version-pinned remote archive restoration
Branch `xami/remote-archive-restore-m5-v2`; draft PR stacked on the hardened S3 publisher PR #37. Adds `restore_archive_from_s3`: requires a versioned S3 bucket, pins a concrete object VersionId, verifies the expected customer-managed KMS key and COMPLIANCE retention metadata, streams that exact version to a temporary file, checks byte length and full-file SHA-256, validates SQLite integrity/schema/append-only triggers and every payload checksum, then restores through SQLite's online backup API into a separate previously nonexistent database. It never modifies the remote object or overwrites a destination. Tests use a fake versioned S3 client and cover successful recovery, wrong KMS key, missing version ID, corrupt bytes, event-count metadata tampering, overwrite refusal and missing COMPLIANCE retention. No real AWS account or data was used. A real cross-account restore drill and measured recovery objectives remain outstanding. See `docs/research/remote-archive-restore.md`.


**Remote restore validation:** Application/test head `23f8315ae9e3703809cbb74e568dba6fa439a2b5` passed GitHub Actions XAMI CI run #273: https://github.com/Iamgetty/XAMI/actions/runs/48593197729 (262 tests passed, one existing Starlette/httpx deprecation warning). Initial CI runs found and corrected a missing local restore import and test isolation around the publisher's own read-back request; the final application/test head is green.



### M5 follow-up — Scheduled backup coordinator and freshness guard
Branch `xami/backup-coordinator-m5`; draft PR stacked on version-pinned remote archive restoration PR #38. Adds `app/data/backup_coordinator.py` with a persistent SQLite scheduler-state database, validated interval/max-age/lease/retry policy, atomic `BEGIN IMMEDIATE` claims, non-overlapping leases, expired-lease reclamation, stale-worker fencing, retry backoff, verified-success metadata and failure recording that preserves the last known good backup. `run_once` invokes an injected publisher only after a lease is claimed and accepts success only when the publisher returns an archive digest and event count; a completion clock is injectable for deterministic tests. `status(now)` exposes due/stale state and last-success age for an external alerting system. The scheduler state must be on a local filesystem with SQLite WAL semantics and separate from the raw archive. This is not a distributed lease service; no daemon, cron/EventBridge schedule, real S3 account, credentials or notification integration is configured. A crash after remote publication but before state commit may cause a retry; the existing content-addressed S3 publisher is the idempotency boundary, not an exactly-once guarantee. Tests cover concurrent claims, retry, lease expiry/reclaim, stale-owner fencing, freshness, persistence, publisher success/failure and validation. CI evidence will be recorded against the exact final PR head.


**Scheduled backup coordinator validation:** Application/test head `cbe028cd19bb2e09d6b9640eafd007f86ce37818` passed GitHub Actions XAMI CI run #283: https://github.com/Iamgetty/XAMI/actions/runs/48595403425 (277 tests passed, one existing Starlette/httpx deprecation warning). Initial CI runs exposed a retry-policy test setup mismatch: the test expected a one-hour interval but instantiated the six-hour default; it now declares the intended one-hour policy. The retry guard was also narrowed to failed attempts so a successful run's schedule interval is not incorrectly treated as retry backoff. The subsequent canonical-reference-only commit is validated by the final exact-head PR CI run; see PR #39 for the precise commit and run link.


### M6 — Integrated causal XAUUSD decision engine (initial prototype)
Branch `xami/integrated-decision-engine-m6`; draft PR stacked on PR #39. Adds `app/intelligence/decision_engine.py`, a single-feed, strictly chronological, XAUUSD-only decision engine combining short-horizon momentum/persistence with long-horizon trend confirmation. It emits BUY, SELL or NO_TRADE; abstains during warm-up, weak movement, horizon disagreement, excessive spread and sharp latest-quote opposition. The strength score is a transparent heuristic, not a calibrated probability or profitability claim. Includes tests for warm-up, aligned trend, horizon disagreement, spread veto, provider isolation, timestamp ordering and invalid configuration. No real feed, news, order construction, broker credentials, sizing or live execution. Synthetic tests validate mechanics only; empirical validation requires licensed real XAUUSD bid/ask data. This milestone intentionally prioritizes the core intelligence over further backup/archive expansion.


**M6 API integration follow-up:** `app/api.py` now exposes `POST /v1/intelligence/tick` and `GET /v1/intelligence/latest`. The endpoint keeps one in-memory engine per provider source, serializes access with a lock, validates chronological quotes through the engine and returns paper-only BUY/SELL/NO_TRADE snapshots. API tests cover warm-up-to-signal flow and out-of-order rejection. This is a single-process research API integration; engine state is not durable or shared across multiple workers, and no provider network adapter is connected.


**Historical intelligence replay follow-up:** `app/intelligence/replay.py` adds streaming replay from chronological `timestamp,bid,ask` CSV files using the integrated decision engine. It reports processed/rejected rows, action and reason counts, time coverage and the final paper-only decision. Run with `python -m app.intelligence.replay path/to/approved-manifest.json`. Replay requires research-approved manifest rights, verifies the source-file SHA-256, enforces manifest provider/feed identity and UTC coverage bounds, and currently requires CSV bid/ask field names. The replay rejects mixed feeds and non-chronological valid quotes; malformed CSV rows are counted and reported rather than treated as market observations. This is a research replay, not a cost-aware backtest or evidence of profitability. No dataset is bundled and no external data rights are implied. `DecisionSnapshot.observed_at` is typed as datetime, and the opposing last-quote threshold is named accurately (it is not acceleration).


**Provider selection gate:** `docs/research/provider-selection-gate.md` records current official-source findings. AllTick advertises XAUUSD-related gold quote/tick/history/streaming capabilities, but its public documentation and terms state data is informational only/not intended for trading or investing and restrict redistribution/exploitation absent written consent; it is therefore not approved for XAMI strategy development without an explicit written permission grant. IBKR documents XAUUSD/XAGUSD unallocated metals for qualifying UK/IE customers and API streaming/tick-by-tick capabilities generally, but XAMI-specific account eligibility, API contract resolution, historical tick access and data-use rights remain unverified. No vendor adapter is to be coded against assumptions; first obtain an authorized sample and evidence for exact XAUUSD instrument, bid/ask, timestamps, cadence, API entitlement and retention/derived-use rights.

### M6 follow-up — Rights-gated quote-to-intelligence pipeline
Adds `app/intelligence/quote_pipeline.py`, connecting the existing normalized provider-neutral quote contract, exact-byte raw-event archive, feed-health monitor and integrated paper decision engine. Each pipeline is bound to one provider/feed, requires explicit receive timestamps and relies on the raw archive's research/commercial rights gate. It archives original bytes before deriving a decision, measures source-to-receive latency, and fails closed to NO_TRADE whenever feed health is not HEALTHY or latency exceeds the configured decision limit. Tests cover exact-byte archival, paper decision flow, latency veto, feed isolation and missing receive timestamps. This is a provider-neutral ingestion boundary only: no vendor adapter, network transport, credentials, broker or live execution is connected. Synthetic tests do not establish live feed behavior or profitability. Details: `docs/research/quote-to-intelligence-pipeline.md`.

### Exness MT5 read-only feed feasibility
The user has an Exness account registered in Nigeria and uses MT5. Exness's current help page says standard MetaTrader accounts cannot connect to its direct Exness Trading API, so XAMI should not assume the newer Exness REST/WebSocket API is available to this account. The first route is the official MetaTrader 5 Python integration against a locally running, already-authenticated MT5 terminal. Added `app/data/mt5_readonly.py`, a read-only adapter scaffold using symbol metadata, Market Watch selection and latest-tick access; it preserves source `time_msc` and local receive timestamps, and deliberately rejects suffixed symbols until contract identity is verified. Added synthetic tests and `docs/research/exness-mt5-readonly.md`. Important limitation: polling `symbol_info_tick` reads only the latest tick and can miss intermediate events; this is not a complete tick-stream solution. The MT5 Python bridge returns structured terminal observations, not original wire payload bytes. Exness's public Tick History help article lists MT4 servers, so MT5 archive availability must be checked in the user's Personal Area or with support. No credentials, orders or live execution are used.

### MT5 historical tick retrieval follow-up
Extended `app/data/mt5_readonly.py` with bounded `read_history(start, end, max_ticks)` using MT5 `copy_ticks_range` / `COPY_TICKS_ALL`. It verifies timezone-aware intervals and exact XAUUSD symbol identity, applies a returned-row ceiling, preserves equal-millisecond events, rejects out-of-order data, and stamps each historical quote with query-completion receive time (not original live-arrival time). Synthetic tests cover successful history, equal timestamps, empty/error results, interval/limit validation, row ceiling and ordering. Important caveat: the ceiling is checked after MT5 materializes its result; callers must keep intervals short. No actual account history has been downloaded, and no claim of completeness/live cadence is made. Latest adapter/test/docs work is on PR #40; no trading methods or credentials are involved.


### MT5 timestamp precision hardening
Changed MT5 epoch-millisecond conversion to integer seconds plus integer millisecond remainder, avoiding unnecessary floating-point conversion. This preserves the millisecond precision supplied by MT5 only; it makes no claim of sub-millisecond resolution or event cadence.


### MT5 incremental polling collector
Added `app/data/mt5_polling.py` with a caller-driven `MT5IncrementalTickCollector`. Each `poll_once(end=...)` fetches bounded `COPY_TICKS_ALL` history from a configurable overlap window (default five seconds), suppresses previously observed overlap rows with multiplicity-aware timestamp/bid/ask fingerprints, and can recover newly appearing ticks within that horizon. It rejects backward poll windows and out-of-window data. This is polling, not a lossless OnTick stream: events delayed beyond the overlap may be missed, and identical same-millisecond bid/ask events have no unique event ID in this adapter. Query completion time is not original event receive time. No background loop, terminal connection, credentials or trade methods are included. Synthetic tests cover overlap and late-arrival behavior.


### MT5 tick-capture strategy note
MQL5's official OnTick reference states that a NewTick event is not enqueued if an earlier one is pending or executing, so an EA OnTick callback is not guaranteed once per market tick. XAMI's incremental collector instead uses bounded `copy_ticks_range` queries against the terminal tick-history database. MQL5 documents that CopyTicks synchronizes missing local tick history from the trade server, but real account completeness, synchronization timeouts and server availability still require measurement. Official refs: https://www.mql5.com/en/docs/event_handlers/ontick and https://www.mql5.com/en/docs/series/copyticks.


### MT5 polling telemetry and fail-closed batch handling
`MT5IncrementalTickCollector` now exposes `last_metrics` after successful polls: queried interval, monotonic query duration, fetched/emitted/overlap-suppressed counts, and largest observed gap between distinct source timestamps. The observed gap is diagnostic only, not evidence of missing events. If a query returns exactly `max_ticks`, the collector fails closed without advancing its cursor because the batch may be truncated; callers should retry using a smaller interval. Synthetic tests cover these behaviors. No broker cadence or completeness claim is made.


### Cumulative MT5 collection statistics
`MT5IncrementalTickCollector.totals` now exposes a constant-size immutable summary across successful polls: poll count, fetched/emitted/overlap-suppressed ticks, total/max monotonic query duration and largest observed inter-tick gap. Failed or potentially truncated polls do not update successful totals. These are terminal-returned observation metrics, not verified completeness or live cadence.



### MT5 terminal metadata and collection failure telemetry
The MT5 read-only adapter now preserves terminal-bridge time_msc, flags, last, volume and volume_real in structured quote metadata when present. These are parsed terminal fields, not original network-wire bytes; broker tick volume is not global OTC volume or executable depth. The incremental collector's bounded cumulative totals also track failed polls and the latest bounded failure type/message. Failed history synchronization, invalid/out-of-window responses and full-batch truncation safeguards do not advance the successful cursor or successful metrics. This adds observability only; there is no automatic reconnect/retry, no lossless-capture guarantee and no live source-to-receive latency measurement from historical query completion timestamps.


### MT5 polling-to-intelligence handoff and failure-counter fix
Added `app/intelligence/mt5_polling_bridge.py` as a paper-only handoff from newly observed MT5 history rows into the causal XAUUSD decision engine. The bridge returns decisions and collection metrics together. Since the engine requires strictly increasing source timestamps, overlap events arriving late or at an already-processed timestamp are counted and skipped rather than causing an exception or rewinding the engine. The bridge deliberately does not use the raw-byte archive or live delivery-latency health monitor: MT5 history query completion is not original event receive time, and structured terminal records are not original network bytes. This is not a lossless event stream or execution adapter.

A code review also found that successful polling rebuilt cumulative totals from defaults and inadvertently reset prior failure counters. The collector now updates immutable totals with a replacement operation, preserving the failure history across later successful polls. A regression test covers failure followed by recovery.


### Persistent MT5 collector checkpoints
Added `app/data/mt5_checkpoint.py`, a local SQLite WAL/FULL-synchronous checkpoint store keyed by feed and exact instrument. The collector can export/restore a versioned state containing feed/config identity, polling cursor, latest source timestamp, bounded overlap fingerprints and cumulative collection/failure counters. Restore rejects incompatible feed/configuration, malformed counters/timestamps and non-fresh collectors. The caller explicitly saves only after downstream processing has committed; this avoids advancing durable collection state before downstream handoff succeeds. Checkpoints contain no credentials or account identifiers. This persists collector deduplication/cursors only—not the decision engine's rolling tick window or decision history. A restarted paper engine must be reconstructed from separately retained authorized observations before decisions resume; do not treat collector restore alone as complete strategy-state recovery. Synthetic tests cover restart overlap suppression, totals continuity and configuration mismatch. No real Exness terminal data or production runtime is connected.


### MT5 checkpoint restore validation hardening
A follow-up review tightened restore_checkpoint: every persisted fingerprint timestamp must be parseable and timezone-aware; bid/ask values must be finite, positive and non-crossed; duplicate fingerprint entries are rejected; fingerprint times must fall within the collector's persisted range; and cursor, successful-poll, failure-metadata, duration and cumulative count invariants are checked before state is applied. Added regression tests for naive fingerprint timestamps, non-finite prices, inconsistent counters and a latest source timestamp beyond the poll cursor. These checks validate local checkpoint integrity, not the completeness of broker history or restoration of decision-engine state.


### MT5 collector + paper-engine restart recovery
Added versioned state export/restore to the integrated decision engine, preserving its causal rolling XAUUSD tick window, feed identity, configuration and last source timestamp. Added bridge-level checkpoint save/load that stores collector state, engine state and the bridge cursor together in one SQLite checkpoint record. Restore validates both components in temporary fresh instances before mutating the running bridge, rejects mismatched cursors/configuration/feed state, and restores both components together. Added regression tests for engine-window round trips, feed/config mismatch, bridge restart continuity and cursor mismatch. This is local paper-state recovery only: it does not make MT5 polling lossless, persist an external decision ledger, coordinate multiple processes, or authorize trading. Callers must save only after downstream handoff/decision persistence has committed.


**Joint MT5/engine recovery validation:** Exact application/test/reference head `7eec509b718eff01ae41698e92836d3b16ae4dbf` passed GitHub Actions XAMI CI run #370: **337 passed, 1 existing Starlette/httpx deprecation warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48668363238. Tests use synthetic terminal records; no live Exness connection or market-data completeness claim.


### Exness XAUUSDm symbol identity and verified contract mapping
The user confirmed that the exact gold symbol in their Exness MT5 Market Watch is `XAUUSDm`. The read-only adapter now accepts a broker symbol separately from XAMI's canonical `XAUUSD` instrument identity. A suffixed symbol is rejected unless the caller supplies an explicit `MT5InstrumentSpecification` containing contract size, digits, point, tick size/value, volume min/max/step, base/profit/margin currencies, calculation mode and trade mode. On every quote/history request, the adapter reads terminal symbol metadata and requires an exact match before selecting the broker symbol or normalizing prices. Quotes retain the exact broker symbol and verified specification as structured MT5 terminal metadata. No default or guessed contract values are supplied. Synthetic tests cover verified mapping, mismatched and missing metadata, history reads, and the read-only method boundary. The expected specification still must be populated from this user's authenticated terminal and checked against Exness's applicable contract specification; XAUUSDm has not yet been connected or validated against a real account.


**Exness XAUUSDm mapping validation:** Exact implementation/test head `3c2eb1b5cc3da3dd80dbf69075373ce3f51a3735` passed GitHub Actions XAMI CI run #375: all workflow test steps completed successfully. Run: https://github.com/Iamgetty/XAMI/actions/runs/48669247235. The tests use synthetic MT5 metadata and quotes; they do not validate the user's actual Exness contract values or connect to the terminal.


### Causal acceleration and reversal-risk integration
The integrated XAUUSD decision snapshot now includes past-only acceleration, rolling return volatility, latest-move expansion, simple price structure and a reversal-risk label. A directional candidate is vetoed when the change between the latest two quote returns materially opposes the established movement. The acceleration threshold is expressed in basis points per observation and is cadence-dependent; it is an uncalibrated research guard, not a guaranteed reversal detector. Synthetic regression coverage confirms a reversal-shaped sequence produces NO_TRADE. This adds no broker execution or live trading functionality.


**Causal acceleration/reversal-risk validation:** Exact implementation/test head `74ab079b7ef29a900c872f47d3c5fae5c741682b` passed XAMI CI run #377: **342 passed, 1 existing Starlette/httpx deprecation warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48671716249. This validates synthetic mechanics only; acceleration thresholds remain cadence-dependent research defaults and do not establish reversal prediction or profitability.


### Causal breakout-state integration
The integrated XAUUSD decision engine now reuses the existing `CausalBehaviourEngine` for past-only acceleration, volatility, structure and breakout state. The decision snapshot exposes breakout status/level. Directional decisions abstain while a breakout is pending confirmation, after a rejected breakout, and when an accepted breakout conflicts with the candidate direction. Behaviour parameters are part of the engine configuration and checkpoint identity. This is a conservative rule-based filter, not proof of predictive value; it can reduce signal frequency and requires evaluation on licensed real XAUUSD bid/ask data.


### Breakout-state checkpoint continuity
The causal behaviour engine now persists its rolling XAUUSD window, feed/cursor identity, pending breakout level/count and last breakout status in a validated versioned checkpoint. The integrated decision-engine checkpoint now uses version 2 and includes the complete behaviour checkpoint; older version-1 checkpoints are rejected rather than silently dropping breakout context. Restore does not synthesize a market tick. Regression tests cover pending confirmation continuity and malformed pending state.


**Causal breakout integration validation:** Exact application/test head `b6502bc267ff7f1880ac589252490f05be2cfe88` passed GitHub Actions XAMI CI run #382: **346 passed, 1 existing warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48673116807. This confirms synthetic test mechanics only; no licensed live XAUUSD data has been evaluated and no profitability claim is made.


## 2026-12-11 — User authorization for real-data onboarding
The user authorized Exness MT5 as XAMI's first real-data source and a parallel investigation of a separately licensed secondary XAUUSD provider. Authorization is strictly read-only: market-data access, technical validation and research ingestion only. It does not authorize account changes, credentials in chat, order placement/modification/cancellation, live trading or deployment.

The user's exact Exness MT5 broker symbol is `XAUUSDm`; canonical research identity remains `XAUUSD`. The existing adapter requires an explicit operator-verified `MT5InstrumentSpecification` and validates it against terminal metadata before reading. Actual account contract values remain unverified. User authorization does not establish Exness data-use rights. Before strategy research ingestion, confirm written/account-specific rights for model development, historical retention, derived features, backtesting and any commercial use. Then run a short read-only sample and measure actual timestamps, cadence, gaps, duplicates, history availability and failures.

No real Exness observations were acquired during this documentation update because an authenticated desktop terminal was not available. No credentials, order methods, background collector, live execution or deployment were enabled. Do not repeatedly prompt the user to run the desktop inspection; continue code/research work until they are ready. See `docs/research/exness-mt5-readonly.md` for the detailed onboarding gates.

Secondary-source candidates remain unapproved until exact XAUUSD bid/ask coverage, jurisdiction/entitlement, source timestamps, history, retention, derived-use and automated research rights are evidenced in writing. Do not substitute futures or CFDs without explicit labelling and approval.


## Secondary provider licensing correction — 2026-12-11
A current official IBKR Market Data API FAQ materially narrows the earlier preliminary assessment: standard API market data is restricted to trading-related use connected to the subscriber's own IBKR brokerage account(s); it is not a general data feed; creating/distributing derived models from API data is prohibited; and third-party-accessible storage is restricted. Therefore IBKR is not an approved XAMI shared/product research source under standard API terms. Reconsider only if written permissions specifically cover XAMI's intended model-development, storage and downstream use. See `docs/research/provider-selection-gate.md`.

A public CC-BY-labelled XAUUSD tick dataset and CommodityPriceAPI were identified as research leads only. The dataset's upstream broker-data relicensing authority/provenance is unverified; CommodityPriceAPI's reviewed standard terms distinguish internal research from commercial product/distribution rights and tick-level XAUUSD capability has not been established. Neither is approved. LSEG is a possible enterprise licensing path, but AI/non-display/derived-data permissions must be scoped and priced with the relevant upstream providers. No secondary source is approved as of this note.


## One-shot Exness terminal diagnostic
Added `app/data/exness_probe.py` and `tests/test_exness_probe.py`. When the user is ready on the Windows machine with the authenticated MT5 terminal already open, `python -m app.data.exness_probe --history-seconds 60` performs a bounded read-only diagnostic for exact symbol `XAUUSDm`: terminal connectivity, contract metadata, one latest bid/ask quote and a recent tick-history count/coverage summary. It calls no account-info API, prints no account identifier, writes no files, and invokes no order/trade method. It shuts down the Python bridge on completion. Terminal-reported contract fields must still be checked against the account's applicable Exness specification; this probe does not establish data rights, completeness or event cadence. The user previously said not to run the desktop inspection yet; do not prompt repeatedly. Detailed usage/limits: `docs/research/exness-mt5-readonly.md`.


### MT5 diagnostic clock-skew correction
The first real desktop run reached MT5 initialization and quote/history retrieval, but rejected a returned history row as outside the requested interval. Root cause: the probe bounded history with the local PC clock while MT5 history rows are stamped on the broker quote clock; clock skew can therefore make valid broker rows appear out of range. Updated `app/data/exness_probe.py` to anchor the bounded history interval and validation to the latest tick's source `time_msc`, while retaining local receive time separately. Added a regression test with the local clock several hours ahead. Commits: `b7a72db` (implementation), `07f4929` (test). This is a code-level correction only; the user must rerun the probe to establish whether MT5 returns usable history. CI for this new head has not yet been verified.


### Exness probe regression status — 2026-12-11
The MT5 history-window boundary correction is now green on the exact current PR head. Commit `121f08bda353732be9a0e3363853440b653cfbc4`, GitHub Actions run #406: **355 passed, 1 existing Starlette/httpx deprecation warning**. The correction anchors the history interval to the latest broker tick's integer-millisecond timestamp, filters second-precision MT5 boundary spill to the exact millisecond window, and keeps out-of-order/invalid timestamp checks. This validates synthetic CI tests only; the user's live Exness probe has not yet succeeded and actual account contract metadata remains unverified. Next external validation is one rerun of `python -m app.data.exness_probe --history-seconds 60` after pulling the current branch, with MT5 open and authenticated. Do not treat CI as evidence of live feed availability, completeness, cadence, or data-use rights.


### First successful live Exness MT5 read-only probe — 2026-12-11
The user successfully ran `python -m app.data.exness_probe --history-seconds 60` against an already-authenticated MT5 terminal. The terminal returned the exact broker symbol `XAUUSDm`, canonical research instrument `XAUUSD`, a valid bid/ask quote, contract metadata, and **243 historical ticks** within the requested 60-second broker-source-time interval. No data was persisted and no trading/account mutation methods were called. The exact quote and account-specific details are intentionally not copied into this repository reference.

Observed MT5 metadata: contract size 100.0; digits 3; point/tick size 0.001; tick value 0.1; volume minimum 0.01, maximum 200.0, step 0.01; base/profit/margin currencies XAU/USD/XAU; calculation mode 0; trade mode 4. Exness's public commodities specification independently lists XAUUSD contract size 100 troy ounces and minimum/maximum volume 0.01/200 lots, which agrees on those fields. Its published pip size is 0.01; this is distinct from the MT5 point/tick increment of 0.001. The public generic XAUUSD specification does not prove every suffixed-symbol/account-specific field, so the remaining metadata still needs account-context confirmation before treating the entire specification as approved. Reference: Exness Help Center, Commodities.

**Clock observation:** the sample's broker source timestamp was about 652 ms ahead of the local receive/observation timestamp. Therefore this probe does not establish one-way feed latency; local clock synchronization/offset must be measured before using source-to-receive differences as latency. The 243-row sample is a point-in-time history response, not proof of complete capture, stable tick rate, or millisecond event cadence.

Next engineering gate: build a bounded, read-only capture path using MT5 historical overlap polling, preserving source timestamps and local receive timestamps separately, detecting duplicates/gaps/clock-offset anomalies, and writing only to an explicitly rights-approved research store. Keep live execution disabled. Exness data-use/retention rights for research, backtesting, derived features, and any commercial use remain unconfirmed; do not enable persistent collection until those rights are verified. No secondary feed is approved yet.


### Shared MT5 history exact-window filtering — 2026-12-11
The shared `MT5ReadOnlyQuoteSource.read_history` now checks chronological order for all terminal rows and filters second-precision boundary spill using exact millisecond UTC bounds before returning quotes. This prevents the incremental collector from rejecting harmless boundary spill while retaining fail-closed ordering and row-limit checks. Synthetic tests cover inclusive start/end and spill just outside both boundaries. This does not establish tick-history completeness or lossless capture.


### Source-clock alignment gate — 2026-12-11
Feed-health latency classification now requires an explicit provider-source clock offset (local clock minus provider source clock). Without it, latency is unknown rather than inferred from unaligned timestamps; the paper quote pipeline abstains with NO_TRADE until alignment is established. The successful Exness probe showed provider source time ahead of local observation time, so no offset is approved yet. This avoids mistaking clock skew for feed latency. Tests cover calibrated and uncalibrated paths; they do not establish the live Exness clock offset.


## MT5 cross-poll tick-gap observability
- The incremental collector now includes the previous poll's latest source timestamp when calculating the largest observed gap, so gaps spanning polling boundaries are not omitted merely because each individual response has dense rows.
- This remains a diagnostic over terminal-returned observations only. It cannot establish that a tick was missed, that the market was inactive, or that capture was complete.
- Added a synthetic regression test for a 1.4-second gap spanning two overlapping polls. Exact-head CI must pass before treating this change as validated.
- No live terminal, account credentials, persistence of market observations, order methods or deployment are involved.

### Breakout rejection recovery
Fixed a state-machine lockout: `REJECTED_UP` / `REJECTED_DOWN` previously persisted indefinitely when no new breakout was pending, causing the integrated engine to remain at `NO_TRADE` forever after one failed attempt. Rejection is now a one-observation diagnostic; the next quote clears it and is evaluated against the rolling prior range. Any fresh breakout still requires the existing candidate and acceptance sequence. Added a deterministic regression test. Synthetic mechanics only; no real-data performance claim.

### Volatility-shock abstention gate
Added a conservative decision-engine veto for an unusually large latest quote move. It requires both an absolute move floor (`min_shock_move_bps`) and a range-expansion threshold relative to prior absolute returns (`max_range_expansion`), then emits `NO_TRADE` / `VOLATILITY_SHOCK`. This catches same-direction spikes that the opposing-last-move guard would not catch. Both thresholds are uncalibrated and cadence-dependent; the gate may suppress valid breakouts and needs licensed real-data evaluation. Added deterministic synthetic coverage. No live data or execution path changed.

### Multi-observation reversal confirmation — 2026-12-11
Added a distinct sustained-counter-move gate to the integrated XAUUSD decision engine. Once the long horizon is ready, the engine examines the last configured number of quote-to-quote returns and emits `NO_TRADE` / `CONFIRMED_REVERSAL` only when all consecutive returns oppose the established long-horizon direction and their cumulative move meets a minimum bps threshold. Defaults: three observations and 2.0 cumulative bps. A single small pullback is not enough; existing one-observation exhaustion, acceleration and volatility-shock guards remain in place. Added deterministic synthetic tests for a one-tick pullback and a sustained reversal. Thresholds remain cadence-dependent and uncalibrated; no real-data performance or predictive guarantee is claimed. No broker, order, credential, persistence or live-execution path changed.


### Second successful user-run Exness MT5 probe — 2026-12-11
The user pulled the latest M6 branch head and successfully reran the read-only 60-second `XAUUSDm` probe. MT5 reported connected and returned the same terminal contract metadata as the earlier run (contract size 100.0; digits 3; point/tick size 0.001; tick value 0.1; volume min/max/step 0.01/200.0/0.01; currencies XAU/USD/XAU; calculation mode 0; trade mode 4). The probe itself still does not independently verify broker identity or every account-specific contract field.

The new history sample contained 160 returned ticks from 12:06:18.496Z to 12:07:17.947Z. The latest quote source timestamp was 12:07:18.203Z and local observation timestamp was 12:07:17.181289Z, a source-clock lead of approximately 1.022 seconds. Treat this as clock offset/skew, not one-way feed latency. The sample is roughly 2.67 returned rows/second for this single minute only; it does not prove complete capture, stable cadence, or millisecond event delivery. The observed spread was 0.200 (200 MT5 points at 0.001 per point; 20 pips at 0.01 pip size), not a typical-spread estimate. The probe wrote no files and called no order/account mutation methods.

Next step: synchronize the Windows clock and repeat the probe to assess source/local clock alignment over multiple samples. Do not enable latency-based health classification or persistent research ingestion until clock alignment and written data-use/retention rights are established. The exact M6 head `003bdb8639e4e42e5255d99fe42cdfcf37c0dd29` passed GitHub Actions run #435 (all test steps successful). PR #40 remains open, draft and unmerged.


### Third successful user-run Exness MT5 probe — 2026-12-11
A further read-only 60-second probe confirmed MT5 connected to the exact terminal symbol `XAUUSDm`; terminal-reported contract metadata remained unchanged (contract size 100.0, digits 3, point/tick size 0.001, tick value 0.1, volume min/max/step 0.01/200.0/0.01, XAU/USD/XAU currencies, calculation mode 0, trade mode 4). Broker identity and account-specific contractual terms remain unverified. The sample returned 166 ticks; latest bid/ask 3733.175/3733.375 (spread 0.200). Latest source timestamp 12:10:18.486Z was approximately 623.619 ms behind local observation time 12:10:19.109619Z. This reverses the sign of the preceding sample's approximately 1.022-second source-clock lead. The apparent offset changed by about 1.646 seconds in roughly three minutes, so it is not valid to interpret either difference as one-way feed latency. Clock synchronization and timestamp semantics remain unresolved; do not enable latency-based health classification or persistent research ingestion yet. The 166-row count is not evidence of complete capture or millisecond cadence. Probe remained stdout-only and read-only. Details recorded in `docs/research/exness-mt5-readonly.md`. The exact prior head `c3e351de6918622038ec68f6b4104f6bdba34921` passed GitHub Actions run #437; PR #40 remains open, draft and unmerged.


### Windows clock confirmation and MT5 timestamp investigation — 2026-12-11
The user confirms Windows system time is accurate and synchronized. Do not repeatedly ask them to resync or presume the PC clock caused the observed timestamp offset. The two latest one-shot probes show source-minus-local observation offset changing from approximately +1.022 s to -0.624 s. This is not a validated feed-latency measure. The current probe captures one local wall-clock timestamp after retrieving the latest tick and cannot distinguish MT5 source/server clock behavior, timestamp semantics, or call timing. Next implementation: bounded read-only repeated sampling with UTC wall-clock and monotonic timestamps bracketing each MT5 call, call-duration and offset summaries, no file persistence, and no account/trading methods. Keep latency-based feed-health decisions disabled until reviewed.


## Bounded Exness MT5 source-clock diagnostic — 2026-12-11
Added `app/data/exness_clock_diagnostic.py` and deterministic tests. Command: `python -m app.data.exness_clock_diagnostic --samples 20 --interval-ms 250`. It samples exact symbol `XAUUSDm` 2–120 times (default 20), brackets each latest-tick MT5 call with local UTC wall-clock and monotonic timestamps, and reports request duration, source-minus-local-midpoint offset, bracket-width uncertainty indicator, offset range/median/first-to-last change, and repeated/distinct source timestamp counts. Sampling interval is bounded 10–5000 ms. Stdout only; no file persistence, account identifiers, or trading methods; terminal shutdown is guaranteed. Offset is not one-way feed latency; the bracket indicator is not calibrated server-clock uncertainty; repeated timestamps do not prove a feed stall; latest-tick polling can miss intermediate ticks. Do not enable latency-based feed-health decisions or persistent research ingestion from this diagnostic alone. User-confirmed Windows clock synchronization is accepted; do not repeatedly request resynchronization.


### User-run Exness MT5 source-clock diagnostic — 2026-12-11
The user successfully ran 20 read-only latest-tick samples at 250 ms intervals for exact broker symbol `XAUUSDm`. Across about 4.76 seconds, 10 distinct source timestamps and 10 repeated latest-tick observations were returned. All-sample source-minus-local-midpoint offset ranged from -1,020.139 to -171.835 ms (median -415.161 ms), but the first-to-last offset change between different source ticks was only +4.964 ms. The wide range is largely the age increase when the same latest tick is observed repeatedly as local time advances; it is not evidence of 848 ms source-clock drift. MT5 bridge call durations were 0.039–0.189 ms (mean 0.086 ms), measuring local call time rather than network/feed latency. This short run suggests a comparatively stable source/local relationship over that interval but does not calibrate a durable clock offset or establish one-way latency, complete capture, event cadence, or millisecond delivery. Keep latency-based health classification disabled. Do not ask the user to resynchronize Windows; they confirmed it is accurate and synchronized. Full account-specific contract verification and written research/retention rights remain outstanding. Detailed interpretation is in `docs/research/exness-mt5-readonly.md`.


### Distinct-tick source-clock diagnostic refinement — 2026-12-11
The Exness MT5 clock diagnostic now labels each observation as a first-seen source timestamp or a repeated latest tick, and reports all-sample offset statistics separately from first-seen-tick offset statistics. The all-sample range includes the age of a repeated latest tick and must not be interpreted as clock drift. The first-seen-tick offset change is a more useful short-window comparison but remains uncalibrated and is not one-way feed latency. Backward-compatible `offset_*` aliases remain for all-sample values. A deterministic test covers new/repeated tick alternation. No real terminal, account, persistence or trading access is added. Detailed semantics are in `docs/research/exness-mt5-readonly.md`.


### Secondary XAUUSD source research — TickFeed candidate (2026-12-11)
Reviewed TickFeed's official product page and current Terms of Service. It advertises XAUUSD bid/ask, freshness labels, millisecond source timestamps and paginated historical raw ticks (approximately six rolling months). Its terms expressly permit use within one's own software, trading systems, research, analysis and AI applications, and incidental display of data/derived results in one's own application; raw data redistribution/resale is restricted absent written permission. This is a promising licensing fit compared with AllTick, but not approved: terms do not explicitly resolve long-term retention, model training/derived-feature rights, cloud processing, multi-user hosted use or future commercial model-output rights. Public integration materials list REST/MCP, not a confirmed push WebSocket; millisecond timestamp precision is not a delivery-cadence guarantee. Upstream provider identity is unpublished and provider warns data may be delayed, incomplete or inaccurate. Next gate: written vendor confirmation for XAMI's exact retention, model development, derived-data, cloud, multi-user and commercial scope, followed by a small authorized sample and technical validation. No account/key/payment, download, adapter or ingestion created. Details in `docs/research/provider-selection-gate.md`.


## Exness overlapping-history collection diagnostic — 2026-12-11
Added `app/data/exness_collection_diagnostic.py` and deterministic tests. This is a bounded, stdout-only terminal diagnostic that repeatedly queries `COPY_TICKS_ALL` with a configurable overlap and reports newly observed rows, overlap suppression, late arrivals within the overlap, out-of-window boundary spill, distinct timestamps, observed timestamp gaps and query duration. It is intentionally separate from decision ingestion: no files, retained data, account identifiers, credentials, or trading methods. The user can run it when the authenticated Windows MT5 terminal is available:

```powershell
C:\Python313\python.exe -m app.data.exness_collection_diagnostic --samples 20 --interval-ms 1000 --overlap-seconds 5
```

Exact implementation/test head `7a189e14c78a10c9d7a12cdf99d90b0c1d7b2a89` passed GitHub Actions run #459: **381 passed, 1 existing Starlette/httpx deprecation warning**. This validates synthetic diagnostic mechanics only; it is not evidence of real Exness collection completeness, cadence, latency or data-use rights. The PR remains draft/open/unmerged and no live execution is enabled.


### MT5 capped-history recovery — 2026-12-11
Improved `MT5IncrementalTickCollector` so potentially capped history responses are recursively split into disjoint millisecond-aligned subranges. The collector advances its cursor only after every subrange succeeds; if a range cannot be split at millisecond precision or exceeds the bounded split depth, the poll fails closed and records a failure without advancing successful state. Regression coverage verifies a multi-range response is reassembled in chronological order and an unsplittable range fails safely. Exact implementation/test head `29c0020ff57cc78d5314ebf51cc3c8f66d983ad2` passed GitHub Actions XAMI CI run #465: **381 passed, 1 existing Starlette/httpx deprecation warning**. This improves recovery from terminal response caps; it does not prove MT5 history completeness or lossless market capture. PR #40 remains draft/open/unmerged.


### MT5 interruption visibility — 2026-12-11
Added `poll_gap` to successful collector metrics and exposed `poll_gap_seconds` plus `continuity_break` from the paper intelligence bridge. A gap longer than the configured overlap horizon is now explicitly visible to downstream monitoring; it is not treated as proof of lost ticks or verified recovery. Added regression coverage for first-poll and extended-gap behaviour. The collector attempts history backfill, but the terminal's completeness remains unverified. A continuity-break flag must be treated as a paper-only safety warning, not permission to trade.


## Decision-window reset after collection interruption

The MT5 polling-to-intelligence bridge treats a poll-end gap larger than the collector overlap horizon as a continuity break. Before processing the recovered history, it replaces the paper decision engine with a fresh instance using the same configuration and clears the bridge's processed-tick cursor. This prevents a pre-interruption trend window from carrying directly into post-reconnection decisions. Recovered observations must warm the engine again; until its normal long-horizon requirements are met, output remains `NO_TRADE`. This is a conservative reset, not proof that the history endpoint returned every event in the gap. The collector's durable checkpoint should be saved only after downstream decision persistence commits. Synthetic regression coverage verifies the reset and warm-up behavior; no live trading or automatic reconnect is enabled.


## Repeated terminal failures and recovery regression

Synthetic bridge coverage now exercises two consecutive MT5 history API failures between successful polling windows. Failed attempts leave the successful collector cursor and decision-engine cursor unchanged, preserve failure counters, and do not produce decisions. When polling resumes beyond the configured overlap horizon, the bridge flags a continuity break and resets the paper decision window before processing recovered observations; the fresh engine returns `NO_TRADE` during warm-up. This validates local failure/recovery mechanics only, not terminal reconnection behavior or complete history recovery.


## Atomic collection-to-intelligence handoff

The MT5 polling bridge now snapshots the collector checkpoint before polling and stages the decision engine in a separate candidate instance. It commits the candidate engine and processed cursor only after every newly observed quote in the batch has been accepted. If downstream processing raises, the collector rolls back to its pre-poll checkpoint and the prior engine/cursor remain active, allowing a retry without silently consuming a partial batch. A synthetic regression test injects a failure on the second quote and verifies that a retry receives the full batch. This is an in-process atomicity guarantee only: it does not provide a distributed transaction with an external database or checkpoint store. Persist the combined bridge checkpoint only after downstream durable outputs have committed.


## Cost-aware decision evaluation follow-up — 2026-12-11
- Added `app/intelligence/cost_aware_backtest.py`: causal BUY/SELL decisions are filled no earlier than the next quote; BUY enters at ask/exits at bid and SELL enters at bid/exits at ask. Commission, slippage and per-observation financing assumptions are included; incomplete final positions are excluded rather than force-closed.
- Added a rights-gated CSV entry point. It requires a research-approved provenance manifest, verifies SHA-256, provider/feed identity and UTC coverage, and fails closed on malformed rows.
- Added `evaluate_engine_walk_forward` and `evaluate_engine_untouched_holdout` to connect the integrated decision engine to the existing bid/ask-aware cost evaluator. Each fold receives a fresh engine warmed only on quotes before its test window; signal targets are changed only when the action changes so evaluator latency is not perpetually reset.
- Exact PR head `2477370e11dc6f7de5e65a672379460376349625` passed GitHub Actions run #48798027795: **397 passed, 1 existing Starlette/httpx deprecation warning**.
- These are evaluation mechanics, not a profitability result. No research-approved real XAUUSD dataset is currently connected; the Exness observations and TickFeed candidate are not approved for retention/model research. No live feed, real-money order routing, merge or deployment is enabled.


## Approved-data walk-forward runner — 2026-12-11
- Added `app/evaluation/approved_walk_forward.py` and `tests/test_approved_walk_forward.py`.
- The runner refuses datasets without `research_approved` or `commercial_approved` rights, verifies SHA-256 and provider/feed identity, enforces UTC coverage, and fails closed on malformed rows.
- It runs the integrated decision engine through expanding chronological folds, warms each fold only on prior observations, applies the bid/ask-aware cost evaluator, and reports a separately reserved untouched holdout. It emits dataset hash, fold boundaries, execution assumptions and limitations as JSON.
- Command documented in `docs/research/cost-aware-paper-backtest.md`. Example partition sizes are illustrative and must be selected from measured cadence and intended horizons.
- Exact PR head `d1869c2850b3d73d1a87e7013f4c2f91adbdbde5` passed CI run #48800811362: **400 passed, 1 existing Starlette/httpx deprecation warning**.
- No real dataset has been approved or run. Synthetic fixtures validate the runner only. No strategy performance conclusion, deployment, merge or live order routing is implied.


## 9. Autonomous trading and continuous multi-market learning — 2026-12-11

### Product outcome
XAMI's end goal is not a signal-only dashboard. It is an autonomous XAUUSD trading system that observes the wider gold ecosystem, forms its own BUY/SELL/NO_TRADE decisions, sizes and risk-checks positions, executes through the authorized XAUUSD broker connection, manages open positions and reconciles broker state. The first execution target remains the user's Exness MT5 account and exact Market Watch symbol `XAUUSDm`; the canonical internal execution instrument remains `XAUUSD`.

### Intelligence universe
The intelligence layer is broader than the execution instrument and should progressively cover:
- Broker-specific gold CFDs (XAUUSD and clearly identified broker suffix variants) from more than one approved provider.
- Spot gold / OTC XAUUSD feeds, kept provider-specific.
- COMEX gold futures (GC/MGC), including contract month, expiry/roll and futures-session metadata.
- Gold ETFs such as GLD and IAU, with their exchange sessions and fund-specific characteristics.
- Related drivers including DXY, US Treasury yields and real yields, silver/other precious metals, and relevant macroeconomic or geopolitical event data.

These sources are corroborating/context inputs, not substitutes for the XAUUSD execution quote. Preserve native units, quote conventions, currency, contract multiplier, trading calendar, session, provider identity, timestamp semantics and rights. Normalize and time-align before cross-market feature calculation. Never describe a collection of broker CFDs as a consolidated global OTC tape, infer global volume from quote counts, or treat futures/ETF prices as spot prices.

### Live learning and continuous improvement
- Update causal features, market-state estimates, cross-market relationships and uncertainty/freshness diagnostics as new approved events arrive; publish the configured live snapshots without fabricating missing events.
- Maintain persistent, provenance-linked observations and outcomes so learning can continue across restarts and sessions.
- Evaluate predictions and trade outcomes against actual subsequent movement, spreads, slippage, commissions, financing, rejects and drawdown.
- Support continuously refreshed candidate models and, when separately implemented and validated, bounded online adaptation. Keep candidate updates isolated from the active model; use shadow/canary evaluation, drift and data-quality gates, versioning, audit trails, promotion thresholds and immediate rollback.
- Do not equate live feature/state updates with model-weight updates. Never allow an unvalidated update, contaminated label, rights-ineligible feed or a single anomalous provider to change live trading behaviour without controls.

### Current implementation versus target
The repository currently contains a causal, rule-based XAUUSD paper decision engine, Exness MT5 read-only data/diagnostic components, provider/feed-isolated collection and replay primitives, and rights-gated cost-aware walk-forward/holdout evaluation. The continuous-learning note currently specifies event ingestion and per-feed one-second snapshots, not a deployed cross-market learner or automatic model-weight updater. No secondary gold-market provider is approved or connected; no persistent approved real-market research dataset has been run through the strategy; no autonomous order execution or position manager is enabled. These are explicit engineering gaps, not completed capabilities.

### Required delivery sequence
1. Qualify each gold/related-market source independently for exact instrument, timestamps, coverage, cadence, data rights, retention and model-development/trading use.
2. Build normalized, time-aligned multi-market ingestion while preserving each raw source and feed identity.
3. Implement persistent live feature/state learning and cross-market context with stale/missing-source handling.
4. Add governed candidate-model training/adaptation, drift monitoring, shadow evaluation, promotion and rollback.
5. Complete real-data walk-forward and untouched-holdout validation with execution costs and risk analysis.
6. Implement account-aware sizing, hard risk limits, order lifecycle, position management, reconciliation, kill switch and operational monitoring for Exness MT5.
7. Run sustained paper/shadow operation, independent safety review and explicit user authorization before any live trading.

No provider, dataset, model performance, live feed, autonomous execution, deployment or launch readiness is implied by documenting this target.


## Cross-market gold context foundation — 2026-12-11

Added `app/intelligence/cross_market.py` with a bounded, rights-gated `CrossMarketGoldContext` and deterministic tests in `tests/test_cross_market.py`. It accepts independently identified broker-CFD, spot/OTC, gold-futures and gold-ETF bid/ask observations; requires approved rights evidence, provider/feed/instrument identity, source and receive timestamps, currency and quote units; requires explicit futures contract month; and enforces strict per-stream chronology and bounded capacity.

The component emits per-stream freshness and within-instrument return snapshots. It never compares absolute ETF/futures/CFD/spot prices, merges providers, rolls futures contracts together, forward-fills stale data, or converts a stale stream into a current directional signal. It is an offline context primitive only: no vendor adapter, durable multi-market archive, live cross-market synchronizer, model learner, decision-engine integration, execution or deployment is added. It is not yet connected to the XAUUSD decision path. The next integration stage must add instrument-aware raw-event persistence and a time-aligned feature interface, then test it against authorized source samples.


### Durable multi-market event archive — 2026-12-11

Added `app/data/cross_market_event_store.py` and `tests/test_cross_market_event_store.py`. The new append-only SQLite table persists approved cross-market gold observations (broker CFD, spot/OTC, futures and ETFs) with exact provider/feed/instrument/contract-month identity, source/receive timestamps, normalized bid/ask/currency/quote units, rights evidence and original payload bytes plus SHA-256. It supports restart recovery and append-order event-ID cursors, explicit-source-ID idempotency with conflict detection, and retains late arrivals without reordering. It coexists with the legacy XAUUSD-only `RawEventStore` table/API without altering its schema. Rights status remains caller-attested and requires independent licensing review. No adapter, event-time synchronizer, decision integration, model learning or execution is included until validated.


### Causal cross-market event-time alignment — 2026-12-11

Extended `CrossMarketGoldContext.snapshot` with an optional independent `received_as_of` cutoff. XAUUSD decision replay can now restrict cross-market inputs by both market source/event time and the time each observation became available, preventing future-event and late-arrival lookahead. Source age and receive age use their respective cutoffs; omitting the new argument preserves legacy behavior. Added regression tests for future market events, late arrivals and backward compatibility. This is an alignment primitive only; no archive replay orchestrator, clock-offset correction, decision-engine integration, online learner or execution is added.


## Delivery roadmap

See `docs/ROADMAP.md` for the canonical batch-by-batch delivery plan from the current research baseline through live launch and post-launch operations. The immediate next engineering batch is Batch 2: deterministic archive-to-context replay with event-time and availability-time synchronization. Real Exness terminal qualification and written data-use rights remain tracked gates; no live activation without explicit authorization.


## Stage 1 — Batch 2 replay implementation (2026-12-11)
- Added `app/intelligence/cross_market_replay.py` for offline replay of provider/feed-scoped cross-market archive events against independent event-time and availability-time cutoffs.
- Replay verifies archived payload hashes, sorts eligible observations within exact stream identities, preserves instrument and futures contract separation, fails closed on duplicate source timestamps, and reports per-stream scan high-watermarks plus receive-minus-source timestamp diagnostics (not a network-latency measurement).
- Added `tests/test_cross_market_replay.py` for deterministic output, late archive arrivals, future/late exclusions, source separation, futures rolls, duplicate chronology, payload integrity and reopen/replay consistency.
- Batch 2 is **in progress**, not complete. Durable consumer checkpoint/commit semantics, source-clock quality policy, session/calendar metadata, continuity-gap handling and confirmed code-head CI remain outstanding. Synthetic tests do not qualify any real data provider or rights.


## Batch 2 replay and checkpoint validation (2026-12-11)
- Added deterministic archive replay and persistent per-consumer/provider/feed cursors. Replay applies independent event-time and availability-time cutoffs, verifies raw payload hashes, orders eligible events per exact instrument/contract stream and fails closed on duplicate source timestamps.
- Cursor checkpoints are monotonic, durable across process restarts, feed-scoped and compare-and-set protected. Consumers advance only after downstream state is durably committed.
- Added regression coverage for deterministic replay, late archive arrivals, future/late exclusions, provider/instrument separation, futures roll isolation, duplicate chronology, payload tampering, archive restart, cursor durability and concurrent cursor conflicts.
- Exact tested code head `5b166497dea39ce0636e28dbcc6c050d1fb7f617`; GitHub Actions run #542 passed: **438 passed, 1 existing Starlette/httpx deprecation warning**.
- Batch 2 remains in progress: provider-specific session-calendar integration, source-clock quality policy, continuity-gap handling and end-to-end recovery integration remain outstanding. No real secondary provider is approved or connected.


## Batch 2 session-aware continuity follow-up


**Batch 2 session/continuity follow-up (2026-12-11):** Replay now accepts a caller-supplied provider/instrument session-calendar function and a configured maximum inter-event gap. It reports continuity gaps only within the same supplied session, avoiding false gap alarms across session boundaries; missing/invalid calendar output fails closed. Added tests for within-session gaps, session transitions and invalid calendar configuration. Exact tested head `b704effb2f2dd4dfe4108dce9884f2e274f5c827`; GitHub Actions run #546 passed: **442 passed, 1 existing Starlette/httpx deprecation warning**. The calendar implementation is intentionally injected: XAMI has not yet certified individual provider calendars. Receive-minus-source distributions remain observed timestamp deltas, not true clock offsets or one-way latency; a trusted clock reference and provider-specific quality thresholds remain open work. Batch 2 is still in progress.


**Batch 2 replay-quality hardening (2026-12-11):** Replay now enforces a per-instrument stream observation ceiling, reports source- and receive-timestamp regressions in archive append order, and explicitly marks clock-reference calibration as `NOT_CALIBRATED`. This prevents observed receive-minus-source deltas from being misrepresented as true clock offset or one-way latency. Added tests for bounded replay failure and timestamp-order anomalies. Exact tested head `a6b420e8f3181c4374d637efe79e2a7884facc9f`; GitHub Actions run #550 passed: **444 passed, 1 existing Starlette/httpx deprecation warning**. Remaining Batch 2 qualification: trusted source-clock calibration/thresholds and real provider-specific session calendars; corrections are currently rejected on conflicting provider event identity or duplicate source timestamp rather than silently rewritten.


**TickFeed metals session calendar added (2026-12-11):** Added `app/intelligence/session_calendars.py` with a New York-time metals schedule matching the public TickFeed developer guide: Sunday 18:00 through Friday 17:00 New York, daily 17:00–18:00 break, DST-aware via IANA timezone data. The replay engine accepts it as its injected session-key function, so continuity gaps are detected within a session and not across a scheduled break. Tests cover Sunday open, daily break/reopen, Friday close, Saturday closure and DST. Provider says exchange holidays are not modelled; calendar is not yet used for any live/approved source. Exact tested head `6e799574dee0e51ee5e0eba958bfee7e0f2c9fc3`; GitHub Actions run #558 passed: **449 passed, 1 existing Starlette/httpx deprecation warning**.

**Stage 1 Batch 2 status:** Replay orchestration, dual-time eligibility, hash verification, duplicate fail-closed policy, bounded per-stream replay, durable cursors, session-aware continuity gaps and timestamp-order diagnostics are implemented and CI-tested. Batch 2 still needs actual provider-specific clock calibration and real-feed/session validation; the receive-minus-source metric is not a true clock offset or one-way latency. Data correction events are rejected unless the provider supplies a separately identifiable, unambiguous event; no historical row is silently rewritten.

## Stage 1 — shadow cross-market feature integration (2026-12-11)
- Added `app/intelligence/cross_market_features.py`: source-specific return/spread/freshness features, exact replay-event lineage, provider-level deduplication, and directional agreement only for time-aligned XAUUSD CFD/spot streams with matching USD/oz semantics. Futures and ETFs remain separate; no absolute cross-instrument price comparison is performed.
- Alignment checks use a common decision-time lookback anchor, configurable start-coverage tolerance and end-time skew. Conflicting feeds from one provider are excluded rather than counted as independent votes. Insufficient, stale or misaligned sources do not produce an agreement result.
- Feature snapshots retain feature version, source event IDs, per-feed scan high-watermarks, excluded future/late event IDs, continuity gaps, source-clock diagnostics and explicit NOT_CALIBRATED clock status.
- Added `app/intelligence/cross_market_shadow_bridge.py` to attach these features to an existing `DecisionSnapshot` without changing BUY/SELL/NO_TRADE. This is shadow-only; no feature changes the action or places orders.
- Added synthetic tests for aligned multi-provider agreement, conflicting feeds, provider deduplication, futures/ETF isolation, stale/misaligned source exclusion, exact lineage, outage/insufficient-source behavior and unchanged decision actions.
- Exact tested code head `79b012f1c393923009babd6b4147d973dcf05f0b`; GitHub Actions run #576 passed: **465 passed, 1 existing Starlette/httpx deprecation warning**.

**Batch 4 remains partial:** futures curve/roll features, ETF session-aware movement, macro-driver feeds, lead/lag research, cross-market volatility/regime features, API exposure and real-data ablation/out-of-sample validation are not implemented. No actual secondary provider is connected; synthetic tests do not validate predictive value.

**Stage 1 remains open.** Batch 1 still needs authenticated Exness terminal continuity/history qualification and written rights for the user's actual contracting entity. Batch 3 still needs written TickFeed permissions for retention, model training, cloud processing and future commercial/multi-user use, plus an authorized sample. Source clock calibration and real provider calendars remain external gates. No provider adapter or account/API key has been created.

## Supplier approval and staging ingestion checkpoint (2026-12-11)
- The user has confirmed that the relevant data suppliers have approved XAMI's data use. Treat this as a user-reported approval milestone; register each supplier's exact written grant, feed, instrument allowlist, permitted purposes, effective/expiry dates and retention limit before enabling its adapter. Do not infer redistribution or commercial rights from general supplier approval.
- Added `app/data/approved_source_registry.py`: exact provider/feed/market/instrument/purpose authorization, time-bounded grants, evidence-reference matching, explicit retention deadline calculation, provider adapter protocol and fail-closed archive ingestion boundary.
- Added `SQLiteApprovedSourceRegistry` for restart-persistent staging grants. Grant records are append-only and reject update/delete. The registry currently has no supplier-specific entries; no supplier API has been called and no credentials have been configured.
- Added `tests/test_approved_source_registry.py` for exact-scope authorization, purpose restrictions, expiry, evidence/status matching, immutable restart-persistent grant records and raw payload preservation.
- **Important limitation:** this registry calculates the approved retention deadline but does not yet enforce expiry deletion in the raw-event archive. Do not ingest supplier data with a retention limit until retention enforcement is implemented and tested.
- The next supplier-onboarding step is to encode each named supplier's approved feed/instrument/purpose scope, then implement its concrete adapter from the supplier's API documentation and validate an authorized sample. No provider names, endpoints or schemas are assumed.
- Current implementation is staging-branch code only. No staging deployment, production deployment, supplier account, purchase, API credential, live MT5 order route or account mutation has occurred.

### Supplier-retention enforcement and CI checkpoint (2026-12-11)
- Extended `CrossMarketEventStore` with per-event `retention_expires_at`, schema migration for existing staging databases, and `purge_expired(as_of=...)`.
- Expired payload deletion is permitted only through the audited purge path. Each deletion records immutable metadata (event ID, provider/feed/instrument/market type, payload hash, expiry and purge time); the original payload is removed. Unexpired rows remain immutable.
- `ApprovedSourceIngestionService.archive` now applies the grant's explicit retention deadline. An idempotent provider-event retry does not extend the original deadline.
- Exact tested code head `8c89f776e91f96534bdd39288c1762c57970036a`; GitHub Actions run #590 passed: **484 passed, 1 existing Starlette/httpx deprecation warning**.
- This is staging-branch code; supplier grants are not yet populated, no provider adapter has been connected, and no real supplier data has been ingested.

**Stage 1 is still open.** Supplier approval has been reported by the user, so the remaining Batch 3 work is now to encode each named supplier's exact feed/instrument/purpose grant and implement/test its concrete adapter against an authorized sample. Batch 2's durable incremental consumer checkpoint/commit path and real source-clock qualification also remain. Batch 1 still needs the authenticated Exness desktop continuity/history qualification and exact current contract check. Batch 4 still needs the remaining futures/ETF/macro features and real-data ablation/out-of-sample validation.

### Incremental archive consumer checkpoint (2026-12-11)
- Added `app/data/cross_market_archive_consumer.py` with per-consumer/per-provider/per-feed SQLite checkpoints, compare-and-swap commits, immutable checkpoint history, bounded batches and restart recovery.
- Delivery is at-least-once: reading a batch does not advance its cursor. The caller must durably persist its derived output and then acknowledge. If the process stops before acknowledgement, the same events are replayed. Stale concurrent acknowledgements fail rather than overwriting a newer cursor.
- Acknowledgement verifies the exact next archive event IDs and payload hashes before advancing the checkpoint. This prevents forged batches and skipped events from moving the cursor.
- Added `tests/test_cross_market_archive_consumer.py` for restart, unacknowledged replay, per-consumer/feed isolation, bounded batches, concurrent conflicts, forged-batch rejection and immutable history.
- Exact tested code head `dcf499fb3536ce3f7fb2f1a4dc165aa0b16baebf`; GitHub Actions run #595 passed: **492 passed, 1 existing Starlette/httpx deprecation warning**.

**Batch 2 remains open:** calibrated source-clock reference/quality policy and real provider session/calendar validation remain. The replay's receive-minus-source values are diagnostics, not measured network latency; current uncalibrated feeds must remain visibly uncalibrated.

**Supplier onboarding next:** the user reports supplier approvals. The registry and retention-enforced archive boundary are implemented, but supplier names, approved API products/feed IDs, instrument coverage and exact permitted-use terms must be mapped into grant records before any concrete adapter is enabled.

### Exness collection diagnostic regression checkpoint (2026-12-11)
- Re-read `app/data/exness_collection_diagnostic.py` and its tests. The prior NumPy-like empty-result truth-value failure is handled using an explicit `len(rows) == 0` check, and `tests/test_exness_collection_diagnostic.py::test_collection_diagnostic_accepts_empty_array_like_history_result` covers it.
- The diagnostic remains bounded, stdout-only and read-only. It does not persist events or establish lossless capture. Batch 1 still requires a real authenticated MT5 desktop run, history/continuity inspection and current contract/session verification.

## TickFeed supplier onboarding and adapter checkpoint (2026-12-11)
- User identified **Exness and TickFeed** as the approved suppliers for XAMI.
- Exness remains the sole execution route through the user's MT5 terminal and exact broker symbol `XAUUSDm`; TickFeed is an independent XAUUSD spot-market intelligence/history source only.
- User explicitly confirmed that TickFeed approval covers **indefinite raw-data retention**. The registry represents this as `retention_days=None`; ingestion writes `retention_expires_at=NULL`, so `purge_expired` will not delete those raw events. This statement is specific to TickFeed raw-data retention and does not grant model-training, redistribution, cloud-processing or commercial-use permission.
- Model-training permission is not inferred from retention approval. Keep the `model_training` purpose disabled until separately confirmed in the supplier grant. Cloud processing, redistribution and commercial/multi-user use also remain individually gated.
- Added `app/data/tickfeed_adapter.py`: read-only REST access to `GET /v1/ticks/XAUUSD`, bounded page size, exact TickFeed response bytes retained in each event, millisecond UTC source timestamps, local receive timestamps, chronology and instrument validation, and explicit pagination cursor exposure. No credentials are stored in source; API key is read from `TICKFEED_API_KEY`.
- The adapter intentionally does not auto-follow pagination, archive events, deduplicate equal timestamps, or call the live price endpoint. TickFeed does not provide a unique event ID per tick in this response; same-millisecond events remain distinct. The adapter returns one page and exposes `next_start_time` for the caller to checkpoint and request the next page.
- The adapter requires an explicit rights evidence reference and rights status. It must still pass through `ApprovedSourceIngestionService` and an exact supplier grant before persistence.
- Added `tests/test_tickfeed_adapter.py` for normalization, same-millisecond events, pagination, instrument/chronology validation, timezone requirements, secret header handling and bounds. GitHub Actions exact-head validation is pending.
- Updated the supplier registry to encode indefinite retention as `retention_days=None`; event records then have no expiry and are excluded from retention purge. Added SQLite restart and purge-survival regression tests. Supplier authorization expiry remains separate.
- Updated `ApprovedSourceGrant.retention_days` to accept `None` as an explicit indefinite-retention grant. SQLite persistence uses a documented `-1` sentinel to remain compatible with the existing NOT NULL column; the event archive stores no expiry (`NULL`). Added tests for restart persistence and survival of expiry purges. The supplier grant's own `expires_at` remains a separate authorization-validity control.
- No API key was configured, no TickFeed request was made, no supplier data was ingested, and no Exness account was modified. This is code on the staging branch only; no deployment or live trading.


**TickFeed adapter CI validation:** Exact tested code/test head `555540ad42477228e33e398878b3897d1e3089cc` passed GitHub Actions XAMI CI run #605: **500 passed, 1 existing Starlette/httpx deprecation warning**. The first run exposed a test-fixture omission after the adapter was hardened to require explicit rights status; the test now supplies that status explicitly. No live TickFeed request was made; validation uses mocked HTTP responses.

## TickFeed incremental REST collection (2026-12-11)
- Verified current TickFeed developer guide: tick history is REST, not documented WebSocket/push delivery; per-tick UTC timestamps have millisecond precision, multiple ticks may share a millisecond, and there is no unique tick ID or sub-ms sequence.
- Added `app/data/tickfeed_collector.py` with caller-driven overlapping history polling, exact `next_start_time` pagination, multiplicity-based overlap suppression, quiet-period cursor progression and a rolling-minute request budget (default 90/min, hard maximum 120/min).
- Added `tests/test_tickfeed_collector.py` for pagination, same-ms distinct ticks, repeated overlap suppression and budget enforcement.
- Added `docs/research/tickfeed-incremental-collection.md` describing provider limits and latency/continuity guarantees.
- This collector does not run a background scheduler and its cursor/dedup ledger are not yet restart-persistent. The provider exposes no unique tick ID, so exact identical late same-ms events cannot be perfectly disambiguated.
- No real supplier request, API credential, supplier data ingestion, deployment or live execution occurred. Synthetic test coverage is added; exact-head CI has not yet been verified.

## TickFeed durable collector recovery (2026-12-11)
- Added `app/data/tickfeed_checkpoint.py`, a SQLite checkpoint keyed by exact provider/feed/instrument, persisting source-time cursor, overlap-signature multiplicities and rolling-minute request reservations.
- Extended `app/data/tickfeed_collector.py` with optional checkpoint recovery and explicit `acknowledge_archived(result)`. With checkpointing enabled, the next poll is blocked until the caller archives every event in the pending result and acknowledges it. Request reservations are persisted before outbound requests so a restart does not reset the rolling-minute budget.
- Added `tests/test_tickfeed_checkpoint.py` for restart overlap recovery, no cursor advancement before acknowledgement and persisted request-budget enforcement.
- Delivery is at-least-once, not exactly-once: a crash after archival but before checkpoint acknowledgement may cause overlap events to be archived again. TickFeed does not provide unique tick IDs, so perfect identity for identical same-ms ticks is unavailable. Caller must acknowledge only after all returned events pass the approved-source archive path.
- GitHub Actions CI run #625 passed for code/test head `d143cd44b49f2047747fc1c2f0048234f7313f37`: **508 passed, 1 existing warning**. Docs-only follow-up commit `69bb49ddc90ccd6ac3cc1cbf520ffe64ad8f1d10` also passed CI run #626 with the same 508 tests. The collector still has no scheduler, no configured supplier credentials and no real TickFeed collection.

## TickFeed rights-gated archive pipeline (2026-12-11)
- Added `app/data/tickfeed_archive_pipeline.py`: one-shot caller-invoked pipeline connecting TickFeed incremental collection to `ApprovedSourceIngestionService`. Every event is passed through exact supplier/feed/instrument/purpose authorization and evidence/status matching before archive; the durable collector cursor is acknowledged only after all event archive calls succeed.
- Added `tests/test_tickfeed_archive_pipeline.py` covering successful rights-gated archive/checkpoint flow and partial-archive failure/retry behavior.
- CI run #630 passed for implementation/test head `fb6209665571b592818dc39694cbabc4aa81231c`: **510 passed, 1 existing warning**. Documentation follow-up CI is running.
- If a multi-event archive partially succeeds and then fails, retry may duplicate events already inserted. This path is explicitly at-least-once; it does not claim exactly-once semantics. Cursor does not advance on failed archive.
- This is not yet an always-on scheduler. No TickFeed credentials or API calls, real supplier ingestion, model-training authorization, Exness MT5 live execution or deployment have been added.


## 2026-12-11 stage ledger refresh

The authoritative batch-by-batch acceptance state is in `docs/ROADMAP.md` under **Live stage ledger — refreshed 2026-12-11**. Stage 1 remains open; no Stage 2 or Stage 3 acceptance is claimed.

Added `app/data/tickfeed_runtime.py` and `tests/test_tickfeed_runtime.py`: an explicitly started/stoppable supervisor for the existing TickFeed REST collection/archive pipeline, with health counters, pending-batch retry through the existing checkpoint contract, and capped exponential backoff. It is not push streaming, does not guarantee millisecond tick arrival, and construction does not issue requests. The collector's provider request budget remains authoritative.

Runtime/test head: `b7c20d5eecf58a6052e1d423aec09b5f2c9f6a36`. Exact-head CI is pending/unobserved. No API key, real supplier request, real TickFeed data, production deployment, Exness order route or live trading is enabled. TickFeed's user-confirmed indefinite raw retention is not evidence of model-training or other usage rights.


**TickFeed runtime validation:** The runtime/test implementation and docs at exact branch head `e2d10ae2941fd378d852fc06ea9139355e76a24a` passed GitHub Actions XAMI CI run #636: **519 passed, 1 existing Starlette/httpx deprecation warning**. This is synthetic test validation; no real TickFeed API request or supplier ingestion occurred.


## Retention retry regression repair (2026-12-11)
- Corrected a malformed comment in `app/data/cross_market_event_store.py` that had caused Python test collection to fail. The corrected comparison excludes `retention_expires_at` from provider-event identity, preserving the original stored retention deadline on idempotent retries.
- Exact source fix: `c3d38a31559590e0c195fee7d49d71a950798d9e`. GitHub Actions XAMI CI run #662 completed successfully on that exact source head (all test-job steps successful).
- Documentation follow-up is recorded in `docs/ROADMAP.md`. PR #40 remains draft/unmerged; no live order route, supplier ingestion or deployment was enabled.


## Stage 1 engineering continuation — 2026-12-11
- Current working branch: `xami/integrated-decision-engine-m6`; exact head `79511052b6ad2df2a18884fc7e76a0d37c75bfce`.
- GitHub Actions XAMI CI run #672 passed on that exact SHA: **537 passed, 1 existing Starlette/httpx deprecation warning**. https://github.com/Iamgetty/XAMI/actions/runs/48888811188
- TickFeed runtime poll/archive cycles are serialized across manual and background calls; regression test covers concurrent invocation.
- Cross-market archive replay scan ceiling now counts every scanned archived row, not only causally eligible rows; future and late excluded rows cannot bypass the memory bound.
- Stage 1 is still open. No authenticated Exness continuity/history qualification, exact current contract/session verification, written Exness rights scope, trusted source-clock calibration, real provider calendar validation, populated evidence-backed supplier grants, authorized TickFeed sample ingestion or real-data cross-market validation has been completed. Synthetic CI is not a substitute for these gates.
- PR #40 remains draft/unmerged. No deployment or live trading is enabled.


## Cross-market feature-window alignment correction (2026-12-12)

- `CrossMarketFeatureBuilder` now accepts a small negative start lag when the provider window begins before the target replay window but remains within the configured absolute alignment tolerance. The prior one-sided check incorrectly excluded overlapping windows.
- Added a regression test for the early-start/overlapping-window case.
- Exact code/test head `be6ec0de4c9d2d5555cee46cb520a8a86bbbc24e` passed GitHub Actions XAMI CI run #676: **538 passed, 1 existing Starlette/httpx deprecation warning**. https://github.com/Iamgetty/XAMI/actions/runs/48894536305.
- Shadow-only; this does not authorize secondary feeds or alter BUY/SELL/NO_TRADE decisions. Stage 1 remains open pending real-data and rights gates.


### Bounded event-time replay window (2026-12-12)

- Fixed archive-growth behavior in `CrossMarketArchiveReplayer`: replay now reads only source events from (lookback + max_source_age) before event time through max_source_age after event time, rather than scanning every historical row from event ID zero. A long-lived feed therefore does not exhaust the per-window observation ceiling merely because its archive is old.
- Added a SQLite index on provider/feed/source timestamp, a range iterator that retains late arrivals (it does not filter on receive time), and an indexed high-watermark lookup. Payload hashes are still verified for every candidate in the replay window; eligible events still require both event-time and availability-time cutoffs.
- Future-event diagnostics are intentionally limited to the configured `max_source_age` horizon. Clock-offset and archive-order regression diagnostics now describe the bounded replay candidate window, not the entire lifetime archive. Older events outside the requested lookback cannot affect the reconstructed state.
- Added a regression test with 20 older archived events plus eligible and near-future observations; the replay succeeds with a three-observation window cap and reports the full append high-watermark.
- Synthetic mechanics only. No live feed, broker, order routing, deployment or trading was used.


### Decision-anchored cross-market end-window alignment (2026-12-12)

- Fixed a second alignment defect in `CrossMarketFeatureBuilder`: previously, two providers whose windows ended at the same time could pass mutual end-time skew even when both windows ended too far before the XAUUSD decision timestamp. The configured end-skew tolerance now applies both to each source window's age relative to the decision time and to inter-provider end-time differences.
- Added a regression test where two feeds end two seconds before the decision, are mutually aligned, but exceed a one-second decision-anchored tolerance. They now produce `WINDOWS_NOT_ALIGNED` and contribute zero independent providers.
- Exact code/test head: `10f6013ca4007e53d9100dc68d6ed90deb0a283f`. GitHub Actions XAMI CI run #689 passed: **539 passed, 1 existing Starlette/httpx deprecation warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48902621846.
- This remains shadow-only and does not change BUY/SELL/NO_TRADE actions. No real provider data or live routing was used; Stage 1 external acceptance gates remain open.


### Typed macro-driver context foundation (2026-12-12)

- Added `app/intelligence/macro_driver_context.py` with a separate typed model for DXY, US 10-year nominal yield, US 10-year real yield and silver. It does not coerce these instruments into `GoldMarketObservation` or compare unlike absolute price levels.
- Driver streams preserve provider/feed/instrument identity, explicit units, source and receive timestamps, rights evidence, bounded per-stream history and strict source chronology. Snapshots apply independent event-time and availability-time cutoffs, freshness checks and warm-up requirements.
- DXY and silver changes are expressed as percentage changes; nominal and real yield changes are expressed in basis points. The feature snapshot is diagnostic-only; it is not connected to BUY/SELL/NO_TRADE and has no archive/provider adapter yet.
- Added synthetic tests for unit correctness, yield-vs-price change semantics, future/late-arrival exclusion, stale-data handling, rights rejection and bounded chronological streams.
- Code/test commits: `625e3dced3a65dd33776607c3d421f7ac87de227` and `63174dbffcefaa40108de4edf1102f81f3a2211e`. Exact-head CI run #693: https://github.com/Iamgetty/XAMI/actions/runs/48903546217 (pending at documentation time).
- This is a typed feature foundation only. It does not implement a macro-event/news feed, economic-calendar surprise normalization, futures curve/roll analytics, ETF exchange-session features, or real-data validation. Stage 1 remains open; no real supplier ingestion, deployment or live trading occurred.


### Explicit-contract gold futures curve and roll diagnostics (2026-12-12)

- Added `app/intelligence/gold_futures_curve.py` with explicit contract metadata (contract month, last trade, first notice, tick size, quote currency/unit, provider and metadata evidence) and rights-gated bid/ask observations.
- Computes near/far calendar spreads, spread ticks and annualized carry only for same-provider, same-currency/unit quotes within configured source-time skew. No continuous-contract price series is stitched and no price jump is hidden at a roll.
- Marks expired and first-notice-passed contracts unusable, identifies a configured pre-expiry roll window and exposes a suggested near/next pair only as diagnostic metadata. Both event-time and availability-time cutoffs apply; stale/future/late quotes are excluded.
- Added synthetic tests for curve spread/carry, roll-window identification, first notice, expiry, two-clock filtering, quote skew, rights and contract metadata validation. Corrected fixtures to anchor quotes to the replay event time and use the exact 60-day expiry interval in carry expectations.
- Code/test commits: `599ac802fe67b0d80b4522c21b5e0f38b164b3dc`, `e7173463522cde91e1f70c83fada7444cebdcb1a`, and `e8f091e3ee1446002959e289ad7700721401f086`. Exact-head CI run #698: https://github.com/Iamgetty/XAMI/actions/runs/48903854170 (pending at documentation time).
- This is diagnostic-only and not yet wired to archive replay or XAUUSD decisions. Contract calendar metadata must come from an approved, verified exchange/provider source; synthetic tests do not establish actual COMEX dates, provider rights, roll liquidity or trading rules. Stage 1 remains open.


### Session-aware ETF diagnostics (2026-12-12)

- Added `app/intelligence/etf_sessions.py` with explicit UTC exchange-session intervals, one-stream ETF quote identity, bid/ask validation, source/receive freshness, event-time and availability-time cutoffs, and separate OPEN/PRE_MARKET/POST_MARKET/CLOSED/NO_SESSION states.
- Corporate-action continuity is based only on an explicit positive adjustment factor and evidence reference supplied with each quote. The module does not infer split/dividend adjustments or fetch a market calendar. Raw share midpoint and adjusted midpoint remain separately visible; returns use adjusted midpoints only.
- ETF currency and quote unit are retained (for example USD/share); ETF prices are never compared directly with XAUUSD USD/oz and cannot contribute to the existing CFD/spot agreement feature.
- Synthetic tests cover open/pre/post/closed sessions, stale/out-of-session handling, split-factor continuity, causal cutoffs, rights and overlapping calendar rejection.
- Code/test commits: `e2ca64d5bf117fbafcab318ebe21a77619423d43` and `22e796edb5c5e7d31f8b909b48b0538ee95a28d3`. Exact code/test head `f515a0f4ad806842d85670f283e4ddb5c7951a82` passed GitHub Actions run #709: **562 passed, 1 existing Starlette/httpx deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48904558258. Documentation follow-up commits are separate from that tested code head.
- This is a standalone diagnostic foundation, not yet connected to the persistent archive, a licensed ETF data adapter, a trusted exchange calendar, macro event ingestion or decision scoring. Real corporate-action factors and calendar metadata require evidence-backed sources. Stage 1 remains open.


### Causal macro-calendar event windows (2026-12-12)

- Added `app/intelligence/macro_event_context.py` with typed scheduled-event metadata, provider identity, region/category/importance, source rights evidence, scheduled timestamp and separate publication/receive timestamps.
- Calendar entries are visible only when received by the replay availability time. A scheduled future event may be known in advance, but an event publication timestamp/value is hidden until its publication time is available. Event windows classify PRE_EVENT, RELEASE_WINDOW, POST_EVENT and CLEAR; this is timing context only, not a directional signal or automatic trade veto.
- Added bounded-capacity, duplicate-ID, rights and causal-cutoff tests. No news-text ingestion, actual/forecast surprise scoring, macro provider adapter, or decision-engine connection is implied.
- Code/test commits: `e313c54d224e12b875e6b2b2adc2214338fb7a31`, `c57cc5be1c6d424b690a947f9849edc69fe6889d`, and `b4abea0514ce4df6f7ad709dc44b643d43b089ec`. Exact code/test head `b4abea0514ce4df6f7ad709dc44b643d43b089ec` passed GitHub Actions run #714: **567 passed, 1 existing Starlette/httpx deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48904782566. Documentation follow-up commits are separate from that tested code head.
- Stage 1 remains open pending evidence-backed calendar/data rights, real provider feeds, persistent replay integration and real-data validation.


### Futures provider-calendar isolation hardening (2026-12-12)

- Corrected futures metadata ordering so expiry monotonicity is enforced within each provider/instrument calendar, not globally across providers. Independent vendors can legitimately publish the same contract months and expiry dates.
- Added regression coverage for two providers carrying the same contract months: each provider's calendar spreads remain separately calculable, while cross-provider contract comparisons are marked NOT_COMPARABLE.
- Exact code/test head `8d04bec5f5cb3a1987b9a01d7ad38552734d5882` passed GitHub Actions run #720: **568 passed, 1 existing Starlette/httpx deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48904961750.
- This remains explicit-contract, diagnostic-only research. Real exchange metadata and provider rights are still required.



### Causal realized-volatility research layer (2026-12-12)

- Replay results now retain the exact eligible `GoldMarketObservation` rows after both event-time and availability-time filtering, preserving each provider/feed/instrument/contract identity.
- Added `CrossMarketVolatilityAnalyzer` and wired it into `ResearchContextFeatureBuilder`. It calculates within-stream log-return realized volatility (root sum of squared interval returns), mean/max absolute return, observed coverage and median sample interval.
- No annualization or forecasting is implied. Large gaps can be excluded explicitly; the analyzer never forward-fills, never combines futures contract months, and fails closed if observations exceed either causal cutoff or configured capacity.
- Added tests for exact stream isolation, causal cutoff enforcement, gap exclusion, futures-month separation, and capacity/parameter validation. Integration test now verifies the volatility diagnostics are present in the unified archive pipeline.
- Exact tested head `e19976dfca64ce63475c1da089729623879dfc48` passed GitHub Actions run #784: **610 passed, 1 existing dependency deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48986015898.
- These are diagnostic volatility descriptors, not predictive volatility estimates or trading signals. No lead/lag correlation, feature selection, decision-engine connection, live provider ingestion or order execution is implied.
