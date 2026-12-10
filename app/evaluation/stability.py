"""Fold-level stability and dependence-aware uncertainty summaries."""
from __future__ import annotations

from dataclasses import dataclass
from math import floor, isfinite
from random import Random
from statistics import fmean, median
from typing import Sequence

from app.strategies.evaluation import BaselineFoldResult


@dataclass(frozen=True)
class StabilitySummary:
    strategy_name: str
    fold_count: int
    trade_count: int
    total_net_pnl: float
    mean_fold_return_pct: float
    median_fold_return_pct: float
    positive_fold_fraction: float
    worst_fold_return_pct: float
    best_fold_return_pct: float
    maximum_fold_drawdown_pct: float
    mean_trade_net_pnl: float
    best_trade_net_pnl: float
    worst_trade_net_pnl: float
    maximum_consecutive_losses: int
    best_trade_share_of_gross_gains: float
    bootstrap_mean_return_ci_pct: tuple[float, float] | None
    bootstrap_block_length: int
    bootstrap_samples: int


def summarize_fold_stability(
    folds: Sequence[BaselineFoldResult],
    *,
    confidence_level: float = 0.95,
    bootstrap_samples: int = 2_000,
    block_length: int = 1,
    seed: int = 7,
) -> StabilitySummary:
    """Summarize ordered disjoint folds using a moving-block bootstrap.

    The interval estimates uncertainty in mean fold return under the selected
    block scheme. It is descriptive, not proof of significance or future return.
    """
    if not folds:
        raise ValueError("at least one fold result is required")
    if not 0 < confidence_level < 1:
        raise ValueError("confidence_level must be between zero and one")
    if bootstrap_samples < 100:
        raise ValueError("bootstrap_samples must be at least 100")
    if block_length < 1 or block_length > len(folds):
        raise ValueError("block_length must be between one and the fold count")

    strategy_name = folds[0].strategy_name
    previous_end = -1
    returns: list[float] = []
    trades = []
    for fold in folds:
        if fold.strategy_name != strategy_name:
            raise ValueError("all folds must belong to the same strategy")
        if fold.test_start < previous_end or fold.test_end <= fold.test_start:
            raise ValueError("folds must be ordered, non-overlapping valid ranges")
        previous_end = fold.test_end
        value = float(fold.result.return_pct)
        if not isfinite(value):
            raise ValueError("fold returns must be finite")
        returns.append(value)
        trades.extend(fold.result.closed_trades)

    trade_pnls = [float(trade.net_pnl) for trade in trades]
    if any(not isfinite(value) for value in trade_pnls):
        raise ValueError("trade results must be finite")
    gross_gains = sum(value for value in trade_pnls if value > 0)
    best_trade = max(trade_pnls, default=0.0)
    streak = longest = 0
    for value in trade_pnls:
        if value < 0:
            streak += 1
            longest = max(longest, streak)
        elif value > 0:
            streak = 0

    interval = None
    if len(returns) >= 2:
        samples = _moving_block_means(returns, bootstrap_samples, block_length, seed)
        samples.sort()
        tail = (1 - confidence_level) / 2
        interval = (_quantile(samples, tail), _quantile(samples, 1 - tail))

    return StabilitySummary(
        strategy_name=strategy_name,
        fold_count=len(folds),
        trade_count=len(trade_pnls),
        total_net_pnl=sum(fold.result.net_pnl for fold in folds),
        mean_fold_return_pct=fmean(returns),
        median_fold_return_pct=median(returns),
        positive_fold_fraction=sum(value > 0 for value in returns) / len(returns),
        worst_fold_return_pct=min(returns),
        best_fold_return_pct=max(returns),
        maximum_fold_drawdown_pct=max(f.result.max_drawdown_pct for f in folds),
        mean_trade_net_pnl=fmean(trade_pnls) if trade_pnls else 0.0,
        best_trade_net_pnl=best_trade,
        worst_trade_net_pnl=min(trade_pnls, default=0.0),
        maximum_consecutive_losses=longest,
        best_trade_share_of_gross_gains=best_trade / gross_gains if gross_gains > 0 else 0.0,
        bootstrap_mean_return_ci_pct=interval,
        bootstrap_block_length=block_length,
        bootstrap_samples=bootstrap_samples if interval is not None else 0,
    )


def _moving_block_means(values: Sequence[float], samples: int, block_length: int, seed: int) -> list[float]:
    rng = Random(seed)
    count = len(values)
    output = []
    for _ in range(samples):
        selected: list[float] = []
        while len(selected) < count:
            start = rng.randrange(0, count - block_length + 1)
            selected.extend(values[start:start + block_length])
        output.append(fmean(selected[:count]))
    return output


def _quantile(sorted_values: Sequence[float], probability: float) -> float:
    position = (len(sorted_values) - 1) * probability
    lower = floor(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight
