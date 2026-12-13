"""Cost-aware, event-driven XAUUSD paper backtest.

Signals are generated causally on quote i and can only enter on quote i+1.
Bid/ask are used for fills; additional costs are applied on both sides.
This module never submits orders and is not evidence of future profitability.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Iterable

from app.data.csv_ingest import iter_xauusd_csv
from app.data.provenance import DatasetManifest

from app.intelligence.decision_engine import IntegratedDecisionEngine
from app.models import Tick


@dataclass(frozen=True)
class BacktestConfig:
    holding_ticks: int = 10
    commission_bps_per_side: float = 0.0
    slippage_bps_per_side: float = 0.0
    financing_bps_per_tick: float = 0.0

    def __post_init__(self) -> None:
        if type(self.holding_ticks) is not int or self.holding_ticks < 1:
            raise ValueError("holding_ticks must be a positive integer")
        for name in (
            "commission_bps_per_side",
            "slippage_bps_per_side",
            "financing_bps_per_tick",
        ):
            value = getattr(self, name)
            if not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")


@dataclass(frozen=True)
class PaperTrade:
    side: str
    signal_timestamp: str
    entry_timestamp: str
    exit_timestamp: str
    entry_price: float
    exit_price: float
    holding_ticks: int
    gross_return_bps: float
    costs_bps: float
    net_return_bps: float


@dataclass(frozen=True)
class BacktestSummary:
    source: str | None
    quotes_seen: int
    directional_signals: int
    trades_closed: int
    trades_unclosed_at_end: int
    wins: int
    losses: int
    win_rate: float | None
    expectancy_bps: float | None
    profit_factor: float | None
    max_drawdown_pct: float
    compounded_return_pct: float
    total_costs_bps: float
    average_holding_ticks: float | None
    trades: tuple[PaperTrade, ...]
    assumptions: dict
    paper_only: bool = True

    def to_dict(self) -> dict:
        result = asdict(self)
        result["trades"] = [asdict(trade) for trade in self.trades]
        return result


@dataclass
class _OpenPosition:
    side: str
    signal_timestamp: str
    entry_timestamp: str
    entry_price: float
    raw_entry_price: float
    entry_index: int
    exit_index: int


def _utc_text(value) -> str:
    return value.isoformat().replace("+00:00", "Z")


def run_backtest(
    ticks: Iterable[Tick],
    *,
    config: BacktestConfig | None = None,
    engine: IntegratedDecisionEngine | None = None,
) -> BacktestSummary:
    """Evaluate non-overlapping, fixed-horizon paper trades on chronological quotes.

    A signal on quote i is filled no earlier than quote i+1. Longs enter at ask
    and exit at bid; shorts enter at bid and exit at ask. A final position without
    a complete holding horizon is excluded from closed-trade metrics and counted
    as unclosed rather than force-closed with a fabricated price.
    """
    cfg = config or BacktestConfig()
    decision_engine = engine or IntegratedDecisionEngine()
    trades: list[PaperTrade] = []
    position: _OpenPosition | None = None
    pending: tuple[str, str] | None = None
    source: str | None = None
    previous_timestamp = None
    quotes_seen = 0
    directional_signals = 0
    total_costs = 0.0
    cost_rate = (
        cfg.commission_bps_per_side + cfg.slippage_bps_per_side
    ) / 10_000.0

    for index, tick in enumerate(ticks):
        if tick.symbol != "XAUUSD":
            raise ValueError("only XAUUSD is supported")
        if source is None:
            source = tick.source
        elif tick.source != source:
            raise ValueError("a backtest must contain exactly one provider/feed")
        if previous_timestamp is not None and tick.timestamp <= previous_timestamp:
            raise ValueError("backtest quotes must be strictly chronological")
        previous_timestamp = tick.timestamp
        quotes_seen += 1

        decision = decision_engine.update(tick)

        # Close only after the configured number of subsequent quote observations.
        if position is not None and index >= position.exit_index:
            if position.side == "BUY":
                raw_exit_price = tick.bid
                exit_price = raw_exit_price * (1.0 - cost_rate)
                gross = (raw_exit_price - position.raw_entry_price) / position.raw_entry_price * 10_000
                net = (exit_price - position.entry_price) / position.entry_price * 10_000
            else:
                raw_exit_price = tick.ask
                exit_price = raw_exit_price * (1.0 + cost_rate)
                gross = (position.raw_entry_price - raw_exit_price) / position.raw_entry_price * 10_000
                net = (position.entry_price - exit_price) / position.entry_price * 10_000
            financing = (
                (position.exit_index - position.entry_index)
                * cfg.financing_bps_per_tick
            )
            net -= financing
            costs = max(0.0, gross - net)
            total_costs += costs
            trades.append(PaperTrade(
                side=position.side,
                signal_timestamp=position.signal_timestamp,
                entry_timestamp=position.entry_timestamp,
                exit_timestamp=_utc_text(tick.timestamp),
                entry_price=position.entry_price,
                exit_price=exit_price,
                holding_ticks=index - position.entry_index,
                gross_return_bps=gross,
                costs_bps=costs,
                net_return_bps=net,
            ))
            position = None

        # A signal from the prior quote enters at this quote, never at its signal quote.
        if position is None and pending is not None:
            side, signal_time = pending
            if side == "BUY":
                raw_entry_price = tick.ask
                entry_price = raw_entry_price * (1.0 + cost_rate)
            else:
                raw_entry_price = tick.bid
                entry_price = raw_entry_price * (1.0 - cost_rate)
            position = _OpenPosition(
                side=side,
                signal_timestamp=signal_time,
                entry_timestamp=_utc_text(tick.timestamp),
                entry_price=entry_price,
                raw_entry_price=raw_entry_price,
                entry_index=index,
                exit_index=index + cfg.holding_ticks,
            )
            pending = None

        if position is None and pending is None and decision.action in {"BUY", "SELL"}:
            directional_signals += 1
            pending = (decision.action, _utc_text(tick.timestamp))

    # A signal on the final quote cannot be filled. A position without a complete
    # horizon remains open and is excluded from realized performance.
    unclosed = 1 if position is not None else 0

    equity = peak = 1.0
    max_drawdown = 0.0
    for trade in trades:
        equity *= max(0.0, 1.0 + trade.net_return_bps / 10_000.0)
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)

    returns = [trade.net_return_bps for trade in trades]
    wins = sum(value > 0 for value in returns)
    losses = sum(value < 0 for value in returns)
    gross_wins = sum(value for value in returns if value > 0)
    gross_losses = -sum(value for value in returns if value < 0)
    profit_factor = (
        gross_wins / gross_losses if gross_losses > 0
        else None
    )
    return BacktestSummary(
        source=source,
        quotes_seen=quotes_seen,
        directional_signals=directional_signals,
        trades_closed=len(trades),
        trades_unclosed_at_end=unclosed,
        wins=wins,
        losses=losses,
        win_rate=(wins / len(trades) if trades else None),
        expectancy_bps=(sum(returns) / len(returns) if returns else None),
        profit_factor=profit_factor,
        max_drawdown_pct=max_drawdown * 100.0,
        compounded_return_pct=(equity - 1.0) * 100.0,
        total_costs_bps=total_costs,
        average_holding_ticks=(
            sum(trade.holding_ticks for trade in trades) / len(trades)
            if trades else None
        ),
        trades=tuple(trades),
        assumptions={
            "holding_ticks": cfg.holding_ticks,
            "commission_bps_per_side": cfg.commission_bps_per_side,
            "slippage_bps_per_side": cfg.slippage_bps_per_side,
            "financing_bps_per_tick": cfg.financing_bps_per_tick,
            "entry": "next quote; BUY at ask, SELL at bid",
            "exit": "holding horizon; BUY at bid, SELL at ask",
            "overlapping_positions": False,
            "unclosed_final_position": "excluded from realized metrics",
        },
    )


def backtest_csv(
    manifest_path: str | Path,
    *,
    config: BacktestConfig | None = None,
) -> BacktestSummary:
    """Run only against a hash-verified dataset explicitly approved for research."""
    manifest_file = Path(manifest_path).resolve()
    manifest = DatasetManifest.load(manifest_file)
    manifest.require_research_approval()
    manifest.verify_file(root=manifest_file.parent)
    dataset_file = (manifest_file.parent / manifest.source_file).resolve()
    expected_source = f"{manifest.provider}:{manifest.feed_id}"
    coverage_start = datetime.fromisoformat(manifest.coverage_start.replace("Z", "+00:00"))
    coverage_end = datetime.fromisoformat(manifest.coverage_end_exclusive.replace("Z", "+00:00"))

    def approved_ticks():
        for row in iter_xauusd_csv(dataset_file, default_source=expected_source):
            if row.tick is None:
                raise ValueError(f"invalid CSV quote at line {row.line_number}: {row.error}")
            tick = row.tick
            if tick.source != expected_source:
                raise ValueError("CSV row source differs from manifest provider/feed identity")
            if not coverage_start <= tick.timestamp < coverage_end:
                raise ValueError("CSV quote timestamp falls outside manifest coverage")
            yield tick

    return run_backtest(approved_ticks(), config=config)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cost-aware, paper-only XAUUSD backtest from an approved dataset manifest."
    )
    parser.add_argument("manifest_path", help="Research-approved dataset manifest JSON")
    parser.add_argument("--holding-ticks", type=int, default=10)
    parser.add_argument("--commission-bps-per-side", type=float, default=0.0)
    parser.add_argument("--slippage-bps-per-side", type=float, default=0.0)
    parser.add_argument("--financing-bps-per-tick", type=float, default=0.0)
    args = parser.parse_args()
    config = BacktestConfig(
        holding_ticks=args.holding_ticks,
        commission_bps_per_side=args.commission_bps_per_side,
        slippage_bps_per_side=args.slippage_bps_per_side,
        financing_bps_per_tick=args.financing_bps_per_tick,
    )
    result = backtest_csv(args.manifest_path, config=config)
    print(json.dumps(result.to_dict(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
