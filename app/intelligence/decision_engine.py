"""Integrated, causal XAUUSD decision engine (research/paper only).

This is a transparent rule-based prototype, not a trained predictor. Its score is
a ranking heuristic, not a calibrated probability of profit.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from dataclasses import asdict, dataclass
from math import isfinite
from typing import Literal

from app.models import Tick
from app.behavior.causal import CausalBehaviourEngine, BehaviourSnapshot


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
    max_range_expansion: float = 4.0
    min_shock_move_bps: float = 3.0
    reversal_confirmation_ticks: int = 3
    min_confirmed_reversal_bps: float = 2.0
    behaviour_window: int = 20
    behaviour_min_observations: int = 8
    breakout_acceptance_ticks: int = 3
    breakout_buffer_bps: float = 1.0

    def __post_init__(self) -> None:
        if self.short_lookback < 2 or self.long_lookback <= self.short_lookback:
            raise ValueError("long_lookback must exceed short_lookback >= 2")
        if self.behaviour_window < 3 or self.behaviour_min_observations < 3:
            raise ValueError("behaviour window and minimum observations must be at least three")
        if self.behaviour_min_observations > self.behaviour_window:
            raise ValueError("behaviour minimum observations cannot exceed its window")
        if self.breakout_acceptance_ticks < 1:
            raise ValueError("breakout_acceptance_ticks must be positive")
        if self.reversal_confirmation_ticks < 2:
            raise ValueError("reversal_confirmation_ticks must be at least two")
        if not isfinite(self.breakout_buffer_bps) or self.breakout_buffer_bps < 0:
            raise ValueError("breakout_buffer_bps must be finite and non-negative")
        for name in ("short_min_momentum_bps", "long_min_momentum_bps",
                     "max_spread_bps", "max_opposing_last_move_bps",
                     "max_opposing_acceleration_bps", "max_range_expansion",
                     "min_shock_move_bps", "min_confirmed_reversal_bps"):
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
    breakout: str
    breakout_level: float | None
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
        self._last_behaviour: BehaviourSnapshot | None = None
        self._behaviour = CausalBehaviourEngine(
            window=self.config.behaviour_window,
            min_observations=self.config.behaviour_min_observations,
            acceptance_ticks=self.config.breakout_acceptance_ticks,
            breakout_buffer_bps=self.config.breakout_buffer_bps,
        )

    def checkpoint_state(self) -> dict:
        """Export the causal rolling window needed to resume paper decisions."""
        return {
            "version": 2,
            "config": asdict(self.config),
            "source": self._source,
            "last_timestamp": self._last_timestamp.isoformat() if self._last_timestamp else None,
            "ticks": [tick.model_dump(mode="json") for tick in self._ticks],
            "behaviour_state": self._behaviour.checkpoint_state(),
        }

    def restore_checkpoint(self, state: dict) -> None:
        """Restore into a fresh engine after validating config, feed and chronology."""
        if self._ticks or self._source is not None or self._last_timestamp is not None:
            raise RuntimeError("engine checkpoint can only be restored into a fresh engine")
        if not isinstance(state, dict) or state.get("version") != 2:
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
        behaviour_state = state.get("behaviour_state")
        if not isinstance(behaviour_state, dict):
            raise ValueError("decision-engine checkpoint behaviour state is missing")
        candidate = CausalBehaviourEngine(window=self.config.behaviour_window, min_observations=self.config.behaviour_min_observations, acceptance_ticks=self.config.breakout_acceptance_ticks, breakout_buffer_bps=self.config.breakout_buffer_bps)
        candidate.restore_checkpoint(behaviour_state)
        if ticks and candidate._last_timestamp != ticks[-1].timestamp:
            raise ValueError("decision-engine checkpoint behaviour cursor mismatch")
        if not ticks and candidate._last_timestamp is not None:
            raise ValueError("empty decision-engine checkpoint has behaviour observations")
        self._ticks.extend(ticks)
        self._behaviour = candidate
        self._last_behaviour = candidate.current_snapshot()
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
        behaviour = self._behaviour.update(tick)
        self._last_behaviour = behaviour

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

        # Require a run of consecutive opposing observations plus a minimum
        # cumulative reversal before labelling a sustained reversal. This is
        # distinct from the single-observation shock/exhaustion guards below.
        reversal_ticks = list(self._ticks)[-(self.config.reversal_confirmation_ticks + 1):]
        if long_direction and len(reversal_ticks) == self.config.reversal_confirmation_ticks + 1:
            reversal_returns = [
                (reversal_ticks[i].mid - reversal_ticks[i - 1].mid)
                / reversal_ticks[i - 1].mid * 10_000
                for i in range(1, len(reversal_ticks))
            ]
            cumulative_reversal_bps = (
                (reversal_ticks[-1].mid - reversal_ticks[0].mid)
                / reversal_ticks[0].mid * 10_000
            )
            if (all(move * long_direction < 0 for move in reversal_returns)
                    and abs(cumulative_reversal_bps) >= self.config.min_confirmed_reversal_bps):
                return self._decision(tick, "NO_TRADE",
                    "Consecutive opposing observations confirm a sustained counter-move; waiting for a new trend structure.",
                    0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                    spread_bps, "CONFIRMED_REVERSAL", True, behaviour)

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

        # Avoid entering on an unusually large single-observation move.
        # Expansion is measured against prior absolute quote returns in the
        # causal behaviour window; the absolute floor avoids tiny-denominator
        # spikes when the preceding market was nearly motionless.
        recent = list(self._ticks)
        last_move_bps = ((recent[-1].mid - recent[-2].mid) / recent[-2].mid) * 10_000
        if (abs(last_move_bps) >= self.config.min_shock_move_bps
                and behaviour.range_expansion >= self.config.max_range_expansion):
            return self._decision(tick, "NO_TRADE",
                "Latest quote move is unusually large relative to recent movement; waiting for conditions to normalize.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "VOLATILITY_SHOCK", True, behaviour)

        if behaviour.momentum_bps * behaviour.acceleration_bps < 0 and abs(behaviour.acceleration_bps) >= self.config.max_opposing_acceleration_bps:
            return self._decision(tick, "NO_TRADE",
                "Causal acceleration sharply opposes the established movement; reversal risk is elevated.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "POSSIBLE_REVERSAL", True)

        if behaviour.breakout.startswith("CANDIDATE_"):
            return self._decision(tick, "NO_TRADE",
                "Breakout is only a candidate; waiting for subsequent quote confirmation.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "BREAKOUT_PENDING", True, behaviour)
        if behaviour.breakout.startswith("REJECTED_"):
            return self._decision(tick, "NO_TRADE",
                "A prior breakout attempt was rejected; waiting for a fresh confirmed structure.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "FALSE_BREAKOUT", True, behaviour)
        if behaviour.breakout == "ACCEPTED_UP" and short_direction < 0:
            return self._decision(tick, "NO_TRADE",
                "Confirmed upside breakout conflicts with the short-horizon candidate.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "BREAKOUT_CONFLICT", True, behaviour)
        if behaviour.breakout == "ACCEPTED_DOWN" and short_direction > 0:
            return self._decision(tick, "NO_TRADE",
                "Confirmed downside breakout conflicts with the short-horizon candidate.",
                0.0, short_momentum, long_momentum, short_persistence, long_persistence,
                spread_bps, "BREAKOUT_CONFLICT", True, behaviour)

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
            spread_bps, "TRENDING_UP" if short_direction > 0 else "TRENDING_DOWN", True, behaviour)

    def _decision(self, tick, action, reason, score, sm, lm, sp, lp, spread, regime, ready,
                  behaviour: BehaviourSnapshot | None = None):
        behaviour = behaviour or self._last_behaviour
        if behaviour is None:
            raise RuntimeError("behaviour snapshot is unavailable before the first quote")
        return DecisionSnapshot(
            observed_at=tick.timestamp, source=tick.source, action=action,
            reason=reason, score=round(max(0.0, min(1.0, score)), 4),
            short_momentum_bps=sm, long_momentum_bps=lm,
            short_persistence=sp, long_persistence=lp,
            acceleration_bps=behaviour.acceleration_bps,
            volatility_bps=behaviour.volatility_bps,
            range_expansion=behaviour.range_expansion,
            structure=behaviour.structure,
            reversal_risk=behaviour.reversal_risk,
            breakout=behaviour.breakout,
            breakout_level=behaviour.breakout_level,
            spread_bps=spread, regime=regime, ready=ready,
        )
