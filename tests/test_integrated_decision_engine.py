from datetime import datetime, timedelta, timezone

import pytest

from app.models import Tick
from app.intelligence.decision_engine import DecisionConfig, IntegratedDecisionEngine


def make_tick(i, price, *, spread=0.1, source="feed-a"):
    return Tick(symbol="XAUUSD", timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc)
                + timedelta(seconds=i), bid=price, ask=price + spread, source=source)


def rising(count=64, step=0.2):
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
        short_lookback=3, long_lookback=12,
        short_min_momentum_bps=0.5, long_min_momentum_bps=1.0,
        short_min_persistence=0.5, long_min_persistence=0.5,
    ))
    prices = [2000 + i for i in range(10)] + [2009 - i * 0.8 for i in range(1, 4)]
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
    other = IntegratedDecisionEngine()
    other.update(make_tick(0, 2000))
    with pytest.raises(ValueError, match="chronological"):
        other.update(make_tick(0, 2001))


def test_unusually_large_same_direction_quote_move_is_vetoed_as_shock():
    config = DecisionConfig(
        short_lookback=3, long_lookback=5,
        short_min_momentum_bps=0.1, long_min_momentum_bps=0.1,
        short_min_persistence=0.5, long_min_persistence=0.5,
        behaviour_window=5, behaviour_min_observations=3,
        breakout_acceptance_ticks=100, breakout_buffer_bps=0.0,
        max_range_expansion=4.0, min_shock_move_bps=3.0,
    )
    engine = IntegratedDecisionEngine(config)
    prices = [2000.0, 2000.2, 2000.4, 2000.6, 2000.8, 2012.0]
    result = None
    for i, price in enumerate(prices):
        result = engine.update(make_tick(i, price))
    assert result.action == "NO_TRADE"
    assert result.regime == "VOLATILITY_SHOCK"
    assert result.range_expansion >= config.max_range_expansion


def test_acceleration_reversal_vetoes_otherwise_aligned_trend():
    config = DecisionConfig(
        short_lookback=4, long_lookback=5,
        short_min_momentum_bps=0.5, long_min_momentum_bps=0.5,
        short_min_persistence=0.5, long_min_persistence=0.5,
        behaviour_min_observations=3,
        max_opposing_acceleration_bps=2.0,
    )
    engine = IntegratedDecisionEngine(config)
    result = None
    for i, price in enumerate([2000.0, 2001.0, 2002.0, 2003.0, 2004.0, 2003.8]):
        result = engine.update(make_tick(i, price))
    assert result.action == "NO_TRADE"
    assert result.regime == "POSSIBLE_REVERSAL"
    assert result.acceleration_bps < -2.0
    assert result.reversal_risk == "ELEVATED"
    assert result.structure == "HIGHER"


def test_breakout_candidate_waits_for_acceptance_before_directional_signal():
    config = DecisionConfig(
        short_lookback=3, long_lookback=8,
        short_min_momentum_bps=0.5, long_min_momentum_bps=1.0,
        short_min_persistence=0.5, long_min_persistence=0.5,
        behaviour_window=5, behaviour_min_observations=3,
        breakout_acceptance_ticks=6, breakout_buffer_bps=0.0,
    )
    engine = IntegratedDecisionEngine(config)
    prices = [2000 + i for i in range(9)]
    results = [engine.update(make_tick(i, price)) for i, price in enumerate(prices)]
    assert results[-1].action == "NO_TRADE"
    assert results[-1].regime == "BREAKOUT_PENDING"
    assert results[-1].breakout == "CANDIDATE_UP"


def test_rejected_breakout_is_exposed_and_blocks_directional_signal():
    config = DecisionConfig(
        short_lookback=4, long_lookback=5,
        short_min_momentum_bps=0.5, long_min_momentum_bps=1.0,
        short_min_persistence=0.5, long_min_persistence=0.5,
        behaviour_window=5, behaviour_min_observations=4,
        breakout_acceptance_ticks=2, breakout_buffer_bps=0.0,
        max_opposing_acceleration_bps=100.0, max_opposing_last_move_bps=100.0,
    )
    engine = IntegratedDecisionEngine(config)
    prices = [2000, 2001, 2002, 2003, 2004, 2003]
    results = [engine.update(make_tick(i, price)) for i, price in enumerate(prices)]
    assert any(result.breakout == "REJECTED_UP" for result in results)
    assert results[-1].action == "NO_TRADE"
    assert results[-1].regime == "FALSE_BREAKOUT"


def test_single_small_pullback_does_not_confirm_a_reversal():
    config = DecisionConfig(
        short_lookback=4, long_lookback=8,
        short_min_momentum_bps=0.1, long_min_momentum_bps=0.1,
        short_min_persistence=0.5, long_min_persistence=0.5,
        behaviour_window=20, behaviour_min_observations=20,
        max_opposing_last_move_bps=1.5,
        reversal_confirmation_ticks=3, min_confirmed_reversal_bps=2.0,
    )
    engine = IntegratedDecisionEngine(config)
    prices = [2000 + i for i in range(9)] + [2007.8, 2008.0]
    results = [engine.update(make_tick(i, price)) for i, price in enumerate(prices)]
    assert results[-2].regime != "CONFIRMED_REVERSAL"
    assert results[-1].regime != "CONFIRMED_REVERSAL"


def test_consecutive_small_counter_moves_confirm_reversal_before_short_trend_fails():
    config = DecisionConfig(
        short_lookback=4, long_lookback=8,
        short_min_momentum_bps=0.1, long_min_momentum_bps=0.1,
        short_min_persistence=0.5, long_min_persistence=0.5,
        behaviour_window=20, behaviour_min_observations=20,
        max_opposing_last_move_bps=1.5,
        reversal_confirmation_ticks=3, min_confirmed_reversal_bps=2.0,
    )
    engine = IntegratedDecisionEngine(config)
    prices = [2000 + i for i in range(9)] + [2007.8, 2007.6, 2007.4]
    results = [engine.update(make_tick(i, price)) for i, price in enumerate(prices)]
    assert results[-1].action == "NO_TRADE"
    assert results[-1].regime == "CONFIRMED_REVERSAL"


def test_config_rejects_invalid_lookbacks():
    with pytest.raises(ValueError):
        DecisionConfig(short_lookback=10, long_lookback=10)


def test_engine_checkpoint_restores_rolling_window_and_causal_cursor():
    original = IntegratedDecisionEngine()
    for tick in rising(40):
        original.update(tick)
    restored = IntegratedDecisionEngine()
    restored.restore_checkpoint(original.checkpoint_state())
    assert restored._source == original._source
    assert restored._last_timestamp == original._last_timestamp
    assert list(restored._ticks) == list(original._ticks)
    next_tick = make_tick(40, 2000 + 40 * 0.2)
    assert restored.update(next_tick) == original.update(next_tick)


def test_engine_checkpoint_rejects_mixed_feed_and_nonchronological_ticks():
    engine = IntegratedDecisionEngine()
    state = engine.checkpoint_state()
    ticks = [tick.model_dump(mode="json") for tick in rising(2)]
    ticks[1]["source"] = "different-feed"
    state.update({"source": "feed-a", "ticks": ticks,
                  "last_timestamp": ticks[-1]["timestamp"]})
    with pytest.raises(ValueError, match="mixes provider feeds"):
        IntegratedDecisionEngine().restore_checkpoint(state)


def test_engine_checkpoint_rejects_configuration_mismatch():
    engine = IntegratedDecisionEngine()
    state = engine.checkpoint_state()
    other = IntegratedDecisionEngine(DecisionConfig(short_lookback=4, long_lookback=12))
    with pytest.raises(ValueError, match="configuration mismatch"):
        other.restore_checkpoint(state)
