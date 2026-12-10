"""Fold-isolated evaluation of causal XAUUSD baseline strategies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from app.evaluation.engine import (
    CostAwareEvaluator, EvaluationConfig, EvaluationResult,
)
from app.models import Tick
from app.evaluation.time_windows import TimeWalkForwardPlan
from app.evaluation.walk_forward import WalkForwardPlan
from app.strategies.baselines import BaselineConfig, generate_target_intents


@dataclass(frozen=True)
class BaselineFoldResult:
    strategy_name: str
    fold: int
    test_start: int
    test_end: int
    result: EvaluationResult


@dataclass(frozen=True)
class BaselineHoldoutResult:
    strategy_name: str
    holdout_start: int
    holdout_end: int
    result: EvaluationResult


def evaluate_baseline_walk_forward(
    ticks: Sequence[Tick],
    plan: WalkForwardPlan | TimeWalkForwardPlan,
    strategy: BaselineConfig,
    config: EvaluationConfig | None = None,
) -> tuple[BaselineFoldResult, ...]:
    """Generate each fold's intents from its own available history.

    The baseline is replayed over quotes up to each fold's test end. It may use
    pre-test quotes for causal warm-up but emits intents only inside that fold's
    test interval. The cost evaluator receives only the fold's test quotes.
    """
    _validate_plan(ticks, plan)
    evaluator = CostAwareEvaluator(config)
    output = []
    previous_test_end = 0
    for window in plan.folds:
        start, end = window.test_start, window.test_end
        if start < previous_test_end:
            raise ValueError("walk-forward test windows must be disjoint and ordered")
        intents = generate_target_intents(
            ticks, strategy, start_index=start, end_index=end,
        )
        local_intents = {index - start: target for index, target in intents.items()}
        result = evaluator.run(ticks[start:end], local_intents)
        output.append(BaselineFoldResult(
            strategy.name, window.fold, start, end, result,
        ))
        previous_test_end = end
    return tuple(output)


def evaluate_baseline_holdout(
    ticks: Sequence[Tick],
    plan: WalkForwardPlan | TimeWalkForwardPlan,
    strategy: BaselineConfig,
    config: EvaluationConfig | None = None,
) -> BaselineHoldoutResult:
    """Evaluate the reserved holdout once, using only its prior quote history."""
    _validate_plan(ticks, plan)
    if not getattr(plan, "has_holdout", False):
        raise ValueError("walk-forward plan does not reserve a holdout")
    start, end = plan.holdout_start, plan.holdout_end
    if start is None or end is None or not 0 <= start < end <= len(ticks):
        raise ValueError("holdout boundaries are invalid")
    intents = generate_target_intents(
        ticks, strategy, start_index=start, end_index=end,
    )
    local_intents = {index - start: target for index, target in intents.items()}
    result = CostAwareEvaluator(config).run(ticks[start:end], local_intents)
    return BaselineHoldoutResult(strategy.name, start, end, result)


def _validate_plan(ticks: Sequence[Tick], plan: WalkForwardPlan | TimeWalkForwardPlan) -> None:
    if len(ticks) != getattr(plan, "observation_count", None):
        raise ValueError("tick count does not match walk-forward plan")
    if not getattr(plan, "folds", None):
        raise ValueError("walk-forward plan must contain at least one fold")
    source = ticks[0].source if ticks else None
    previous = None
    for tick in ticks:
        if tick.symbol != "XAUUSD" or tick.source != source:
            raise ValueError("evaluation requires one XAUUSD provider stream")
        if previous is not None and tick.timestamp <= previous:
            raise ValueError("quotes must be strictly chronological")
        previous = tick.timestamp
    for window in plan.folds:
        if not (0 <= window.test_start < window.test_end <= len(ticks)):
            raise ValueError("walk-forward test boundaries are invalid")
