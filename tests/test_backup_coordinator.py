from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.data.backup_coordinator import (
    BackupCoordinator, BackupLeaseLost, BackupSchedulePolicy,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)
DIGEST = "a" * 64


def coordinator(path, **kwargs):
    return BackupCoordinator(path, BackupSchedulePolicy(**kwargs))


def test_first_run_is_due_and_success_persists_freshness(tmp_path):
    item = coordinator(tmp_path / "state.db")
    lease = item.claim_if_due(T0)
    assert lease is not None
    item.complete_success(lease.token, T0 + timedelta(seconds=1),
                          archive_sha256=DIGEST, event_count=12)
    status = item.status(T0 + timedelta(minutes=1))
    assert status.last_success_at == T0 + timedelta(seconds=1)
    assert status.archive_sha256 == DIGEST
    assert status.event_count == 12
    assert status.due is False
    assert status.stale is False


def test_interval_prevents_early_run(tmp_path):
    item = coordinator(tmp_path / "state.db", interval=timedelta(hours=2))
    lease = item.claim_if_due(T0)
    item.complete_success(lease.token, T0, archive_sha256=DIGEST, event_count=1)
    assert item.claim_if_due(T0 + timedelta(hours=1)) is None
    assert item.claim_if_due(T0 + timedelta(hours=2)) is not None


def test_active_lease_blocks_overlapping_claims(tmp_path):
    item = coordinator(tmp_path / "state.db")
    first = item.claim_if_due(T0)
    assert item.claim_if_due(T0 + timedelta(seconds=1)) is None
    assert first is not None


def test_concurrent_callers_only_one_claims(tmp_path):
    item = coordinator(tmp_path / "state.db")
    moments = [T0] * 12
    with ThreadPoolExecutor(max_workers=12) as pool:
        leases = list(pool.map(item.claim_if_due, moments))
    assert sum(lease is not None for lease in leases) == 1


def test_expired_lease_can_be_reclaimed_and_old_owner_cannot_complete(tmp_path):
    item = coordinator(tmp_path / "state.db", lease_duration=timedelta(seconds=10))
    first = item.claim_if_due(T0)
    second = item.claim_if_due(T0 + timedelta(seconds=11))
    assert second is not None
    with pytest.raises(BackupLeaseLost):
        item.complete_success(first.token, T0 + timedelta(seconds=12),
                              archive_sha256=DIGEST, event_count=1)
    item.complete_success(second.token, T0 + timedelta(seconds=12),
                          archive_sha256=DIGEST, event_count=2)


def test_failure_releases_lease_and_preserves_last_success(tmp_path):
    item = coordinator(
        tmp_path / "state.db",
        interval=timedelta(hours=1),
        retry_interval=timedelta(minutes=5),
    )
    first = item.claim_if_due(T0)
    item.complete_success(first.token, T0, archive_sha256=DIGEST, event_count=4)
    due = T0 + timedelta(hours=1)
    second = item.claim_if_due(due)
    item.complete_failure(second.token, due, "remote timeout")
    status = item.status(due + timedelta(seconds=1))
    assert status.last_success_at == T0
    assert status.last_error == "remote timeout"
    assert status.archive_sha256 == DIGEST
    assert item.claim_if_due(due + timedelta(minutes=4)) is None
    assert item.claim_if_due(due + timedelta(minutes=5)) is not None


def test_stale_status_without_success_and_after_max_age(tmp_path):
    item = coordinator(tmp_path / "state.db", max_age=timedelta(hours=1))
    assert item.status(T0).stale is True
    lease = item.claim_if_due(T0)
    item.complete_success(lease.token, T0, archive_sha256=DIGEST, event_count=0)
    assert item.status(T0 + timedelta(minutes=59)).stale is False
    assert item.status(T0 + timedelta(hours=1, seconds=1)).stale is True


def test_state_survives_reopen(tmp_path):
    path = tmp_path / "state.db"
    item = coordinator(path)
    lease = item.claim_if_due(T0)
    item.complete_success(lease.token, T0, archive_sha256=DIGEST, event_count=9)
    reopened = coordinator(path)
    status = reopened.status(T0 + timedelta(minutes=1))
    assert status.event_count == 9
    assert status.last_success_at == T0


def test_run_once_uses_verified_report_contract(tmp_path):
    item = coordinator(tmp_path / "state.db")
    report = SimpleNamespace(archive_sha256=DIGEST, event_count=3)
    outcome = item.run_once(lambda: report, T0, clock=lambda: T0)
    assert outcome.status == "success"
    assert outcome.report is report
    assert item.status(T0).event_count == 3


def test_run_once_records_publisher_failure_and_retry_backoff(tmp_path):
    item = coordinator(tmp_path / "state.db", retry_interval=timedelta(minutes=3))
    calls = []
    def fail():
        calls.append(True)
        raise TimeoutError("storage unavailable")
    outcome = item.run_once(fail, T0, clock=lambda: T0)
    assert outcome.status == "failed"
    assert "storage unavailable" in outcome.error
    assert len(calls) == 1
    assert item.run_once(lambda: None, T0 + timedelta(minutes=2), clock=lambda: T0 + timedelta(minutes=2)).status == "not_due_or_leased"
    assert len(calls) == 1


@pytest.mark.parametrize("field,value", [
    ("interval", timedelta(0)),
    ("max_age", timedelta(seconds=-1)),
    ("lease_duration", timedelta(0)),
    ("retry_interval", timedelta(0)),
])
def test_policy_rejects_non_positive_durations(field, value):
    with pytest.raises(ValueError):
        BackupSchedulePolicy(**{field: value})


def test_rejects_naive_time_and_invalid_completion_metadata(tmp_path):
    item = coordinator(tmp_path / "state.db")
    with pytest.raises(ValueError, match="timezone-aware"):
        item.claim_if_due(datetime(2026, 1, 1))
    lease = item.claim_if_due(T0)
    with pytest.raises(ValueError, match="64-character"):
        item.complete_success(lease.token, T0, archive_sha256="bad", event_count=1)
    with pytest.raises(ValueError, match="non-negative"):
        item.complete_success(lease.token, T0, archive_sha256=DIGEST, event_count=-1)
