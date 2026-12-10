"""Raw-first, event-driven XAUUSD quote ingestion.

The caller supplies each provider message as the original bytes. The archive
append happens before decoding or normalization, so malformed messages remain
available for forensic review. This module does not own a network connection.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol

from app.data.bounded_quote_processor import BoundedQuoteProcessor
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import ApprovedRights, RawEventStore
from app.data.feed_health import FeedHealthMonitor


class Normalizer(Protocol):
    def normalize(self, payload: Mapping[str, Any]) -> NormalizedQuote: ...


@dataclass(frozen=True, slots=True)
class IngestedQuote:
    raw_event_id: int
    quote: NormalizedQuote


class RawFirstQuoteIngestor:
    """Archive exact bytes, then parse/normalize, then update event intelligence.

    Source timestamp is optional in the raw archive because it must not be
    extracted by parsing before the original bytes have been safely appended.
    Provider and feed identity are supplied by the transport boundary, not
    trusted from an unvalidated payload.
    """

    def __init__(
        self,
        *,
        archive: RawEventStore,
        normalizer: Normalizer,
        aggregator: OneSecondAggregator,
        provider: str,
        feed_id: str,
        market_type: str,
        rights_status: ApprovedRights,
        rights_evidence_ref: str,
        content_type: str = "application/json",
        processor: BoundedQuoteProcessor | None = None,
        health_monitor: FeedHealthMonitor | None = None,
    ) -> None:
        self.archive = archive
        self.normalizer = normalizer
        self.aggregator = aggregator
        self.provider = provider
        self.feed_id = feed_id
        self.market_type = market_type
        self.rights_status = rights_status
        self.rights_evidence_ref = rights_evidence_ref
        self.content_type = content_type
        if processor is not None and processor.aggregator is not aggregator:
            raise ValueError("processor must use the ingestor's aggregator")
        self.processor = processor
        self.health_monitor = health_monitor

    def ingest(self, raw_payload: bytes, *, received_at: datetime) -> IngestedQuote:
        """Persist bytes first; malformed/invalid payloads remain archived."""
        event_id = self.archive.append(
            provider=self.provider,
            feed_id=self.feed_id,
            instrument="XAUUSD",
            market_type=self.market_type,
            received_at=received_at,
            payload=raw_payload,
            rights_status=self.rights_status,
            rights_evidence_ref=self.rights_evidence_ref,
            content_type=self.content_type,
        )
        try:
            decoded = json.loads(raw_payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("raw event archived, but payload is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise ValueError("raw event archived, but JSON payload must be an object")

        quote = self.normalizer.normalize(decoded)
        if quote.provider != self.provider or quote.feed_id != self.feed_id:
            raise ValueError("normalized quote provider/feed identity differs from transport identity")
        if quote.instrument != "XAUUSD":
            raise ValueError("normalized quote instrument must be exactly XAUUSD")
        if quote.received_at is None:
            raise ValueError("normalized quote must include received_at")
        # Compare aware UTC datetimes directly; float timestamps can lose
        # precision near sub-millisecond boundaries on some platforms.
        if quote.received_at != received_at.astimezone(timezone.utc):
            raise ValueError("normalized quote receive time differs from transport receive time")
        if self.health_monitor is not None:
            self.health_monitor.observe(
                self.provider,
                self.feed_id,
                source_timestamp=quote.source_timestamp,
                received_at=received_at,
            )
        if self.processor is not None:
            self.processor.submit(quote)
        else:
            self.aggregator.ingest(quote)
        return IngestedQuote(raw_event_id=event_id, quote=quote)
