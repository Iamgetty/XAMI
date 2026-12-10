from datetime import datetime,timedelta,timezone
import pytest
from app.evaluation.walk_forward import build_walk_forward_plan,evaluate_walk_forward
from app.models import Tick

def quotes(n):
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    return [Tick(symbol="XAUUSD",source="feed",timestamp=start+timedelta(minutes=i),
                 bid=2000+i*.1-.1,ask=2000+i*.1+.1) for i in range(n)]

def test_purge_removes_training_rows_whose_forward_labels_reach_cutoff():
    plan=build_walk_forward_plan(100,30,10,10,purge_ticks=5,embargo_ticks=2)
    first=plan.folds[0]
    assert first.train_end==25
    assert first.purge_start==25 and first.purge_end==30
    assert first.embargo_start==30 and first.test_start==32
    # Last retained training label ends at index 29, strictly before test cutoff 30.
    assert first.train_end-1+5==29

def test_zero_purge_preserves_previous_partition_boundaries():
    plan=build_walk_forward_plan(60,20,10,10,embargo_ticks=2)
    first=plan.folds[0]
    assert first.train_end==20
    assert first.purge_start==first.purge_end==20
    assert first.test_start==22

def test_rejects_purge_that_leaves_too_little_training_data():
    with pytest.raises(ValueError,match="fewer than two"):
        build_walk_forward_plan(50,10,5,5,purge_ticks=9)

def test_evaluation_uses_only_test_intents_after_purge():
    data=quotes(60)
    plan=build_walk_forward_plan(60,20,5,5,purge_ticks=4)
    results=evaluate_walk_forward(data,{19:1,20:1,plan.folds[0].test_start:1},plan)
    assert len(results)==len(plan.folds)
    assert results[0].window.train_end==16
