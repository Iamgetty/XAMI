import hashlib
import io
from datetime import datetime, timedelta, timezone

import pytest

from app.data.remote_archive_storage import publish_archive_to_s3
from app.data.raw_event_store import RawEventStore

UTC = timezone.utc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class FakeBody:
    def __init__(self, payload):
        self.stream = io.BytesIO(payload)

    def iter_chunks(self, chunk_size):
        while chunk := self.stream.read(min(chunk_size, 127)):
            yield chunk

    def close(self):
        self.stream.close()


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.put_calls = []

    def get_bucket_versioning(self, **kwargs):
        return {"Status": "Enabled"}

    def get_object_lock_configuration(self, **kwargs):
        return {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}}

    def put_object(self, **kwargs):
        assert kwargs["IfNoneMatch"] == "*"
        assert kwargs["ServerSideEncryption"] == "aws:kms"
        assert kwargs["ObjectLockMode"] == "COMPLIANCE"
        payload = kwargs["Body"].read()
        key = (kwargs["Bucket"], kwargs["Key"])
        if key in self.objects:
            error = RuntimeError("precondition failed")
            error.response = {
                "Error": {"Code": "PreconditionFailed"},
                "ResponseMetadata": {"HTTPStatusCode": 412},
            }
            raise error
        self.objects[key] = {
            "payload": payload,
            "Metadata": kwargs["Metadata"],
            "ServerSideEncryption": kwargs["ServerSideEncryption"],
            "SSEKMSKeyId": kwargs["SSEKMSKeyId"],
            "ObjectLockMode": kwargs["ObjectLockMode"],
            "ObjectLockRetainUntilDate": kwargs["ObjectLockRetainUntilDate"],
            "VersionId": "version-1",
        }
        self.put_calls.append(key)
        return {"VersionId": "version-1"}

    def get_object(self, **kwargs):
        item = self.objects[(kwargs["Bucket"], kwargs["Key"])]
        assert kwargs.get("VersionId") == item["VersionId"]
        return {"Body": FakeBody(item["payload"])}

    def head_object(self, **kwargs):
        return dict(self.objects[(kwargs["Bucket"], kwargs["Key"])])


def make_store(path):
    store = RawEventStore(path)
    stamp = datetime(2026, 12, 10, 11, 59, 59, tzinfo=UTC)
    store.append(
        provider="test-broker",
        feed_id="xauusd-spot",
        instrument="XAUUSD",
        market_type="spot_otc",
        source_timestamp=stamp,
        received_at=stamp,
        payload=b'{"symbol":"XAUUSD","bid":"4200.10","ask":"4200.30"}',
        rights_status="research_approved",
        rights_evidence_ref="approved-fixture-rights",
    )
    return store


def publish(store, client, **overrides):
    args = {
        "bucket": "xami-backup-test",
        "kms_key_id": "arn:aws:kms:eu-north-1:111122223333:key/example",
        "retention_days": 30,
        "prefix": "xami/archives",
        "now": NOW,
    }
    args.update(overrides)
    return publish_archive_to_s3(store, client, **args)


def test_publish_requires_bucket_versioning_and_object_lock(tmp_path):
    class Unprotected(FakeS3):
        def get_bucket_versioning(self, **kwargs):
            return {}

    store = make_store(tmp_path / "source.db")
    with pytest.raises(PermissionError, match="versioning"):
        publish(store, Unprotected())


def test_publish_requires_object_lock(tmp_path):
    class NoLock(FakeS3):
        def get_object_lock_configuration(self, **kwargs):
            return {"ObjectLockConfiguration": {"ObjectLockEnabled": "Disabled"}}

    store = make_store(tmp_path / "source.db")
    with pytest.raises(PermissionError, match="Object Lock"):
        publish(store, NoLock())


def test_publish_uses_kms_compliance_retention_and_readback_verification(tmp_path):
    store = make_store(tmp_path / "source.db")
    client = FakeS3()
    report = publish(store, client)

    assert report.event_count == 1
    assert report.encryption == "aws:kms"
    assert report.object_lock_mode == "COMPLIANCE"
    assert report.retained_until == NOW + timedelta(days=30)
    assert report.version_id == "version-1"
    assert report.already_present is False
    stored = client.objects[(report.bucket, report.key)]
    assert hashlib.sha256(stored["payload"]).hexdigest() == report.object_sha256
    assert stored["Metadata"]["xami-archive-sha256"] == report.archive_sha256
    assert stored["SSEKMSKeyId"].endswith("example")


def test_identical_snapshot_is_idempotent_and_readback_verified(tmp_path):
    store = make_store(tmp_path / "source.db")
    client = FakeS3()
    first = publish(store, client)
    second = publish(store, client)

    assert first.key == second.key
    assert second.already_present is True
    assert len(client.put_calls) == 1


def test_existing_object_with_wrong_metadata_is_rejected(tmp_path):
    store = make_store(tmp_path / "source.db")
    client = FakeS3()
    first = publish(store, client)
    item = client.objects[(first.bucket, first.key)]
    item["Metadata"]["xami-event-count"] = "999"

    with pytest.raises(ValueError, match="does not match required"):
        publish(store, client)


def test_remote_corruption_fails_readback_verification(tmp_path):
    class CorruptOnRead(FakeS3):
        def get_object(self, **kwargs):
            item = self.objects[(kwargs["Bucket"], kwargs["Key"])]
            return {"Body": FakeBody(item["payload"][:-1] + b"x")}

    store = make_store(tmp_path / "source.db")
    with pytest.raises(ValueError, match="checksum"):
        publish(store, CorruptOnRead())


def test_invalid_prefix_and_retention_fail_closed(tmp_path):
    store = make_store(tmp_path / "source.db")
    client = FakeS3()
    with pytest.raises(ValueError, match="safe relative"):
        publish(store, client, prefix="../unsafe")
    with pytest.raises(ValueError, match="positive integer"):
        publish(store, client, retention_days=0)
    with pytest.raises(ValueError, match="timezone-aware"):
        publish(store, client, now=datetime(2026, 12, 10, 12, 0))


def test_existing_object_with_insufficient_retention_is_rejected(tmp_path):
    store = make_store(tmp_path / "source.db")
    client = FakeS3()
    first = publish(store, client)
    item = client.objects[(first.bucket, first.key)]
    item["ObjectLockRetainUntilDate"] = NOW + timedelta(days=1)

    with pytest.raises(PermissionError, match="insufficient retention"):
        publish(store, client)
