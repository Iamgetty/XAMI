"""Deterministic reconstruction of XAUUSD feed state from the raw archive.

Replay is intentionally performed into a fresh aggregator. A caller must not
mix replay with already-live state: rebuilding from the immutable event log is
the recovery boundary. Events are traversed in archive append order, not sorted
by provider timestamps, so out-of-order delivery remains observable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol, Any, Mapping

from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEvent, RawEventStore


class QuoteNormalizer(Protocol):
    def normalize(self, payload: Mapping[str, Any]) -> NormalizedQuote: ...


@dataclass(frozen=True, slots=True)
class ReplayReport:
    provider: str
    feed_id: str
    archived_events: int
    restored_quotes: int
    rejected_event_ids: tuple[int, ...]
    last_event_id: int | None

    @property
    def rejected_events(self) -> int:
        return len(self.rejected_event_ids)


def _restore_event(
    event: RawEvent, normalizer: QuoteNormalizer
) -> NormalizedQuote:
    import hashlib

    if hashlib.sha256(event.payload).hexdigest() != event.sha256:
        raise ValueError("raw payload checksum mismatch")
    if event.rights_status not in ("research_approved", "commercial_approved"):
        raise PermissionError("archived event no longer has approved rights")
    decoded = json.loads(event.payload)
    if not isinstance(decoded, dict):
        raise ValueError("archived JSON payload must be an object")
    quote = normalizer.normalize(decoded)
    if quote.provider != event.provider or quote.feed_id != event.feed_id:
        raise ValueError("replayed quote provider/feed identity mismatch")
    if quote.instrument != "XAUUSD" or event.instrument != "XAUUSD":
        raise ValueError("replay accepts only exact XAUUSD spot quote identity")
    if quote.received_at is None or quote.received_at != event.received_at:
        raise ValueError("replayed quote receive timestamp differs from archive")
    return quote


def replay_feed(
    archive: RawEventStore,
    *,
    provider: str,
    feed_id: str,
    normalizer: QuoteNormalizer,
    aggregator: OneSecondAggregator,
    batch_size: int = 1_000,
) -> ReplayReport:
    """Rebuild one provider/feed into a fresh aggregator from verified raw bytes.

    Invalid or tampered rows are not deleted or rewritten. Their event IDs are
    reported and replay continues, allowing an operator to inspect the source.
    The supplied aggregator should be new and dedicated to this recovery pass.
    """
    archived = restored = 0
    rejected: list[int] = []
    last_event_id: int | None = None

    for event in archive.iter_events_in_append_order(
        provider, feed_id, batch_size=batch_size
    ):
        archived += 1
        last_event_id = event.event_id
        try:
            quote = _restore_event(event, normalizer)
            aggregator.ingest(quote)
            restored += 1
        except Exception:
            # Preserve fail-closed behavior per event while retaining the
            # original archive. Report IDs, not payloads or sensitive data.
            rejected.append(event.event_id)

    return ReplayReport(
        provider=provider,
        feed_id=feed_id,
        archived_events=archived,
        restored_quotes=restored,
        rejected_event_ids=tuple(rejected),
        last_event_id=last_event_id,
    )
