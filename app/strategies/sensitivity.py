"""Walk-forward execution-cost sensitivity for fixed causal XAUUSD baselines.

Each fold's target intents are generated once, then replayed unchanged across
all cost scenarios. The reserved holdout is never accessed by this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import fmean, median
from typing import Sequence

from app.evaluation.engine import EvaluationConfig
from app.evaluation.sensitivity import CostSensitivityResult, run_cost_sensitivity
from app.evaluation.time_windows import TimeWalkForwardPlan
from app.evaluation.walk_forward import WalkForwardPlan
from app.models import Tick
from app.strategies.baselines import BaselineConfig, generate_target_intents


@dataclass(frozen=True)
class FoldCostSensitivityResult:
    fold: int
    test_start: int
    test_end: int
    result: CostSensitivityResult


@dataclass(frozen=True)
class BaselineCostSensitivitySummary:
    strategy_name: str
    slippage_bps: float
    commission_per_unit: float
    financing_per_unit_per_day: float
    max_spread: float
    fold_count: int
    total_net_pnl: float
    mean_fold_return_pct: float
    median_fold_return_pct: float
    positive_fold_fraction: float
    worst_fold_return_pct: float
    maximum_fold_drawdown_pct: float
    total_trade_count: int
    total_rejected_intents: int
    total_partial_fills: int
    total_commission_paid: float
    total_financing_paid: float
    folds: tuple[FoldCostSensitivityResult, ...]


def run_baseline_fold_cost_sensitivity(
    ticks: Sequence[Tick],
    plan: WalkForwardPlan | TimeWalkForwardPlan,
    strategy: BaselineConfig,
    base_config: EvaluationConfig | None = None,
    *,
    slippage_bps: Sequence[float] | None = None,
    commission_per_unit: Sequence[float] | None = None,
    financing_per_unit_per_day: Sequence[float] | None = None,
    max_spread: Sequence[float] | None = None,
    max_scenarios: int = 256,
) -> tuple[BaselineCostSensitivitySummary, ...]:
    """Evaluate one baseline's fixed per-fold intents over cost scenarios.

    Strategy intents are generated once per fold from causal history through
    that fold's test end. The exact same local intent map is reused by every
    scenario. Fold test slices are disjoint; the reserved holdout is excluded.
    Call separately for each baseline to keep horizons and exposure distinct.
    """
    if len(ticks) != getattr(plan, "observation_count", None):
        raise ValueError("tick count does not match walk-forward plan")
    windows = tuple(getattr(plan, "folds", ()))
    if not windows:
        raise ValueError("walk-forward plan must contain at least one fold")

    source = ticks[0].source if ticks else None
    previous_time = None
    for tick in ticks:
        if tick.symbol != "XAUUSD" or tick.source != source:
            raise ValueError("evaluation requires one XAUUSD provider stream")
        if previous_time is not None and tick.timestamp <= previous_time:
            raise ValueError("quotes must be strictly chronological")
        previous_time = tick.timestamp

    previous_end = 0
    scenario_folds: list[tuple[FoldCostSensitivityResult, ...]] | None = None
    for window in windows:
        start, end = window.test_start, window.test_end
        if not (0 <= start < end <= len(ticks)) or start < previous_end:
            raise ValueError("walk-forward test windows must be valid, ordered and disjoint")
        previous_end = end

        # One causal intent generation per fold, independent of cost assumptions.
        intents = generate_target_intents(
            ticks, strategy, start_index=start, end_index=end,
        )
        local_intents = {index - start: target for index, target in intents.items()}
        results = run_cost_sensitivity(
            ticks[start:end],
            local_intents,
            base_config,
            slippage_bps=slippage_bps,
            commission_per_unit=commission_per_unit,
            financing_per_unit_per_day=financing_per_unit_per_day,
            max_spread=max_spread,
            max_scenarios=max_scenarios,
        )
        if scenario_folds is None:
            scenario_folds = [tuple() for _ in results]
        if len(results) != len(scenario_folds):
            raise RuntimeError("scenario grid changed between folds")
        for index, result in enumerate(results):
            scenario_folds[index] += (FoldCostSensitivityResult(
                fold=window.fold, test_start=start, test_end=end, result=result,
            ),)

    summaries = []
    for fold_results in scenario_folds or ():
        results = [item.result for item in fold_results]
        returns = [item.return_pct for item in results]
        first = results[0]
        summaries.append(BaselineCostSensitivitySummary(
            strategy_name=strategy.name,
            slippage_bps=first.slippage_bps,
            commission_per_unit=first.commission_per_unit,
            financing_per_unit_per_day=first.financing_per_unit_per_day,
            max_spread=first.max_spread,
            fold_count=len(results),
            total_net_pnl=sum(item.net_pnl for item in results),
            mean_fold_return_pct=fmean(returns),
            median_fold_return_pct=median(returns),
            positive_fold_fraction=sum(value > 0 for value in returns) / len(returns),
            worst_fold_return_pct=min(returns),
            maximum_fold_drawdown_pct=max(item.max_drawdown_pct for item in results),
            total_trade_count=sum(item.trade_count for item in results),
            total_rejected_intents=sum(item.rejected_intents for item in results),
            total_partial_fills=sum(item.partial_fills for item in results),
            total_commission_paid=sum(item.commission_paid for item in results),
            total_financing_paid=sum(item.financing_paid for item in results),
            folds=fold_results,
        ))
    return tuple(summaries)
