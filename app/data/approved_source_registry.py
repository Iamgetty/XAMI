"""Fail-closed supplier rights registry and ingestion boundary for gold feeds.

Provider adapters must preserve original payload bytes and normalize each event
into a provider-specific GoldMarketObservation. This module enforces the
approved supplier/feed/instrument/purpose scope before persistent archival.
It contains no network client and never invents supplier permissions.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Iterable, Literal, Protocol

from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import GoldMarketObservation, GoldMarketType, RightsStatus


PermittedPurpose = Literal[
    "archive", "replay", "research", "model_training",
    "cloud_processing", "commercial_use", "redistribution", "display",
]


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class ApprovedSourceGrant:
    """One explicit, time-bounded supplier grant for an exact feed scope."""

    provider: str
    feed_id: str
    market_type: GoldMarketType
    instruments: frozenset[str]
    permitted_purposes: frozenset[PermittedPurpose]
    rights_status: RightsStatus
    evidence_ref: str
    approved_at: datetime
    expires_at: datetime
    retention_days: int | None

    def __post_init__(self) -> None:
        for value, name in ((self.provider, "provider"), (self.feed_id, "feed_id"),
                            (self.evidence_ref, "evidence_ref")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if self.market_type not in ("broker_cfd", "spot_otc", "gold_future", "gold_etf"):
            raise ValueError("unsupported market_type")
        if not self.instruments or any(not isinstance(item, str) or not item.strip() for item in self.instruments):
            raise ValueError("an exact, non-empty instrument allowlist is required")
        if not self.permitted_purposes:
            raise ValueError("at least one explicitly approved purpose is required")
        allowed = {"archive", "replay", "research", "model_training", "cloud_processing",
                   "commercial_use", "redistribution", "display"}
        if not self.permitted_purposes <= allowed:
            raise ValueError("unknown permitted purpose")
        if self.rights_status not in ("research_approved", "commercial_approved"):
            raise ValueError("invalid rights_status")
        approved_at = _utc(self.approved_at, "approved_at")
        expires_at = _utc(self.expires_at, "expires_at")
        if expires_at <= approved_at:
            raise ValueError("expires_at must be later than approved_at")
        if self.retention_days is not None and (
            isinstance(self.retention_days, bool) or not isinstance(self.retention_days, int)
            or self.retention_days < 1
        ):
            raise ValueError("retention_days must be a positive integer or None for indefinite retention")
        object.__setattr__(self, "approved_at", approved_at)
        object.__setattr__(self, "expires_at", expires_at)


class SourceApprovalError(PermissionError):
    """Raised when a supplier grant does not authorize the requested use."""


class ApprovedSourceRegistry:
    """In-memory registry; production/staging persistence is a separate task."""

    def __init__(self, grants: Iterable[ApprovedSourceGrant] = ()) -> None:
        self._grants: dict[tuple[str, str, str], ApprovedSourceGrant] = {}
        for grant in grants:
            self.register(grant)

    def register(self, grant: ApprovedSourceGrant) -> None:
        if not isinstance(grant, ApprovedSourceGrant):
            raise TypeError("grant must be an ApprovedSourceGrant")
        key = (grant.provider.casefold(), grant.feed_id.casefold(), grant.market_type)
        if key in self._grants:
            raise ValueError("a grant already exists for this provider/feed/market type")
        self._grants[key] = grant

    def authorize(
        self, *, provider: str, feed_id: str, instrument: str,
        market_type: GoldMarketType, purpose: PermittedPurpose, at: datetime,
    ) -> ApprovedSourceGrant:
        at = _utc(at, "authorization time")
        key = (provider.casefold(), feed_id.casefold(), market_type)
        grant = self._grants.get(key)
        if grant is None:
            raise SourceApprovalError("no supplier grant exists for this exact provider/feed/market type")
        if instrument not in grant.instruments:
            raise SourceApprovalError("instrument is outside the supplier-approved allowlist")
        if purpose not in grant.permitted_purposes:
            raise SourceApprovalError(f"supplier grant does not permit {purpose}")
        if at < grant.approved_at or at >= grant.expires_at:
            raise SourceApprovalError("supplier grant is not active at the requested time")
        return grant


@dataclass(frozen=True, slots=True)
class ProviderEvent:
    observation: GoldMarketObservation
    payload: bytes
    content_type: str
    source_event_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.observation, GoldMarketObservation):
            raise TypeError("observation must be a GoldMarketObservation")
        if not isinstance(self.payload, bytes) or not self.payload:
            raise ValueError("original provider payload bytes are required")
        if not isinstance(self.content_type, str) or not self.content_type.strip():
            raise ValueError("content_type is required")


class CrossMarketProviderAdapter(Protocol):
    """Contract implemented by a supplier-specific adapter; no vendor assumed."""

    provider: str
    feed_id: str

    def fetch_events(self, *, since: datetime | None, limit: int) -> Iterable[ProviderEvent]: ...


class ApprovedSourceIngestionService:
    """Persist events only after exact supplier/feed/instrument rights checks."""

    def __init__(self, registry: ApprovedSourceRegistry, store: CrossMarketEventStore) -> None:
        self.registry = registry
        self.store = store

    def validate_archive(self, event: ProviderEvent, *, ingested_at: datetime) -> ApprovedSourceGrant:
        """Validate exact archive permission and event evidence without writing."""
        if not isinstance(event, ProviderEvent):
            raise TypeError("event must be a ProviderEvent")
        observation = event.observation
        grant = self.registry.authorize(
            provider=observation.provider, feed_id=observation.feed_id,
            instrument=observation.instrument, market_type=observation.market_type,
            purpose="archive", at=ingested_at,
        )
        if observation.rights_evidence_ref != grant.evidence_ref:
            raise SourceApprovalError("event rights evidence does not match the registered supplier grant")
        if observation.rights_status != grant.rights_status:
            raise SourceApprovalError("event rights status does not match the registered supplier grant")
        return grant

    def archive(self, event: ProviderEvent, *, ingested_at: datetime) -> int:
        grant = self.validate_archive(event, ingested_at=ingested_at)
        return self.store.append(
            event.observation, payload=event.payload, content_type=event.content_type,
            source_event_id=event.source_event_id,
            retention_expires_at=self.retention_deadline(grant, archived_at=ingested_at),
        )

    def archive_many(self, events: Iterable[tuple[ProviderEvent, datetime]]) -> tuple[int, ...]:
        """Rights-check a complete batch, then commit all rows atomically."""
        prepared = []
        for event, ingested_at in events:
            grant = self.validate_archive(event, ingested_at=ingested_at)
            prepared.append({
                "observation": event.observation, "payload": event.payload,
                "content_type": event.content_type, "source_event_id": event.source_event_id,
                "retention_expires_at": self.retention_deadline(grant, archived_at=ingested_at),
            })
        return self.store.append_many(prepared)

    def authorize_use(
        self, observation: GoldMarketObservation, *, purpose: PermittedPurpose, at: datetime,
    ) -> ApprovedSourceGrant:
        return self.registry.authorize(
            provider=observation.provider, feed_id=observation.feed_id,
            instrument=observation.instrument, market_type=observation.market_type,
            purpose=purpose, at=at,
        )

    @staticmethod
    def retention_deadline(grant: ApprovedSourceGrant, *, archived_at: datetime) -> datetime | None:
        """Return None for an explicitly approved indefinite-retention grant."""
        if grant.retention_days is None:
            return None
        return _utc(archived_at, "archived_at") + timedelta(days=grant.retention_days)


class SQLiteApprovedSourceRegistry(ApprovedSourceRegistry):
    """Restart-persistent, append-only supplier grant registry for staging."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self._grants = {}
        with sqlite3.connect(self.path, timeout=30.0) as db:
            db.execute('PRAGMA journal_mode = WAL')
            db.execute('PRAGMA synchronous = FULL')
            db.execute('''
                CREATE TABLE IF NOT EXISTS approved_source_grants (
                    provider TEXT NOT NULL, feed_id TEXT NOT NULL, market_type TEXT NOT NULL,
                    instruments_json TEXT NOT NULL, purposes_json TEXT NOT NULL,
                    rights_status TEXT NOT NULL, evidence_ref TEXT NOT NULL,
                    approved_at TEXT NOT NULL, expires_at TEXT NOT NULL, retention_days INTEGER NOT NULL,
                    PRIMARY KEY(provider, feed_id, market_type)
                )
            ''')
            db.execute('''CREATE TRIGGER IF NOT EXISTS approved_grants_no_update
                BEFORE UPDATE ON approved_source_grants
                BEGIN SELECT RAISE(ABORT, 'approved_source_grants is append-only'); END''')
            db.execute('''CREATE TRIGGER IF NOT EXISTS approved_grants_no_delete
                BEFORE DELETE ON approved_source_grants
                BEGIN SELECT RAISE(ABORT, 'approved_source_grants is append-only'); END''')
            rows = db.execute('SELECT * FROM approved_source_grants').fetchall()
        for row in rows:
            grant = ApprovedSourceGrant(
                provider=row[0], feed_id=row[1], market_type=row[2],
                instruments=frozenset(json.loads(row[3])),
                permitted_purposes=frozenset(json.loads(row[4])),
                rights_status=row[5], evidence_ref=row[6],
                approved_at=datetime.fromisoformat(row[7]),
                expires_at=datetime.fromisoformat(row[8]),
                # -1 is the on-disk sentinel for None; keep the existing NOT NULL schema compatible.
                retention_days=None if row[9] == -1 else row[9],
            )
            key = (grant.provider.casefold(), grant.feed_id.casefold(), grant.market_type)
            self._grants[key] = grant

    def register(self, grant: ApprovedSourceGrant) -> None:
        if not isinstance(grant, ApprovedSourceGrant):
            raise TypeError('grant must be an ApprovedSourceGrant')
        key = (grant.provider.casefold(), grant.feed_id.casefold(), grant.market_type)
        if key in self._grants:
            raise ValueError('a grant already exists for this provider/feed/market type')
        with sqlite3.connect(self.path, timeout=30.0) as db:
            db.execute('''
                INSERT INTO approved_source_grants VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                grant.provider, grant.feed_id, grant.market_type,
                json.dumps(sorted(grant.instruments)),
                json.dumps(sorted(grant.permitted_purposes)),
                grant.rights_status, grant.evidence_ref, grant.approved_at.isoformat(),
                grant.expires_at.isoformat(), -1 if grant.retention_days is None else grant.retention_days,
            ))
        self._grants[key] = grant