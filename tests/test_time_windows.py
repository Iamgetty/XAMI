from datetime import datetime, timedelta, timezone
import pytest
from app.evaluation.time_windows import build_time_walk_forward_plan, evaluate_time_holdout, evaluate_time_walk_forward
from app.models import Tick

def quotes(count, spacing=timedelta(hours=1), source="provider-a"):
    start = datetime(2026, 1, 5, tzinfo=timezone.utc)
    return [Tick(symbol="XAUUSD", source=source, timestamp=start+spacing*i,
                 bid=2000+i*.1-.1, ask=2000+i*.1+.1) for i in range(count)]

def test_time_windows_use_elapsed_duration_not_quote_counts():
    data=quotes(100, timedelta(minutes=30))
    plan=build_time_walk_forward_plan(data,timedelta(days=1),timedelta(hours=6),timedelta(hours=6),
                                      embargo_duration=timedelta(hours=1),holdout_duration=timedelta(hours=12))
    first=plan.folds[0]
    assert first.train_end_at-first.train_start_at >= timedelta(days=1)
    assert first.test_start_at-first.train_end_at >= timedelta(hours=1)
    assert first.test_end_at-first.test_start_at >= timedelta(hours=6)
    assert first.train_end==first.embargo_start
    assert first.test_start>=first.embargo_start
    assert plan.holdout_start_at is not None
    assert plan.holdout_start>plan.folds[-1].test_end

def test_session_boundaries_snap_splits_forward_to_session_opens():
    data=quotes(120)
    start=data[0].timestamp
    boundaries=[start+timedelta(hours=24*d) for d in range(6)]
    plan=build_time_walk_forward_plan(data,timedelta(hours=20),timedelta(hours=10),timedelta(hours=10),
                                      session_boundaries=boundaries)
    for fold in plan.folds:
        assert fold.train_end_at in boundaries
        assert fold.test_start_at in boundaries
        assert fold.test_end_at in boundaries

def test_time_walk_forward_evaluates_only_test_intents():
    data=quotes(80,timedelta(minutes=30))
    plan=build_time_walk_forward_plan(data,timedelta(hours=12),timedelta(hours=4),timedelta(hours=4))
    intents={0:1,plan.folds[0].test_start:1,plan.folds[0].test_end:-1}
    results=evaluate_time_walk_forward(data,intents,plan)
    assert len(results)==len(plan.folds)
    assert all(len(x.result.equity_curve)==x.window.test_end-x.window.test_start for x in results)

def test_time_holdout_is_separate_and_rejects_non_holdout_intents():
    data=quotes(80)
    plan=build_time_walk_forward_plan(data,timedelta(hours=12),timedelta(hours=4),timedelta(hours=4),
                                      holdout_duration=timedelta(hours=8))
    with pytest.raises(ValueError,match="only inside the holdout"):
        evaluate_time_holdout(data,{plan.holdout_start-1:1},plan)
    result=evaluate_time_holdout(data,{plan.holdout_start:1},plan)
    assert len(result.equity_curve)==plan.holdout_end-plan.holdout_start

def test_rejects_naive_or_unsorted_session_boundaries():
    data=quotes(80); start=data[0].timestamp
    with pytest.raises(ValueError,match="timezone-aware"):
        build_time_walk_forward_plan(data,timedelta(hours=12),timedelta(hours=4),timedelta(hours=4),
                                     session_boundaries=[datetime(2026,1,6)])
    with pytest.raises(ValueError,match="strictly increasing"):
        build_time_walk_forward_plan(data,timedelta(hours=12),timedelta(hours=4),timedelta(hours=4),
                                     session_boundaries=[start+timedelta(days=2),start+timedelta(days=1)])

@pytest.mark.parametrize("kwargs",[
 {"initial_train_duration":timedelta(0),"test_duration":timedelta(hours=1),"step_duration":timedelta(hours=1)},
 {"initial_train_duration":timedelta(hours=2),"test_duration":timedelta(hours=2),"step_duration":timedelta(hours=1)},
 {"initial_train_duration":timedelta(hours=2),"test_duration":timedelta(hours=1),"step_duration":timedelta(hours=1),"embargo_duration":timedelta(seconds=-1)},
 {"initial_train_duration":timedelta(hours=2),"test_duration":timedelta(hours=1),"step_duration":timedelta(hours=1),"holdout_duration":timedelta(0)},
])
def test_rejects_invalid_durations(kwargs):
    with pytest.raises(ValueError):
        build_time_walk_forward_plan(quotes(80),**kwargs)
