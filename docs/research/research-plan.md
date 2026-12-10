# XAMI Research Plan

## Research objective
Investigate whether a cost-aware, uncertainty-aware system can identify and follow tradable XAUUSD movements across short-duration and longer-duration regimes while controlling downside risk. Zero loss is not scientifically or operationally guaranteeable; capital preservation is a design priority, not a promised result.

## Research questions
1. Which observable features distinguish persistent directional movement from short-lived price noise?
2. Can false breakouts be identified using only information available at decision time?
3. Which combinations of price path, volatility, spread and tick activity improve reversal detection?
4. When should the system choose short-horizon movement capture, trend-following, or no-trade?
5. Does any model retain positive net expectancy after realistic transaction costs and across unseen market regimes?
6. How should prediction uncertainty and data-quality uncertainty change position eligibility?

## Hypotheses to test (not assumptions)
- H1: Multi-horizon movement features may improve regime classification over a single lookback.
- H2: A no-trade classifier may reduce tail losses enough to improve net risk-adjusted performance.
- H3: Breakout acceptance/rejection features may help distinguish continuation from failed breaks.
- H4: Strategy selection by market regime may outperform a single fixed-horizon baseline after costs.

Each hypothesis requires a written protocol, baseline, feature availability timestamp, chronological split, cost model, metrics and falsification criteria before results are examined.

## Data requirements
- Timestamped XAUUSD bid and ask quotes (not midpoint-only if execution is evaluated).
- Source/provider, symbol definition, timezone, precision and collection method.
- Duplicate, out-of-order, missing, crossed and stale quote detection.
- Session and market-closure metadata where available.
- Documented licensing and permitted research use.
- For trade simulation: broker-specific contract size, tick value, spread, commission, financing, latency, slippage and fill/rejection rules.

Do not treat one broker's tick volume as centralized global XAUUSD volume. Spot gold/OTC feed coverage is fragmented; provider-specific observations must be labelled as such.

## Validation protocol
1. Freeze a simple baseline before adding complex models.
2. Split data chronologically into train, validation and untouched test periods.
3. Use walk-forward evaluation; never shuffle time-series rows randomly.
4. Purge/embargo overlapping labels where target horizons can leak across splits.
5. Include realistic bid/ask execution, spread, commissions, slippage, financing and latency.
6. Report net expectancy, profit factor, max drawdown, tail loss, exposure, turnover, trade count, calibration and confidence intervals.
7. Test quiet, active, high-volatility, news and abnormal-liquidity periods where data permits.
8. Compare against no-trade, simple momentum and simple trend baselines.
9. Preserve negative results and conduct ablations.
10. Require independent review before any live-execution proposal.

## Safety boundaries
- Paper-only by default; no broker credentials or live order routes in M1.
- No martingale, grid recovery, doubling down or loss-chasing.
- Future execution proposals require hard exposure limits, max daily loss, max drawdown, stale-feed checks, duplicate-order protection and a kill switch.
- A stop loss is not a guaranteed fill price during gaps or illiquid conditions.
- A backtest cannot establish a guarantee of future profit or zero loss.
