from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.engine import EvaluationConfig
from app.evaluation.sensitivity import run_cost_sensitivity
from app.models import Tick


def quotes(prices, spread=0.2, source="feed-a"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(
            symbol="XAUUSD", source=source,
            timestamp=start + timedelta(hours=i),
            bid=price - spread / 2, ask=price + spread / 2,
        )
        for i, price in enumerate(prices)
    ]


def test_sensitivity_replays_identical_intents_across_cost_grid():
    data = quotes([2000, 2002, 2004, 2005])
    results = run_cost_sensitivity(
        data, {0: 1, 2: 0},
        EvaluationConfig(initial_cash=10_000),
        slippage_bps=[0, 2],
        commission_per_unit=[0, 0.5],
    )
    assert len(results) == 4
    assert results[0].net_pnl > results[1].net_pnl
    assert results[0].net_pnl > results[2].net_pnl
    assert results[0].trade_count == 1
    assert results[0].fill_count == 2
    assert results[0].commission_paid == 0


def test_financing_sensitivity_increases_with_holding_cost():
    data = quotes([2000, 2002, 2004, 2005])
    results = run_cost_sensitivity(
        data, {0: 1, 2: 0},
        EvaluationConfig(initial_cash=10_000),
        financing_per_unit_per_day=[0, 24],
    )
    assert results[0].net_pnl > results[1].net_pnl
    assert results[1].financing_paid > 0


def test_spread_threshold_sensitivity_reports_rejected_intents():
    data = quotes([2000, 2001, 2002], spread=0.8)
    results = run_cost_sensitivity(
        data, {0: 1},
        EvaluationConfig(initial_cash=10_000),
        max_spread=[0.5, 1.0],
    )
    assert results[0].rejected_intents == 1
    assert results[0].fill_count == 0
    assert results[1].fill_count > 0


@pytest.mark.parametrize("kwargs", [
    {"slippage_bps": []},
    {"commission_per_unit": [-0.1]},
    {"financing_per_unit_per_day": [float("nan")]},
    {"max_spread": [0]},
    {"max_scenarios": 0},
])
def test_rejects_invalid_sensitivity_inputs(kwargs):
    data = quotes([2000, 2001, 2002])
    with pytest.raises(ValueError):
        run_cost_sensitivity(data, {0: 1}, **kwargs)


def test_caps_cartesian_scenario_count():
    data = quotes([2000, 2001, 2002])
    with pytest.raises(ValueError, match="scenario grid"):
        run_cost_sensitivity(
            data, {0: 1},
            slippage_bps=[0, 1, 2],
            commission_per_unit=[0, 1],
            max_scenarios=5,
        )
