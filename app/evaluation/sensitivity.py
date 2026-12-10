"""Controlled execution-cost sensitivity analysis for fixed XAUUSD intents.

Every scenario replays identical quotes and identical externally generated
intents. This module does not optimize strategies or infer broker costs.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from math import isfinite
from typing import Mapping, Sequence

from app.evaluation.engine import CostAwareEvaluator, EvaluationConfig
from app.models import Tick


@dataclass(frozen=True)
class CostSensitivityResult:
    slippage_bps: float
    commission_per_unit: float
    financing_per_unit_per_day: float
    max_spread: float
    net_pnl: float
    return_pct: float
    max_drawdown_pct: float
    trade_count: int
    rejected_intents: int
    partial_fills: int
    fill_count: int
    commission_paid: float
    financing_paid: float
    open_units: float
    unrealized_pnl: float


def run_cost_sensitivity(
    ticks: Sequence[Tick],
    intents: Mapping[int, float],
    base_config: EvaluationConfig | None = None,
    *,
    slippage_bps: Sequence[float] | None = None,
    commission_per_unit: Sequence[float] | None = None,
    financing_per_unit_per_day: Sequence[float] | None = None,
    max_spread: Sequence[float] | None = None,
    max_scenarios: int = 256,
) -> tuple[CostSensitivityResult, ...]:
    """Replay fixed intents over a Cartesian grid of explicit cost assumptions.

    Unspecified dimensions retain the base configuration value. Results are
    returned in deterministic product order. This is sensitivity analysis,
    not parameter optimization: signals/intents are never regenerated per
    scenario. A spread limit may alter fills through the evaluator's existing
    rejection rules.
    """
    base = base_config or EvaluationConfig()
    slip_values = _values(slippage_bps, base.slippage_bps, "slippage_bps")
    commission_values = _values(
        commission_per_unit, base.commission_per_unit, "commission_per_unit",
    )
    financing_values = _values(
        financing_per_unit_per_day, base.financing_per_unit_per_day,
        "financing_per_unit_per_day",
    )
    spread_values = _values(
        max_spread, base.max_spread, "max_spread", allow_infinite=True,
    )
    if not isinstance(max_scenarios, int) or max_scenarios < 1:
        raise ValueError("max_scenarios must be a positive integer")
    count = len(slip_values) * len(commission_values) * len(financing_values) * len(spread_values)
    if count > max_scenarios:
        raise ValueError(f"scenario grid has {count} cases; limit is {max_scenarios}")

    output = []
    for slip, commission, financing, spread in product(
        slip_values, commission_values, financing_values, spread_values,
    ):
        config = replace(
            base,
            slippage_bps=slip,
            commission_per_unit=commission,
            financing_per_unit_per_day=financing,
            max_spread=spread,
        )
        result = CostAwareEvaluator(config).run(ticks, intents)
        output.append(CostSensitivityResult(
            slippage_bps=slip,
            commission_per_unit=commission,
            financing_per_unit_per_day=financing,
            max_spread=spread,
            net_pnl=result.net_pnl,
            return_pct=result.return_pct,
            max_drawdown_pct=result.max_drawdown_pct,
            trade_count=len(result.closed_trades),
            rejected_intents=result.rejected_intents,
            partial_fills=result.partial_fills,
            fill_count=result.fill_count,
            commission_paid=result.commission_paid,
            financing_paid=result.financing_paid,
            open_units=result.open_units,
            unrealized_pnl=result.unrealized_pnl,
        ))
    return tuple(output)


def _values(
    values: Sequence[float] | None,
    default: float,
    name: str,
    *,
    allow_infinite: bool = False,
) -> tuple[float, ...]:
    output = tuple(float(value) for value in (values if values is not None else (default,)))
    if not output:
        raise ValueError(f"{name} must contain at least one value")
    for value in output:
        if value != value or (not allow_infinite and not isfinite(value)):
            raise ValueError(f"{name} values must be finite")
        if value < 0 or (name == "max_spread" and value == 0):
            raise ValueError(f"{name} values must be non-negative and spread positive")
    return output
