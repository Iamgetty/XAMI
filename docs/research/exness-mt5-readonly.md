# Exness MT5 read-only feed feasibility

**Decision: proceed with an MT5-terminal read-only proof of concept; do not use the direct Exness Trading API for this MT5 account.**

## Account-specific route
The user reports an Exness account registered in Nigeria and connected through MetaTrader 5. Exness's current API help page says standard MetaTrader accounts cannot connect to the direct Exness Trading API; that API is for eligible Exness trading accounts.

The viable first route is the official MetaTrader 5 Python integration attached to a running MT5 terminal already logged in to the Exness account. MQL5 documents Python interprocess integration with the terminal and exposes symbol_info, symbol_select, symbol_info_tick, copy_ticks_from and copy_ticks_range. Tick records expose time_msc, bid and ask.

Official references:
- Exness API eligibility: https://get.exness.help/hc/en-us/articles/27866287512476-Exness-API
- MetaTrader 5 Python integration: https://www.mql5.com/en/docs/python_metatrader5
- Tick history functions: https://www.mql5.com/en/book/advanced/python/python_copyticks
- Latest tick function: https://www.mql5.com/en/book/advanced/python/python_symbols

## Read-only adapter scaffold
Added app/data/mt5_readonly.py. It accepts an injected MetaTrader5 Python module, reads symbol metadata and the latest XAUUSD tick, converts the provider's millisecond epoch timestamp to UTC, records local receive time, and returns the existing NormalizedQuote contract. It never invokes order/trade functions and does not require the optional MetaTrader5 package at module import time.

The adapter currently insists the terminal symbol is exactly XAUUSD. It deliberately rejects XAUUSDm, XAUUSDc or other suffix variants until Exness instrument metadata and contract characteristics are checked.

## Critical limitations
- symbol_info_tick returns only the latest available tick, not an event queue. Polling can miss intermediate ticks if multiple updates arrive between polls. This is a connectivity/latency proof, not complete tick capture.
- For historical ticks, evaluate copy_ticks_range / copy_ticks_from separately and verify actual timestamp precision, ordering, gaps and overlap behavior.
- Exness's public Tick History help page describes a downloadable archive, but lists MT4 source servers. Availability and exact symbol/server coverage for this user's MT5 account must be confirmed in the Personal Area or with Exness support; do not assume the MT4 archive applies to MT5.
- Exness direct API docs describe typical 100–500 ms price throttling. This is not a proven MT5 terminal cadence.
- time_msc is timestamp resolution, not proof events arrive every millisecond.
- MT5 quotes are broker-specific OTC/CFD pricing, not a consolidated global spot-gold tape or COMEX futures.
- The MT5 Python bridge returns structured terminal observations, not the original provider network payload. Any archive representation must be labelled accordingly.
- The collector likely runs on a Windows machine with MT5 installed and can forward normalized quotes to XAMI later through a separately authenticated ingestion channel.
- No API key, password, investor password or account identifier is required in this adapter.

## Next proof required
1. Confirm the exact gold symbol shown in MT5 Market Watch (XAUUSD or a suffixed name).
2. Confirm MT5 desktop can stay open and connected while a collector runs.
3. Run a read-only probe to capture symbol metadata and a short tick sample with source time_msc and local receive timestamps.
4. Measure update intervals, source-to-receive latency, duplicate timestamps and missed-event risk.
5. Test historical tick retrieval on a small UTC interval and inspect actual records.
6. Confirm the account's exact Exness legal entity/jurisdiction and data-use terms before retaining data for research/model development.

No live order routing, order placement, modification, cancellation, credentials or trading automation are included.

## Historical tick retrieval scaffold

Extended `app/data/mt5_readonly.py` with `read_history(start, end, max_ticks=100_000)`. It calls the official MT5 bridge's `copy_ticks_range` using `COPY_TICKS_ALL`, requires an explicit timezone-aware UTC-convertible interval, validates the exact symbol first, enforces a returned-row ceiling, preserves equal-millisecond timestamps, and rejects out-of-order rows rather than sorting them. Each historical row is stamped with the local time the range query completed; this is **retrieval completion time**, not the original live receive time.

The row ceiling is a post-response safety check: MT5 has already materialized the returned array before Python can inspect its length. Keep requested intervals short enough to bound memory, and split large research windows into explicitly managed time slices. Empty ranges return an empty tuple. Terminal errors, missing millisecond timestamps and invalid quotes fail closed through the shared NormalizedQuote contract.

Synthetic tests cover valid history, equal timestamps, empty results, invalid intervals/limits, over-limit results, terminal errors, ordering and read-only method boundaries.

**Not yet solved:** this does not prove that the MT5 terminal supplies complete tick history for the account/symbol; nor does it reconstruct the original live receive timestamp, raw wire payload or provider sequence ID. Historical batch retrieval cannot be used as evidence of live event cadence. No historical records have been downloaded from the user's account.


## Timestamp precision hardening
The MT5 millisecond epoch is now converted using integer seconds plus integer millisecond remainder rather than floating-point division. This avoids introducing avoidable binary-float rounding into the UTC timestamp conversion. It preserves the precision MT5 actually supplies; it does not imply sub-millisecond source precision or event cadence.


## Incremental polling collector

Added `app/data/mt5_polling.py` with `MT5IncrementalTickCollector`. The caller controls cadence by invoking `poll_once(end=...)`; each request uses MT5 `COPY_TICKS_ALL` range retrieval and an explicit configurable overlap horizon (default five seconds). It suppresses rows already observed in the overlap using a multiplicity-aware fingerprint of source timestamp, bid and ask. This preserves repeated identical rows within a single response and can recover newly appearing rows inside the configured overlap. It rejects backwards poll windows and rows outside the requested interval.

**Important limits:** this is bounded polling, not an event-driven OnTick stream and not a lossless capture guarantee. Events arriving later than the overlap horizon may be missed. MT5 does not expose a unique sequence/event ID through this adapter, so repeated events with identical millisecond timestamp and bid/ask are observationally ambiguous across responses. Query results are batch observations; their receive timestamp is the local query-completion time. Polling cadence, query duration, returned row counts, overlap and late-arrival behavior must be measured against the real account before relying on coverage. No timers, background worker, terminal connection or order functions are started by this class.

Synthetic tests cover first poll, overlap suppression, late arrival inside the horizon, multiplicity of identical rows, empty windows, backwards windows, out-of-window rows and read-only method boundaries.


## Why the collector uses terminal tick history rather than relying on OnTick
MQL5's official reference explicitly states that a NewTick event is not added while an earlier NewTick event is queued or being processed; the EA's OnTick handler is therefore not guaranteed to run once per market tick. The CopyTicks reference describes retrieving the terminal's tick database, synchronizing missing local history from the trade server, and returning ticks oldest-to-newest. XAMI's Python collector therefore uses bounded `copy_ticks_range` queries against terminal tick history instead of treating an OnTick callback or repeated latest-tick polling as a complete event stream. This improves the recovery path but still requires empirical verification: synchronization can be incomplete/timeout, returned-row ceilings apply, and the account's server/history availability is unknown until tested.

Official MQL5 references:
- OnTick event coalescing: https://www.mql5.com/en/docs/event_handlers/ontick
- CopyTicks terminal history and synchronization: https://www.mql5.com/en/docs/series/copyticks
- Event queue behavior: https://www.mql5.com/en/docs/event_handlers


## Poll telemetry and truncation safeguards
Extended `MT5IncrementalTickCollector` with an immutable `last_metrics` snapshot after each successful poll. It records the queried UTC interval, monotonic query duration, fetched row count, emitted row count, overlap-suppressed row count and largest gap between distinct source timestamps observed in that returned batch. The largest gap is a diagnostic of observed records, not proof of missing events or market inactivity.

The collector now handles a potentially capped history response by recursively splitting the requested interval into disjoint millisecond-aligned ranges and retrying each slice. It only advances its cursor after all slices return below the configured row ceiling. If the range cannot be split further at millisecond precision, or a split-depth safety bound is reached, the poll fails closed without advancing the cursor. This avoids silently accepting a potentially truncated batch while keeping recovery bounded. It still depends on the terminal's returned history and does not prove complete upstream capture.

Synthetic tests cover metrics arithmetic, monotonic duration, full-batch rejection without cursor advancement, and prior overlap behavior. These tests do not measure actual broker performance.


## Cumulative bounded collection statistics
The collector now exposes immutable `totals`, updated only after successful polls. The constant-size summary accumulates successful poll count, fetched/emitted/overlap-suppressed tick counts, total and maximum monotonic query duration, and the largest observed inter-tick gap. It stores no per-tick history in this metrics object. Failed polls do not advance the successful totals; a capped response is now split into smaller ranges where safely possible. These metrics describe what MT5 returned, not independently verified feed completeness.



## MT5 terminal tick metadata and failed-poll observability

The normalized MT5 observation now retains the terminal-bridge fields time_msc, flags, last, volume and volume_real in structured metadata when supplied by the terminal. These values are not original network-wire bytes. Tick volume is broker/terminal-specific and must not be treated as global OTC gold volume or as executable depth.

The incremental collector's constant-size totals now also count failed polls and retain the latest failure type/message (bounded to 500 characters). Terminal synchronization/API exceptions, out-of-window records, invalid monotonic timing and unsplittable full-batch/truncation safeguards count as failures; they do not advance the successful cursor, per-poll metrics or successful totals. This is diagnostic state only: it does not reconnect, retry automatically, or prove data completeness.

Historical query completion timestamps remain unsuitable as original event receive timestamps. Do not feed them into source-to-receive latency calculations or claim live latency from this polling path.


## Polling-to-intelligence bridge

Added a paper-only bridge that passes newly emitted MT5 history observations to the integrated XAUUSD decision engine and returns the resulting decisions alongside collector metrics. Because the engine accepts strictly increasing source timestamps, late overlap arrivals and duplicate/non-increasing timestamps are explicitly counted and skipped. They are not replayed out of order, and no rewind/recompute behavior is implied. The bridge intentionally avoids the raw-wire archive and feed-health delivery-latency monitor: MT5 historical query completion time is not the event's original receive time, and the Python bridge exposes structured terminal records rather than original broker-wire bytes. It is not a live-stream completeness or latency guarantee.

Code review found and fixed a cumulative-statistics bug: a successful poll previously reset prior failure counters when constructing a new totals object. Successful polls now preserve earlier failure telemetry; a regression test covers a failed poll followed by a successful one.


## Persistent collector checkpointing

Added an optional local SQLite checkpoint store for the MT5 incremental collector. Checkpoints are scoped by feed ID and exact XAUUSD symbol, use SQLite WAL with FULL synchronous commits, and store a versioned state including collector configuration, poll/source cursors, overlap fingerprints and cumulative success/failure totals. Restore validates the stored feed, symbol and collection configuration and is allowed only before the collector has polled. The collector exposes explicit save/load operations; the application must save only after downstream processing has committed to avoid checkpointing past uncommitted decisions.

Important boundary: this checkpoint does not persist the decision engine's rolling tick window or decision history. Restoring it alone is not sufficient to resume decisions safely. A restarted paper engine must first be reconstructed from separately retained, authorized observations. The checkpoint is local single-host recovery support, not distributed coordination or a data archive. No credentials, real account data or trading methods are involved.


## User-confirmed broker symbol: XAUUSDm

The user confirmed the exact Exness MT5 Market Watch gold symbol is `XAUUSDm`. The adapter now separates this broker-facing symbol from XAMI's canonical research instrument `XAUUSD`. This mapping is not automatic: construction requires an explicit `MT5InstrumentSpecification` and each read rechecks the terminal's current metadata against it.

The verified specification covers contract size, digits, point, trade tick size/value, minimum/maximum/step volume, base/profit/margin currencies, calculation mode and trade mode. Missing metadata or any mismatch fails closed before Market Watch selection or quote/history access. Normalized observations preserve `broker_symbol: XAUUSDm` and the verified specification in structured terminal metadata.

No actual Exness values have been assumed or committed as defaults. The synthetic fixture values in tests are test-only and are not the user's contract specification. Next real-terminal verification remains: inspect `symbol_info("XAUUSDm")`, compare the fields with the applicable Exness contract specifications for the user's account entity, and only then construct the adapter with those verified values. No credentials, orders, or live execution are involved.


## User authorization: real-data onboarding (2026-12-11)

The user has authorized XAMI to proceed with Exness MT5 as its first real-data source and to investigate a separately licensed secondary XAUUSD source. The approved scope is limited to read-only market-data access, technical validation, and research ingestion. This authorization does not authorize account changes, credential collection in chat, order placement/modification/cancellation, live trading, or deployment.

The exact broker symbol is `XAUUSDm`; the canonical XAMI research instrument remains `XAUUSD`. The existing adapter requires an explicit operator-verified `MT5InstrumentSpecification` and rechecks all required contract fields before reading. The user's authorization does not itself verify those values or grant data-use rights.

### Remaining gates before real observations can be accepted
1. On the user's own authenticated MT5 desktop, inspect `symbol_info("XAUUSDm")` and confirm the applicable Exness legal entity/account contract specification. Do not send passwords, investor passwords, account numbers, or session tokens to XAMI or ChatGPT.
2. Confirm with Exness the account-specific rights for research/model development, historical retention, derived features, backtesting, and any commercial use. Keep data ingestion disabled for strategy research until this permission is evidenced.
3. Run a short, explicitly read-only terminal probe and inspect actual bid/ask, source `time_msc`, query/receive timestamps, gaps, duplicates, historical availability and collection failures.
4. Label all observations as Exness broker-specific XAUUSDm quotes. Do not describe them as a consolidated global spot-gold feed, COMEX data, or guaranteed complete millisecond ticks.
5. Only after the rights and instrument gates pass, route a small authorized sample through the existing provenance, collection and paper-intelligence path. Record source identity, terms/permission evidence, sample interval and hash in the dataset manifest.

### Current operational status
Authorization is recorded, but no MT5 desktop session was available during this implementation step. No real Exness observation has yet been downloaded or ingested. The existing collector remains caller-driven and read-only; no background process, credentials, trade methods, order routing, or live execution has been enabled. The user previously asked not to run the desktop inspection immediately, so implementation must not repeatedly interrupt them for it.

### Secondary source
Investigate a second XAUUSD bid/ask provider independently. A candidate is not approved merely because it offers a free tier, WebSocket, or millisecond timestamps. Written permission must explicitly cover automated research/model development, storage, derived data, backtesting and intended downstream use. Do not substitute futures or CFDs without clear labelling and explicit user approval.


## One-shot terminal probe (no file writes)
Added `python -m app.data.exness_probe --history-seconds 60` as a one-shot diagnostic for the user's Windows machine with MT5 already open and authenticated. It is intentionally restricted to the exact `XAUUSDm` symbol, calls MT5 initialization without login arguments, verifies terminal connectivity, reads the terminal-reported contract fields, one latest bid/ask quote and a bounded recent history count/coverage summary, then shuts down the Python bridge. It does not call account_info, expose account identifiers, write files, start a background collector or call any trading method. Output is stdout JSON only.

The terminal-reported specification is evidence to inspect, not automatically an independently verified broker contract. Compare it with the applicable Exness specification before constructing `MT5InstrumentSpecification`. A 60-second history count is a small connectivity/history probe, not a completeness or cadence guarantee. Data-use rights remain a separate gate. Synthetic probe tests are in `tests/test_exness_probe.py`.


## Exact millisecond range filtering in the shared adapter

The shared `MT5ReadOnlyQuoteSource.read_history` now validates chronological order across every returned terminal row, then filters boundary-second spill records against the exact timezone-aware millisecond start/end requested by the caller. This makes the behavior consistent with the one-shot probe and prevents the incremental collector from treating harmless MT5 second-precision boundary spill as an invalid feed. The returned-row ceiling is still checked before filtering because the terminal has already materialized the response. Synthetic regression coverage includes rows immediately before, exactly at, and immediately after both requested boundaries.

This is a correctness guard, not a completeness guarantee. It cannot recover events the terminal did not return or prove lossless collection.


## Second successful user-run terminal probe — 2026-12-11

After updating the local checkout to branch head `003bdb8639e4e42e5255d99fe42cdfcf37c0dd29`, the user reran the read-only 60-second probe successfully. MT5 reported connected and returned exact symbol `XAUUSDm`, canonical `XAUUSD`, and the same terminal metadata as the earlier probe: contract size 100.0; digits 3; point/tick size 0.001; tick value 0.1; volume min/max/step 0.01/200.0/0.01; currencies XAU/USD/XAU; calculation mode 0; trade mode 4. Broker identity is still not independently verified by the probe, and public generic XAUUSD documentation does not independently confirm every account-specific suffixed-symbol field.

The 60-second source-time query returned 160 ticks, spanning 2026-12-11 12:06:18.496Z through 12:07:17.947Z. The latest quote's source timestamp was 12:07:18.203Z, while local observation time was 12:07:17.181289Z: source time was approximately 1.022 seconds ahead of the local clock. This is a clock-offset observation, **not** a measurement of one-way feed latency. Do not feed this difference into latency scoring until local/broker clock alignment is independently measured. The sample count (about 2.67 returned rows/second over this one interval) is not evidence of a stable tick rate, completeness, or millisecond event delivery. The reported bid/ask spread was 0.200 (200 MT5 points at 0.001 per point; 20 pips if using the published 0.01 pip size); spread is time-varying and this single observation is not a typical-spread estimate.

The command remained stdout-only: no persistence and no trading/account mutation methods. This proves the user's current terminal can provide a bounded historical sample and current quote, not that data-use/retention rights are granted. Keep research persistence and strategy evaluation gated on written Exness permission and verified clock alignment. Next operational check: synchronize the Windows system clock, rerun the probe, and compare source/observation offset over multiple samples before enabling any latency-based feed-health decision.


## Third successful user-run terminal probe — 2026-12-11

The user reran the read-only 60-second probe after the previous sample. MT5 again reported connected and returned the exact broker-facing symbol `XAUUSDm`, canonical instrument `XAUUSD`, and unchanged terminal-reported metadata: contract size 100.0; digits 3; point/tick size 0.001; tick value 0.1; volume minimum/maximum/step 0.01/200.0/0.01; currencies XAU/USD/XAU; calculation mode 0; trade mode 4. Broker identity and account-specific contractual terms remain independently unverified.

The new sample returned 166 ticks over the requested 60-second range, with source timestamps from 12:09:18.575Z to 12:10:17.442Z. The latest quote was bid 3733.175 / ask 3733.375, spread 0.200 (200 MT5 points). Its source timestamp was 12:10:18.486Z and local observation timestamp was 12:10:19.109619Z, so source time was approximately 623.619 ms behind local observation time.

This offset has the opposite sign from the immediately preceding sample, where source time was approximately 1.022 seconds ahead of local observation time. Across the two samples, the apparent source-minus-local offset shifted by about 1.646 seconds in roughly three minutes. This is not a feed-latency measurement. It indicates that the clocks/time bases are not yet stable or independently aligned; possible causes include local clock adjustment, broker/terminal server clock behavior, or timestamp semantics. Do not calculate one-way latency, train latency-sensitive feed-health rules, or use these offsets to rank providers until clock synchronization and timestamp semantics are independently established.

The sample count (166 returned rows in this one minute) is not evidence of complete capture, stable event rate, or millisecond delivery. Historical query completion time remains distinct from original event receive time. The probe wrote no files and called no account mutation or trading methods. No research retention or downstream data-use rights are inferred.

Next: confirm Windows automatic time synchronization has actually completed, then collect several repeated observations over a longer bounded session and assess source/local offset stability, query duration, source-time gaps, duplicates and poll overlap. Keep persistent research ingestion and latency-based health classification gated on verified clock alignment and written Exness permission for research/model development and retention.


## User confirmation of Windows clock accuracy — 2026-12-11

The user confirms Windows system time is accurate and that they synchronized it before the latest probe. Do not keep asking them to resynchronize Windows or assume the PC clock is the cause. The two probe samples still show a large change in source-minus-observation offset (approximately +1.022 s, then -0.624 s). This points to an unresolved difference in MT5 tick timestamp versus local observation semantics, terminal/server clock behavior, or observation timing; the current one-shot probe cannot distinguish these causes. Neither offset is a validated one-way feed-latency measurement.

Next engineering step: add a bounded, read-only clock-diagnostics mode that samples the latest tick repeatedly, brackets each MT5 call with local UTC wall-clock and monotonic timestamps, records call duration and source-time offset, and summarizes offset range/drift without writing files or invoking account/trading methods. Keep this separate from historical batch query completion time. Use it to distinguish local clock jumps from changing source-timestamp offset and MT5 call delay. Do not enable latency-based feed-health rules until this diagnostic has been reviewed and the timestamp semantics are understood.


## Bounded MT5 source-clock diagnostic

Added `app/data/exness_clock_diagnostic.py`, runnable on the Windows machine with the authenticated MT5 terminal open:

```powershell
C:\\Python313\\python.exe -m app.data.exness_clock_diagnostic --samples 20 --interval-ms 250
```

The diagnostic is restricted to exact broker symbol `XAUUSDm`, samples the latest terminal tick a bounded 2–120 times (default 20), and brackets each `symbol_info_tick` call with local UTC wall-clock and monotonic timestamps. It reports per-call duration, source-minus-local-midpoint offset, a conservative bracket-width uncertainty indicator, offset range/median/first-to-last change, distinct/repeated source timestamps and request-duration summaries. The interval is bounded to 10–5000 ms (default 250 ms). It writes no files, reads no account identifiers, and invokes no order/trading methods; MT5 is shut down in a `finally` block.

Interpretation is deliberately conservative: offset is not one-way network/feed latency; the half-call-duration plus one-millisecond indicator is not a calibrated server-clock uncertainty; repeated latest-tick timestamps do not prove a feed stall; and polling can miss intermediate ticks. This diagnostic does not establish capture completeness, event cadence, or rights to retain/use data. Do not enable latency-based feed-health rules or persistent research ingestion from this output alone. User-confirmed Windows clock synchronization is accepted; do not repeatedly request resynchronization.


## User-run source-clock diagnostic — 2026-12-11

The user successfully ran the bounded diagnostic against the authenticated Exness MT5 terminal for 20 samples at a configured 250 ms polling interval. The exact broker symbol was `XAUUSDm`; the diagnostic remained stdout-only and invoked no account or trading methods.

Observed summary:
- 20 latest-tick reads over approximately 4.76 seconds.
- 10 distinct source millisecond timestamps and 10 repeated observations (the same latest tick was returned on consecutive polls).
- Source-minus-local-midpoint offset across **all** polls: minimum -1,020.139 ms, median -415.161 ms, maximum -171.835 ms, range 848.304 ms.
- First-to-last offset change: +4.964 ms.
- MT5 Python call duration: 0.039–0.189 ms (mean 0.086 ms).

**Interpretation correction:** the 848 ms all-sample offset range is largely explained by repeatedly observing the same latest tick while local time advances by about 250 ms between polls. It must not be interpreted as 848 ms of source-clock drift. The first and last observations are different source ticks and their offset changed by only about 5 ms over this short sample, which is consistent with a comparatively stable source/local relationship during this one run. It is not enough to calibrate the broker clock or establish a durable offset. The per-call durations measure the local Python/terminal bridge call, not network delivery or market-data latency. Repeated timestamps show that the latest-tick API returned an unchanged tick during some polls; they do not prove a feed stall or reveal all intermediate events.

This diagnostic therefore narrows the earlier ambiguity but does not validate one-way latency, complete event capture, a stable event cadence, or sub-millisecond delivery. Keep latency-based feed-health decisions disabled. The next engineering improvement should report first-seen observations separately from repeated latest-tick samples (so tick age is not conflated with clock-offset variation), then compare a longer bounded run with historical overlap polling. Do not ask the user to resynchronize Windows; the user has confirmed its clock is accurate and synchronized. Data-use/retention rights and independent verification of the full account-specific contract specification remain separate gates.


## Distinct-tick clock statistics — 2026-12-11

Refined `app.data.exness_clock_diagnostic` to classify each sample as either `new_source_timestamp` (first observation of that source millisecond timestamp) or `repeated_latest_tick`. The summary now reports all-sample offset statistics separately from first-seen-tick offset statistics, including the first-to-last offset change across distinct ticks. Legacy `offset_*` summary keys remain as aliases for all-sample statistics for compatibility; new consumers should use the explicitly named `all_sample_offset_*` and `first_seen_tick_offset_*` fields.

This prevents repeated reads of one unchanged latest tick from being mistaken for source-clock drift. All-sample offsets still reflect both clock relationship and tick age. First-seen-tick offsets are a better short-window comparison, but remain uncalibrated and cannot establish one-way latency or a durable clock offset. A latest-tick polling diagnostic can still miss intermediate ticks. Added a deterministic regression test with alternating new/repeated timestamps; no terminal access, persistence, account APIs or trading methods are used by the tests.


## Bounded overlapping-history collection diagnostic

Added `app/data/exness_collection_diagnostic.py`, a bounded stdout-only diagnostic for the authenticated MT5 terminal. It repeatedly reads the latest `XAUUSDm` tick and queries `COPY_TICKS_ALL` history with a configurable overlap (defaults: 20 polls, 1-second interval, 5-second overlap). It reports fetched rows, newly observed rows, overlap-suppressed rows, late arrivals visible inside the overlap, out-of-window boundary rows, distinct source timestamps, largest observed timestamp gap and query durations.

The diagnostic is restricted to the exact broker symbol `XAUUSDm`, verifies terminal connectivity and symbol identity, bounds poll count/interval/overlap and per-query row count, checks chronological order and quote validity, and always shuts down the MT5 Python bridge in a `finally` block. It writes no files, retains no tick history, reads no account identifiers and invokes no account mutation or trading methods.

Run on the Windows machine with the authenticated MT5 terminal open:

```powershell
C:\Python313\python.exe -m app.data.exness_collection_diagnostic --samples 20 --interval-ms 1000 --overlap-seconds 5
```

Interpretation limits: this measures only what the terminal history API returned during this short sample. It cannot prove complete tick capture, event cadence, original receive latency, upstream sequence continuity or rights to retain/use observations. Late arrivals beyond the configured overlap are not detectable. Timestamp/bid/ask multiplicity is used for overlap suppression because the exposed terminal records have no unique event ID. The largest observed gap is diagnostic, not proof of missing events or market inactivity. The diagnostic is for a future user-run terminal validation; no real collection was performed by adding this code.


## Poll interruption and continuity-gap reporting

Each successful incremental poll now records `poll_gap`: the elapsed source-query window between the current poll end and the preceding successful poll end. The paper intelligence bridge exposes this as `poll_gap_seconds` and sets `continuity_break=true` when the elapsed gap exceeds the collector's configured overlap horizon. The first successful poll has no prior gap and reports `continuity_break=false`.

This is an explicit operational warning, not proof that market events were lost. The collector attempts to backfill the interval through MT5 history (including bounded range splitting), but the terminal may not provide complete history. The bridge remains paper-only; downstream consumers must treat a continuity break as a reason to withhold execution and inspect/revalidate the feed. This flag does not itself certify current quote freshness, calibrate source clocks, or guarantee that the engine's rolling state is safe for live execution.


## Decision-window reset after collection interruption

The MT5 polling-to-intelligence bridge treats a poll-end gap larger than the collector overlap horizon as a continuity break. Before processing the recovered history, it replaces the paper decision engine with a fresh instance using the same configuration and clears the bridge's processed-tick cursor. This prevents a pre-interruption trend window from carrying directly into post-reconnection decisions. Recovered observations must warm the engine again; until its normal long-horizon requirements are met, output remains `NO_TRADE`. This is a conservative reset, not proof that the history endpoint returned every event in the gap. The collector's durable checkpoint should be saved only after downstream decision persistence commits. Synthetic regression coverage verifies the reset and warm-up behavior; no live trading or automatic reconnect is enabled.


## Repeated terminal failures and recovery regression

Synthetic bridge coverage now exercises two consecutive MT5 history API failures between successful polling windows. Failed attempts leave the successful collector cursor and decision-engine cursor unchanged, preserve failure counters, and do not produce decisions. When polling resumes beyond the configured overlap horizon, the bridge flags a continuity break and resets the paper decision window before processing recovered observations; the fresh engine returns `NO_TRADE` during warm-up. This validates local failure/recovery mechanics only, not terminal reconnection behavior or complete history recovery.


## Atomic collection-to-intelligence handoff

The MT5 polling bridge now snapshots the collector checkpoint before polling and stages the decision engine in a separate candidate instance. It commits the candidate engine and processed cursor only after every newly observed quote in the batch has been accepted. If downstream processing raises, the collector rolls back to its pre-poll checkpoint and the prior engine/cursor remain active, allowing a retry without silently consuming a partial batch. A synthetic regression test injects a failure on the second quote and verifies that a retry receives the full batch. This is an in-process atomicity guarantee only: it does not provide a distributed transaction with an external database or checkpoint store. Persist the combined bridge checkpoint only after downstream durable outputs have committed.


## Exness quote-data rights and account-entity gate (2026-12-11)
A current Exness B.V. Client Agreement (version 05 January 2026 /023) defines pricing data as information supplied to the client terminal. Part C, section 4.3 permits the client to store, display, analyze, modify, reformat and print information made available through the website or trading platform, but says publication, transmission or reproduction to a third party requires express written consent. Part E also describes terminal quotes as indicative and not necessarily directly/exclusively from one source.

This is not yet a rights determination for XAMI: the user's actual contracting Exness legal entity and applicable agreement have not been verified, and a cloud-hosted XAMI archive/AI model may involve transmission or third-party processing. Before persistent research ingestion, obtain the exact agreement for the user's account and written Exness clarification covering local retention, cloud transmission/processing, model training/derived features, backtesting and any later multi-user/commercial use. Do not infer permission from the ability to read ticks through MT5.

Official agreement reviewed: https://www.exness.global/cdn/media/exnessbv/exness_bv_client_agreement.pdf (Part C, section 4.3; Part E, section 2). The account's contracting entity remains unverified.