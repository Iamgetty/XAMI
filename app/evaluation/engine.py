"""Deterministic, bid/ask-aware event-driven evaluation for XAUUSD.

This module evaluates externally supplied target-position intents. It does not
generate signals, connect to a broker, or submit orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from statistics import fmean
from typing import Mapping, Sequence

from app.models import Tick


@dataclass(frozen=True)
class EvaluationConfig:
    initial_cash: float = 100_000.0
    latency_ticks: int = 1
    max_spread: float = float("inf")
    slippage_bps: float = 0.0
    commission_per_unit: float = 0.0
    financing_per_unit_per_day: float = 0.0
    max_units_per_fill: float = float("inf")
    liquidate_at_end: bool = True

    def __post_init__(self) -> None:
        numeric = (
            self.initial_cash, self.slippage_bps, self.commission_per_unit,
            self.financing_per_unit_per_day,
        )
        if any(not isfinite(x) for x in numeric):
            raise ValueError("configuration values must be finite")
        if self.initial_cash <= 0 or self.latency_ticks < 1:
            raise ValueError("initial_cash must be positive and latency_ticks at least one")
        if self.max_spread <= 0 or self.max_spread != self.max_spread or self.slippage_bps < 0:
            raise ValueError("max_spread must be positive and slippage non-negative")
        if self.commission_per_unit < 0 or self.financing_per_unit_per_day < 0:
            raise ValueError("cost assumptions cannot be negative")
        if self.max_units_per_fill <= 0 or self.max_units_per_fill != self.max_units_per_fill:
            raise ValueError("max_units_per_fill must be positive")


@dataclass(frozen=True)
class ClosedTrade:
    side: str
    quantity: float
    opened_at: datetime
    closed_at: datetime
    entry_price: float
    exit_price: float
    gross_pnl: float
    entry_commission: float
    exit_commission: float
    financing: float
    net_pnl: float


@dataclass(frozen=True)
class EvaluationResult:
    initial_cash: float
    final_equity: float
    net_pnl: float
    return_pct: float
    max_drawdown_pct: float
    closed_trades: tuple[ClosedTrade, ...]
    rejected_intents: int
    partial_fills: int
    fill_count: int
    commission_paid: float
    financing_paid: float
    slippage_bps_assumption: float
    latency_ticks: int
    equity_curve: tuple[tuple[datetime, float], ...]
    open_units: float
    unrealized_pnl: float

    @property
    def win_rate(self) -> float:
        if not self.closed_trades:
            return 0.0
        return sum(t.net_pnl > 0 for t in self.closed_trades) / len(self.closed_trades)

    @property
    def profit_factor(self) -> float:
        gains = sum(t.net_pnl for t in self.closed_trades if t.net_pnl > 0)
        losses = -sum(t.net_pnl for t in self.closed_trades if t.net_pnl < 0)
        if losses == 0:
            return float("inf") if gains > 0 else 0.0
        return gains / losses

    @property
    def expectancy_per_trade(self) -> float:
        if not self.closed_trades:
            return 0.0
        return fmean(t.net_pnl for t in self.closed_trades)


@dataclass
class _Position:
    signed_units: float = 0.0
    average_entry: float = 0.0
    opened_at: datetime | None = None
    entry_commission_per_unit: float = 0.0


@dataclass
class _PendingIntent:
    target_units: float
    eligible_index: int


class CostAwareEvaluator:
    """Replay target-position intents against chronological provider quotes.

    intents maps zero-based quote indexes to desired signed units: positive is
    long, negative is short, and zero is flat. A signal is executed no earlier
    than latency_ticks after its observation. Market buys pay ask; sells pay
    bid. Slippage is applied adversely. Large spreads reject the pending intent.
    A maximum fill size creates partial fills that remain pending for later
    quotes unless superseded by a newer intent.
    """

    def __init__(self, config: EvaluationConfig | None = None):
        self.config = config or EvaluationConfig()

    def run(self, ticks: Sequence[Tick], intents: Mapping[int, float]) -> EvaluationResult:
        if len(ticks) < 2:
            raise ValueError("at least two XAUUSD quotes are required")
        source = ticks[0].source
        previous_time = None
        for tick in ticks:
            if tick.symbol != "XAUUSD" or tick.source != source:
                raise ValueError("evaluation requires one XAUUSD provider stream")
            if previous_time is not None and tick.timestamp <= previous_time:
                raise ValueError("quotes must be strictly chronological")
            previous_time = tick.timestamp
        for index, target in intents.items():
            if not isinstance(index, int) or index < 0 or index >= len(ticks):
                raise ValueError("intent indexes must reference an available quote")
            if not isfinite(float(target)):
                raise ValueError("target units must be finite")

        cfg = self.config
        cash = cfg.initial_cash
        position = _Position()
        pending: _PendingIntent | None = None
        trades: list[ClosedTrade] = []
        equity_curve: list[tuple[datetime, float]] = []
        rejected = partials = fills = 0
        commission_total = financing_total = 0.0

        def execute(tick: Tick, target: float) -> None:
            nonlocal cash, position, fills, partials, commission_total, financing_total
            delta = target - position.signed_units
            if abs(delta) < 1e-12:
                return
            requested = abs(delta)
            quantity = min(requested, cfg.max_units_per_fill)
            if quantity + 1e-12 < requested:
                partials += 1
            direction = 1.0 if delta > 0 else -1.0
            raw_price = tick.ask if direction > 0 else tick.bid
            fill_price = raw_price * (1 + direction * cfg.slippage_bps / 10_000)
            commission = quantity * cfg.commission_per_unit
            cash -= commission
            commission_total += commission
            fills += 1

            old_units = position.signed_units
            if old_units != 0 and old_units * direction < 0:
                closing = min(abs(old_units), quantity)
                held_days = max(0.0, (tick.timestamp - position.opened_at).total_seconds() / 86400)
                financing = closing * cfg.financing_per_unit_per_day * held_days
                gross = (fill_price - position.average_entry) * closing * (1 if old_units > 0 else -1)
                entry_fee = closing * position.entry_commission_per_unit
                exit_fee = closing * cfg.commission_per_unit
                net = gross - entry_fee - exit_fee - financing
                cash += gross - financing
                financing_total += financing
                trades.append(ClosedTrade(
                    side="LONG" if old_units > 0 else "SHORT",
                    quantity=closing, opened_at=position.opened_at, closed_at=tick.timestamp,
                    entry_price=position.average_entry, exit_price=fill_price,
                    gross_pnl=gross, entry_commission=entry_fee,
                    exit_commission=exit_fee, financing=financing, net_pnl=net,
                ))
                remaining_old = abs(old_units) - closing
                residual = quantity - closing
                if remaining_old > 1e-12:
                    position.signed_units = (1 if old_units > 0 else -1) * remaining_old
                else:
                    position = _Position()
                if residual > 1e-12:
                    position = _Position(
                        signed_units=direction * residual, average_entry=fill_price,
                        opened_at=tick.timestamp,
                        entry_commission_per_unit=cfg.commission_per_unit,
                    )
            else:
                new_units = old_units + direction * quantity
                if old_units == 0:
                    position = _Position(
                        signed_units=new_units, average_entry=fill_price,
                        opened_at=tick.timestamp,
                        entry_commission_per_unit=cfg.commission_per_unit,
                    )
                else:
                    total = abs(old_units) + quantity
                    position.average_entry = (
                        position.average_entry * abs(old_units) + fill_price * quantity
                    ) / total
                    position.entry_commission_per_unit = (
                        position.entry_commission_per_unit * abs(old_units)
                        + cfg.commission_per_unit * quantity
                    ) / total
                    position.signed_units = new_units

        for index, tick in enumerate(ticks):
            if index in intents:
                pending = _PendingIntent(
                    target_units=float(intents[index]),
                    eligible_index=index + cfg.latency_ticks,
                )
            if pending is not None and index >= pending.eligible_index:
                if tick.spread > cfg.max_spread:
                    rejected += 1
                    pending = None
                else:
                    before = position.signed_units
                    execute(tick, pending.target_units)
                    if abs(position.signed_units - pending.target_units) < 1e-12:
                        pending = None
                    elif abs(position.signed_units - before) < 1e-12:
                        pending = None
            liquidation = tick.bid if position.signed_units > 0 else tick.ask
            unrealized = (
                (liquidation - position.average_entry) * position.signed_units
                if position.signed_units else 0.0
            )
            equity_curve.append((tick.timestamp, cash + unrealized))

        if cfg.liquidate_at_end and position.signed_units:
            last = ticks[-1]
            target = 0.0
            if last.spread <= cfg.max_spread:
                execute(last, target)
                liquidation = last.bid if position.signed_units > 0 else last.ask
                unrealized = (
                    (liquidation - position.average_entry) * position.signed_units
                    if position.signed_units else 0.0
                )
                equity_curve[-1] = (last.timestamp, cash + unrealized)

        last_tick = ticks[-1]
        liquidation_price = last_tick.bid if position.signed_units > 0 else last_tick.ask
        unrealized_pnl = (
            (liquidation_price - position.average_entry) * position.signed_units
            if position.signed_units else 0.0
        )
        final_equity = cash + unrealized_pnl
        equity_curve[-1] = (last_tick.timestamp, final_equity)
        peak = cfg.initial_cash
        max_drawdown = 0.0
        for _, equity in equity_curve:
            peak = max(peak, equity)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - equity) / peak)
        return EvaluationResult(
            initial_cash=cfg.initial_cash, final_equity=final_equity,
            net_pnl=final_equity - cfg.initial_cash,
            return_pct=(final_equity / cfg.initial_cash - 1) * 100,
            max_drawdown_pct=max_drawdown * 100,
            closed_trades=tuple(trades), rejected_intents=rejected,
            partial_fills=partials, fill_count=fills,
            commission_paid=commission_total, financing_paid=financing_total,
            slippage_bps_assumption=cfg.slippage_bps,
            latency_ticks=cfg.latency_ticks, equity_curve=tuple(equity_curve),
            open_units=position.signed_units, unrealized_pnl=unrealized_pnl,
        )
