from collections import deque
from dataclasses import asdict, dataclass
from statistics import pstdev

from app.models import Tick


@dataclass(frozen=True)
class MovementFeatures:
    timestamp: str
    source: str
    mid: float
    spread_bps: float
    return_1_tick_bps: float | None
    return_5_tick_bps: float | None
    return_20_tick_bps: float | None
    return_60_tick_bps: float | None
    realized_vol_20_bps: float | None

    def to_dict(self) -> dict:
        return asdict(self)


class MultiHorizonFeatureEngine:
    """Causal tick-count features; each snapshot uses current and past ticks only."""

    HORIZONS = (1, 5, 20, 60)

    def __init__(self):
        self._mids: deque[float] = deque(maxlen=61)
        self._returns: deque[float] = deque(maxlen=20)
        self._last_timestamp = None
        self._source = None

    def update(self, tick: Tick) -> MovementFeatures:
        if self._source is None:
            self._source = tick.source
        elif tick.source != self._source:
            raise ValueError("feature engine accepts one source stream at a time")
        if self._last_timestamp is not None and tick.timestamp <= self._last_timestamp:
            raise ValueError("ticks must be strictly chronological")

        previous = self._mids[-1] if self._mids else None
        if previous is not None:
            self._returns.append(((tick.mid - previous) / previous) * 10_000)
        self._mids.append(tick.mid)
        self._last_timestamp = tick.timestamp

        values = list(self._mids)
        returns = {}
        for horizon in self.HORIZONS:
            returns[horizon] = (
                ((tick.mid - values[-horizon - 1]) / values[-horizon - 1]) * 10_000
                if len(values) > horizon else None
            )

        vol = pstdev(self._returns) if len(self._returns) >= 2 else None
        return MovementFeatures(
            timestamp=tick.timestamp.isoformat(), source=tick.source, mid=tick.mid,
            spread_bps=(tick.spread / tick.mid) * 10_000,
            return_1_tick_bps=returns[1], return_5_tick_bps=returns[5],
            return_20_tick_bps=returns[20], return_60_tick_bps=returns[60],
            realized_vol_20_bps=vol,
        )
