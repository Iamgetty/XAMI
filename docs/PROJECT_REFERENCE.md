# XAMI — Canonical Project Reference

> **This is the durable source of truth for XAMI.** Read this document before planning, coding, researching, reviewing, or continuing work. Update it whenever an agreed project decision, milestone, architecture, research result, test result, or limitation changes.

**Repository:** https://github.com/Iamgetty/XAMI  
**Project name:** XAMI  
**Instrument scope:** XAUUSD (gold priced in US dollars) only  
**Document status:** Living project charter and continuity record  
**Last updated:** 2026-12-10

## 1. Original vision
Build XAMI as an advanced market-intelligence system for understanding and responding to movements in XAUUSD. Study price movement, distinguish continuation from false moves and reversals, and abstain when evidence is weak. Follow supported upward/downward movement and support short-duration and longer-term trend-following research. Zero losses cannot be guaranteed; design for risk control, uncertainty detection, abstention and out-of-sample evidence.

## 2. Non-negotiable scope
1. XAUUSD only unless explicitly changed.
2. Movement-following first; continuation and trend following are central.
3. Research short and long horizons separately.
4. Historical research, replay, backtesting and paper trading before execution.
5. No broker connection, credentials, live orders or production execution without explicit approval and safety review.
6. Never fabricate data, results, profitability, fills or tests.
7. No martingale, grid recovery, uncontrolled averaging down or automatic risk escalation.
8. Preserve provider identity; one broker feed is not the global OTC gold market and tick count is not global traded volume.
9. Record implementation, research, failures and limitations in GitHub.
10. No silent changes to scope, risk policy or execution permissions.

## 3. Market intelligence research
Study regimes, direction, persistence, momentum, acceleration, trend structure, breakouts, acceptance/rejection, false breakouts, reversal risk, multi-horizon context, feed quality, execution reality and uncertainty. Claims such as liquidity sweeps or institutional manipulation require suitable order-flow/venue evidence; ordinary quote ticks alone do not prove them.

## 4. Data and research integrity
Use timestamped bid/ask quotes with provider metadata at the finest precision supplied (millisecond or finer where available); preserve each event before normalization; isolate feeds; enforce chronology; flag duplicates, gaps, jumps, crossed quotes and abnormal spreads without silently rewriting source data. Use licensed data with documented provenance and coverage. Use chronological partitions, walk-forward and untouched holdout. Prevent look-ahead leakage. Keep offline future labels separate from causal live features. Distinguish spot XAUUSD from gold futures.

## 5. Evaluation standard
Evaluate net expectancy after costs, drawdown and duration, adverse/favourable excursion, loss tails/streaks, profit factor, turnover, exposure, trade frequency, spread/slippage sensitivity, latency, stale/rejected/partial fills, regime/session splits, sample sizes/uncertainty, baselines, ablations, walk-forward and untouched holdout. Win rate alone is insufficient.

## 6. Safety architecture
Risk veto can block any action. Missing, stale, invalid or conflicting data fails closed. Define exposure, sizing, daily-loss, drawdown and kill-switch limits before execution-capable work. Separate signal, risk, order construction, execution and reconciliation. Keep secrets out of source/logs. No live execution without explicit approval and independent review.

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
Branch `xami/idempotent-replay-processing-m5`; draft PR stacked on append-order replay PR #32. Adds `OneSecondAggregator.ingest_archived(event_id, quote)` and routes `RawEventReplayService` through it. If aggregation succeeds but checkpoint persistence fails, retrying the same event ID with the same normalized quote does not count it twice. Reusing an event ID with conflicting quote content fails closed. Distinct event IDs remain distinct even for identical payloads/prices. The in-memory identity ledger is bounded by the aggregator's per-feed event capacity. Tests inject a checkpoint-save failure after aggregation, retry, verify one snapshot observation, preserve distinct identical quotes, and reject conflicting event-ID reuse. Exact implementation/test head `120329ad395d8c47b0a745d78a8f3e6f91681de7` passed GitHub Actions XAMI CI run #215: https://github.com/Iamgetty/XAMI/actions/runs/48587491127 (231 tests passed, one existing deprecation warning). Still at-least-once; no atomic aggregate+checkpoint transaction or exactly-once claim. Full archive replay into a fresh aggregator remains the restart recovery strategy.
