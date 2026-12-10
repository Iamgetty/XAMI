# XAMI — Canonical Project Reference

> **This is the durable source of truth for XAMI.** Read this document before planning, coding, researching, reviewing, or continuing work. Update it whenever an agreed project decision, milestone, architecture, research result, test result, or limitation changes.

**Repository:** https://github.com/Iamgetty/XAMI  
**Project name:** XAMI  
**Instrument scope:** XAUUSD (gold priced in US dollars) only  
**Document status:** Living project charter and continuity record  
**Last updated:** 2026-12-10

## 1. Original vision

Build XAMI as an advanced market-intelligence system for understanding and responding to movements in the XAUUSD market. It should study price movement, distinguish continuation from false moves and reversals, and decide when evidence is too weak to participate.

The preferred core behaviour is to trade with the movement: participate in supported upward or downward continuation, detect deceptive/exhausted moves and reversal risk, support both short-duration opportunities and longer-duration trend following, and abstain when evidence is weak.

Exceptional reliability is an aspiration, not a zero-loss guarantee. No real-market system can guarantee zero losses. Design for risk control, uncertainty detection, abstention, stop conditions and rigorous out-of-sample evidence.

## 2. Non-negotiable scope

1. XAUUSD only unless the user explicitly changes scope.
2. Movement-following first; continuation and trend following are central.
3. Research short and long horizons separately.
4. Historical research, deterministic replay, backtesting and paper trading before execution.
5. No broker connection, credentials, live orders or production execution without explicit approval and safety review.
6. Never fabricate data, results, profitability, fills or tests.
7. No martingale, grid recovery, uncontrolled averaging down or automatic risk escalation.
8. Preserve provider/source identity; one broker feed is not the global OTC gold market and tick count is not global traded volume.
9. Record implementation, research, failures and limitations in GitHub.
10. No silent changes to scope, risk policy or execution permissions.

## 3. Market intelligence research

Study regimes, direction, persistence, momentum, acceleration, trend structure, breakouts, acceptance/rejection, false breakouts, reversal risk, multi-horizon context, feed quality, execution reality and uncertainty. Claims such as liquidity sweeps or institutional manipulation require suitable order-flow/venue evidence; ordinary quote ticks alone do not prove them.

## 4. Data and research integrity

Use timestamped bid/ask quotes with provider metadata; isolate provider streams; enforce chronology; flag duplicates, gaps, jumps, crossed quotes and abnormal spreads without silently rewriting source data. Use licensed data with documented provenance and coverage. Use chronological partitions, walk-forward evaluation and an untouched holdout. Prevent look-ahead leakage. Keep offline future labels separate from causal live features. Distinguish spot XAUUSD from gold futures.

## 5. Evaluation standard

Evaluate net expectancy after costs, drawdown and duration, adverse/favourable excursion, loss tails and streaks, profit factor, turnover, exposure, trade frequency, spread/slippage sensitivity, latency, stale/rejected/partial fills, regime/session splits, sample sizes and uncertainty, baselines, ablations, walk-forward and untouched holdout. Win rate alone is insufficient.

## 6. Safety architecture

Risk veto can block any action. Missing, stale, invalid or conflicting data fails closed. Define exposure, sizing, daily-loss, drawdown and kill-switch limits before execution-capable work. Separate signal, risk, order construction, execution and reconciliation. Keep secrets out of source control/logs. No live execution without explicit approval and independent review.

## 7. Architecture

- `app/`: API, market contracts, state baseline, risk veto and paper decision log.
- `app/data/`: provider-aware ingestion, quality diagnostics, SQLite, replay and causal tick features.
- `app/behavior/`: causal descriptors, breakout state machine and offline labels.
- `app/evaluation/`: cost-aware event-driven evaluation and chronological validation partitions.
- `docs/research/`, `docs/experiments/`, `tests/`, `.github/workflows/`.

Keep raw data, causal features, offline labels, descriptions, decisions, risk approval and paper simulation separated.

## 8. Milestone ledger

### M1 — Foundation
Branch `xami/foundation-m1`; PR https://github.com/Iamgetty/XAMI/pull/1. FastAPI foundation, XAUUSD bid/ask contract, market-state baseline, risk veto, paper-only decision recorder, initial research docs and CI. Initial reported local tests: 7 passed. No live trading or profitability claim.

### M2 — Data intelligence
Branch `xami/data-intelligence-m2`; PR https://github.com/Iamgetty/XAMI/pull/2. Provider-labelled CSV ingestion, XAUUSD validation, SQLite idempotency, chronological/source-scoped replay, data-quality diagnostics and causal tick-count features. Licensed historical data remains outstanding. Tick-count horizons are not wall-clock durations.

### M3 — Market behaviour intelligence
Branch `xami/market-behaviour-m3`; PR https://github.com/Iamgetty/XAMI/pull/3. Causal momentum, acceleration, persistence, volatility, range expansion, structure descriptors, breakout candidate/acceptance/rejection and offline future labels. Latest implementation head recorded: `836f7ec9305ad2ababd95465b514e96ce31847c7`. GitHub Actions push runs for this exact SHA: two completed successfully. Empirical validation is not complete.

### M4 — Cost-aware evaluation
Branch `xami/cost-aware-evaluation-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/5 against M3. Bid/ask-aware event-driven evaluator, quote latency, spread rejection, slippage, commission, financing assumptions, partial fills, end-of-data liquidation attempts, residual open exposure and performance metrics. Latest M4 engine commit `024dc963a81c4304a54ba32e52f20132ac212120`; GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48508343253 completed successfully for that exact SHA. Synthetic fixtures validate mechanics only.

### M4 follow-up — Walk-forward partitions and holdout governance
Branch `xami/walk-forward-m4`; draft PR https://github.com/Iamgetty/XAMI/pull/6 against M4. Adds expanding chronological training windows, disjoint test windows, optional embargo gaps, a trailing holdout excluded from fold tests, and separate fold/holdout evaluation using the cost-aware engine. Observation-count based only; caller must ensure causal intent generation. Implementation commit `ab29ee822c7e0ab5a2d6c10daf189e88d3476a5b` passed GitHub Actions run https://github.com/Iamgetty/XAMI/actions/runs/48554498339. The PR description records CI evidence for the final head after the documentation update. No licensed historical XAUUSD data or strategy-performance evidence exists.

### M5 — Monitored live paper trading
Only after M4 evidence: feed adapter/health, stale/outlier/disconnection handling, paper order lifecycle, monitoring, audit logs, alerts and kill switches. No real capital/live orders.

### M6 — Broker integration research
Only after paper evidence and explicit approval: broker contract specifications, execution/cost/margin/liquidation rules, security and independent safety review. Live trading remains disabled unless explicitly authorized.

## 9. Open dependencies

Acquire licensed historical XAUUSD bid/ask tick data with source/coverage metadata. Define actual elapsed-time horizons and session/time-zone conventions. Establish realistic cost assumptions. Validate behaviour definitions on real data. Define risk limits and abstention policy. Implement wall-clock folds, purge/embargo based on label horizon, baselines and uncertainty analysis. Keep CI evidence tied to exact head SHA.

## 10. Mandatory PR and continuity protocol

Every PR links this reference; states milestone, purpose, scope and acceptance criteria; lists files and design decisions; records hypotheses, data provenance and limitations; records tests and actual CI for exact head SHA; separates completed/partial/blocked/planned work; records bugs/risks/next steps; updates this ledger; remains draft until evidence/review requirements are met. Never merge to main, deploy, connect a broker or enable live execution without explicit user approval. At every continuation, read this document and inspect current branches, PRs and CI. “Continue” means continue the roadmap, not approve scope changes, merges, deployment or live trading.

## 11. Current project truth

XAMI is an XAUUSD-only movement-following market-intelligence research system. Both short and long horizons matter. Zero losses cannot be guaranteed. All work belongs in the GitHub repository. PRs and this file are the durable continuity record. No live broker execution is authorized.
