# XAMI — Autonomous gold-market intelligence and continuous learning

## Product objective

XAMI's end goal is an autonomous trading system, not a signal-only application. It continuously observes the wider gold-market ecosystem, learns market state and relationships, independently decides BUY, SELL or NO_TRADE for XAUUSD, applies account-aware risk controls, executes through its authorized broker connection, and manages/reconciles open positions.

The initial execution broker is Exness MT5. The exact broker Market Watch symbol supplied by the user is `XAUUSDm`; XAMI's canonical internal execution identity remains `XAUUSD`. Other markets are intelligence inputs and do not change the execution instrument.

## Intelligence universe

- **Gold CFDs:** XAUUSD and broker-specific suffixed symbols across independently identified providers.
- **Spot gold:** provider-specific XAU/USD bid/ask feeds.
- **Gold futures:** COMEX GC/MGC contracts, with contract month, expiry, roll, exchange session and contract multiplier.
- **Gold ETFs:** for example GLD and IAU, with exchange hours, currency and fund metadata.
- **Related drivers:** DXY, US Treasury yields and real yields, silver/other precious metals, and relevant macroeconomic/geopolitical events.

This is not a request to turn XAMI into a multi-asset execution bot. XAUUSD remains the sole initial execution instrument. The broader universe provides context, corroboration, regime information and possible lead/lag features.

## Source isolation and normalization

Every observation must retain source/provider, feed ID, exact instrument, market type, venue/broker, native units, currency, bid/ask or price semantics, source timestamp, receive timestamp, sequence/event ID where available, session/calendar and provenance/rights metadata.

- Never treat broker CFDs as a consolidated global OTC tape.
- Never mix spot, CFD, futures and ETF prices without explicit instrument-aware normalization.
- Normalize currency, units, contract multipliers, tick sizes, quote conventions and session boundaries.
- Model futures expiry/roll and ETF exchange hours explicitly.
- Do not forward-fill closed, stale or unavailable markets as live observations.
- Cross-market features must use only information available at the decision time; prevent look-ahead leakage and account for delayed/revised macro releases.
- Preserve raw source events separately from normalized features and derived snapshots.

## Live and continuous learning

XAMI should update causal features and live market-state estimates as new approved observations arrive, including short/long horizon momentum, persistence, acceleration, volatility, structure, breakout/reversal state, cross-market divergence and source uncertainty.

Learning must continue across sessions and restarts using provenance-linked observations, predictions and outcomes. The system should support continuously refreshed candidate models and governed online adaptation, but it must not blindly rewrite the active model on every tick.

Required controls:
1. Strict source-rights and data-quality gate before learning.
2. Separate active model from candidate/shadow models.
3. Versioned datasets, feature definitions, configurations and model artifacts.
4. Chronological walk-forward evaluation and an untouched holdout.
5. Shadow/canary comparison, drift and calibration monitoring, tail-risk and execution-cost checks.
6. Explicit promotion criteria, audit trail and immediate rollback.
7. No learning from future labels before their outcome time, synthetic fixtures as if they were real outcomes, or feeds whose licence excludes retention/model development.

Live feature/state adaptation is distinct from model-weight updates. Both are required capabilities in the long-term design, with model updates governed by the controls above.

## Autonomous trading lifecycle

1. Observe and validate multi-source market data.
2. Build time-aligned, instrument-aware gold-market context.
3. Independently decide BUY, SELL or NO_TRADE for XAUUSD.
4. Calculate position size from verified account equity, exposure, contract specification, stop distance, volatility and transaction costs.
5. Apply hard risk limits and vetoes before order construction.
6. Execute through the authorized Exness MT5 connection.
7. Manage protective stops, targets, trailing/exit logic and position limits.
8. Reconcile local state against broker orders, deals and positions.
9. Record actual outcomes and costs for subsequent evaluation and learning.
10. Stop safely on stale data, feed disagreement, broker/API failure, reconciliation mismatch, breached risk limits or emergency kill-switch activation.

Autonomy is the intended operating mode; live trading remains disabled until execution, risk, reconciliation, recovery, security and sustained paper/shadow validation are complete and the user explicitly authorizes activation.

## Current repository status (2026-12-11)

Implemented foundations include a causal rule-based XAUUSD paper decision engine, Exness MT5 read-only adapter/diagnostics, provider/feed-isolated quote collection and replay components, persistent local checkpoints, and rights-gated cost-aware walk-forward/untouched-holdout evaluation.

Not yet implemented or evidenced:
- Approved secondary CFD/spot/futures/ETF/macro data adapters and real cross-market synchronization.
- A persistent multi-market live learner and governed online candidate-model update/promotion service.
- Approved real research datasets and empirical strategy validation.
- Account-aware risk sizing and the complete MT5 order/position lifecycle.
- Sustained autonomous paper operation, failure/recovery drills and independent safety review.
- Authorized live order routing, live deployment or production launch.

## Data licensing rule

Technical API access is not permission to retain data, train models, create derived features, backtest, combine feeds, operate a hosted multi-user service or commercialize outputs. Obtain written, use-specific rights for each provider and upstream source before ingestion into persistent research/training paths. AllTick and standard IBKR API terms are not currently approved for XAMI's intended model-development use; TickFeed is a candidate requiring written clarification and technical verification. Exness terminal access is not itself proof of historical retention or model-training rights.

## Delivery order

1. Finish and verify the existing Exness read-only collection path and data-quality semantics without asking the user to repeat already-completed diagnostics.
2. Obtain written rights and qualify at least one independent secondary gold source.
3. Implement normalized multi-market ingestion and time alignment.
4. Implement persistent live state learning and cross-market features.
5. Implement governed continuous candidate learning, drift checks, shadow evaluation, promotion and rollback.
6. Validate on approved real data with cost-aware walk-forward and untouched holdout.
7. Complete risk sizing, MT5 execution, position management, reconciliation, kill switch and operational monitoring.
8. Run sustained paper/shadow validation and independent safety review; enable live autonomy only after explicit user authorization.

No unimplemented capability is represented as complete, and no performance or profitability claim is made.