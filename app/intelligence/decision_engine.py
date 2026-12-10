"""Integrated, causal XAUUSD decision engine (research/paper only).

This is a transparent rule-based prototype, not a trained predictor. Its score is
a ranking heuristic, not a calibrated probability of profit.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from dataclasses import asdict, dataclass
from math import isfinite
from statistics import fmean, pstdev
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
    max_opposing_acceleration_bps: float = 2.0

    def __post_init__(self) -> None:
        if self.short_lookback < 2 or self.long_lookback <= self.short_lookback:
            raise ValueError("long_lookback must exceed short_lookback >= 2")
        for name in ("short_min_momentum_bps", "long_min_momentum_bps",
                     "max_spread_bps", "max_opposing_last_move_bps",
                     "max_opposing_acceleration_bps"):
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
    acceleration_bps: float
    volatility_bps: float
    range_expansion: float
    structure: str
    reversal_risk: str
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

    def checkpoint_state(self) -> dict:
        """Export the causal rolling window needed to resume paper decisions."""
        return {
            "version": 1,
            "config": asdict(self.config),
            "source": self._source,
            "last_timestamp": self._last_timestamp.isoformat() if self._last_timestamp else None,
            "ticks": [tick.model_dump(mode="json") for tick in self._ticks],
        }

    def restore_checkpoint(self, state: dict) -> None:
        """Restore into a fresh engine after validating config, feed and chronology."""
        if self._ticks or self._source is not None or self._last_timestamp is not None:
            raise RuntimeError("engine checkpoint can only be restored into a fresh engine")
        if not isinstance(state, dict) or state.get("version") != 1:
            raise ValueError("unsupported decision-engine checkpoint version")
        if state.get("config") != asdict(self.config):
            raise ValueError("decision-engine checkpoint configuration mismatch")
        raw_ticks = state.get("ticks")
        if not isinstance(raw_ticks, list) or len(raw_ticks) > self.config.long_lookback + 1:
            raise ValueError("decision-engine checkpoint tick window is invalid")
        try:
            ticks = [Tick.model_validate(item) for item in raw_ticks]
        except Exception as exc:
            raise ValueError("decision-engine checkpoint contains an invalid tick") from exc
        source = state.get("source")
        if ticks:
            if not isinstance(source, str) or not source:
                raise ValueError("decision-engine checkpoint feed identity is missing")
            if any(tick.source != source for tick in ticks):
                raise ValueError("decision-engine checkpoint mixes provider feeds")
            if any(right.timestamp <= left.timestamp for left, right in zip(ticks, ticks[1:])):
                raise ValueError("decision-engine checkpoint ticks are not chronological")
            last_raw = state.get("last_timestamp")
            if not isinstance(last_raw, str):
                raise ValueError("decision-engine checkpoint cursor is missing")
            try:
                last_timestamp = datetime.fromisoformat(last_raw)
            except ValueError as exc:
                raise ValueError("decision-engine checkpoint cursor is invalid") from exc
            if last_timestamp.tzinfo is None or last_timestamp.utcoffset() is None:
                raise ValueError("decision-engine checkpoint cursor must be timezone-aware")
            if last_timestamp.astimezone(timezone.utc) != ticks[-1].timestamp:
                raise ValueError("decision-engine checkpoint cursor does not match final tick")
        else:
            if source is not None or state.get("last_timestamp") is not None:
                raise ValueError("empty decision-engine checkpoint has a non-empty cursor")
            last_timestamp = None
        self._ticks.extend(ticks)
        self._source = source
        self._last_timestamp = last_timestamp.astimezone(timezone.utc) if last_timestamp else None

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

        behaviour = self._behaviour_metrics()
        if behaviour["reversal_risk"] == "ELEVATED":
            return self._decision(tick, "NO_TRADE",
                "Causal acceleration sharply opposes the established movement; reversal risk is elevated.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "POSSIBLE_REVERSAL", True)

        # Last quote-to-quote move is a separate one-observation veto.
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

    def _behaviour_metrics(self) -> dict[str, float | str]:
        """Compute past-only movement, acceleration and volatility descriptors."""
        mids = [tick.mid for tick in self._ticks]
        returns = [
            (mids[index] - mids[index - 1]) / mids[index - 1] * 10_000
            for index in range(1, len(mids))
        ]
        acceleration = returns[-1] - returns[-2] if len(returns) >= 2 else 0.0
        volatility = pstdev(returns) if len(returns) >= 2 else 0.0
        mean_prior_move = fmean(abs(value) for value in returns[:-1]) if len(returns) > 1 else 0.0
        expansion = abs(returns[-1]) / mean_prior_move if mean_prior_move > 0 and returns else 0.0
        momentum = ((mids[-1] - mids[0]) / mids[0] * 10_000) if len(mids) > 1 else 0.0
        structure = ("HIGHER" if mids[-1] > mids[0] else
                     "LOWER" if mids[-1] < mids[0] else "RANGE") if mids else "UNKNOWN"
        reversal = ("ELEVATED" if momentum * acceleration < 0
                    and abs(acceleration) >= self.config.max_opposing_acceleration_bps
                    else "UNCONFIRMED")
        return {
            "acceleration_bps": acceleration,
            "volatility_bps": volatility,
            "range_expansion": expansion,
            "structure": structure,
            "reversal_risk": reversal,
        }

    def _decision(self, tick, action, reason, score, sm, lm, sp, lp, spread, regime, ready):
        behaviour = self._behaviour_metrics()
        return DecisionSnapshot(
            observed_at=tick.timestamp, source=tick.source, action=action,
            reason=reason, score=round(max(0.0, min(1.0, score)), 4),
            short_momentum_bps=sm, long_momentum_bps=lm,
            short_persistence=sp, long_persistence=lp,
            acceleration_bps=behaviour["acceleration_bps"],
            volatility_bps=behaviour["volatility_bps"],
            range_expansion=behaviour["range_expansion"],
            structure=behaviour["structure"],
            reversal_risk=behaviour["reversal_risk"],
            spread_bps=spread, regime=regime, ready=ready,
        )
