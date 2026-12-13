from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.engine import EvaluationConfig
from app.evaluation.walk_forward import (
    build_walk_forward_plan,
    evaluate_untouched_holdout,
    evaluate_walk_forward,
    evaluate_engine_walk_forward,
    evaluate_engine_untouched_holdout,
)
from app.models import Tick


def quotes(count, source="licensed-feed"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(
            symbol="XAUUSD", source=source,
            timestamp=start + timedelta(minutes=i),
            bid=2000 + i * 0.1 - 0.1, ask=2000 + i * 0.1 + 0.1,
        )
        for i in range(count)
    ]


def test_expanding_folds_are_chronological_disjoint_and_holdout_is_reserved():
    plan = build_walk_forward_plan(
        100, initial_train_size=30, test_size=10, step_size=10,
        embargo_ticks=2, holdout_size=20,
    )
    assert len(plan.folds) == 4
    for fold in plan.folds:
        assert fold.train_start == 0
        assert fold.train_end <= fold.embargo_start
        assert fold.embargo_start + 2 == fold.test_start
        assert fold.test_end <= plan.holdout_start
    assert plan.holdout_start == 80
    assert plan.holdout_end == 100
    assert all(
        left.test_end <= right.test_start
        for left, right in zip(plan.folds, plan.folds[1:])
    )


def test_walk_forward_executes_only_intents_inside_each_test_window():
    data = quotes(40)
    plan = build_walk_forward_plan(
        40, initial_train_size=10, test_size=5, step_size=5,
        embargo_ticks=1, holdout_size=5,
    )
    intents = {0: 1, 11: 1, 15: 0, 20: -1, 25: 0, 30: 1}
    results = evaluate_walk_forward(data, intents, plan)
    assert len(results) == len(plan.folds)
    for fold_result in results:
        start = fold_result.window.test_start
        end = fold_result.window.test_end
        expected = [i for i in intents if start <= i < end]
        assert len(fold_result.result.equity_curve) == end - start
        assert fold_result.result.fill_count <= len(expected)


def test_holdout_is_separate_and_rejects_non_holdout_intents():
    data = quotes(50)
    plan = build_walk_forward_plan(
        50, initial_train_size=15, test_size=5, step_size=5,
        embargo_ticks=1, holdout_size=10,
    )
    with pytest.raises(ValueError, match="only inside the holdout"):
        evaluate_untouched_holdout(data, {39: 1}, plan)
    result = evaluate_untouched_holdout(data, {40: 1}, plan)
    assert len(result.equity_curve) == 10


def test_requires_holdout_and_matching_data_length():
    data = quotes(30)
    no_holdout = build_walk_forward_plan(
        30, initial_train_size=10, test_size=5, step_size=5,
    )
    with pytest.raises(ValueError, match="does not reserve"):
        evaluate_untouched_holdout(data, {}, no_holdout)
    with pytest.raises(ValueError, match="does not match"):
        evaluate_walk_forward(data[:-1], {}, no_holdout)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"observation_count": 50, "initial_train_size": 10, "test_size": 5, "step_size": 4},
        {"observation_count": 50, "initial_train_size": 10, "test_size": 5, "step_size": 5, "embargo_ticks": -1},
        {"observation_count": 50, "initial_train_size": 10, "test_size": 5, "step_size": 5, "holdout_size": 1},
        {"observation_count": 50, "initial_train_size": 45, "test_size": 5, "step_size": 5, "holdout_size": 10},
    ],
)
def test_rejects_invalid_or_impossible_partition_settings(kwargs):
    with pytest.raises(ValueError):
        build_walk_forward_plan(**kwargs)



def test_integrated_engine_drives_cost_aware_walk_forward_folds():
    data = quotes(80)
    plan = build_walk_forward_plan(
        80, initial_train_size=60, test_size=5, step_size=5,
        holdout_size=5,
    )
    results = evaluate_engine_walk_forward(data, plan)
    assert len(results) == len(plan.folds) == 3
    assert all(len(item.result.equity_curve) == 5 for item in results)
    assert all(item.result.latency_ticks == 1 for item in results)
    assert all(item.result.fill_count >= 1 for item in results)


def test_integrated_engine_evaluates_holdout_only_after_prior_quote_warmup():
    data = quotes(80)
    plan = build_walk_forward_plan(
        80, initial_train_size=60, test_size=5, step_size=5,
        holdout_size=5,
    )
    result = evaluate_engine_untouched_holdout(data, plan)
    assert len(result.equity_curve) == 5
    assert result.latency_ticks == 1
    assert result.fill_count >= 1


def test_integrated_engine_walk_forward_rejects_invalid_position_size():
    data = quotes(80)
    plan = build_walk_forward_plan(
        80, initial_train_size=60, test_size=5, step_size=5,
        holdout_size=5,
    )
    with pytest.raises(ValueError, match="positive"):
        evaluate_engine_walk_forward(data, plan, target_units=0)
