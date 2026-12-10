"""Bounded replay of archived XAUUSD events with durable checkpoints.

This service has no network transport. It replays only rights-approved events
already present in RawEventStore and provides at-least-once delivery semantics.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol

from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEvent, RawEventStore
from app.data.replay_checkpoints import ReplayCheckpoint, ReplayCheckpointStore


class QuoteNormalizer(Protocol):
    def normalize(self, payload: Mapping[str, Any]) -> NormalizedQuote: ...


@dataclass(frozen=True, slots=True)
class ReplayReport:
    consumer_id: str
    provider: str
    feed_id: str
    processed: int
    checkpoint: ReplayCheckpoint | None


class RawEventReplayService:
    """Replay one provider/feed in bounded batches and checkpoint each success.

    A failed event blocks advancement for that feed. This is deliberate:
    malformed, tampered or unnormalizable observations require explicit review
    rather than being silently skipped. A crash between ingest and checkpoint
    commit can replay an event, so this contract is at-least-once, not exactly-once.
    """

    def __init__(
        self,
        *,
        archive: RawEventStore,
        checkpoints: ReplayCheckpointStore,
        normalizer: QuoteNormalizer,
        aggregator: OneSecondAggregator,
        consumer_id: str,
        provider: str,
        feed_id: str,
        batch_size: int = 1_000,
    ) -> None:
        for value, name in (
            (consumer_id, "consumer_id"),
            (provider, "provider"),
            (feed_id, "feed_id"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        self.archive = archive
        self.checkpoints = checkpoints
        self.normalizer = normalizer
        self.aggregator = aggregator
        self.consumer_id = consumer_id
        self.provider = provider
        self.feed_id = feed_id
        self.batch_size = batch_size
        # The current aggregator is in-memory. A new service instance must
        # rebuild it from the archive; only this instance may use its cursor.
        self._session_cursor: tuple[datetime, int] | None = None

    def run(self, *, max_events: int | None = None) -> ReplayReport:
        if max_events is not None and (
            not isinstance(max_events, int) or isinstance(max_events, bool) or max_events < 0
        ):
            raise ValueError("max_events must be a non-negative integer or None")
        checkpoint = self.checkpoints.get(
            self.consumer_id, self.provider, self.feed_id
        )
        # Rebuild volatile aggregator state from the beginning after a process
        # restart. Checkpoints are durable progress evidence, not permission to
        # skip history when the downstream state itself is not durable.
        cursor_time, cursor_id = self._session_cursor or (None, 0)
        processed = 0

        for event in self.archive.iter_events_after(
            self.provider,
            self.feed_id,
            received_at=cursor_time,
            event_id=cursor_id,
            batch_size=self.batch_size,
        ):
            if max_events is not None and processed >= max_events:
                break
            self._process(event)
            event_cursor = (event.received_at, event.event_id)
            if checkpoint is None or event_cursor > (
                checkpoint.received_at, checkpoint.event_id
            ):
                checkpoint = self.checkpoints.save(
                    self.consumer_id,
                    self.provider,
                    self.feed_id,
                    received_at=event.received_at,
                    event_id=event.event_id,
                )
            self._session_cursor = event_cursor
            processed += 1

        return ReplayReport(
            consumer_id=self.consumer_id,
            provider=self.provider,
            feed_id=self.feed_id,
            processed=processed,
            checkpoint=checkpoint,
        )

    def _process(self, event: RawEvent) -> None:
        if event.provider != self.provider or event.feed_id != self.feed_id:
            raise ValueError("archived event identity differs from replay stream")
        if event.instrument != "XAUUSD":
            raise ValueError("archived event instrument is not XAUUSD")
        if event.rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("replay requires approved dataset rights")
        if not self.archive.verify_event(event.event_id):
            raise ValueError(f"raw event checksum verification failed: {event.event_id}")
        try:
            decoded = json.loads(event.payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"archived event {event.event_id} is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError(f"archived event {event.event_id} must contain a JSON object")

        quote = self.normalizer.normalize(decoded)
        if quote.provider != event.provider or quote.feed_id != event.feed_id:
            raise ValueError("normalized quote identity differs from archived feed")
        if quote.instrument != "XAUUSD":
            raise ValueError("normalized quote instrument must be exactly XAUUSD")
        if quote.received_at is None:
            raise ValueError("normalized quote must include received_at")
        if quote.received_at != event.received_at.astimezone(timezone.utc):
            raise ValueError("normalized receive timestamp differs from archived receive time")
        if event.source_timestamp is not None and quote.source_timestamp != event.source_timestamp:
            raise ValueError("normalized source timestamp differs from archived source timestamp")
        self.aggregator.ingest(quote)
