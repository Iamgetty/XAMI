from datetime import datetime, timedelta, timezone

import pytest

from app.models import Tick
from app.strategies.baselines import (
    BaselineConfig, LONG_TREND_BASELINE, SHORT_DURATION_BASELINE,
    generate_target_intents,
)


def quotes(prices, spread=0.2, source="feed"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(symbol="XAUUSD", source=source,
             timestamp=start + timedelta(seconds=i),
             bid=price - spread / 2, ask=price + spread / 2)
        for i, price in enumerate(prices)
    ]


def test_short_baseline_follows_supported_up_and_down_movement():
    up = quotes([2000 + i * 0.2 for i in range(30)])
    down = quotes([2006 - i * 0.2 for i in range(30)])
    up_intents = generate_target_intents(up, SHORT_DURATION_BASELINE)
    down_intents = generate_target_intents(down, SHORT_DURATION_BASELINE)
    assert any(value > 0 for value in up_intents.values())
    assert any(value < 0 for value in down_intents.values())


def test_long_baseline_requires_its_longer_warmup():
    data = quotes([2000 + i * 0.2 for i in range(70)])
    intents = generate_target_intents(data, LONG_TREND_BASELINE)
    assert 59 not in intents
    assert intents.get(60) == 1.0


def test_baseline_does_not_use_quotes_after_requested_end():
    prefix = [2000 + i * 0.1 for i in range(25)]
    normal = quotes(prefix + [2000 + i * 0.1 for i in range(25, 40)])
    reversed_future = quotes(prefix + [2100 - i * 0.5 for i in range(15)])
    end = len(prefix)
    a = generate_target_intents(normal, SHORT_DURATION_BASELINE, end_index=end)
    b = generate_target_intents(reversed_future, SHORT_DURATION_BASELINE, end_index=end)
    assert a == b


def test_fold_range_uses_pre_test_history_but_emits_only_test_indexes():
    data = quotes([2000 + i * 0.1 for i in range(80)])
    intents = generate_target_intents(
        data, SHORT_DURATION_BASELINE, start_index=30, end_index=50
    )
    assert all(30 <= index < 50 for index in intents)


def test_wide_spread_forces_baseline_flat():
    data = quotes([2000 + i * 0.2 for i in range(20)])
    data[12] = Tick(symbol="XAUUSD", source="feed", timestamp=data[12].timestamp,
                    bid=1999, ask=2001)
    intents = generate_target_intents(data, SHORT_DURATION_BASELINE)
    assert intents.get(12) == 0.0


def test_baseline_rejects_mixed_provider_and_invalid_ranges():
    data = quotes([2000 + i * 0.2 for i in range(20)])
    mixed = list(data)
    mixed[10] = mixed[10].model_copy(update={"source": "other"})
    with pytest.raises(ValueError, match="one XAUUSD"):
        generate_target_intents(mixed, SHORT_DURATION_BASELINE)
    with pytest.raises(ValueError, match="start_index"):
        generate_target_intents(data, SHORT_DURATION_BASELINE, start_index=20)


def test_baseline_configuration_rejects_invalid_thresholds():
    with pytest.raises(ValueError):
        BaselineConfig("short_momentum", 1, 2.0, 0.6)
