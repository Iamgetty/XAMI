# XAMI — Canonical Project Reference

> **This is the durable source of truth for XAMI.** Read this document before planning, coding, researching, reviewing, or continuing work. Update it whenever an agreed project decision, milestone, architecture, research result, test result, or limitation changes.

**Repository:** https://github.com/Iamgetty/XAMI  
**Project name:** XAMI  
**Instrument scope:** XAUUSD (gold priced in US dollars) only  
**Document status:** Living project charter and continuity record  
**Last updated:** 2026-12-10

---

## 1. Original vision

Build XAMI as an advanced market-intelligence system for understanding and responding to movements in the XAUUSD market. It should study price movement, distinguish continuation from false moves and reversals, and decide when evidence is too weak to participate.

The user's preferred core behaviour is to **trade with the movement**:
- Participate in upward movement when evidence supports upward continuation.
- Participate in downward movement when evidence supports downward continuation.
- Detect when an apparent move may be deceptive, exhausted, or reversing.
- Support both short-duration movement opportunities and longer-duration trend-following behaviour.
- Avoid forcing trades when market conditions are unclear.

The aspiration is exceptional intelligence and reliability. The engineering standard must remain evidence-based: no system can guarantee zero losses in real markets. “Zero loss” is an aspiration, not a mathematically or empirically defensible guarantee. XAMI must therefore be designed to control risk, identify uncertainty, abstain, stop under unsafe conditions, and prove performance through rigorous out-of-sample testing. Never market or describe it as loss-proof.

## 2. Non-negotiable project scope

1. **XAUUSD only.** Do not add forex pairs, indices, crypto, equities, commodities other than gold, or other instruments unless the user explicitly changes scope.
2. **Movement-following first.** Continuation and trend-following are central; reversal and false-breakout intelligence protect against deceptive movement.
3. **Both horizons.** Research short-duration movement and longer-duration trends as distinct horizons. Do not assume one parameter set or one model works for both.
4. **Research before execution.** Start with historical analysis, deterministic replay, backtesting and paper trading.
5. **No live orders by default.** No broker connection, credentials, live order routing, or production execution without explicit later approval and a safety review.
6. **No fabricated performance.** Never invent market data, trade results, win rates, profitability, paper fills or test outcomes.
7. **No loss-recovery schemes.** Do not introduce martingale, grid recovery, uncontrolled averaging down, or automatic risk escalation.
8. **Provider-aware data.** Keep each broker/vendor feed identified and isolated. One broker's XAUUSD quote stream is not the entire global OTC gold market. Do not misrepresent tick count as global traded volume.
9. **Traceability.** Every meaningful implementation and research milestone must be documented in GitHub, including failed experiments and outstanding limitations.
10. **No silent scope changes.** Ask before changing the agreed direction, instrument scope, risk policy, or execution permissions.

## 3. How XAMI should reason about markets

The intelligence programme should progressively study:

- Market regime: directional, range-bound, volatile, quiet, transitioning.
- Direction and persistence: whether movement is sustained or inconsistent.
- Momentum and acceleration: whether movement is strengthening or weakening.
- Trend structure: swings, higher/lower structures and confirmation timing.
- Breakouts: candidate levels, acceptance beyond a level, and rejection/reclaim.
- False breakouts: apparent break followed by return inside the prior range.
- Reversal risk: exhaustion, opposing movement, failed continuation and changing volatility.
- Multi-horizon context: short-term signals must be interpreted in the context of broader movement.
- Data quality and feed divergence: stale, malformed, out-of-order, anomalous or inconsistent observations.
- Execution reality: spread, slippage, commissions, financing/swap, latency, rejected orders and partial fills.
- Uncertainty: when evidence is insufficient, contradictory or outside validated conditions, XAMI should abstain.

Terms such as “liquidity sweep”, “stop hunt” or “institutional manipulation” must not be asserted as facts from ordinary quote ticks alone. Treat them as hypotheses unless suitable order-flow or venue-level evidence supports them.

## 4. Data and research integrity

- Use timestamped bid/ask observations and retain provider/source metadata.
- Keep provider streams separate for storage, replay, features and evaluation.
- Enforce chronological observations; reject or explicitly quarantine out-of-order data.
- Detect duplicates, gaps, anomalous jumps, crossed/invalid quotes and abnormal spreads. Do not silently rewrite source data.
- Require timezone-aware timestamps and explicit instrument identity.
- Use only appropriately licensed datasets and record provenance, coverage, time zone, sampling, gaps and limitations.
- Use chronological train/validation/test partitions, walk-forward evaluation and a final untouched holdout.
- Never randomly shuffle time-series rows for a time-dependent evaluation.
- Prevent look-ahead leakage: a live feature at time t can use only information available at or before t.
- Historical labels may use future windows only in a clearly separated offline evaluation/training workflow. They must never leak into live decision features.
- If a swing/pivot requires later confirmation, timestamp its availability at confirmation time, not retrospectively at its origin.
- Distinguish spot XAUUSD feeds from gold futures data. Do not silently combine their prices or volume.
- Record research questions, hypotheses, operational definitions, parameters, datasets, code versions, metrics, failures and conclusions.

## 5. Evaluation standard

A strategy must not be judged by win rate alone. Evaluation should include:
- Net expectancy after all modeled costs.
- Maximum drawdown and duration of drawdown.
- Average and tail adverse/favourable excursion.
- Loss distribution, worst-case scenarios and consecutive-loss behaviour.
- Profit factor, turnover, exposure and trade frequency.
- Spread sensitivity and slippage sensitivity.
- Latency, stale-data and rejected/partial-fill scenarios.
- Results by session, volatility regime and market condition where data supports it.
- Confidence intervals, sample sizes and uncertainty.
- Comparison against simple momentum, trend and no-trade baselines.
- Ablation studies to identify which features add measurable value.
- Walk-forward and untouched holdout performance.
- Stress tests and failure-mode analysis.

No model advances to a more permissive stage merely because it performs well on one backtest. Require repeatable evidence and independent review.

## 6. Safety architecture principles

- A risk veto must be able to block any proposed action.
- Missing, stale, invalid or conflicting data should fail closed.
- Define maximum exposure, position sizing constraints, maximum daily loss, drawdown limits and kill-switch conditions before any live execution research.
- Avoid leverage assumptions until broker-specific margin and liquidation mechanics are understood.
- Separate signal generation, risk approval, order construction, execution, and post-trade reconciliation.
- Log the inputs, model version, decision, veto reason and timestamp for every paper decision.
- Keep secrets and broker credentials out of source control and logs.
- No live-trading enablement without explicit user approval and independent safety review.

## 7. Architecture and repository map

Current intended structure:
- `app/`: API, validated market contracts, market-state baseline, risk veto and paper decision log.
- `app/data/`: provider-aware CSV ingestion, quality diagnostics, SQLite storage, chronological replay and causal tick features.
- `app/behavior/`: causal market-behaviour descriptors, breakout state machine and offline-only outcome labels.
- `docs/research/`: project research, hypotheses, data contracts, integrity and validation protocols.
- `docs/experiments/`: versioned experiment records, configurations and findings.
- `tests/`: deterministic automated tests.
- `.github/workflows/`: CI.

Preserve clear boundaries between:
1. Raw source data and normalized observations.
2. Causal online features and offline future labels.
3. Market-state/behaviour descriptions and trading decisions.
4. Signal proposals and risk approval.
5. Paper simulation and any future broker execution adapter.

## 8. Milestone ledger

### M1 — Foundation
**Implemented on branch:** `xami/foundation-m1`  
**PR:** https://github.com/Iamgetty/XAMI/pull/1

Foundation work includes:
- FastAPI application foundation.
- XAUUSD bid/ask tick contract and market-state baseline.
- Conservative risk rejection/veto layer.
- Paper-only decision recording.
- Initial research plan and experiment documentation.
- GitHub Actions CI.
- Initial reported local tests: 7 passed.

Do not infer live trading or profitability from this milestone.

### M2 — Data intelligence foundation
**Implemented on branch:** `xami/data-intelligence-m2`  
**PR:** https://github.com/Iamgetty/XAMI/pull/2

Includes:
- Provider-labelled `Tick.source` field.
- Streaming CSV ingestion with timestamp, bid, ask, optional symbol/source and XAUUSD-only validation.
- SQLite storage, idempotent inserts and chronological queries.
- Provider-scoped replay; rejects mixed streams and non-chronological data.
- Data-quality checks for duplicates, ordering, gaps, jumps and wide spreads.
- Causal multi-horizon tick features: 1/5/20/60 tick returns, spread basis points and rolling return volatility.
- Tests for ingestion, malformed data, idempotency, provider isolation, replay, features and quality checks.
- Data pipeline contract and experiment documentation.
- Historical licensed real-market dataset acquisition remains outstanding.

The horizons above are tick-count horizons, not fixed wall-clock periods.

### M3 — Market behaviour intelligence
**Implementation branch:** `xami/market-behaviour-m3`  
**PR:** https://github.com/Iamgetty/XAMI/pull/3  
**Current implementation head at this record:** `836f7ec9305ad2ababd95465b514e96ce31847c7`

Includes:
- Causal movement descriptors: momentum, acceleration, persistence, return volatility and range expansion.
- Basic direction/structure descriptions.
- A rolling prior-range breakout candidate/acceptance/rejection state machine.
- Offline future-horizon outcome labels separated from the causal engine.
- Tests for warm-up, direction, breakout reclaim/rejection, acceptance, future-data invariance, provider isolation, timestamp order and offline horizon.
- Market-behaviour hypothesis and experiment documents.

A breakout candidate tick must not count as one of its own subsequent acceptance confirmations. Acceptance requires later observations. The state machine is a research baseline, not proof of a profitable signal.

**Status:** implementation submitted as a draft PR. Confirm CI on the latest head before describing tests as passing. Empirical validation is not complete; licensed historical data is still required.

### M4 — Cost-aware evaluation (next)
Planned:
- Event-driven historical replay/backtesting.
- Bid/ask-aware entry and exit assumptions.
- Explicit spread, commission, slippage, financing and latency models.
- Stop/target and risk policy experiments without assuming perfect fills.
- Separate short-duration and trend-following evaluation tracks.
- Walk-forward and untouched holdout evaluation.
- Baseline comparisons, stress tests and full metrics.
- Reproducible experiment reports and limitations.

No performance conclusion until validated datasets and cost assumptions are documented.

### M5 — Monitored live paper trading
Planned only after M4 evidence:
- Feed adapter and feed health monitoring.
- Stale/outlier/disconnection handling.
- Paper order lifecycle and realistic execution simulation.
- Monitoring, audit logs, alerts and operational kill switches.
- No real capital or live orders.

### M6 — Broker integration research
Research only after paper evidence and explicit approval:
- Broker-specific XAUUSD contract specifications.
- Execution, spread, commissions, swaps, margin and liquidation rules.
- Security review, operational controls and independent safety review.
- Live trading remains disabled unless explicitly authorized later.

## 9. Known open questions and dependencies

- Acquire appropriately licensed historical XAUUSD bid/ask tick data with source/provider and coverage metadata.
- Define representative short-duration and longer-term horizons using actual elapsed time as well as tick counts.
- Establish reliable session/time-zone conventions and daylight-saving handling.
- Define realistic spread/slippage/commission/financing models for candidate data providers and future brokers.
- Validate breakout state definitions against real data; tune only on training/validation data.
- Determine whether multi-feed comparisons add robust information without incorrectly treating feeds as independent global volume.
- Define explicit risk limits and abstention policy before any execution-capable system is considered.
- Confirm CI on the latest PR head and keep the test record current.

## 10. PR and continuity protocol — mandatory

For every future XAMI development or research PR:

1. Link this canonical project reference in the PR description.
2. State the milestone, purpose, scope and acceptance criteria.
3. List every file/module changed and explain its role.
4. Record architecture and design decisions, including rejected alternatives where material.
5. Document research hypotheses, definitions, dataset provenance and limitations.
6. Include tests added/changed and actual test/CI results for the exact PR head SHA.
7. Separate completed work, partially completed work, blocked work and planned work.
8. Record known bugs, risks, assumptions and follow-up tasks.
9. Update the milestone ledger and relevant research/experiment documents when facts change.
10. Keep PRs draft until the milestone's evidence and review requirements are met.
11. Do not merge to `main`, deploy, connect a broker or enable live execution without explicit user approval.
12. At the start of every continuation session, read this document, inspect current repository branches/PRs/CI, and report the actual current state before proceeding.

A chat message saying “continue” means continue the current agreed XAMI roadmap. It does not authorize changing scope, merging PRs, deploying, or enabling live trading.

## 11. Current project truth

- XAMI is a market-intelligence research system for XAUUSD only.
- The central approach is to follow price movement while recognizing continuation failure, false breakouts, reversals and uncertainty.
- Both short-duration movement and longer-term trend-following research are required.
- The user wants unusually high reliability and as few losses as possible; zero losses cannot be guaranteed and must never be promised.
- The work belongs in https://github.com/Iamgetty/XAMI, not only in chat.
- GitHub PRs and this reference are the durable continuity record.
- No live broker execution is currently authorized.
