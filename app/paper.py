from dataclasses import dataclass

from .models import SignalDecision, Tick


@dataclass
class PaperPosition:
    side: str
    entry_price: float
    opened_at: str


class PaperBroker:
    """Decision audit log only; does not model fills or submit broker orders."""

    def __init__(self):
        self.position: PaperPosition | None = None
        self.events: list[dict] = []

    def record_decision(self, decision: SignalDecision, tick: Tick) -> dict:
        event = {
            "timestamp": tick.timestamp.isoformat(),
            "symbol": "XAUUSD",
            "decision": decision.action,
            "reason": decision.reason,
            "paper_only": True,
            "execution_status": "NOT_EXECUTED",
            "note": "Signal recorded only; no fill or P&L is inferred in M1.",
        }
        self.events.append(event)
        return event
