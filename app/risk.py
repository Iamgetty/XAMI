from datetime import datetime, timezone

from .config import settings
from .models import MarketState, SignalDecision


class RiskGate:
    """Conservative signal veto layer. It cannot guarantee against losses."""

    def approve_candidate(self, state: MarketState) -> SignalDecision:
        now = datetime.now(timezone.utc)
        if not state.ready:
            return self._reject(now, "Insufficient observations; waiting for data.")
        if state.spread_bps > settings.max_spread_bps:
            return self._reject(now, "Spread exceeds the configured research threshold.")
        if state.regime == "HIGH_VOLATILITY":
            return self._reject(now, "High-volatility regime; baseline strategy stands aside.")
        if state.direction == "UP":
            return SignalDecision(
                decision_at=now, action="BUY",
                reason="Baseline upward-momentum candidate; paper mode only.",
                confidence=0.50,
            )
        if state.direction == "DOWN":
            return SignalDecision(
                decision_at=now, action="SELL",
                reason="Baseline downward-momentum candidate; paper mode only.",
                confidence=0.50,
            )
        return self._reject(now, "No sufficiently clear directional movement.")

    @staticmethod
    def _reject(now: datetime, reason: str) -> SignalDecision:
        return SignalDecision(
            decision_at=now, action="NO_TRADE", reason=reason, confidence=0.0
        )
