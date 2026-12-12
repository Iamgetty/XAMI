from datetime import datetime, timedelta, timezone

import pytest

from app.data.approved_source_registry import (
    ApprovedSourceGrant, ApprovedSourceIngestionService, ApprovedSourceRegistry,
    ProviderEvent, SourceApprovalError, SQLiteApprovedSourceRegistry,
)
from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import GoldMarketObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def grant(**overrides):
    values = dict(
        provider="approved-vendor", feed_id="gold-ticks", market_type="broker_cfd",
        instruments=frozenset({"XAUUSD"}),
        permitted_purposes=frozenset({"archive", "replay", "research", "model_training", "cloud_processing"}),
        rights_status="research_approved", evidence_ref="supplier-approval-ref-001",
        approved_at=T0, expires_at=T0 + timedelta(days=30), retention_days=14,
    )
    values.update(overrides)
    return ApprovedSourceGrant(**values)


def event(**overrides):
    values = dict(
        provider="approved-vendor", feed_id="gold-ticks", instrument="XAUUSD",
        market_type="broker_cfd", source_timestamp=T0, received_at=T0 + timedelta(milliseconds=25),
        bid="2000.00", ask="2000.10", currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="supplier-approval-ref-001",
    )
    values.update(overrides)
    observation = GoldMarketObservation(**values)
    return ProviderEvent(observation, b'{"bid":"2000.00","ask":"2000.10"}', "application/json", "event-1")


def service(tmp_path, source_grant=None):
    registry = ApprovedSourceRegistry([source_grant or grant()])
    store = CrossMarketEventStore(tmp_path / "approved-ingest.sqlite")
    return ApprovedSourceIngestionService(registry, store), store


def test_archive_requires_exact_registered_grant_and_preserves_original_payload(tmp_path):
    ingestor, store = service(tmp_path)
    provider_event = event()
    event_id = ingestor.archive(provider_event, ingested_at=T0 + timedelta(seconds=1))
    stored, = list(store.iter_events_after_id("approved-vendor", "gold-ticks"))
    assert stored.event_id == event_id
    assert stored.payload == provider_event.payload
    assert stored.source_event_id == "event-1"
    assert stored.observation.rights_evidence_ref == "supplier-approval-ref-001"
    assert stored.retention_expires_at == T0 + timedelta(seconds=1, days=14)


def test_unregistered_supplier_feed_or_market_type_fails_closed(tmp_path):
    ingestor, _ = service(tmp_path)
    with pytest.raises(SourceApprovalError, match="no supplier grant"):
        ingestor.archive(event(provider="unapproved-vendor"), ingested_at=T0 + timedelta(seconds=1))
    with pytest.raises(SourceApprovalError, match="no supplier grant"):
        ingestor.archive(event(feed_id="unapproved-feed"), ingested_at=T0 + timedelta(seconds=1))
    with pytest.raises(SourceApprovalError, match="no supplier grant"):
        ingestor.archive(event(market_type="spot_otc"), ingested_at=T0 + timedelta(seconds=1))


def test_instrument_allowlist_is_exact_and_rejects_other_symbols(tmp_path):
    ingestor, _ = service(tmp_path)
    with pytest.raises(SourceApprovalError, match="allowlist"):
        ingestor.archive(event(instrument="XAUUSDm"), ingested_at=T0 + timedelta(seconds=1))


def test_archive_rejects_mismatched_rights_evidence_or_status(tmp_path):
    ingestor, _ = service(tmp_path)
    with pytest.raises(SourceApprovalError, match="evidence"):
        ingestor.archive(event(rights_evidence_ref="different-contract"), ingested_at=T0 + timedelta(seconds=1))
    with pytest.raises(SourceApprovalError, match="status"):
        ingestor.archive(event(rights_status="commercial_approved"), ingested_at=T0 + timedelta(seconds=1))


def test_use_authorization_is_purpose_specific(tmp_path):
    ingestor, _ = service(tmp_path, grant(permitted_purposes=frozenset({"archive", "replay", "research"})))
    observation = event().observation
    ingestor.authorize_use(observation, purpose="research", at=T0 + timedelta(seconds=1))
    with pytest.raises(SourceApprovalError, match="model_training"):
        ingestor.authorize_use(observation, purpose="model_training", at=T0 + timedelta(seconds=1))
    with pytest.raises(SourceApprovalError, match="cloud_processing"):
        ingestor.authorize_use(observation, purpose="cloud_processing", at=T0 + timedelta(seconds=1))


def test_grant_is_not_valid_before_approval_or_at_expiry(tmp_path):
    ingestor, _ = service(tmp_path)
    observation = event().observation
    with pytest.raises(SourceApprovalError, match="not active"):
        ingestor.authorize_use(observation, purpose="research", at=T0 - timedelta(microseconds=1))
    with pytest.raises(SourceApprovalError, match="not active"):
        ingestor.authorize_use(observation, purpose="research", at=T0 + timedelta(days=30))


def test_retention_deadline_is_explicit_and_utc(tmp_path):
    ingestor, _ = service(tmp_path)
    grant_value = ingestor.authorize_use(event().observation, purpose="research", at=T0 + timedelta(seconds=1))
    assert ingestor.retention_deadline(grant_value, archived_at=T0) == T0 + timedelta(days=14)

def test_indefinite_retention_has_no_deadline_and_survives_expiry_purge(tmp_path):
    ingestor, store = service(tmp_path, grant(retention_days=None))
    ingestor.archive(event(), ingested_at=T0 + timedelta(seconds=1))
    stored, = list(store.iter_events_after_id("approved-vendor", "gold-ticks"))
    assert stored.retention_expires_at is None
    assert store.purge_expired(as_of=T0 + timedelta(days=36500)) == ()
    stored_after_purge, = list(store.iter_events_after_id("approved-vendor", "gold-ticks"))
    assert stored_after_purge.payload == event().payload


def test_sqlite_registry_round_trips_indefinite_retention(tmp_path):
    path = tmp_path / "indefinite-rights.sqlite"
    first = SQLiteApprovedSourceRegistry(path)
    first.register(grant(retention_days=None))
    reopened = SQLiteApprovedSourceRegistry(path)
    restored = reopened.authorize(
        provider="approved-vendor", feed_id="gold-ticks", instrument="XAUUSD",
        market_type="broker_cfd", purpose="archive", at=T0 + timedelta(seconds=1),
    )
    assert restored.retention_days is None


@pytest.mark.parametrize("kwargs", [
    {"instruments": frozenset()},
    {"permitted_purposes": frozenset()},
    {"retention_days": 0},
    {"expires_at": T0},
    {"permitted_purposes": frozenset({"archive", "unknown"})},
])
def test_invalid_supplier_grants_are_rejected(kwargs):
    with pytest.raises(ValueError):
        grant(**kwargs)


def test_duplicate_grant_identity_is_rejected():
    registry = ApprovedSourceRegistry([grant()])
    with pytest.raises(ValueError, match="already exists"):
        registry.register(grant())

def test_sqlite_registry_persists_supplier_grants_across_restart(tmp_path):
    path = tmp_path / 'staging-rights.sqlite'
    first = SQLiteApprovedSourceRegistry(path)
    first.register(grant())
    reopened = SQLiteApprovedSourceRegistry(path)
    reopened.authorize(
        provider='approved-vendor', feed_id='gold-ticks', instrument='XAUUSD',
        market_type='broker_cfd', purpose='model_training', at=T0 + timedelta(seconds=1),
    )
    with pytest.raises(SourceApprovalError, match='allowlist'):
        reopened.authorize(
            provider='approved-vendor', feed_id='gold-ticks', instrument='XAUUSDm',
            market_type='broker_cfd', purpose='model_training', at=T0 + timedelta(seconds=1),
        )


def test_sqlite_supplier_grant_ledger_rejects_mutation(tmp_path):
    path = tmp_path / 'immutable-rights.sqlite'
    registry = SQLiteApprovedSourceRegistry(path)
    registry.register(grant())
    import sqlite3
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match='append-only'):
            db.execute("UPDATE approved_source_grants SET retention_days=999")
        with pytest.raises(sqlite3.IntegrityError, match='append-only'):
            db.execute("DELETE FROM approved_source_grants")


def test_sqlite_registry_rejects_duplicate_grant_after_restart(tmp_path):
    path = tmp_path / 'duplicate-rights.sqlite'
    SQLiteApprovedSourceRegistry(path).register(grant())
    reopened = SQLiteApprovedSourceRegistry(path)
    with pytest.raises(ValueError, match='already exists'):
        reopened.register(grant())

def test_idempotent_supplier_event_retry_does_not_extend_retention(tmp_path):
    ingestor, store = service(tmp_path)
    first = ingestor.archive(event(), ingested_at=T0 + timedelta(seconds=1))
    retry = ingestor.archive(event(), ingested_at=T0 + timedelta(days=2))
    assert retry == first
    stored, = list(store.iter_events_after_id("approved-vendor", "gold-ticks"))
    assert stored.retention_expires_at == T0 + timedelta(seconds=1, days=14)
