from collections import deque
from dataclasses import dataclass
from datetime import datetime
from statistics import fmean, pstdev
from app.models import Tick


@dataclass(frozen=True)
class BehaviourSnapshot:
    observed_at: datetime
    source: str
    ready: bool
    direction: str
    momentum_bps: float
    acceleration_bps: float
    persistence: float
    volatility_bps: float
    range_expansion: float
    structure: str
    breakout: str
    breakout_level: float | None
    reversal_risk: str


class CausalBehaviourEngine:
    """Past-only movement descriptors and a causal breakout state machine."""

    def __init__(self, *, window=20, min_observations=8, acceptance_ticks=3,
                 breakout_buffer_bps=1.0):
        if window < 3 or min_observations < 3 or acceptance_ticks < 1:
            raise ValueError("window/min_observations/acceptance_ticks are too small")
        self.window = window
        self.min_observations = min_observations
        self.acceptance_ticks = acceptance_ticks
        self.breakout_buffer_bps = breakout_buffer_bps
        self._ticks = deque(maxlen=window + 1)
        self._source = None
        self._last_timestamp = None
        self._pending = None
        self._last_breakout = "NONE"

    def update(self, tick: Tick) -> BehaviourSnapshot:
        if self._source is None:
            self._source = tick.source
        elif tick.source != self._source:
            raise ValueError("behaviour engine accepts one provider stream at a time")
        if self._last_timestamp is not None and tick.timestamp <= self._last_timestamp:
            raise ValueError("ticks must arrive in strictly increasing timestamp order")

        prior = list(self._ticks)
        self._last_timestamp = tick.timestamp
        mid = tick.mid
        breakout_level = None
        breakout = "WARMING_UP"
        if len(prior) >= self.min_observations:
            prior_mids = [item.mid for item in prior[-self.window:]]
            high, low = max(prior_mids), min(prior_mids)
            buffer = mid * self.breakout_buffer_bps / 10_000
            created_now = False
            if self._pending is None:
                if mid > high + buffer:
                    self._pending = {"side": "UP", "level": high, "count": 0}
                    self._last_breakout = "CANDIDATE_UP"
                    created_now = True
                elif mid < low - buffer:
                    self._pending = {"side": "DOWN", "level": low, "count": 0}
                    self._last_breakout = "CANDIDATE_DOWN"
                    created_now = True
            if self._pending is not None:
                p = self._pending
                breakout_level = p["level"]
                beyond = mid > p["level"] if p["side"] == "UP" else mid < p["level"]
                if not created_now:
                    if beyond:
                        p["count"] += 1
                        if p["count"] >= self.acceptance_ticks:
                            self._last_breakout = f"ACCEPTED_{p['side']}"
                            self._pending = None
                    else:
                        self._last_breakout = f"REJECTED_{p['side']}"
                        self._pending = None
                breakout = self._last_breakout
            else:
                breakout = self._last_breakout

        self._ticks.append(tick)
        mids = [item.mid for item in self._ticks]
        returns = [((mids[i] - mids[i-1]) / mids[i-1]) * 10_000
                   for i in range(1, len(mids)) if mids[i-1] > 0]
        ready = len(returns) >= self.min_observations - 1
        momentum = ((mids[-1] - mids[0]) / mids[0]) * 10_000 if len(mids) > 1 else 0.0
        acceleration = returns[-1] - returns[-2] if len(returns) >= 2 else 0.0
        persistence = ((sum(v > 0 for v in returns) - sum(v < 0 for v in returns)) /
                       len(returns)) if returns else 0.0
        volatility = pstdev(returns) if len(returns) >= 2 else 0.0
        mean_move = fmean(abs(v) for v in returns[:-1]) if len(returns) > 1 else 0.0
        expansion = abs(returns[-1]) / mean_move if mean_move > 0 and returns else 0.0
        direction = "UP" if momentum > 0 else "DOWN" if momentum < 0 else "FLAT"
        structure = ("UNKNOWN" if len(mids) < 3 else
                     "HIGHER" if mids[-1] > mids[0] else
                     "LOWER" if mids[-1] < mids[0] else "RANGE")
        reversal = ("ELEVATED" if momentum * acceleration < 0 and acceleration != 0
                    else "UNCONFIRMED")
        if not ready:
            direction, structure, reversal = "UNKNOWN", "UNKNOWN", "UNKNOWN"
        return BehaviourSnapshot(tick.timestamp, tick.source, ready, direction, momentum,
                                 acceleration, persistence, volatility, expansion,
                                 structure, breakout, breakout_level, reversal)
