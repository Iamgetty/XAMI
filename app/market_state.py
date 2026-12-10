from collections import deque
from statistics import pstdev

from .config import settings
from .models import MarketState, Tick


class MarketStateEstimator:
    """Transparent rolling baseline; not a trained or validated predictor."""

    def __init__(self):
        capacity = max(settings.volatility_window, settings.momentum_window) + 1
        self._mids: deque[float] = deque(maxlen=capacity)
        self._last_timestamp = None
        self._source: str | None = None

    def update(self, tick: Tick) -> MarketState:
        if self._source is None:
            self._source = tick.source
        elif tick.source != self._source:
            raise ValueError("market-state estimator accepts one provider stream at a time")

        if self._last_timestamp is not None and tick.timestamp <= self._last_timestamp:
            raise ValueError("ticks must arrive in strictly increasing timestamp order")

        self._last_timestamp = tick.timestamp
        self._mids.append(tick.mid)
        values = list(self._mids)
        ready = len(values) >= settings.min_ticks_for_analysis
        mid = tick.mid
        spread_bps = (tick.spread / mid) * 10_000 if mid else 0.0

        lookback = min(settings.momentum_window, len(values) - 1)
        if lookback > 0:
            start = values[-lookback - 1]
            momentum_bps = ((mid - start) / start) * 10_000 if start else 0.0
        else:
            momentum_bps = 0.0

        returns_bps = [
            ((values[i] - values[i - 1]) / values[i - 1]) * 10_000
            for i in range(1, len(values)) if values[i - 1] > 0
        ]
        volatility_bps = pstdev(returns_bps) if len(returns_bps) >= 2 else 0.0

        if not ready:
            direction, regime = "UNKNOWN", "UNKNOWN"
        else:
            threshold = settings.min_momentum_bps
            direction = (
                "UP" if momentum_bps > threshold else
                "DOWN" if momentum_bps < -threshold else
                "FLAT"
            )
            regime = (
                "HIGH_VOLATILITY" if volatility_bps >= settings.high_volatility_bps else
                "ACTIVE" if volatility_bps >= settings.active_volatility_bps else
                "CALM"
            )

        return MarketState(
            observed_at=tick.timestamp, mid=mid, spread=tick.spread,
            spread_bps=spread_bps, momentum_bps=momentum_bps,
            volatility_bps=volatility_bps, direction=direction,
            regime=regime, ready=ready,
        )
