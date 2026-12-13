"""Rights-gated quote-to-intelligence vertical slice.

The transport/provider adapter remains external. This component accepts an already
normalized XAUUSD quote plus its exact original payload bytes, archives the bytes,
measures delivery health, and only then updates the causal paper engine.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta

from app.data.feed_health import FeedHealthMonitor, FeedHealthSnapshot, FeedHealthStatus
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore
from app.intelligence.decision_engine import DecisionSnapshot, IntegratedDecisionEngine


@dataclass(frozen=True, slots=True)
class QuotePipelineSnapshot:
    raw_event_id: int
    health: FeedHealthSnapshot
    decision: DecisionSnapshot


class QuoteIntelligencePipeline:
    """Connect raw archival, delivery-health vetoes and the paper decision engine.

    Instantiate one pipeline per provider/feed. No network transport, credentials,
    order routing or live execution are included.
    """

    def __init__(
        self,
        *,
        provider: str,
        feed_id: str,
        market_type: str,
        raw_store: RawEventStore,
        rights_status: str,
        rights_evidence_ref: str,
        health_monitor: FeedHealthMonitor | None = None,
        decision_engine: IntegratedDecisionEngine | None = None,
        max_decision_latency: timedelta = timedelta(seconds=1),
    ) -> None:
        if not provider.strip() or not feed_id.strip():
            raise ValueError("provider and feed_id are required")
        if max_decision_latency < timedelta(0):
            raise ValueError("max_decision_latency must be non-negative")
        self.provider = provider
        self.feed_id = feed_id
        self.market_type = market_type
        self.raw_store = raw_store
        self.rights_status = rights_status
        self.rights_evidence_ref = rights_evidence_ref
        self.health = health_monitor or FeedHealthMonitor()
        self.health.register_feed(provider, feed_id)
        self.engine = decision_engine or IntegratedDecisionEngine()
        self.max_decision_latency = max_decision_latency

    def ingest(self, quote: NormalizedQuote, *, raw_payload: bytes) -> QuotePipelineSnapshot:
        """Archive the exact event, assess feed health, then produce a paper decision."""
        if quote.provider != self.provider or quote.feed_id != self.feed_id:
            raise ValueError("quote provider/feed identity does not match this pipeline")
        if quote.received_at is None:
            raise ValueError("received_at is required for live-ingestion health measurement")

        # Preserve original bytes before deriving any intelligence from the quote.
        event_id = self.raw_store.append(
            provider=self.provider,
            feed_id=self.feed_id,
            instrument=quote.instrument,
            market_type=self.market_type,
            source_timestamp=quote.source_timestamp,
            received_at=quote.received_at,
            content_type="application/json",
            payload=raw_payload,
            rights_status=self.rights_status,
            rights_evidence_ref=self.rights_evidence_ref,
            source_event_id=None,
        )

        health = self.health.observe(
            self.provider,
            self.feed_id,
            source_timestamp=quote.source_timestamp,
            received_at=quote.received_at,
        )
        decision = self.engine.update(quote.to_tick())

        # Fail closed: degraded, stale, disconnected or recovering data cannot
        # produce a directional decision. The underlying observation remains archived.
        if health.status is not FeedHealthStatus.HEALTHY:
            decision = replace(
                decision,
                action="NO_TRADE",
                reason=f"Feed-health veto ({health.status.value}): "
                       f"{health.last_issue or 'feed is not healthy'}.",
                score=0.0,
            )
        elif health.last_delivery_latency is None:
            decision = replace(
                decision,
                action="NO_TRADE",
                reason="Feed-health veto: provider source clock is not aligned; delivery latency is unknown.",
                score=0.0,
            )
        elif health.last_delivery_latency > self.max_decision_latency:
            decision = replace(
                decision,
                action="NO_TRADE",
                reason="Feed-health veto: delivery latency exceeds decision limit.",
                score=0.0,
            )

        return QuotePipelineSnapshot(raw_event_id=event_id, health=health, decision=decision)
