"""Chronological walk-forward partitioning with label-horizon purging."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Mapping, Sequence
from app.evaluation.engine import CostAwareEvaluator, EvaluationConfig, EvaluationResult
from app.models import Tick
from app.intelligence.decision_engine import DecisionConfig, IntegratedDecisionEngine

@dataclass(frozen=True)
class EvaluationWindow:
    """Half-open observation ranges; purge and embargo are excluded."""
    fold: int
    train_start: int
    train_end: int
    purge_start: int
    purge_end: int
    embargo_start: int
    test_start: int
    test_end: int

@dataclass(frozen=True)
class WalkForwardPlan:
    observation_count: int
    folds: tuple[EvaluationWindow, ...]
    holdout_start: int | None
    holdout_end: int | None
    @property
    def has_holdout(self) -> bool:
        return self.holdout_start is not None

@dataclass(frozen=True)
class FoldEvaluation:
    window: EvaluationWindow
    result: EvaluationResult

def build_walk_forward_plan(
    observation_count: int, initial_train_size: int, test_size: int, step_size: int, *,
    embargo_ticks: int = 0, purge_ticks: int = 0, holdout_size: int = 0,
) -> WalkForwardPlan:
    """Create expanding folds; purge the trailing training label horizon.

    purge_ticks is the maximum forward label horizon in quote observations.
    A training label's final observation must precede the raw training cutoff.
    The purge and optional embargo are separate, explicit excluded intervals.
    Sizes are observations, not elapsed time.
    """
    values=(observation_count,initial_train_size,test_size,step_size,embargo_ticks,purge_ticks,holdout_size)
    if any(not isinstance(v,int) or isinstance(v,bool) for v in values):
        raise ValueError("partition sizes must be integers")
    if observation_count<2 or initial_train_size<2 or test_size<2:
        raise ValueError("observation, training and test sizes must be at least two")
    if step_size<test_size:
        raise ValueError("step_size must be at least test_size to keep test windows disjoint")
    if embargo_ticks<0 or purge_ticks<0 or holdout_size<0:
        raise ValueError("embargo_ticks, purge_ticks and holdout_size cannot be negative")
    if holdout_size not in (0,) and holdout_size<2:
        raise ValueError("holdout_size must be zero or at least two observations")
    if initial_train_size+purge_ticks+embargo_ticks+test_size>observation_count-holdout_size:
        raise ValueError("not enough observations for initial train, purge, embargo and test windows")
    holdout_start=observation_count-holdout_size if holdout_size else None
    development_end=holdout_start if holdout_start is not None else observation_count
    folds=[]
    raw_train_end=initial_train_size
    while True:
        train_end=raw_train_end-purge_ticks
        test_start=raw_train_end+embargo_ticks
        test_end=test_start+test_size
        if test_end>development_end:
            break
        if train_end<2:
            raise ValueError("purge_ticks leaves fewer than two training observations")
        folds.append(EvaluationWindow(
            fold=len(folds),train_start=0,train_end=train_end,
            purge_start=train_end,purge_end=raw_train_end,
            embargo_start=raw_train_end,test_start=test_start,test_end=test_end,
        ))
        raw_train_end+=step_size
    if not folds:
        raise ValueError("partition settings produce no complete walk-forward folds")
    return WalkForwardPlan(observation_count,tuple(folds),
                           holdout_start,observation_count if holdout_start is not None else None)

def evaluate_walk_forward(ticks: Sequence[Tick], intents: Mapping[int,float],
                           plan: WalkForwardPlan, config: EvaluationConfig|None=None
                           ) -> tuple[FoldEvaluation,...]:
    """Evaluate only test intents; caller must generate them causally."""
    _validate_plan_data(ticks,plan)
    evaluator=CostAwareEvaluator(config)
    results=[]
    for window in plan.folds:
        local={i-window.test_start:v for i,v in intents.items()
               if window.test_start<=i<window.test_end}
        results.append(FoldEvaluation(window,evaluator.run(ticks[window.test_start:window.test_end],local)))
    return tuple(results)

def evaluate_untouched_holdout(ticks: Sequence[Tick],intents: Mapping[int,float],
                               plan: WalkForwardPlan,config: EvaluationConfig|None=None)->EvaluationResult:
    _validate_plan_data(ticks,plan)
    if not plan.has_holdout:
        raise ValueError("this plan does not reserve an untouched holdout")
    start,end=plan.holdout_start,plan.holdout_end
    if any(i<start or i>=end for i in intents):
        raise ValueError("holdout intents must be indexed only inside the holdout range")
    return CostAwareEvaluator(config).run(ticks[start:end],{i-start:v for i,v in intents.items()})

def _validate_plan_data(ticks: Sequence[Tick],plan: WalkForwardPlan)->None:
    if len(ticks)!=plan.observation_count:
        raise ValueError("tick count does not match the partition plan")
    if not ticks:
        raise ValueError("partition data cannot be empty")
    source=ticks[0].source
    previous=None
    for tick in ticks:
        if tick.symbol!="XAUUSD" or tick.source!=source:
            raise ValueError("partition data must be one XAUUSD provider stream")
        if previous is not None and tick.timestamp<=previous:
            raise ValueError("partition data must be strictly chronological")
        previous=tick.timestamp


def evaluate_engine_walk_forward(
    ticks: Sequence[Tick],
    plan: WalkForwardPlan,
    *,
    decision_config: DecisionConfig | None = None,
    evaluation_config: EvaluationConfig | None = None,
    target_units: float = 1.0,
) -> tuple[FoldEvaluation, ...]:
    """Warm a fresh causal decision engine on prior quotes for each test fold.

    The engine sees only observations strictly before or at the current quote.
    BUY/SELL map to signed target units; NO_TRADE maps to flat. The existing
    bid/ask-aware evaluator applies configured latency, spread rejection,
    slippage, commission and financing. No fold shares mutable engine state.
    """
    if not isinstance(target_units, (int, float)) or isinstance(target_units, bool):
        raise ValueError("target_units must be a finite non-zero number")
    from math import isfinite
    if not isfinite(float(target_units)) or target_units <= 0:
        raise ValueError("target_units must be finite and positive")
    _validate_plan_data(ticks, plan)
    evaluator = CostAwareEvaluator(evaluation_config)
    results = []
    for window in plan.folds:
        engine = IntegratedDecisionEngine(decision_config)
        for tick in ticks[:window.test_start]:
            engine.update(tick)
        local_ticks = ticks[window.test_start:window.test_end]
        intents = {}
        previous_target = 0.0
        for index, tick in enumerate(local_ticks):
            decision = engine.update(tick)
            target = (
                float(target_units) if decision.action == "BUY"
                else -float(target_units) if decision.action == "SELL"
                else 0.0
            )
            if target != previous_target:
                intents[index] = target
                previous_target = target
        results.append(FoldEvaluation(
            window=window,
            result=evaluator.run(local_ticks, intents),
        ))
    return tuple(results)


def evaluate_engine_untouched_holdout(
    ticks: Sequence[Tick],
    plan: WalkForwardPlan,
    *,
    decision_config: DecisionConfig | None = None,
    evaluation_config: EvaluationConfig | None = None,
    target_units: float = 1.0,
) -> EvaluationResult:
    """Warm on all pre-holdout observations, then evaluate the untouched holdout."""
    from math import isfinite
    if not isinstance(target_units, (int, float)) or isinstance(target_units, bool):
        raise ValueError("target_units must be a finite non-zero number")
    if not isfinite(float(target_units)) or target_units <= 0:
        raise ValueError("target_units must be finite and positive")
    _validate_plan_data(ticks, plan)
    if not plan.has_holdout:
        raise ValueError("this plan does not reserve an untouched holdout")
    start, end = plan.holdout_start, plan.holdout_end
    engine = IntegratedDecisionEngine(decision_config)
    for tick in ticks[:start]:
        engine.update(tick)
    local_ticks = ticks[start:end]
    intents = {}
    previous_target = 0.0
    for index, tick in enumerate(local_ticks):
        decision = engine.update(tick)
        target = (
            float(target_units) if decision.action == "BUY"
            else -float(target_units) if decision.action == "SELL"
            else 0.0
        )
        if target != previous_target:
            intents[index] = target
            previous_target = target
    return CostAwareEvaluator(evaluation_config).run(local_ticks, intents)
