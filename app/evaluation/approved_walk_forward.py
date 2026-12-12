"""Rights-gated CLI for causal XAMI walk-forward and untouched-holdout evaluation."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Any

from app.data.csv_ingest import iter_xauusd_csv
from app.data.provenance import DatasetManifest
from app.evaluation.engine import EvaluationConfig
from app.evaluation.walk_forward import (
    build_walk_forward_plan,
    evaluate_engine_untouched_holdout,
    evaluate_engine_walk_forward,
)
from app.intelligence.decision_engine import DecisionConfig
from app.models import Tick


def _finite_or_none(value: float) -> float | None:
    return float(value) if isfinite(float(value)) else None


def _result_summary(result) -> dict[str, Any]:
    return {
        "initial_cash": result.initial_cash,
        "final_equity": result.final_equity,
        "net_pnl": result.net_pnl,
        "return_pct": result.return_pct,
        "max_drawdown_pct": result.max_drawdown_pct,
        "closed_trades": len(result.closed_trades),
        "win_rate": result.win_rate if result.closed_trades else None,
        "profit_factor": _finite_or_none(result.profit_factor),
        "expectancy_per_trade": (
            result.expectancy_per_trade if result.closed_trades else None
        ),
        "rejected_intents": result.rejected_intents,
        "partial_fills": result.partial_fills,
        "fill_count": result.fill_count,
        "commission_paid": result.commission_paid,
        "financing_paid": result.financing_paid,
        "slippage_bps_assumption": result.slippage_bps_assumption,
        "latency_ticks": result.latency_ticks,
        "open_units": result.open_units,
        "unrealized_pnl": result.unrealized_pnl,
    }


def evaluate_approved_csv(
    manifest_path: str | Path,
    *,
    initial_train_size: int,
    test_size: int,
    step_size: int,
    holdout_size: int,
    purge_ticks: int = 0,
    embargo_ticks: int = 0,
    decision_config: DecisionConfig | None = None,
    evaluation_config: EvaluationConfig | None = None,
    target_units: float = 1.0,
) -> dict[str, Any]:
    """Verify an approved manifest, then run chronological folds and one holdout."""
    manifest_file = Path(manifest_path).resolve()
    manifest = DatasetManifest.load(manifest_file)
    manifest.require_research_approval()
    if manifest.file_format.lower() != "csv":
        raise ValueError("approved walk-forward runner currently supports CSV only")
    digest = manifest.verify_file(root=manifest_file.parent)
    dataset_file = (manifest_file.parent / manifest.source_file).resolve()
    expected_source = f"{manifest.provider}:{manifest.feed_id}"
    coverage_start = datetime.fromisoformat(
        manifest.coverage_start.replace("Z", "+00:00")
    )
    coverage_end = datetime.fromisoformat(
        manifest.coverage_end_exclusive.replace("Z", "+00:00")
    )
    ticks: list[Tick] = []
    for row in iter_xauusd_csv(dataset_file, default_source=expected_source):
        if row.tick is None:
            raise ValueError(
                f"invalid CSV quote at line {row.line_number}: {row.error}"
            )
        tick = row.tick
        if tick.source != expected_source:
            raise ValueError("CSV row source differs from manifest provider/feed identity")
        if not coverage_start <= tick.timestamp < coverage_end:
            raise ValueError("CSV quote timestamp falls outside manifest coverage")
        ticks.append(tick)

    effective_decision_config = decision_config or DecisionConfig()
    effective_evaluation_config = evaluation_config or EvaluationConfig(max_spread=2.0)
    plan = build_walk_forward_plan(
        len(ticks),
        initial_train_size=initial_train_size,
        test_size=test_size,
        step_size=step_size,
        holdout_size=holdout_size,
        purge_ticks=purge_ticks,
        embargo_ticks=embargo_ticks,
    )
    folds = evaluate_engine_walk_forward(
        ticks,
        plan,
        decision_config=effective_decision_config,
        evaluation_config=effective_evaluation_config,
        target_units=target_units,
    )
    holdout = evaluate_engine_untouched_holdout(
        ticks,
        plan,
        decision_config=effective_decision_config,
        evaluation_config=effective_evaluation_config,
        target_units=target_units,
    )
    return {
        "status": "completed_paper_evaluation",
        "paper_only": True,
        "profitability_claim": False,
        "dataset": {
            "dataset_id": manifest.dataset_id,
            "instrument": manifest.instrument,
            "market_type": manifest.market_type,
            "provider": manifest.provider,
            "feed_id": manifest.feed_id,
            "sha256": digest,
            "quotes": len(ticks),
            "coverage_start": manifest.coverage_start,
            "coverage_end_exclusive": manifest.coverage_end_exclusive,
            "rights_status": manifest.rights_status.value,
        },
        "partition": {
            "initial_train_size": initial_train_size,
            "test_size": test_size,
            "step_size": step_size,
            "purge_ticks": purge_ticks,
            "embargo_ticks": embargo_ticks,
            "holdout_start": plan.holdout_start,
            "holdout_end": plan.holdout_end,
            "fold_count": len(folds),
        },
        "decision_config": asdict(effective_decision_config),
        "evaluation_config": asdict(effective_evaluation_config),
        "target_units": target_units,
        "folds": [
            {
                "fold": item.window.fold,
                "train_end_exclusive": item.window.train_end,
                "test_start": item.window.test_start,
                "test_end_exclusive": item.window.test_end,
                "metrics": _result_summary(item.result),
            }
            for item in folds
        ],
        "untouched_holdout": {
            "start": plan.holdout_start,
            "end_exclusive": plan.holdout_end,
            "metrics": _result_summary(holdout),
        },
        "limitations": [
            "Synthetic or broker-specific spot/OTC quotes are not a consolidated global gold tape.",
            "Tick-count horizons are not fixed elapsed-time horizons.",
            "Results are historical sample measurements, not a prediction or guarantee.",
            "Do not tune parameters against the untouched holdout.",
            "Execution modelling does not guarantee real fills, slippage or liquidity.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run rights-gated, cost-aware XAUUSD walk-forward evaluation."
    )
    parser.add_argument("manifest_path")
    parser.add_argument("--initial-train-size", type=int, required=True)
    parser.add_argument("--test-size", type=int, required=True)
    parser.add_argument("--step-size", type=int, required=True)
    parser.add_argument("--holdout-size", type=int, required=True)
    parser.add_argument("--purge-ticks", type=int, default=0)
    parser.add_argument("--embargo-ticks", type=int, default=0)
    parser.add_argument("--target-units", type=float, default=1.0)
    parser.add_argument("--initial-cash", type=float, default=100_000.0)
    parser.add_argument("--max-spread", type=float, default=2.0)
    parser.add_argument("--slippage-bps", type=float, default=1.0)
    parser.add_argument("--commission-per-unit", type=float, default=0.0)
    parser.add_argument("--financing-per-unit-per-day", type=float, default=0.0)
    args = parser.parse_args()
    evaluation_config = EvaluationConfig(
        initial_cash=args.initial_cash,
        max_spread=args.max_spread,
        slippage_bps=args.slippage_bps,
        commission_per_unit=args.commission_per_unit,
        financing_per_unit_per_day=args.financing_per_unit_per_day,
    )
    report = evaluate_approved_csv(
        args.manifest_path,
        initial_train_size=args.initial_train_size,
        test_size=args.test_size,
        step_size=args.step_size,
        holdout_size=args.holdout_size,
        purge_ticks=args.purge_ticks,
        embargo_ticks=args.embargo_ticks,
        evaluation_config=evaluation_config,
        target_units=args.target_units,
    )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
