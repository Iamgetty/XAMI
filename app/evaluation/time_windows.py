"""Elapsed-time walk-forward partitions with label-horizon purging."""
from __future__ import annotations
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime,timedelta,timezone
from typing import Mapping,Sequence
from app.evaluation.engine import CostAwareEvaluator,EvaluationConfig,EvaluationResult
from app.models import Tick

@dataclass(frozen=True)
class TimeEvaluationWindow:
    fold:int
    train_start:int
    train_end:int
    purge_start:int
    purge_end:int
    embargo_start:int
    test_start:int
    test_end:int
    train_start_at:datetime
    train_end_at:datetime
    purge_end_at:datetime
    test_start_at:datetime
    test_end_at:datetime

@dataclass(frozen=True)
class TimeWalkForwardPlan:
    observation_count:int
    folds:tuple[TimeEvaluationWindow,...]
    holdout_start:int|None
    holdout_end:int|None
    holdout_start_at:datetime|None
    holdout_end_at:datetime|None
    session_boundaries:tuple[datetime,...]
    @property
    def has_holdout(self)->bool:
        return self.holdout_start is not None

@dataclass(frozen=True)
class TimeFoldEvaluation:
    window:TimeEvaluationWindow
    result:EvaluationResult

def build_time_walk_forward_plan(
    ticks:Sequence[Tick],initial_train_duration:timedelta,test_duration:timedelta,
    step_duration:timedelta,*,embargo_duration:timedelta=timedelta(0),
    purge_duration:timedelta=timedelta(0),holdout_duration:timedelta|None=None,
    session_boundaries:Sequence[datetime]=(),
)->TimeWalkForwardPlan:
    """Create expanding UTC-duration folds with a distinct label-horizon purge.

    purge_duration is the maximum forward time span used by any training label.
    The final training quote must be strictly earlier than raw_cutoff-purge_duration.
    Session boundaries are caller-supplied; XAMI does not infer a universal
    XAUUSD calendar, holidays or daylight-saving rules.
    """
    _validate_ticks(ticks)
    if initial_train_duration<=timedelta(0):
        raise ValueError("initial_train_duration must be positive")
    if test_duration<=timedelta(0) or step_duration<=timedelta(0):
        raise ValueError("test_duration and step_duration must be positive")
    if step_duration<test_duration:
        raise ValueError("step_duration must be at least test_duration for disjoint tests")
    if embargo_duration<timedelta(0) or purge_duration<timedelta(0):
        raise ValueError("embargo_duration and purge_duration cannot be negative")
    if holdout_duration is not None and holdout_duration<=timedelta(0):
        raise ValueError("holdout_duration must be positive when supplied")
    timestamps=[t.timestamp for t in ticks]
    boundaries=tuple(_normalize_boundary(v) for v in session_boundaries)
    if any(b<=a for a,b in zip(boundaries,boundaries[1:])):
        raise ValueError("session_boundaries must be strictly increasing")
    if boundaries and (boundaries[0]>timestamps[0] or boundaries[-1]<timestamps[-1]):
        raise ValueError("session_boundaries must cover the quote data period")
    def snap(target:datetime)->tuple[datetime,int]:
        candidates=boundaries if boundaries else timestamps
        pos=bisect_left(candidates,target)
        if pos>=len(candidates):
            return target,len(ticks)
        boundary=candidates[pos]
        return boundary,bisect_left(timestamps,boundary)
    holdout_start_at=holdout_start=holdout_end=holdout_end_at=None
    development_end=len(ticks)
    if holdout_duration is not None:
        holdout_start_at,holdout_start=snap(timestamps[-1]-holdout_duration)
        if holdout_start<=0 or holdout_start>=len(ticks):
            raise ValueError("holdout duration leaves no usable trailing holdout")
        holdout_end,holdout_end_at=len(ticks),timestamps[-1]
        development_end=holdout_start
    raw_cutoff_at,raw_cutoff=snap(timestamps[0]+initial_train_duration)
    folds=[]
    while raw_cutoff>1 and raw_cutoff<development_end:
        # First quote at/after this threshold is excluded from training.
        train_end=min(bisect_left(timestamps,raw_cutoff_at-purge_duration),raw_cutoff)
        test_start_at,test_start=snap(raw_cutoff_at+embargo_duration)
        test_end_at,test_end=snap(test_start_at+test_duration)
        if test_start>=development_end or test_end>development_end:
            break
        if train_end<2:
            raise ValueError("purge_duration leaves fewer than two training observations")
        if test_end<=test_start:
            raise ValueError("time/session boundaries produce an empty test window")
        folds.append(TimeEvaluationWindow(
            fold=len(folds),train_start=0,train_end=train_end,
            purge_start=train_end,purge_end=raw_cutoff,embargo_start=raw_cutoff,
            test_start=test_start,test_end=test_end,
            train_start_at=timestamps[0],
            train_end_at=timestamps[train_end] if train_end<raw_cutoff else raw_cutoff_at,
            purge_end_at=raw_cutoff_at,test_start_at=test_start_at,test_end_at=test_end_at,
        ))
        next_at,next_cutoff=snap(raw_cutoff_at+step_duration)
        if next_cutoff<=raw_cutoff:
            raise ValueError("time/session boundaries do not advance the training window")
        raw_cutoff_at,raw_cutoff=next_at,next_cutoff
    if not folds:
        raise ValueError("time settings produce no complete walk-forward folds")
    return TimeWalkForwardPlan(len(ticks),tuple(folds),holdout_start,holdout_end,
                               holdout_start_at,holdout_end_at,boundaries)

def evaluate_time_walk_forward(ticks:Sequence[Tick],intents:Mapping[int,float],
                               plan:TimeWalkForwardPlan,
                               config:EvaluationConfig|None=None)->tuple[TimeFoldEvaluation,...]:
    _validate_plan_data(ticks,plan)
    evaluator=CostAwareEvaluator(config)
    output=[]
    for w in plan.folds:
        local={i-w.test_start:v for i,v in intents.items() if w.test_start<=i<w.test_end}
        output.append(TimeFoldEvaluation(w,evaluator.run(ticks[w.test_start:w.test_end],local)))
    return tuple(output)

def evaluate_time_holdout(ticks:Sequence[Tick],intents:Mapping[int,float],
                          plan:TimeWalkForwardPlan,
                          config:EvaluationConfig|None=None)->EvaluationResult:
    _validate_plan_data(ticks,plan)
    if not plan.has_holdout:
        raise ValueError("this plan does not reserve a time-based holdout")
    start,end=plan.holdout_start,plan.holdout_end
    if any(i<start or i>=end for i in intents):
        raise ValueError("holdout intents must be indexed only inside the holdout range")
    return CostAwareEvaluator(config).run(ticks[start:end],{i-start:v for i,v in intents.items()})

def _normalize_boundary(value:datetime)->datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("session boundaries must be timezone-aware")
    return value.astimezone(timezone.utc)

def _validate_ticks(ticks:Sequence[Tick])->None:
    if len(ticks)<4:
        raise ValueError("at least four XAUUSD quotes are required")
    source,previous=ticks[0].source,None
    for tick in ticks:
        if tick.symbol!="XAUUSD" or tick.source!=source:
            raise ValueError("time evaluation requires one XAUUSD provider stream")
        if previous is not None and tick.timestamp<=previous:
            raise ValueError("quotes must be strictly chronological")
        previous=tick.timestamp

def _validate_plan_data(ticks:Sequence[Tick],plan:TimeWalkForwardPlan)->None:
    _validate_ticks(ticks)
    if len(ticks)!=plan.observation_count:
        raise ValueError("tick count does not match the time partition plan")
