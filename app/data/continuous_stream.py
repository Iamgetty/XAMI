"""Coordinated offline XAUUSD stream pipeline.

The transport boundary pushes original provider bytes into this coordinator.
This module owns feed registration, raw-first ingestion, health observation,
bounded queueing and explicit draining. It does not open network connections,
create background threads or submit orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.data.bounded_quote_processor import BoundedQuoteProcessor, QueueStats

from app.data.event_ingestion import IngestedQuote, Normalizer, RawFirstQuoteIngestor
from app.data.feed_health import FeedHealthMonitor, FeedHealthSnapshot
from app.data.one_second_aggregator import OneSecondAggregator, QuoteSnapshot
from app.data.raw_event_store import ApprovedRights, RawEventStore


@dataclass(frozen=True, slots=True)
class FeedRegistration:
    provider: str
    feed_id: str
    market_type: str
    rights_status: ApprovedRights
    rights_evidence_ref: str


@dataclass(frozen=True, slots=True)
class StreamPipelineStats:
    registered_feeds: int
    queue: QueueStats


class ContinuousXAUUSDStream:
    """Bounded coordinator for multiple independently identified XAUUSD feeds.

    A caller supplies a provider-specific normalizer and the original message
    bytes. The raw archive write occurs before parsing. Health observation is
    performed after successful normalization but before queue submission, so a
    full downstream queue does not hide the fact that the provider delivered
    an otherwise valid observation. The raw message remains replayable.
    """

    def __init__(
        self,
        *,
        archive: RawEventStore,
        queue_capacity: int = 10_000,
        max_feeds: int = 32,
        aggregator: OneSecondAggregator | None = None,
        health_monitor: FeedHealthMonitor | None = None,
    ) -> None:
        if not isinstance(max_feeds, int) or isinstance(max_feeds, bool) or max_feeds < 1:
            raise ValueError("max_feeds must be a positive integer")
        self.archive = archive
        self.aggregator = aggregator or OneSecondAggregator()
        self.processor = BoundedQuoteProcessor(
            self.aggregator, capacity=queue_capacity
        )
        self.health = health_monitor or FeedHealthMonitor(max_feeds=max_feeds)
        self.max_feeds = max_feeds
        self._ingestors: dict[tuple[str, str], RawFirstQuoteIngestor] = {}

    def register_feed(
        self,
        *,
        provider: str,
        feed_id: str,
        normalizer: Normalizer,
        market_type: str,
        rights_status: ApprovedRights,
        rights_evidence_ref: str,
    ) -> FeedRegistration:
        key = self._key(provider, feed_id)
        if key in self._ingestors:
            raise ValueError("provider/feed is already registered")
        if len(self._ingestors) >= self.max_feeds:
            raise RuntimeError("stream feed capacity reached; no feed was evicted")

        # Register health state first. If its independent cap is lower than
        # this coordinator's cap, fail registration without creating ingestor.
        self.health.register_feed(provider, feed_id)
        ingestor = RawFirstQuoteIngestor(
            archive=self.archive,
            normalizer=normalizer,
            aggregator=self.aggregator,
            provider=provider,
            feed_id=feed_id,
            market_type=market_type,
            rights_status=rights_status,
            rights_evidence_ref=rights_evidence_ref,
            processor=self.processor,
            health_monitor=self.health,
        )
        self._ingestors[key] = ingestor
        return FeedRegistration(
            provider=provider,
            feed_id=feed_id,
            market_type=market_type,
            rights_status=rights_status,
            rights_evidence_ref=rights_evidence_ref,
        )

    def ingest(
        self,
        provider: str,
        feed_id: str,
        raw_payload: bytes,
        *,
        received_at: datetime,
    ) -> IngestedQuote:
        ingestor = self._ingestor(provider, feed_id)
        return ingestor.ingest(raw_payload, received_at=received_at)

    def process_pending(self, *, max_events: int | None = None) -> int:
        """Deterministically drain queued observations; no implicit timer exists."""
        return self.processor.drain(max_events=max_events)

    def queue_stats(self) -> QueueStats:
        return self.processor.stats()

    def stats(self) -> StreamPipelineStats:
        return StreamPipelineStats(
            registered_feeds=len(self._ingestors),
            queue=self.processor.stats(),
        )

    def feed_health(
        self, provider: str, feed_id: str, *, now: datetime
    ) -> FeedHealthSnapshot:
        self._ingestor(provider, feed_id)
        return self.health.snapshot(provider, feed_id, now=now)

    def snapshot(
        self,
        provider: str,
        feed_id: str,
        interval_start: datetime,
        *,
        created_at: datetime,
    ) -> QuoteSnapshot:
        self._ingestor(provider, feed_id)
        return self.aggregator.snapshot(
            provider, feed_id, interval_start, created_at=created_at
        )

    def mark_disconnected(
        self,
        provider: str,
        feed_id: str,
        *,
        observed_at: datetime,
    ) -> None:
        self._ingestor(provider, feed_id)
        self.health.mark_disconnected(
            provider, feed_id, observed_at=observed_at
        )

    def registered_feeds(self) -> tuple[tuple[str, str], ...]:
        return tuple(sorted(self._ingestors))

    def _ingestor(self, provider: str, feed_id: str) -> RawFirstQuoteIngestor:
        key = self._key(provider, feed_id)
        try:
            return self._ingestors[key]
        except KeyError as exc:
            raise KeyError("provider/feed must be registered before use") from exc

    @staticmethod
    def _key(provider: str, feed_id: str) -> tuple[str, str]:
        for value, name in ((provider, "provider"), (feed_id, "feed_id")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        return provider, feed_id
