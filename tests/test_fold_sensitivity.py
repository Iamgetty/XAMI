from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.engine import EvaluationConfig
from app.evaluation.time_windows import build_time_walk_forward_plan
from app.evaluation.walk_forward import build_walk_forward_plan
from app.models import Tick
from app.strategies.baselines import SHORT_DURATION_BASELINE, LONG_TREND_BASELINE
from app.strategies.sensitivity import run_baseline_fold_cost_sensitivity


def quotes(count):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(
            symbol="XAUUSD", source="fixture",
            timestamp=start + timedelta(minutes=i),
            bid=2000 + i * 0.2 - 0.05,
            ask=2000 + i * 0.2 + 0.05,
        )
        for i in range(count)
    ]


def test_fold_sensitivity_keeps_scenarios_paired_and_holdout_separate():
    data = quotes(180)
    plan = build_walk_forward_plan(
        len(data), initial_train_size=70, test_size=30, step_size=30,
        holdout_size=20, purge_ticks=2, embargo_ticks=1,
    )
    summaries = run_baseline_fold_cost_sensitivity(
        data, plan, SHORT_DURATION_BASELINE,
        EvaluationConfig(initial_cash=10_000),
        slippage_bps=[0, 3],
        commission_per_unit=[0, 0.25],
    )
    assert len(summaries) == 4
    assert all(item.fold_count == len(plan.folds) for item in summaries)
    assert all(item.strategy_name == "short_momentum" for item in summaries)
    assert summaries[0].folds[0].test_start == plan.folds[0].test_start
    assert summaries[0].total_net_pnl > summaries[1].total_net_pnl
    assert all(item.test_end <= plan.holdout_start for item in summaries[0].folds)


def test_elapsed_time_plan_uses_the_same_fold_sensitivity_path():
    data = quotes(180)
    plan = build_time_walk_forward_plan(
        data,
        initial_train_duration=timedelta(minutes=70),
        test_duration=timedelta(minutes=30),
        step_duration=timedelta(minutes=30),
        holdout_duration=timedelta(minutes=20),
        purge_duration=timedelta(minutes=2),
        embargo_duration=timedelta(minutes=1),
    )
    summaries = run_baseline_fold_cost_sensitivity(
        data, plan, SHORT_DURATION_BASELINE,
        slippage_bps=[0, 2],
    )
    assert len(summaries) == 2
    assert all(item.fold_count == len(plan.folds) for item in summaries)
    assert all(
        item.test_end <= plan.holdout_start
        for item in summaries[0].folds
    )


def test_short_and_long_horizons_are_reported_separately():
    data = quotes(180)
    plan = build_walk_forward_plan(
        len(data), initial_train_size=70, test_size=30, step_size=30,
    )
    short = run_baseline_fold_cost_sensitivity(data, plan, SHORT_DURATION_BASELINE)
    long = run_baseline_fold_cost_sensitivity(data, plan, LONG_TREND_BASELINE)
    assert short[0].strategy_name == "short_momentum"
    assert long[0].strategy_name == "long_trend"
    assert short[0].fold_count == long[0].fold_count


def test_rejects_overlapping_or_invalid_plan_data():
    data = quotes(100)
    plan = build_walk_forward_plan(len(data), 50, 20, 20)
    with pytest.raises(ValueError, match="tick count"):
        run_baseline_fold_cost_sensitivity(data[:-1], plan, SHORT_DURATION_BASELINE)
