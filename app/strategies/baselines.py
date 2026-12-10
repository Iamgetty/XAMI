"""Simple, causal XAUUSD movement-following research baselines.

These are deliberately transparent reference rules, not optimized strategies or
production signals. They emit target-position changes only; execution and costs
remain the responsibility of the cost-aware evaluator.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Literal, Sequence

from app.models import Tick


@dataclass(frozen=True)
class BaselineConfig:
    name: Literal["short_momentum", "long_trend"]
    lookback_ticks: int
    min_abs_momentum_bps: float
    min_directional_persistence: float
    max_spread_bps: float = 20.0
    units: float = 1.0

    def __post_init__(self) -> None:
        if self.lookback_ticks < 2:
            raise ValueError("lookback_ticks must be at least two")
        if not isfinite(self.min_abs_momentum_bps) or self.min_abs_momentum_bps <= 0:
            raise ValueError("min_abs_momentum_bps must be finite and positive")
        if not 0.5 <= self.min_directional_persistence <= 1:
            raise ValueError("min_directional_persistence must be between 0.5 and 1")
        if not isfinite(self.max_spread_bps) or self.max_spread_bps <= 0:
            raise ValueError("max_spread_bps must be finite and positive")
        if not isfinite(self.units) or self.units <= 0:
            raise ValueError("units must be finite and positive")


SHORT_DURATION_BASELINE = BaselineConfig(
    name="short_momentum",
    lookback_ticks=8,
    min_abs_momentum_bps=2.0,
    min_directional_persistence=0.625,
    max_spread_bps=20.0,
)
LONG_TREND_BASELINE = BaselineConfig(
    name="long_trend",
    lookback_ticks=60,
    min_abs_momentum_bps=8.0,
    min_directional_persistence=0.60,
    max_spread_bps=20.0,
)


def generate_target_intents(
    ticks: Sequence[Tick],
    config: BaselineConfig,
    *,
    start_index: int = 0,
    end_index: int | None = None,
) -> dict[int, float]:
    """Generate causal target-position changes for [start_index, end_index).

    Each decision at index i uses only quotes at indexes <= i. The preceding
    lookback may include the training history before start_index, but no
    observations after end_index are inspected. Positive units are long,
    negative units short, and zero flat. No broker or order API is called.
    """
    if end_index is None:
        end_index = len(ticks)
    if start_index < 0 or end_index > len(ticks) or start_index >= end_index:
        raise ValueError("require 0 <= start_index < end_index <= len(ticks)")
    visible = ticks[:end_index]
    if len(visible) < 2:
        raise ValueError("at least two visible quotes are required")
    source = visible[0].source
    previous = None
    for tick in visible:
        if tick.symbol != "XAUUSD" or tick.source != source:
            raise ValueError("baseline requires one XAUUSD provider stream")
        if previous is not None and tick.timestamp <= previous:
            raise ValueError("baseline quotes must be strictly chronological")
        previous = tick.timestamp

    target = 0.0
    intents: dict[int, float] = {}
    for index in range(start_index, end_index):
        desired = 0.0
        if index >= config.lookback_ticks:
            window = visible[index - config.lookback_ticks:index + 1]
            first, last = window[0].mid, window[-1].mid
            momentum_bps = (last - first) / first * 10_000
            returns = [
                (window[j].mid - window[j - 1].mid) / window[j - 1].mid * 10_000
                for j in range(1, len(window))
            ]
            persistence = (
                (sum(value > 0 for value in returns) - sum(value < 0 for value in returns))
                / len(returns)
            )
            spread_bps = window[-1].spread / window[-1].mid * 10_000
            if (spread_bps <= config.max_spread_bps
                    and abs(momentum_bps) >= config.min_abs_momentum_bps
                    and abs(persistence) >= config.min_directional_persistence
                    and momentum_bps * persistence > 0):
                desired = config.units if momentum_bps > 0 else -config.units
        if desired != target:
            intents[index] = desired
            target = desired
    return intents
