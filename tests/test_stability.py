from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.engine import CostAwareEvaluator, EvaluationConfig
from app.evaluation.stability import summarize_fold_stability
from app.models import Tick
from app.strategies.evaluation import BaselineFoldResult


def make_fold(index, prices, strategy="short_momentum"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=index * 10)
    ticks = [
        Tick(symbol="XAUUSD", source="fixture",
             timestamp=start + timedelta(minutes=i),
             bid=price - 0.1, ask=price + 0.1)
        for i, price in enumerate(prices)
    ]
    result = CostAwareEvaluator(EvaluationConfig(initial_cash=10_000)).run(
        ticks, {0: 1, len(ticks) - 2: 0},
    )
    return BaselineFoldResult(strategy, index, index * 10, index * 10 + len(ticks), result)


def test_stability_summary_reports_fold_and_trade_distribution():
    folds = [
        make_fold(0, [2000, 2002, 2004, 2003, 2002]),
        make_fold(1, [2000, 2001, 1998, 1997, 1996]),
        make_fold(2, [2000, 2003, 2005, 2006, 2007]),
    ]
    summary = summarize_fold_stability(folds, bootstrap_samples=500, block_length=2, seed=19)
    assert summary.fold_count == 3
    assert summary.trade_count == 3
    assert summary.total_net_pnl == pytest.approx(sum(f.result.net_pnl for f in folds))
    assert summary.positive_fold_fraction == pytest.approx(
        sum(f.result.return_pct > 0 for f in folds) / 3
    )
    assert summary.bootstrap_mean_return_ci_pct is not None
    assert summary.bootstrap_mean_return_ci_pct[0] <= summary.bootstrap_mean_return_ci_pct[1]
    assert summary.bootstrap_block_length == 2


def test_bootstrap_is_reproducible_and_single_fold_has_no_interval():
    folds = [
        make_fold(0, [2000, 2002, 2004, 2003, 2002]),
        make_fold(1, [2000, 2001, 2003, 2004, 2005]),
    ]
    first = summarize_fold_stability(folds, bootstrap_samples=300, seed=41)
    second = summarize_fold_stability(folds, bootstrap_samples=300, seed=41)
    assert first.bootstrap_mean_return_ci_pct == second.bootstrap_mean_return_ci_pct
    single = summarize_fold_stability(folds[:1])
    assert single.bootstrap_mean_return_ci_pct is None
    assert single.bootstrap_samples == 0


def test_rejects_mixed_strategy_and_overlapping_folds():
    first = make_fold(0, [2000, 2002, 2004, 2003, 2002])
    other = make_fold(1, [2000, 2001, 2003, 2004, 2005], "long_trend")
    with pytest.raises(ValueError, match="same strategy"):
        summarize_fold_stability([first, other])
    overlapping = [first, replace(first, test_start=2, test_end=7)]
    with pytest.raises(ValueError, match="non-overlapping"):
        summarize_fold_stability(overlapping)


@pytest.mark.parametrize("kwargs", [
    {"confidence_level": 1.0},
    {"bootstrap_samples": 99},
    {"block_length": 0},
])
def test_rejects_invalid_bootstrap_configuration(kwargs):
    fold = make_fold(0, [2000, 2002, 2004, 2003, 2002])
    with pytest.raises(ValueError):
        summarize_fold_stability([fold], **kwargs)
