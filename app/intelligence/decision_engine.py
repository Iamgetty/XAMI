"""Integrated, causal XAUUSD decision engine (research/paper only).

This is a transparent rule-based prototype, not a trained predictor. Its score is
a ranking heuristic, not a calibrated probability of profit.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime
from dataclasses import dataclass
from math import isfinite
from typing import Literal

from app.models import Tick


Action = Literal["BUY", "SELL", "NO_TRADE"]


@dataclass(frozen=True)
class DecisionConfig:
    short_lookback: int = 8
    long_lookback: int = 60
    short_min_momentum_bps: float = 2.0
    long_min_momentum_bps: float = 8.0
    short_min_persistence: float = 0.625
    long_min_persistence: float = 0.60
    max_spread_bps: float = 20.0
    max_opposing_last_move_bps: float = 1.5

    def __post_init__(self) -> None:
        if self.short_lookback < 2 or self.long_lookback <= self.short_lookback:
            raise ValueError("long_lookback must exceed short_lookback >= 2")
        for name in ("short_min_momentum_bps", "long_min_momentum_bps",
                     "max_spread_bps", "max_opposing_last_move_bps"):
            value = getattr(self, name)
            if not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        for name in ("short_min_persistence", "long_min_persistence"):
            value = getattr(self, name)
            if not 0.5 <= value <= 1:
                raise ValueError(f"{name} must be between 0.5 and 1")


@dataclass(frozen=True)
class DecisionSnapshot:
    observed_at: datetime
    source: str
    action: Action
    reason: str
    score: float
    short_momentum_bps: float | None
    long_momentum_bps: float | None
    short_persistence: float | None
    long_persistence: float | None
    spread_bps: float
    regime: str
    ready: bool
    paper_only: Literal[True] = True


class IntegratedDecisionEngine:
    """Combines short-term trigger, long-term trend confirmation and risk vetoes.

    One instance must be used per provider/feed. It accepts strictly chronological
    XAUUSD quotes. It never sends orders or changes capital/exposure.
    """

    def __init__(self, config: DecisionConfig | None = None) -> None:
        self.config = config or DecisionConfig()
        self._ticks: deque[Tick] = deque(maxlen=self.config.long_lookback + 1)
        self._source: str | None = None
        self._last_timestamp = None

    @staticmethod
    def _measure(window: list[Tick]) -> tuple[float, float]:
        first, last = window[0].mid, window[-1].mid
        momentum = (last - first) / first * 10_000
        changes = [
            (window[i].mid - window[i - 1].mid) / window[i - 1].mid * 10_000
            for i in range(1, len(window))
        ]
        persistence = (
            (sum(v > 0 for v in changes) - sum(v < 0 for v in changes))
            / len(changes)
        )
        return momentum, persistence

    def update(self, tick: Tick) -> DecisionSnapshot:
        if tick.symbol != "XAUUSD":
            raise ValueError("only XAUUSD is supported")
        if self._source is None:
            self._source = tick.source
        elif tick.source != self._source:
            raise ValueError("one decision engine instance accepts one provider feed")
        if self._last_timestamp is not None and tick.timestamp <= self._last_timestamp:
            raise ValueError("quotes must be strictly chronological")
        self._last_timestamp = tick.timestamp
        self._ticks.append(tick)

        spread_bps = tick.spread / tick.mid * 10_000
        short_ready = len(self._ticks) >= self.config.short_lookback + 1
        long_ready = len(self._ticks) >= self.config.long_lookback + 1
        short_momentum = short_persistence = None
        long_momentum = long_persistence = None
        if short_ready:
            short_momentum, short_persistence = self._measure(
                list(self._ticks)[-(self.config.short_lookback + 1):]
            )
        if long_ready:
            long_momentum, long_persistence = self._measure(list(self._ticks))

        if not long_ready:
            return self._decision(tick, "NO_TRADE",
                "Warming up: long-horizon confirmation is not available.", 0.0,
                short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "UNKNOWN", False)

        assert short_momentum is not None and short_persistence is not None
        assert long_momentum is not None and long_persistence is not None

        if spread_bps > self.config.max_spread_bps:
            return self._decision(tick, "NO_TRADE", "Spread exceeds the configured limit.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "COSTLY", True)

        short_direction = 1 if short_momentum > 0 else -1 if short_momentum < 0 else 0
        long_direction = 1 if long_momentum > 0 else -1 if long_momentum < 0 else 0
        short_ok = (abs(short_momentum) >= self.config.short_min_momentum_bps
                    and abs(short_persistence) >= self.config.short_min_persistence
                    and short_direction * short_persistence > 0)
        long_ok = (abs(long_momentum) >= self.config.long_min_momentum_bps
                   and abs(long_persistence) >= self.config.long_min_persistence
                   and long_direction * long_persistence > 0)

        if not short_ok:
            reason = "Short-horizon movement lacks sufficient momentum or persistence."
            return self._decision(tick, "NO_TRADE", reason, 0.0,
                short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "RANGE_OR_WEAK", True)
        if short_direction != long_direction:
            return self._decision(tick, "NO_TRADE",
                "Short- and long-horizon directions conflict.", 0.0,
                short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "CONFLICTED", True)
        if not long_ok:
            return self._decision(tick, "NO_TRADE",
                "Long-horizon trend confirmation is insufficient.", 0.0,
                short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "UNCONFIRMED_TREND", True)

        # Last quote-to-quote move is a simple opposing-move warning, not acceleration or a reversal model.
        recent = list(self._ticks)
        last_move = ((recent[-1].mid - recent[-2].mid) / recent[-2].mid) * 10_000
        if last_move * short_direction < -self.config.max_opposing_last_move_bps:
            return self._decision(tick, "NO_TRADE",
                "Latest movement sharply opposes the candidate direction.", 0.0,
                short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "POSSIBLE_EXHAUSTION", True)

        strength = min(1.0, (
            min(abs(short_momentum) / (2 * self.config.short_min_momentum_bps), 1.0)
            + min(abs(long_momentum) / (2 * self.config.long_min_momentum_bps), 1.0)
            + abs(short_persistence) + abs(long_persistence)
        ) / 4)
        action: Action = "BUY" if short_direction > 0 else "SELL"
        return self._decision(tick, action,
            "Short-term movement and long-term trend agree; spread and persistence gates passed.",
            strength, short_momentum, long_momentum, short_persistence, long_persistence,
            spread_bps, "TRENDING_UP" if short_direction > 0 else "TRENDING_DOWN", True)

    @staticmethod
    def _decision(tick, action, reason, score, sm, lm, sp, lp, spread, regime, ready):
        return DecisionSnapshot(
            observed_at=tick.timestamp, source=tick.source, action=action,
            reason=reason, score=round(max(0.0, min(1.0, score)), 4),
            short_momentum_bps=sm, long_momentum_bps=lm,
            short_persistence=sp, long_persistence=lp,
            spread_bps=spread, regime=regime, ready=ready,
        )
