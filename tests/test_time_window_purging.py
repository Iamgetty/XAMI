from datetime import datetime,timedelta,timezone
import pytest
from app.evaluation.time_windows import build_time_walk_forward_plan
from app.models import Tick

def quotes(n,spacing=timedelta(minutes=30)):
    start=datetime(2026,1,5,tzinfo=timezone.utc)
    return [Tick(symbol="XAUUSD",source="feed",timestamp=start+spacing*i,
                 bid=2000+i*.1-.1,ask=2000+i*.1+.1) for i in range(n)]

def test_time_purge_excludes_training_quotes_inside_label_horizon():
    data=quotes(120)
    plan=build_time_walk_forward_plan(data,timedelta(hours=24),timedelta(hours=6),timedelta(hours=6),
                                      purge_duration=timedelta(hours=2),embargo_duration=timedelta(hours=1))
    w=plan.folds[0]
    assert w.purge_end==w.embargo_start
    assert w.purge_end_at==w.test_start_at-timedelta(hours=1)
    assert w.train_end_at>=w.train_start_at
    assert data[w.train_end-1].timestamp < w.purge_end_at-timedelta(hours=2)

def test_zero_time_purge_keeps_train_and_raw_cutoff_together():
    data=quotes(100)
    plan=build_time_walk_forward_plan(data,timedelta(hours=12),timedelta(hours=4),timedelta(hours=4))
    w=plan.folds[0]
    assert w.train_end==w.purge_end
    assert w.train_end_at==w.purge_end_at

def test_time_purge_rejects_too_short_training_window():
    data=quotes(80)
    with pytest.raises(ValueError,match="fewer than two"):
        build_time_walk_forward_plan(data,timedelta(hours=3),timedelta(hours=2),timedelta(hours=2),
                                     purge_duration=timedelta(hours=3))

def test_session_boundary_between_quotes_does_not_extend_training_past_cutoff():
    data=quotes(60,spacing=timedelta(hours=3))
    start=data[0].timestamp
    boundaries=[start+timedelta(hours=10*i) for i in range(19)]
    plan=build_time_walk_forward_plan(
        data,timedelta(hours=8),timedelta(hours=4),timedelta(hours=4),
        session_boundaries=boundaries,
    )
    w=plan.folds[0]
    assert w.purge_end_at==start+timedelta(hours=10)
    assert w.train_end_at==w.purge_end_at
    assert w.train_end==w.purge_end
    assert data[w.train_end-1].timestamp < w.purge_end_at
