"""Run TickFeed collection through the rights-checked archive before checkpoint ack."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from app.data.approved_source_registry import ApprovedSourceIngestionService
from app.data.tickfeed_collector import TickFeedIncrementalCollector, TickFeedPollResult


@dataclass(frozen=True, slots=True)
class TickFeedArchiveResult:
    poll: TickFeedPollResult
    archived_event_ids: tuple[int, ...]


class TickFeedArchivePipeline:
    """Collect, rights-check and archive events, then durably acknowledge progress.

    If any archive operation fails, the checkpoint is not advanced and the same
    pending poll remains available for retry. The archive path is at-least-once:
    a crash after some inserts but before acknowledgement can replay those events.
    """

    def __init__(
        self,
        collector: TickFeedIncrementalCollector,
        ingestion: ApprovedSourceIngestionService,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if collector.checkpoint_store is None:
            raise ValueError("collector must have a durable checkpoint store")
        if not callable(getattr(ingestion, "archive", None)):
            raise TypeError("ingestion must provide the approved archive method")
        self.collector = collector
        self.ingestion = ingestion
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def collect_and_archive_once(
        self, *, end_time: datetime | None = None
    ) -> TickFeedArchiveResult:
        pending = self.collector.pending_result
        poll = pending if pending is not None else self.collector.poll_once(end_time=end_time)
        archived_ids: list[int] = []
        for event in poll.events:
            archived_ids.append(self.ingestion.archive(event, ingested_at=self._clock()))
        self.collector.acknowledge_archived(poll)
        return TickFeedArchiveResult(poll=poll, archived_event_ids=tuple(archived_ids))
