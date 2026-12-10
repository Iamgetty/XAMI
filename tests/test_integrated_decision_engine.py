from datetime import datetime, timedelta, timezone

import pytest

from app.models import Tick
from app.intelligence.decision_engine import DecisionConfig, IntegratedDecisionEngine


def make_tick(i, price, *, spread=0.1, source="feed-a"):
    return Tick(symbol="XAUUSD", timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc)
                + timedelta(seconds=i), bid=price, ask=price + spread, source=source)


def rising(count=62, step=0.2):
    return [make_tick(i, 2000 + i * step) for i in range(count)]


def test_warms_up_then_confirms_aligned_short_and_long_trend():
    engine = IntegratedDecisionEngine()
    decisions = [engine.update(t) for t in rising()]
    assert decisions[0].action == "NO_TRADE"
    assert decisions[-1].action == "BUY"
    assert decisions[-1].regime == "TRENDING_UP"
    assert decisions[-1].paper_only is True


def test_opposite_short_and_long_directions_abstain():
    engine = IntegratedDecisionEngine(DecisionConfig(
        short_lookback=4, long_lookback=8,
        short_min_momentum_bps=0.5, long_min_momentum_bps=1.0,
        short_min_persistence=0.5, long_min_persistence=0.5,
    ))
    prices = [2000 + i for i in range(9)] + [2008 - i * 0.8 for i in range(9)]
    result = None
    for i, price in enumerate(prices):
        result = engine.update(make_tick(i, price))
    assert result.action == "NO_TRADE"


def test_wide_spread_vetoes_candidate():
    engine = IntegratedDecisionEngine(DecisionConfig(max_spread_bps=1.0))
    result = None
    for i, tick in enumerate(rising()):
        result = engine.update(make_tick(i, tick.bid, spread=1.0))
    assert result.action == "NO_TRADE"
    assert result.regime == "COSTLY"


def test_feed_isolation_and_timestamp_order_are_enforced():
    engine = IntegratedDecisionEngine()
    engine.update(make_tick(0, 2000))
    with pytest.raises(ValueError, match="one provider"):
        engine.update(make_tick(1, 2001, source="feed-b"))
    with pytest.raises(ValueError, match="chronologically"):
        IntegratedDecisionEngine().update(make_tick(0, 2000))
        # same timestamp is rejected on the second observation
    other = IntegratedDecisionEngine()
    other.update(make_tick(0, 2000))
    with pytest.raises(ValueError, match="chronologically"):
        other.update(make_tick(0, 2001))


def test_config_rejects_invalid_lookbacks():
    with pytest.raises(ValueError):
        DecisionConfig(short_lookback=10, long_lookback=10)
