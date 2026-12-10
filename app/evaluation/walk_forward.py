"""Chronological walk-forward and untouched-holdout partitioning.

This module defines data boundaries only. It does not fit models, tune
parameters, create signals, or guarantee that caller-generated intents are
causal. Callers must construct each fold's intents using only information
available at that point in time.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from app.evaluation.engine import (
    CostAwareEvaluator,
    EvaluationConfig,
    EvaluationResult,
)
from app.models import Tick


@dataclass(frozen=True)
class EvaluationWindow:
    """Half-open observation ranges; end indexes are excluded."""

    fold: int
    train_start: int
    train_end: int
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
    observation_count: int,
    initial_train_size: int,
    test_size: int,
    step_size: int,
    *,
    embargo_ticks: int = 0,
    holdout_size: int = 0,
) -> WalkForwardPlan:
    """Create expanding-window folds followed by an optional untouched tail.

    All sizes are observation counts, not elapsed time. Each test window is
    disjoint: step_size must be at least test_size. The training window expands
    by step_size each fold. An embargo gap separates each fold's training end
    from its test start. The trailing holdout is excluded from all folds.
    """
    values = (observation_count, initial_train_size, test_size, step_size,
              embargo_ticks, holdout_size)
    if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
        raise ValueError("partition sizes must be integers")
    if observation_count < 2 or initial_train_size < 2 or test_size < 2:
        raise ValueError("observation, training and test sizes must be at least two")
    if step_size < test_size:
        raise ValueError("step_size must be at least test_size to keep test windows disjoint")
    if embargo_ticks < 0 or holdout_size < 0:
        raise ValueError("embargo_ticks and holdout_size cannot be negative")
    if holdout_size not in (0,) and holdout_size < 2:
        raise ValueError("holdout_size must be zero or at least two observations")
    if initial_train_size + embargo_ticks + test_size > observation_count - holdout_size:
        raise ValueError("not enough observations for initial train, embargo and test windows")

    holdout_start = observation_count - holdout_size if holdout_size else None
    development_end = holdout_start if holdout_start is not None else observation_count
    folds: list[EvaluationWindow] = []
    train_end = initial_train_size
    fold_number = 0

    while True:
        test_start = train_end + embargo_ticks
        test_end = test_start + test_size
        if test_end > development_end:
            break
        folds.append(EvaluationWindow(
            fold=fold_number,
            train_start=0,
            train_end=train_end,
            embargo_start=train_end,
            test_start=test_start,
            test_end=test_end,
        ))
        fold_number += 1
        train_end += step_size

    if not folds:
        raise ValueError("partition settings produce no complete walk-forward folds")

    return WalkForwardPlan(
        observation_count=observation_count,
        folds=tuple(folds),
        holdout_start=holdout_start,
        holdout_end=observation_count if holdout_start is not None else None,
    )


def evaluate_walk_forward(
    ticks: Sequence[Tick],
    intents: Mapping[int, float],
    plan: WalkForwardPlan,
    config: EvaluationConfig | None = None,
) -> tuple[FoldEvaluation, ...]:
    """Evaluate only fold test windows using globally indexed causal intents.

    Intents outside test windows are not executed. The caller is responsible
    for producing each intent without future information and for fitting any
    model only on that fold's [train_start, train_end) observations.
    """
    _validate_plan_data(ticks, plan)
    evaluator = CostAwareEvaluator(config)
    results = []
    for window in plan.folds:
        local_ticks = ticks[window.test_start:window.test_end]
        local_intents = {
            index - window.test_start: target
            for index, target in intents.items()
            if window.test_start <= index < window.test_end
        }
        result = evaluator.run(local_ticks, local_intents)
        results.append(FoldEvaluation(window=window, result=result))
    return tuple(results)


def evaluate_untouched_holdout(
    ticks: Sequence[Tick],
    intents: Mapping[int, float],
    plan: WalkForwardPlan,
    config: EvaluationConfig | None = None,
) -> EvaluationResult:
    """Evaluate the reserved trailing holdout in a separate explicit call.

    This separation is a workflow guard, not a technical guarantee against
    researchers inspecting the holdout and then tuning against it.
    """
    _validate_plan_data(ticks, plan)
    if not plan.has_holdout:
        raise ValueError("this plan does not reserve an untouched holdout")
    start = plan.holdout_start
    end = plan.holdout_end
    if any(index < start or index >= end for index in intents):
        raise ValueError("holdout intents must be indexed only inside the holdout range")
    local_ticks = ticks[start:end]
    local_intents = {index - start: target for index, target in intents.items()}
    return CostAwareEvaluator(config).run(local_ticks, local_intents)


def _validate_plan_data(ticks: Sequence[Tick], plan: WalkForwardPlan) -> None:
    if len(ticks) != plan.observation_count:
        raise ValueError("tick count does not match the partition plan")
    if not ticks:
        raise ValueError("partition data cannot be empty")
    source = ticks[0].source
    previous_timestamp = None
    for tick in ticks:
        if tick.symbol != "XAUUSD" or tick.source != source:
            raise ValueError("partition data must be one XAUUSD provider stream")
        if previous_timestamp is not None and tick.timestamp <= previous_timestamp:
            raise ValueError("partition data must be strictly chronological")
        previous_timestamp = tick.timestamp
