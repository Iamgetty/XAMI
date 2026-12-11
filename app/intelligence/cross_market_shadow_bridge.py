"""Attach cross-market features to XAUUSD decisions without changing actions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone
from typing import Literal

from app.intelligence.cross_market_features import CrossMarketFeatureSnapshot
from app.intelligence.decision_engine import DecisionSnapshot


@dataclass(frozen=True, slots=True)
class ShadowEnrichedDecision:
    decision: DecisionSnapshot
    cross_market: CrossMarketFeatureSnapshot
    shadow_only: Literal[True] = True

    @property
    def action(self) -> str:
        return self.decision.action


class CrossMarketShadowDecisionBridge:
    """Expose time-aligned market context alongside the existing paper decision.

    This bridge is observational only. It never rewrites BUY/SELL/NO_TRADE,
    changes a score, or routes an order.
    """

    @staticmethod
    def attach(
        decision: DecisionSnapshot,
        cross_market: CrossMarketFeatureSnapshot,
    ) -> ShadowEnrichedDecision:
        if not isinstance(decision, DecisionSnapshot):
            raise TypeError("decision must be a DecisionSnapshot")
        if not isinstance(cross_market, CrossMarketFeatureSnapshot):
            raise TypeError("cross_market must be a CrossMarketFeatureSnapshot")
        decision_time = decision.observed_at
        if decision_time.tzinfo is None or decision_time.utcoffset() is None:
            raise ValueError("decision timestamp must be timezone-aware")
        if decision_time.astimezone(timezone.utc) != cross_market.event_time:
            raise ValueError("cross-market event time must match the XAUUSD decision timestamp")
        if cross_market.availability_time < cross_market.event_time:
            raise ValueError("cross-market availability cutoff cannot precede event time")
        if cross_market.diagnostic_only is not True:
            raise ValueError("only diagnostic cross-market features may be attached in shadow mode")
        return ShadowEnrichedDecision(decision=decision, cross_market=cross_market)
