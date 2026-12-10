from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.engine import EvaluationConfig
from app.evaluation.time_windows import build_time_walk_forward_plan
from app.evaluation.walk_forward import build_walk_forward_plan
from app.models import Tick
from app.strategies.baselines import SHORT_DURATION_BASELINE, LONG_TREND_BASELINE
from app.strategies.evaluation import (
    evaluate_baseline_holdout, evaluate_baseline_walk_forward,
)


def quotes(n, spacing=timedelta(minutes=1)):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(symbol="XAUUSD", source="feed",
             timestamp=start + spacing * i,
             bid=2000 + i * 0.1 - 0.1, ask=2000 + i * 0.1 + 0.1)
        for i in range(n)
    ]


def test_quote_count_plan_generates_fold_local_baseline_intents():
    data = quotes(140)
    plan = build_walk_forward_plan(
        len(data), 40, 15, 15, purge_ticks=8, embargo_ticks=2,
        holdout_size=20,
    )
    results = evaluate_baseline_walk_forward(
        data, plan, SHORT_DURATION_BASELINE,
        EvaluationConfig(initial_cash=10_000),
    )
    assert len(results) == len(plan.folds)
    assert all(r.test_start == w.test_start and r.test_end == w.test_end
               for r, w in zip(results, plan.folds))
    assert all(r.result.fill_count > 0 for r in results)


def test_elapsed_time_plan_generates_long_baseline_and_holdout():
    data = quotes(180)
    plan = build_time_walk_forward_plan(
        data, timedelta(minutes=70), timedelta(minutes=20),
        timedelta(minutes=20), purge_duration=timedelta(minutes=60),
        embargo_duration=timedelta(minutes=2),
        holdout_duration=timedelta(minutes=30),
    )
    results = evaluate_baseline_walk_forward(data, plan, LONG_TREND_BASELINE)
    assert len(results) == len(plan.folds)
    holdout = evaluate_baseline_holdout(data, plan, LONG_TREND_BASELINE)
    assert holdout.holdout_start == plan.holdout_start
    assert holdout.holdout_end == plan.holdout_end


def test_holdout_requires_explicit_reserved_period():
    data = quotes(100)
    plan = build_walk_forward_plan(len(data), 30, 10, 10)
    with pytest.raises(ValueError, match="does not reserve"):
        evaluate_baseline_holdout(data, plan, SHORT_DURATION_BASELINE)


def test_evaluation_rejects_mismatched_plan_data():
    data = quotes(100)
    plan = build_walk_forward_plan(len(data), 30, 10, 10)
    with pytest.raises(ValueError, match="does not match"):
        evaluate_baseline_walk_forward(data[:-1], plan, SHORT_DURATION_BASELINE)
