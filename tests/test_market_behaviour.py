from datetime import datetime, timedelta, timezone
import pytest
from app.behavior.causal import CausalBehaviourEngine
from app.behavior.labels import label_future_outcome
from app.models import Tick


def ticks(prices, source="feed-a"):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [Tick(symbol="XAUUSD", source=source, timestamp=base + timedelta(seconds=i),
                 bid=p - .05, ask=p + .05) for i, p in enumerate(prices)]


def test_warmup_and_direction_follow_movement():
    engine = CausalBehaviourEngine(window=5, min_observations=3)
    result = [engine.update(t) for t in ticks([2000, 2001, 2002, 2003])]
    assert result[0].ready is False
    assert result[-1].direction == "UP"


def test_false_breakout_is_rejected_after_reclaim():
    engine = CausalBehaviourEngine(window=5, min_observations=3, acceptance_ticks=2,
                                   breakout_buffer_bps=0)
    results = [engine.update(t) for t in ticks([2000, 2001, 2002, 2001, 2003, 2002])]
    assert results[-2].breakout == "CANDIDATE_UP"
    assert results[-1].breakout == "REJECTED_UP"
    # Rejection is a one-observation event, not a permanent strategy lockout.
    next_result = engine.update(ticks([2000, 2001, 2002, 2001, 2003, 2002, 2002.5])[-1])
    assert next_result.breakout == "NONE"


def test_breakout_acceptance_requires_subsequent_ticks():
    engine = CausalBehaviourEngine(window=5, min_observations=3, acceptance_ticks=2,
                                   breakout_buffer_bps=0)
    results = [engine.update(t) for t in ticks([2000, 2001, 2002, 2003, 2004, 2005])]
    assert results[-1].breakout == "ACCEPTED_UP"


def test_future_ticks_do_not_change_prior_causal_snapshots():
    prices = [2000, 2001, 2002, 2003, 2004, 1900, 1800]
    first = CausalBehaviourEngine(window=5, min_observations=3)
    a = [first.update(t) for t in ticks(prices[:5])]
    second = CausalBehaviourEngine(window=5, min_observations=3)
    b = [second.update(t) for t in ticks(prices)]
    assert a == b[:5]


def test_engine_rejects_mixed_sources_and_out_of_order():
    engine = CausalBehaviourEngine(min_observations=3)
    engine.update(ticks([2000])[0])
    with pytest.raises(ValueError, match="one provider"):
        engine.update(ticks([2000, 2001], source="feed-b")[1])
    engine2 = CausalBehaviourEngine(min_observations=3)
    engine2.update(ticks([2000, 2001])[1])
    with pytest.raises(ValueError, match="increasing"):
        engine2.update(ticks([2000])[0])


def test_offline_labels_use_future_horizon_and_are_provider_scoped():
    data = ticks([2000, 2001, 2002, 2004])
    label = label_future_outcome(data, 0, 3, threshold_bps=5)
    assert label.outcome == "UP"
    with pytest.raises(ValueError, match="future horizon"):
        label_future_outcome(data, 2, 3)


def test_breakout_checkpoint_preserves_pending_confirmation():
    original = CausalBehaviourEngine(window=5, min_observations=3, acceptance_ticks=3, breakout_buffer_bps=0)
    for tick in ticks([2000, 2001, 2002, 2003]):
        original.update(tick)
    restored = CausalBehaviourEngine(window=5, min_observations=3, acceptance_ticks=3, breakout_buffer_bps=0)
    restored.restore_checkpoint(original.checkpoint_state())
    assert restored.checkpoint_state() == original.checkpoint_state()
    next_tick = ticks([2000, 2001, 2002, 2003, 2004])[-1]
    assert restored.update(next_tick) == original.update(next_tick)


def test_behaviour_checkpoint_rejects_invalid_pending_breakout():
    engine = CausalBehaviourEngine(window=5, min_observations=3, acceptance_ticks=2)
    state = engine.checkpoint_state()
    state["pending"] = {"side": "UP", "level": float("nan"), "count": 0}
    state["last_breakout"] = "CANDIDATE_UP"
    with pytest.raises(ValueError, match="pending breakout"):
        CausalBehaviourEngine(window=5, min_observations=3, acceptance_ticks=2).restore_checkpoint(state)
