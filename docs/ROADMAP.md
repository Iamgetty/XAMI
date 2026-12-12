# XAMI delivery roadmap — engineering through post-launch

**Canonical product outcome:** XAMI is an autonomous XAUUSD trading system. It continuously observes and learns from a rights-cleared, instrument-aware gold-market intelligence universe, independently decides BUY / SELL / NO_TRADE for XAUUSD, and—only after explicit live authorization—executes and manages positions through the user's Exness MT5 account. XAUUSD is the initial and only execution instrument. The user's broker symbol is `XAUUSDm`; internal instrument identity is `XAUUSD`.

This roadmap is the single delivery sequence. Work is delivered in batches with a concrete artifact, tests and an exit gate. A batch is not complete merely because code exists: its acceptance criteria must pass. Supplier approval for Exness and TickFeed has already been confirmed by the user; TickFeed indefinite retention has also been confirmed. Do not reopen those approvals as outstanding tasks. Technical feed qualification, authorized endpoint access, actual ingestion, account checks and live activation remain separate gates.

## Current baseline (verified 2026-12-11)

Implemented foundations:
- Causal, rule-based XAUUSD paper decision engine with BUY / SELL / NO_TRADE, multi-horizon confirmation, spread/conflict vetoes and existing causal breakout/reversal behaviour integration.
- Exness MT5 read-only adapter, historical tick retrieval, overlap polling, collection diagnostics, checkpoint/restart support, and paper bridge to the decision engine. User-provided diagnostics identified the broker symbol as `XAUUSDm`; exact current account contract details still require terminal verification.
- Provider/feed-isolated quote and raw-event pipeline, feed-health vetoes, CSV replay, provenance/hash and rights-gated cost-aware evaluation primitives.
- Cross-market gold context foundation for separate CFD, spot/OTC, futures and ETF streams.
- Append-only SQLite cross-market raw-event archive with provenance, rights evidence, original payload hashes and restart cursors.
- Separate event-time and availability-time cutoffs in cross-market snapshots to reduce look-ahead leakage.
- PR #40 current head `7a0dd2daa61f08443ee76cf4f8f856607e378dcf`; exact-head CI run #801: 628 passed, one existing Starlette/httpx deprecation warning. PR #40 remains draft, open and unmerged.

Not yet delivered or proven:
- A real, approved supplier feed successfully connected to XAMI (supplier approval is already confirmed; technical ingestion remains to be completed).
- Archive-to-context replay/synchronization and cross-market features connected to the XAUUSD decision engine.
- Persistent live cross-market state/outcome learning and governed candidate-model refresh/promotion.
- Empirical edge and robustness on approved real data, including untouched holdout.
- Account-aware sizing, full MT5 order and position lifecycle, broker reconciliation and emergency controls.
- Sustained paper/shadow operation, production operations/security review, live deployment or live trading.

### Latest engineering update (2026-12-12)

- Added supervised, explicitly started Exness MT5 polling runtime with startup checkpoint restore, serialized lifecycle transitions, bounded retry backoff, health/continuity states and checkpoint-after-success semantics. Runtime has no broker order methods.
- Added SQLite-backed MT5 runtime restart coverage and concurrent-start regression tests.
- TickFeed collector now rejects any provider event outside the exact requested page interval and rejects pagination cursors that fail to advance or move beyond the requested end time. Regression tests cover both cases.
- TickFeed archival prevalidates the full batch, commits archive rows atomically, and acknowledges the durable cursor only after archive success. Failed archival retains the pending batch for retry.
- Exact-head CI run #801 passed: **628 tests passed, 1 existing Starlette/httpx deprecation warning**.
- Remaining Stage 1 external qualification is unchanged: authenticated Exness MT5 terminal sample/contract verification and successful TickFeed historical-tick endpoint ingestion. TickFeed supplier approval and indefinite retention are already user-confirmed; endpoint HTTP 401 is a technical access issue, not a supplier-approval request.
- No live orders, merge or deployment.

## Delivery batches

### Batch 0 — Baseline freeze and engineering acceptance
**Purpose:** establish one known, reproducible starting point before adding more systems.

Deliver:
- Re-read the current PR head, branch, CI and repository reference before each implementation batch.
- Keep the product scope, data-rights rules, instrument identities and current limitations in this roadmap and `docs/PROJECT_REFERENCE.md`.
- Run the full test suite against the exact code-bearing head; remove duplicate/obsolete paths only when proven safe.
- Add a batch checklist and record commit, CI run, changed files and known limitations in PR #40.

Exit gate:
- Clean exact-head CI; no unreviewed changes or hidden live-order capability.
- PR remains draft until the integrated product reaches its review gate. No merge/deploy implied.

### Batch 1 — Exness MT5 data-path qualification
**Purpose:** make the initial XAUUSD source dependable enough for research and later execution, without trading.

Deliver:
- Verify the authenticated terminal, server/account mode, exact `XAUUSDm` symbol and current contract specification (digits, point/tick size/value, contract size, volume min/max/step, currencies, trading mode and sessions).
- Run bounded live-vs-history capture diagnostics; measure source timestamp behaviour, polling delay, duplicate/repeated timestamps, gaps, history availability and recovery after interruption.
- Harden capture health states: healthy, warming, stale, disconnected, recovering, continuity break and invalid contract.
- Persist approved observations and collector/engine recovery state with explicit commit ordering; expose completeness limitations and collection metrics.
- Keep adapter read-only. No order methods or account mutations in this batch.

Exit gate:
- Repeatable collection/restart tests pass and a real terminal sample is inspected.
- Supplier approval for Exness is already recorded as user-confirmed. Complete authenticated terminal continuity/history qualification and document the applicable permitted-use boundary; do not ask the user to obtain supplier approval again.
- A short diagnostic is not called lossless capture or proof of millisecond cadence.

External dependency: authenticated Exness MT5 desktop access is needed for the real terminal continuity/history check; never request passwords or one-time codes in chat. This is a technical qualification dependency, not a pending supplier-approval request.

### Batch 2 — Multi-market archive replay and causal synchronization

**Batch 2 implementation started (2026-12-11):** Added `app/intelligence/cross_market_replay.py` and `tests/test_cross_market_replay.py`. The offline replayer reads provider/feed-scoped archive history, verifies payload hashes, applies independent event-time and availability-time cutoffs, deterministically orders eligible events within exact instrument/contract streams, fails closed on duplicate source timestamps, and emits eligible/excluded event IDs, per-stream scan high-watermarks and receive-minus-source timestamp diagnostics. The timestamp delta is explicitly not labelled network latency. Initial tests cover deterministic replay, late archive arrivals, future and late exclusion, provider/instrument isolation, futures-roll separation, duplicate chronology, payload tampering and archive reopen/replay. **Batch 2 remains in progress:** durable consumer checkpoint/commit semantics, source-clock quality policy, session/calendar metadata, continuity-gap policy and broader recovery tests still need completion. No approved real secondary source is connected; this work uses synthetic test fixtures only. CI for the new code-bearing head has not yet been confirmed.

**Purpose:** turn stored observations into deterministic, restartable event-time context.

Deliver:
- Add archive readers/replay orchestration for the cross-market SQLite store with durable cursors and restart-safe recovery.
- Synchronize each market stream against each XAUUSD decision using both source/event time and receive/availability time.
- Add source clock-quality/offset diagnostics, session calendars, stale/future/late-event policy, bounded buffering, duplicate/correction handling and continuity-gap flags.
- Preserve provider, feed, instrument, market type, currency, quote unit, contract month, source timestamp and receive timestamp throughout.
- Enforce per-instrument and per-provider separation; futures rolls remain separate contracts.
- Produce deterministic replay output and audit which exact observations were eligible for each decision.

Exit gate:
- Replaying the same archived inputs produces identical eligible observations/features after restart.
- Tests prove no future-event or late-arrival look-ahead, no stale forward-fill, no cross-instrument absolute-price comparison and no futures-roll blending.
- Invalid clock quality or missing provenance fails closed.

### Batch 3 — Approved real-data source onboarding
**Purpose:** connect a broader gold-market universe only when rights and technical behaviour are verified.

Delivery order:
1. Exness XAUUSDm as the execution quote and first reference stream, within confirmed data-use rights.
2. TickFeed is already user-approved as an independent XAUUSD data supplier; user-confirmed retention is indefinite. Its `/v1/price/XAUUSD` and `/v1/ticks/XAUUSD` routes remain subject to endpoint-level technical access and schema/quality qualification, not a new supplier-approval request.
3. Additional CFD/spot sources only when they add independent, documented coverage.
4. COMEX GC/MGC futures with exact contract month, expiry and roll metadata.
5. Gold ETFs (e.g. GLD/IAU) with exchange session, currency and corporate-action/calendar context.
6. Related drivers (DXY, Treasury/real yields, silver/other precious metals and timestamped macro/geopolitical events) as separate contextual data classes.

Deliver:
- One adapter per approved source with schema/version contract, authentication via secret store, rate limits, retry/backoff, pagination/history, health metrics and provider-specific error handling.
- Preserve original bytes where permitted, licence evidence, provenance and corrections.
- Contract tests with provider samples, replay fixtures and source outage simulations.
- A source registry with rights status, approved purposes, retention limit, geography, user/display constraints and review date.

Exit gate:
- Do not reopen the already-confirmed Exness/TickFeed supplier approvals or TickFeed indefinite-retention decision. Enable the relevant exact feed/purpose only within the user's confirmed permission and the provider's applicable published terms; verify endpoint access, data integrity and the authorized sample technically.
- At least one independent secondary source passes schema, timestamp, gap, duplicate, correction and freshness checks.
- If a provider cannot grant the required rights, it is rejected; no silent substitution or scraping.

### Batch 4 — Cross-market features and decision-engine integration
**Purpose:** make the wider market universe materially inform XAUUSD decisions without treating unlike instruments as one tape.

Deliver:
- Build causal, instrument-aware features: within-source returns, spread/liquidity proxies where valid, volatility/regime, source agreement/disagreement, lead/lag candidates, futures curve/roll context, ETF session-aware movement and driver context.
- Normalize returns and units only where mathematically and economically justified; never compare raw CFD, OTC, futures and ETF price levels.
- Attach feature provenance, freshness, confidence/quality and missing-source state to each XAUUSD decision snapshot.
- Integrate features behind configurable, independently testable gates; start as shadow-only context before allowing any feature to alter paper decisions.
- Add feature ablation and source-outage tests to prove that bad or missing secondary feeds cannot force a directional trade.

Exit gate:
- Every decision can be reconstructed from its exact source observations and feature versions.
- Cross-market features improve or at least do not degrade out-of-sample decision quality and risk; otherwise they remain diagnostic-only.
- Stale, conflicting, unlicensed or low-quality context causes abstention or is excluded.

### Batch 5 — Persistent live learning and outcome ledger
**Purpose:** continuously update XAMI's market understanding and learn from verified results across restarts.

Deliver:
- Persist causal feature/state updates and decision snapshots as events arrive.
- Add a durable decision ledger linking input event IDs, feature versions, model/config version, decision, risk vetoes and timestamps.
- Add an outcome ledger for subsequent price path, simulated fills initially, and later broker-confirmed fills, fees, spread, slippage, financing and realized P&L.
- Add labels only after their outcome horizon has elapsed; enforce label availability time to prevent leakage.
- Recover learner state after restart from committed events/checkpoints; handle corrections and late data without rewriting historical decisions.
- Track source quality, drift, missingness, calibration and outcome distributions.

Exit gate:
- Restart/replay yields consistent state and a full audit chain from source event to decision to outcome.
- No future label, synthetic fill or unapproved feed enters a real-data training set.
- Live state/feature adaptation is continuous, but active model weights are not blindly mutated on every tick.

### Batch 6 — Governed continuous model learning
**Purpose:** let models improve continuously without allowing uncontrolled online updates to risk live capital.

Deliver:
- Separate immutable active model from candidate models and version all training data, features, parameters and code.
- Train/refresh candidates on approved chronological data; use walk-forward folds and a final untouched holdout.
- Run candidates in shadow/canary beside the active decision policy; compare prediction quality, calibration, trade frequency, drawdown, tail loss, turnover and net performance after realistic costs.
- Add drift and data-quality triggers, minimum sample requirements, promotion criteria, human-auditable approval, rollback and kill-switch integration.
- Support online/nearline adaptation only inside explicit safety envelopes; preserve reproducible snapshots and training lineage.

Exit gate:
- A candidate cannot promote unless it beats pre-registered risk-adjusted criteria on unseen chronological data and passes stability, cost and tail-risk checks.
- Failed candidates are rejected automatically; rollback to the last approved model is tested.
- No model claims predictive accuracy or profitability from synthetic data alone.

### Batch 7 — Real-data strategy validation
**Purpose:** establish whether XAMI has a repeatable, cost-aware trading edge before execution is enabled.

Deliver:
- Build an event-driven backtest using approved real bid/ask/tick data, correct event timing, realistic spread, commissions, slippage, latency, financing and execution constraints.
- Include walk-forward training/validation, untouched holdout, multiple market regimes, news/volatility periods and source outages.
- Test baselines, ablations, sensitivity, parameter stability, trade clustering, risk of ruin, drawdown duration and tail scenarios.
- Use realistic MT5 contract specifications and volume rounding; no optimistic midpoint-only fills.
- Publish reproducible reports with data hashes, sample coverage, assumptions, limitations and model version.

Exit gate:
- Predefined minimum sample and coverage thresholds are met.
- Positive net expectancy is not sufficient alone: risk, drawdown, tail loss, stability and cost sensitivity must satisfy pre-agreed thresholds.
- Independent review signs off the validation report. If it fails, return to research; do not progress to live orders.

### Batch 8 — Risk engine and execution architecture (demo only)
**Purpose:** build safe autonomous trade operations, first against an Exness demo account.

Deliver:
- Account-aware risk sizing from verified equity/balance, exposure, margin, stop distance, volatility, contract/tick values and costs.
- Hard limits: per-trade risk, daily loss, total drawdown, open positions, aggregate exposure, leverage/margin headroom, spread, slippage and trading hours.
- Deterministic order state machine: intent, pre-trade validation, submit, accepted/rejected, partial fill, filled, cancel/replace, timeout/unknown and reconciliation.
- Position lifecycle: protective SL/TP, trailing/exit logic, partial close policy if justified, max holding/time stops and restart recovery.
- Broker reconciliation of local intents/positions against MT5 orders, deals and positions; idempotency and duplicate-order protection.
- Kill switch, disconnect/stale-data veto, safe shutdown and manual recovery controls.
- Keep live account routing disabled; use demo or isolated test environment first.

Exit gate:
- All order/position state transitions and failure paths are tested against demo.
- No unprotected position can be opened; unknown order outcomes trigger reconciliation rather than duplicate submission.
- Risk limits are enforced server-side/in the execution boundary, not merely in the model prompt or UI.

### Batch 9 — Autonomous paper and demo soak
**Purpose:** prove the complete loop operates without babysitting before any real capital.

Deliver:
- Run end-to-end continuous operation: data ingestion → synchronization → features → decision → risk → simulated/demo execution → position management → reconciliation → outcome ledger → learner evaluation.
- Add operational dashboards/alerts for feed freshness, source disagreement, decisions, orders, positions, risk, P&L, drift, model version and failures.
- Exercise disconnects, terminal restart, host restart, stale/future timestamps, data gaps, duplicate events, broker rejections, partial fills, rate limits, clock shifts and kill switch.
- Run long enough to cover representative sessions/regimes; set the soak duration and minimum event/trade count before starting.
- Produce daily audit and incident summaries; no automatic promotion to live.

Exit gate:
- Pre-agreed soak duration and minimum sample complete without unresolved critical incident.
- Recovery, reconciliation, kill-switch and risk-limit drills pass.
- Demo outcomes and paper results remain within validation bounds; model promotion/rollback works.
- Independent safety review approves the release candidate.

### Batch 10 — Production readiness and controlled deployment
**Purpose:** make the system supportable, secure and recoverable in production.

Deliver:
- Production architecture, least-privilege secrets, encryption, access controls, audit retention, backup/restore, monitoring, alert routing and incident runbooks.
- Secure MT5 terminal/host operation, process supervision, resource limits, network allowlists where practical, patching and dependency/security scanning.
- Database migrations, backup restore tests, deployment rollback, health checks, clock synchronization and disaster recovery.
- Operational playbooks for broker outage, data provider outage, model drift, abnormal P&L, credential compromise and emergency stop.
- Separate research, demo and live environments with hard credential and order-routing boundaries.

Exit gate:
- Security, operational and recovery checklists signed off.
- Restore and rollback drills pass; no critical/high unresolved findings.
- Live secrets and live order routing are absent from research/demo environments.
- Release candidate, model version, risk policy and exact deployment commit are frozen and auditable.

### Batch 11 — Live launch authorization and staged activation
**Purpose:** activate real-money autonomy only with explicit authorization and hard limits.

Pre-launch checklist:
- Approved data rights for every source used in production inference/learning.
- Verified Exness account, `XAUUSDm` contract specification, symbol permissions, trading hours and account currency.
- Approved model, validation report, risk policy, max exposure and loss limits.
- Successful demo soak, recovery/reconciliation drills, kill-switch test and independent review.
- User explicitly authorizes live trading and the initial capital/risk envelope.

Launch sequence:
1. Deploy with order routing disabled and verify production health.
2. Enable read-only production observation and decision shadowing.
3. Enable tightly capped live execution only after explicit user approval.
4. Start with conservative exposure and strict daily loss/position caps; monitor every order and reconciliation result.
5. Expand limits only after a separately reviewed performance and safety checkpoint.

Exit gate:
- Every live action is auditable and broker-reconciled.
- Any stale feed, unknown order state, risk breach, reconciliation mismatch or kill-switch event halts new entries and enters the defined safe state.
- No automatic scale-up based solely on a short profitable run.

### Batch 12 — Post-launch stabilization and continuous operations
**Purpose:** keep the live system safe, measurable and improving after launch.

Deliver:
- Daily monitoring of source quality, decision distribution, execution quality, slippage, costs, exposure, P&L, drawdown, drift and model health.
- Weekly performance/risk review and monthly model/data-rights/security review.
- Candidate model updates remain shadowed and gated; promotion requires the same validation and rollback checks as pre-launch.
- Track provider outages, licence changes, API/schema changes, broker contract changes and MT5 terminal updates.
- Maintain incident log, postmortems, versioned releases, rollback capability and periodic kill-switch/recovery drills.
- Reassess whether each secondary source adds independent predictive value; remove sources that are unreliable, redundant or no longer licensed.
- Add new gold-market sources only through the same rights, identity, quality and validation gates.

Exit gate:
- Continuous operation remains within the approved risk envelope.
- No model/data/provider change reaches live decisions without its required tests and approval.
- Regular reviews can suspend a source, model or the entire execution system without losing auditability.

## Cross-batch rules

1. **One execution instrument initially:** XAUUSD only; Exness broker symbol `XAUUSDm`. Other gold markets are intelligence/context, not new execution products.
2. **Rights before ingestion:** API access is not a licence for retention, research, model training, derived features, cloud processing or commercialization.
3. **Causality always:** event time and availability time both matter. Never use future events or labels in historical decisions.
4. **No fabricated global gold tape:** keep provider/instrument/session/contract identity. Do not compare incompatible absolute prices or forward-fill closed markets.
5. **Learning is governed:** continuous state updates and outcome capture are required; model-weight promotion is versioned, tested, shadowed and reversible.
6. **Fail closed:** stale/disconnected feeds, unknown broker state, risk breach or reconciliation mismatch means no new entry.
7. **No false completion claims:** code, synthetic tests, real-data qualification, profitability validation, demo readiness and live launch are separate statuses.
8. **No live activation without explicit user authorization.**

## Immediate next batch

Start **Batch 2** from the current verified baseline: implement archive-to-context replay with event-time/availability-time synchronization and deterministic recovery. Do not add another vendor adapter yet. In parallel, keep Batch 1's real Exness terminal and rights qualification as a clearly tracked external gate; continue with offline engineering while desktop access is unavailable.

## Release status

As of 2026-12-11, XAMI is in research/paper-engineering stage. The existing PR #40 is still draft and unmerged. The cross-market archive and alignment primitives are implemented and CI-tested, but they are not integrated into the decision engine. No approved secondary data source, validated real-data trading edge, autonomous order/position lifecycle, production deployment or live launch is claimed.


**Batch 2 replay implementation update (2026-12-11):** Added deterministic archive-to-context replay in `app/intelligence/cross_market_replay.py`, durable consumer checkpoint support in `app/data/cross_market_replay_cursor.py`, and regression tests in `tests/test_cross_market_replay.py` and `tests/test_cross_market_replay_cursor.py`. Replay verifies archived payload hashes, applies independent event-time and availability-time cutoffs, orders eligible observations within exact stream identities, rejects ambiguous duplicate source timestamps, and reports eligible/excluded event IDs, per-feed scan high-watermarks and receive-minus-source timestamp diagnostics (not network latency). Checkpoints are monotonic, feed-scoped, restart-persistent and compare-and-set protected; consumers advance them only after downstream state is durably committed. Exact tested code head `5b166497dea39ce0636e28dbcc6c050d1fb7f617`; GitHub Actions run #542 passed: **438 passed, 1 existing Starlette/httpx deprecation warning**. Batch 2 remains open for provider-specific session-calendar integration, source-clock quality policy, continuity-gap handling and broader end-to-end replay recovery. No real secondary provider or live broker data is connected.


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
- Added `app/data/approved_source_registry.py`: exact provider/feed/market/instrument/purpose authorization, time-bounded grants, evidence-reference matching, explicit retention deadline calculation (including `None` for indefinite retention), provider adapter protocol and fail-closed archive ingestion boundary.
- Added `SQLiteApprovedSourceRegistry` for restart-persistent staging grants. Grant records are append-only and reject update/delete. The registry currently has no supplier-specific entries; no supplier API has been called and no credentials have been configured.
- Added `tests/test_approved_source_registry.py` for exact-scope authorization, purpose restrictions, expiry, evidence/status matching, immutable restart-persistent grant records and raw payload preservation.
- Retention is enforced by `CrossMarketEventStore.purge_expired`; an indefinite grant produces `retention_expires_at=NULL` and is never selected for expiry purge. SQLite grant persistence encodes `None` with a `-1` sentinel to preserve compatibility with the existing NOT NULL column.
- The next supplier-onboarding step is to encode each named supplier's approved feed/instrument/purpose scope, then implement its concrete adapter from the supplier's API documentation and validate an authorized sample. No provider names, endpoints or schemas are assumed.
- Current implementation is staging-branch code only. No staging deployment, production deployment, supplier account, purchase, API credential, live MT5 order route or account mutation has occurred.

### TickFeed indefinite retention approval (2026-12-11)
- User identified Exness and TickFeed as approved suppliers and explicitly confirmed TickFeed raw-data retention is approved **indefinitely**.
- The registry accepts `retention_days=None`; ingestion then stores no expiry on each raw event. Automated expiry purge does not delete those records.
- This retention approval does not imply model-training, redistribution, cloud-processing or commercial-use rights. The grant's authorization `expires_at` is independent of its raw-data retention policy.
- Added regression coverage for indefinite-retention archive survival and SQLite grant restart persistence.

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

## Live stage ledger — refreshed 2026-12-11

This section supersedes earlier progress summaries above where they conflict. Code presence and synthetic CI do not by themselves close a batch; every external-data, rights, operational and empirical exit gate remains mandatory.

### Stage 1 — Intelligence foundation

| Batch | Current state | What is actually complete | Remaining exit gate |
|---|---|---|---|
| 0 — Baseline | In progress | Product scope, repo reference and exact-head CI checkpoints have been recorded repeatedly. | Reconfirm one clean current branch head, complete CI for all new code, reconcile PR #40 and this roadmap; keep draft/unmerged. |
| 1 — Exness data qualification | In progress | Read-only MT5 adapter, historical tick retrieval, overlap collector, checkpoint/restart support, collection diagnostics, XAUUSDm explicit mapping and paper-engine bridge exist. User diagnostics previously established the visible broker symbol and a short quote sample. | Real authenticated MT5 continuity/history capture, restart/gap qualification, current account contract/session verification and written Exness rights scope. A short sample is not lossless capture. |
| 2 — Replay and causal synchronization | Implementation substantially complete; acceptance open | Event-time plus availability-time replay, payload hash checks, durable archive-consumer checkpoint/acknowledgement, bounded replay, session-aware gap diagnostics and fail-closed chronology policies exist. | Trusted source-clock calibration/quality thresholds and real provider-specific session/calendar validation. Receive-minus-source is not true latency. |
| 3 — Approved source onboarding | In progress | Supplier grant/rights registry, retention-enforced archive, TickFeed REST history adapter, incremental collector, durable poll checkpoint and rights-gated archive pipeline exist. User reports Exness and TickFeed approval; TickFeed raw retention is confirmed indefinite. | Populate exact supplier/feed/instrument grants and evidence; confirm permissions for research/model training/cloud processing/commercial use separately; configure credentials securely; make an authorized sample request and ingest verified data. No real TickFeed request/data ingestion has happened. |
| 4 — Cross-market features | Partial / shadow only | Per-feed freshness/spread/return features and aligned USD/oz CFD/spot agreement are attached to decision snapshots in shadow mode; futures and ETFs are kept separate. | Add futures curve/roll, ETF session-aware and macro-driver features, lead/lag/regime research, API exposure and real-data ablation plus untouched out-of-sample validation. No shadow feature changes trade action today. |

**Stage 1 is not complete.** Batches 1–4 have open acceptance gates; Batch 2 is furthest along in implementation but still lacks real-feed clock/session qualification. No Stage 2 work is considered production-ready until Stage 1 is accepted.

### Latest runtime engineering addition

- Added `app/data/tickfeed_runtime.py` and `tests/test_tickfeed_runtime.py`.
- The runtime is an explicitly started/stoppable background REST polling supervisor around `TickFeedArchivePipeline`. It records bounded health counters, preserves the pipeline's pending-batch retry behavior, and applies capped exponential backoff after failures.
- Construction does not make requests. The collector's rolling-minute request budget remains the hard provider limit, including paginated requests. This is REST polling, not a WebSocket/push feed and does not promise a new tick every millisecond.
- The new runtime/test commit is `b7c20d5eecf58a6052e1d423aec09b5f2c9f6a36`. Final branch head including the roadmap/reference update `e2d10ae2941fd378d852fc06ea9139355e76a24a` passed GitHub Actions run #636: **519 passed, 1 existing Starlette/httpx deprecation warning**. This validates synthetic tests only.
- No TickFeed API key has been configured, no real request or supplier ingestion has occurred, no model-training grant has been asserted, and no deployment or live trading has occurred.

### Stage 2 — Autonomous trading

Not started as an accepted stage. Persistent outcome learning, governed candidate-model promotion/rollback, real-data edge validation, account-aware risk sizing, MT5 order/position lifecycle, reconciliation, kill switch and autonomous demo soak remain outstanding. The existing causal decision engine is a heuristic paper engine, not a validated profitable model or autonomous trader.

### Stage 3 — Launch and operations

Not started. Production hardening, monitoring/backups/DR, security review, staged live authorization and post-launch governance remain outstanding. Live order routing stays disabled until the user explicitly authorizes it after the safety gates.

### Non-negotiable operating constraints

- XAUUSD is the only initial execution instrument; Exness broker symbol is `XAUUSDm` and must be re-verified against the authenticated terminal before use.
- TickFeed and other cross-market sources are intelligence inputs only; Exness remains the intended execution route.
- TickFeed indefinite raw retention does not imply model-training, redistribution, cloud-processing or commercial-use permission.
- No invented consolidated gold tape, no incompatible absolute-price comparisons, no stale/future forward fill, no look-ahead labels.
- No live account mutation, order routing, deployment or PR merge is implied by this engineering update.


### Retention retry regression repair and exact-head CI checkpoint (2026-12-11)
- A malformed comment in the idempotent-retention comparison caused Python test collection to fail on commit `3a1bdd61811f9f222f059f3adb268508d1fa6708`. The source was corrected on the branch in commit `c3d38a31559590e0c195fee7d49d71a950798d9e`; the retention deadline remains excluded from event identity, so retries return the original event and preserve its original stored expiry.
- GitHub Actions XAMI CI run #662 completed successfully on that exact head. The test job and all workflow steps report success. This verifies the branch's configured CI suite; it does not replace a real local Windows run or close external-data acceptance gates.
- PR #40 remains draft and unmerged. No live trading, supplier ingestion or deployment was enabled.


## Stage 1 engineering continuation — exact-head checkpoint (2026-12-11)

- Branch head: `79511052b6ad2df2a18884fc7e76a0d37c75bfce` on `xami/integrated-decision-engine-m6`; GitHub Actions XAMI CI run #672 passed on this exact SHA: **537 passed, 1 existing Starlette/httpx deprecation warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48888811188.
- Hardened `TickFeedRuntime.run_once()` with a dedicated cycle lock. Manual and background invocations can no longer concurrently enter the same collector/archive/checkpoint pipeline, preventing competing use of its single pending poll and acknowledgement state. Added a threaded regression test.
- Hardened `CrossMarketArchiveReplayer` so `max_observations_per_stream` limits every archived row scanned, including future and late-arriving rows excluded by causal cutoffs. Previously the cap counted eligible rows only, leaving scan/diagnostic memory unbounded for excluded archive history. Added a regression test.
- Intermediate CI runs #669–#671 exposed a missing test event attribute and the initial replay-cap regression setup; the test fixture was corrected. The final exact-head run #672 is green.
- **Stage 1 remains open.** These changes close internal reliability gaps, not the external acceptance gates. Batch 1 still needs authenticated Exness desktop continuity/history and current contract/session verification plus written rights scope. Batch 2 still needs trusted source-clock calibration and real provider calendar validation. Batch 3 still needs exact evidence-backed supplier grants, secure credential configuration and an authorized real TickFeed sample/ingestion. Batch 4 still needs the unimplemented futures-curve/roll, ETF-session and macro-driver research/features, and approved-real-data ablation/untouched holdout validation. No real TickFeed data has been ingested; no supplier grants are populated for the actual user-approved feeds; no deployment or live trading is enabled.
- PR #40 remains draft/unmerged. No merge or deployment is implied by this checkpoint.


### Cross-market feature-window alignment correction (2026-12-12)

- Fixed a false exclusion in `app/intelligence/cross_market_features.py`: a source whose first observation began slightly before the requested replay window was excluded even when its window overlapped the decision window within the configured alignment tolerance. Start-lag alignment now accepts either direction within the absolute tolerance; the separate end-time skew check and freshness gates remain in force.
- Added a regression test proving two independent feeds with a one-second early window start can still qualify when the configured tolerance is two seconds.
- Exact code/test head: `be6ec0de4c9d2d5555cee46cb520a8a86bbbc24e`. GitHub Actions XAMI CI run #676 passed: **538 passed, 1 existing Starlette/httpx deprecation warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48894536305.
- This is a feature-alignment correctness fix only. Cross-market features remain diagnostic/shadow-only; no trade action is changed. Real provider data, supplier rights and external Stage 1 gates remain open.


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


## Stage 1 closeout checkpoint — 2026-12-12 (current branch review)

This checkpoint supersedes older progress notes above where implementation status conflicts. It does **not** waive real-data, legal-rights, account or empirical acceptance gates.

- Current engineering branch: `xami/integrated-decision-engine-m6`.
- Current reviewed branch head at checkpoint: `a17196e91fea2eeddd876a7b3c48b57d41a080f9`.
- Exact-head GitHub Actions XAMI CI run #726 passed: **all configured test job steps successful**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48963058479.
- PR #40 remains open, draft and unmerged. No deployment, supplier ingestion, account mutation or order routing was performed.

### Stage 1 implementation status

- **Batch 0:** current-head CI is green. PR review/reconciliation remains open; keep PR draft.
- **Batch 1 — Exness:** adapter, bounded history/polling, overlap diagnostics, checkpoint/restart and paper bridge are implemented. The existing terminal diagnostics are short samples, not a continuity/restart qualification. Real authenticated MT5 continuity/history qualification, current account-specific contract/session verification and written data-use scope remain open.
- **Batch 2 — replay:** bounded source-time range reads, high-watermark isolation, payload verification, event-time/availability-time cutoffs, durable consumer acknowledgements, session-aware gap diagnostics and concurrency-isolation regression coverage are implemented and CI-tested. Trusted source-clock calibration and real provider calendar/session qualification remain open.
- **Batch 3 — source onboarding:** fail-closed rights registry, retention-enforced raw archive, TickFeed REST adapter/collector/runtime and durable poll checkpoint are implemented. User-confirmed supplier approval for Exness and TickFeed, plus TickFeed indefinite retention, are accepted project decisions—not pending approval tasks. Remaining work is technical: secure credential configuration, resolve the TickFeed ticks endpoint's HTTP 401, perform a bounded authorized sample ingestion, and qualify timestamps/gaps/duplicates/freshness. Do not infer raw redistribution or other downstream rights beyond the confirmed scope and applicable provider terms. No verified TickFeed sample is currently archived.
- **Batch 4 — cross-market features:** CFD/spot aligned features and shadow bridge exist; explicit-contract futures curve/roll diagnostics, session-aware ETF diagnostics, typed DXY/yield/silver context and causal macro-event windows now also have tested foundations. Futures, ETF and macro modules remain diagnostic foundations rather than a complete persistent, provider-backed feature path. Remaining engineering includes durable persistence/replay integration for those typed contexts, validated lead/lag and volatility/regime research, decision/API observability, and feature ablation.

### Remaining Stage 1 acceptance gates (not code-only)

1. On the authenticated Exness MT5 desktop, complete a bounded continuity/history/restart run and re-verify the current `XAUUSDm` contract and session metadata. No credentials should be shared in chat.
2. Configure the already-approved Exness/TickFeed access through secure credential paths outside source control. Resolve TickFeed's endpoint-specific HTTP 401, then ingest a bounded real sample and validate timestamps, coverage, gaps, duplicates, freshness and restart behavior.
3. Validate trusted source-clock references and provider-specific calendars against real observations.
4. Complete the integrated causal replay path across gold, macro, ETF and explicit futures archives; then run feature ablation and untouched chronological out-of-sample evaluation on approved real data. Synthetic CI cannot establish predictive value or a trading edge.
5. Keep model outputs shadow-only until the real-data evidence, operational safeguards and separate execution-stage acceptance criteria are met.

**Stage 1 remains open until these gates pass.** The code foundation is materially advanced, but it is not safe or accurate to mark the stage complete while there is no rights-cleared real supplier sample and no real Exness continuity qualification. Stage 2 autonomous execution, persistent outcome learning, model promotion, demo soak and live trading are not part of this closeout and remain disabled.


### Persistent macro-context archive integration (2026-12-12)

- Added `app/data/macro_context_archive.py`, a separate SQLite archive for typed macro-driver observations and scheduled macro-calendar events. It deliberately does not coerce these records into the bid/ask gold-quote schema.
- Stores normalized typed metadata and original source bytes with SHA-256 verification, rights evidence, provider/feed/instrument identity, source and receive timestamps, idempotent source identity, append-only protection and audited retention expiry purge.
- Driver replay reconstructs bounded `MacroDriverContext` from a source-time lookback window, applying the availability-time cutoff before context construction. It rejects oversized windows rather than silently truncating and rejects naive timestamps. Calendar replay loads only events received by the requested availability time; publication visibility remains governed by `MacroEventCalendar.snapshot`.
- Added restart, causal future/late exclusion, publication cutoff, idempotency/conflict, rights, payload, retention, bounded-capacity and timezone-validation tests.
- This closes the **persistence/replay foundation** for typed macro drivers and calendar events only. It does not connect a real calendar or DXY/yield/silver provider, establish supplier rights, produce surprise scores, or feed trade decisions. No live data was ingested.


### Persistent ETF and futures archive integration (2026-12-12)

- Added `app/data/cross_market_instrument_archive.py` with a dedicated SQLite schema for ETF-share quotes and explicit futures-contract quotes. These event types are deliberately separate from the XAUUSD and macro-context archives.
- ETF rows preserve provider/feed/instrument, currency, quote unit (for example USD/share), raw bid/ask, vendor adjustment factor and evidence, rights evidence, original source bytes/hash, source/receive timestamps, and the exact exchange-session interval/calendar evidence used for the quote.
- Futures rows preserve provider, instrument, exact contract month, currency/quote unit, bid/ask, tick size, first-notice/last-trade metadata and exchange-calendar evidence. A quote must match its registered contract metadata. Contract months remain distinct; no continuous series or cross-month price stitching is produced.
- Both replay paths apply independent source-time and availability-time cutoffs, preserve rights metadata, enforce bounded result capacity, support restart reconstruction, verify original-payload SHA-256, reject conflicting duplicate identities, and support append-only retention purge with an audit log.
- Tests cover restart, causal exclusion of future and late arrivals, share/contract unit preservation, session/contract metadata, duplicate conflicts, rights, payload integrity, retention and replay capacity.
- This is a persistence/replay foundation only. It does not add licensed live ETF/futures providers, prove exchange calendar correctness, feed these features into trade decisions, or establish predictive value. No live supplier data was ingested.


### Supplier approval status correction (2026-12-12)

The user confirmed on 2026-12-11 that supplier approval had already been obtained for **Exness and TickFeed**. The user separately confirmed **TickFeed retention is approved indefinitely**. These are accepted project decisions and must not be repeated as open permission-acquisition gates.

- Exness remains the primary XAUUSDm broker/initial execution route; its authenticated MT5 continuity, history, restart and contract/session qualification are technical gates.
- TickFeed remains an approved independent gold-market data supplier. The known routes are `GET /v1/price/XAUUSD` and `GET /v1/ticks/XAUUSD`. Its indefinite retention approval is recorded. The previously observed HTTP 401 from the ticks route and the absence of a verified ingestion sample are technical access/qualification issues, not evidence that supplier approval is missing.
- Supplier approval does not itself prove every endpoint is currently reachable or that every possible downstream use (for example raw redistribution) is permitted. Respect the applicable provider terms and the user's approved scope; do not invent broader rights.
- Remaining work is to complete the feed adapters, authenticate through the configured secure credential path, resolve the endpoint-specific access behaviour, obtain and validate real samples, and qualify timestamps/gaps/duplicates/freshness. Do not ask the user to seek the same supplier approvals again.


### Unified causal research archive bundle (2026-12-12)

- Added `app/intelligence/research_archive_bundle.py` as a read-only coordinator over the existing gold replay engine, typed macro archive, and ETF/futures archive.
- Every component receives the same decision event-time and availability-time cutoffs. Each archive continues to enforce its own schema, rights metadata, payload integrity, chronology and capacity rules.
- ETF share quotes/sessions and explicit futures quotes/contracts remain separate typed outputs; the bundle does not convert them into XAUUSD prices, stitch futures months, or elevate diagnostics into signals.
- Added contract tests for shared causal cutoffs, preservation of distinct domain outputs, timezone-aware cutoffs and bounded archive capacities.
- This is a unified read boundary, not a complete feature model: it does not create live provider ingestion, compute cross-domain lead/lag features, connect macro/ETF/futures to the decision engine, or authorize execution.
- The exact-head CI run for the prior supplier-status correction commit `56027eee84bb6ae6d5eac0ed66dc53be6272c169` passed (GitHub Actions run #48982554813). The new bundle commits require their own CI result before being considered validated.


### Causal research-context feature composition (2026-12-12)

- Added `app/intelligence/research_context_features.py` to compose the unified archive bundle into one typed, read-only research result at the bundle's shared event-time and availability-time cutoffs.
- The builder now invokes the existing XAUUSD cross-market feature builder, macro-driver snapshot, macro-event calendar, per-stream ETF session diagnostics, and per-provider/instrument explicit-contract futures curve diagnostics.
- Domain separation is retained: ETF share prices are not compared with USD/oz gold, futures contracts are not stitched, macro driver units remain distinct, and the result is explicitly diagnostic-only. No BUY/SELL/NO_TRADE action or execution path consumes these outputs.
- Hardened ETF session provenance by retaining the exact session ID on each quote reconstructed from the archive. The feature builder selects only that stream's exact archived sessions; this avoids accidentally combining overlapping sessions from unrelated ETF exchanges.
- Added tests for shared causal cutoffs, diagnostic-only output, capacity validation, and independent ETF session identity.
- The new builder and tests have been committed to the engineering branch. Exact-head GitHub Actions run #754 passed on commit `adc36092800d71af6c6b80f2d15a282d3833f89c`: https://github.com/Iamgetty/XAMI/actions/runs/48983690188.
- Remaining research work: build explicit, causal lead/lag and volatility/regime feature definitions; produce per-family feature ablation reports; validate them on approved real data using untouched chronological out-of-sample windows. Synthetic tests do not establish predictive value or a trading edge.
- No supplier data ingestion, deployment, PR merge, account mutation or live order routing occurred.


### End-to-end research replay pipeline (2026-12-12)

- Added `ResearchContextPipeline` to invoke `ResearchArchiveBundle.replay` and then `ResearchContextFeatureBuilder.build` in one read-only operation, carrying the exact event-time and availability-time cutoffs through the whole path.
- Replay and feature-builder options are explicit and independently configurable. The result retains both the archive snapshot and domain-separated feature output for audit/research.
- Added orchestration tests verifying call order, shared cutoffs, option forwarding and diagnostic-only status.
- Exact-head GitHub Actions run #759 passed on commit `07711cd837fb9d0d32c5e160f679e1f383c082d4`: https://github.com/Iamgetty/XAMI/actions/runs/48983859466.
- This pipeline is callable engineering infrastructure only. It does not start provider collectors, supply real data, write to archives, feed the trading decision engine, or place orders. Stage 1 real-data acceptance gates remain open.


### TickFeed endpoint diagnostics and worker shutdown hardening (2026-12-12)

- Updated the TickFeed REST adapter and credential preflight to expose only an allowlisted provider error code with the HTTP status (for example `401 unauthorized`, `402 insufficient_balance`, or `403 two_factor_required`). The response body, provider message, URL, headers and credentials remain suppressed. This makes the previously observed ticks-endpoint HTTP 401 more actionable without leaking secrets or reopening supplier approvals.
- XAMI sends a descriptive User-Agent; the official TickFeed developer guide warns that generic default urllib User-Agent values may be rejected. The published guide classifies 401 as missing/wrong/revoked key, 402 as insufficient balance, and 403 as account/two-factor status. If usage and price endpoints succeed while historical ticks still return 401, treat it as an endpoint-specific access issue to diagnose from the sanitized provider code—not as a missing supplier approval.
- Fixed a shutdown race in `SupervisedQuoteWorker`: a `stop(drain=False)` request arriving while the worker waits is now checked before the worker starts another processing batch. Replaced a timing-dependent test with a gated deterministic regression test.
- Exact current branch head `c6cdf863cf5f42c97212f0ae1471101ffc9e0f42` passed GitHub Actions run #770: **604 passed, 1 existing dependency deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48984241217.
- No TickFeed request was made by these code changes, no real data was ingested, and no order route, deployment or PR merge was enabled.


### End-to-end SQLite archive integration test (2026-12-12)

- Added a full integration test that creates temporary SQLite gold, macro/calendar, ETF and futures archives, persists synthetic fixtures, then runs the real `ResearchArchiveBundle` and `ResearchContextPipeline` without mocked archive or feature-builder interfaces.
- The test verifies shared causal cutoffs, archive reconstruction, exact ETF session identity, explicit futures contract metadata, macro-driver change calculation and domain-specific feature outputs.
- Exact tested head `f0455376fe69b4b7551a73827df7d48d2f6425c7` passed GitHub Actions run #774: **605 passed, 1 existing dependency deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48984509840.
- These are synthetic integration fixtures. They validate that the local archive components compose correctly, not provider access, data quality, predictive value or profitability.


### Causal realized-volatility research layer (2026-12-12)

- Replay results now retain the exact eligible `GoldMarketObservation` rows after both event-time and availability-time filtering, preserving each provider/feed/instrument/contract identity.
- Added `CrossMarketVolatilityAnalyzer` and wired it into `ResearchContextFeatureBuilder`. It calculates within-stream log-return realized volatility (root sum of squared interval returns), mean/max absolute return, observed coverage and median sample interval.
- No annualization or forecasting is implied. Large gaps can be excluded explicitly; the analyzer never forward-fills, never combines futures contract months, and fails closed if observations exceed either causal cutoff or configured capacity.
- Added tests for exact stream isolation, causal cutoff enforcement, gap exclusion, futures-month separation, and capacity/parameter validation. Integration test now verifies the volatility diagnostics are present in the unified archive pipeline.
- Exact tested head `e19976dfca64ce63475c1da089729623879dfc48` passed GitHub Actions run #784: **610 passed, 1 existing dependency deprecation warning**: https://github.com/Iamgetty/XAMI/actions/runs/48986015898.
- These are diagnostic volatility descriptors, not predictive volatility estimates or trading signals. No lead/lag correlation, feature selection, decision-engine connection, live provider ingestion or order execution is implied.


## Stage 1 implementation update — 2026-12-12

The Exness MT5 read-only path now has an explicitly supervised runtime in `app/data/mt5_runtime.py`. It provides start/stop lifecycle, serialized polling, paired collector/decision-engine checkpoint commits, startup checkpoint restoration before the first background poll, bounded failure details, exponential retry backoff and explicit healthy/degraded/continuity-break states. It contains no broker order methods. Regression tests cover successful checkpoint commits, failed polls without cursor commits, continuity-break reporting, invalid timing/clock inputs, startup restore and rejection of a bridge without restore support.

Exact implementation head: `a31d2ef68cd339ba19fb94793b4938ed3a37efba`. GitHub Actions CI run #794 passed: **624 passed, 1 existing Starlette/httpx deprecation warning**. Run: https://github.com/Iamgetty/XAMI/actions/runs/48987601330

This closes the code-side supervised-runtime and restart-wiring gap for the MT5 polling component; it does **not** close Batch 1's external terminal qualification gate. A real authenticated terminal sample, current `XAUUSDm` contract specification, bounded live/history continuity capture and restart recovery must still be observed on the user's MT5 machine. The laptop/terminal is currently unavailable, so this cannot be truthfully marked complete from synthetic CI.

TickFeed's durable REST collector, rights-gated archive pipeline and supervised runtime are implemented. Its historical tick endpoint has previously returned HTTP 401 while the live-price endpoint was accessible. This is an endpoint credential/access qualification issue, not an outstanding supplier-approval request. No real TickFeed historical sample has yet been archived; do not mark the independent-secondary-source exit gate complete until the endpoint returns a valid sample and archive/replay succeeds.

**Stage 1 status: engineering implementation is progressing; acceptance is not yet complete.** Remaining blockers are real authenticated Exness terminal qualification and successful TickFeed historical-tick access/ingestion. No live orders, merge or deployment are authorized by this update.


### MT5 runtime restart integration and lifecycle serialization (2026-12-12)

- Added an end-to-end SQLite integration test that runs the supervised MT5 runtime against the real polling bridge and checkpoint store, constructs a fresh bridge/runtime, restores the paired collector and decision-engine state, and confirms the next overlapping history poll emits only the genuinely new quote as a decision.
- Serialized MT5 runtime restore/start/stop lifecycle transitions. Concurrent start callers can no longer race to restore the same non-empty bridge checkpoint into a shared runtime.
- Added a deterministic concurrent-start regression test.
- Exact-head GitHub Actions run #798 passed: **626 passed, 1 existing Starlette/httpx deprecation warning**. Exact head: `ad399f63dea612312a84781f0b0587ea6358d550`. Run: https://github.com/Iamgetty/XAMI/actions/runs/48993633989.
- This validates the local SQLite restart and worker lifecycle mechanics using synthetic MT5 observations. It does not replace the authenticated Exness terminal continuity/contract qualification or TickFeed historical endpoint access and real sample ingestion gates listed above.
