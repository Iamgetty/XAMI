import hashlib
import io
from datetime import datetime, timedelta, timezone

import pytest

from app.data.archive_backup import verify_archive
from app.data.remote_archive_storage import publish_archive_to_s3, restore_archive_from_s3
from app.data.raw_event_store import RawEventStore

UTC = timezone.utc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
KMS = "arn:aws:kms:eu-north-1:111122223333:key/xami-test"


class Body:
    def __init__(self, payload):
        self.stream = io.BytesIO(payload)

    def iter_chunks(self, chunk_size):
        while chunk := self.stream.read(113):
            yield chunk

    def close(self):
        self.stream.close()


class VersionedFakeS3:
    def __init__(self):
        self.objects = {}
        self.get_calls = []

    def get_bucket_versioning(self, **kwargs):
        return {"Status": "Enabled"}

    def get_object_lock_configuration(self, **kwargs):
        return {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}}

    def put_object(self, **kwargs):
        key = (kwargs["Bucket"], kwargs["Key"])
        if key in self.objects:
            error = RuntimeError("already exists")
            error.response = {"Error": {"Code": "PreconditionFailed"}}
            raise error
        payload = kwargs["Body"].read()
        self.objects[key] = {
            "payload": payload,
            "Metadata": kwargs["Metadata"],
            "ServerSideEncryption": kwargs["ServerSideEncryption"],
            "SSEKMSKeyId": kwargs["SSEKMSKeyId"],
            "ObjectLockMode": kwargs["ObjectLockMode"],
            "ObjectLockRetainUntilDate": kwargs["ObjectLockRetainUntilDate"],
            "VersionId": "version-abc",
            "ContentLength": len(payload),
        }
        return {"VersionId": "version-abc"}

    def head_object(self, *, Bucket, Key):
        return dict(self.objects[(Bucket, Key)])

    def get_object(self, *, Bucket, Key, VersionId=None):
        if VersionId is not None:
            self.get_calls.append((Bucket, Key, VersionId))
            assert VersionId == "version-abc"
        return {"Body": Body(self.objects[(Bucket, Key)]["payload"])}


def make_source(path):
    store = RawEventStore(path)
    for index in range(3):
        stamp = datetime(2026, 12, 10, 11, 59, 57 + index, tzinfo=UTC)
        store.append(
            provider="test-provider",
            feed_id="xauusd-primary",
            instrument="XAUUSD",
            market_type="spot_otc",
            source_timestamp=stamp,
            received_at=stamp,
            payload=f'{{"symbol":"XAUUSD","bid":"4200.{10+index}","ask":"4200.{30+index}"}}'.encode(),
            rights_status="research_approved",
            rights_evidence_ref="approved-test-rights",
        )
    return store


def publish(store, client):
    return publish_archive_to_s3(
        store,
        client,
        bucket="xami-remote-test",
        kms_key_id=KMS,
        retention_days=45,
        now=NOW,
    )


def restore(client, report, destination, **overrides):
    args = {
        "bucket": report.bucket,
        "key": report.key,
        "destination": destination,
        "kms_key_id": KMS,
    }
    args.update(overrides)
    return restore_archive_from_s3(client, **args)


def test_restore_downloads_exact_version_verifies_and_restores_separately(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    client.get_calls.clear()

    destination = tmp_path / "recovered.db"
    restored = restore(client, published, destination)

    assert restored.version_id == "version-abc"
    assert restored.event_count == 3
    assert restored.archive_sha256 == published.archive_sha256
    assert restored.object_sha256 == published.object_sha256
    assert verify_archive(destination).event_count == 3
    assert verify_archive(source.path).event_count == 3
    assert client.get_calls == [(published.bucket, published.key, "version-abc")]


def test_restore_refuses_wrong_kms_key_before_downloading(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    client.get_calls.clear()

    with pytest.raises(PermissionError, match="expected customer-managed KMS"):
        restore(client, published, tmp_path / "recovered.db", kms_key_id="wrong-key")
    assert client.get_calls == []


def test_restore_refuses_missing_object_version(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    client.objects[(published.bucket, published.key)]["VersionId"] = "null"

    with pytest.raises(ValueError, match="concrete version ID"):
        restore(client, published, tmp_path / "recovered.db")


def test_restore_refuses_corrupted_remote_bytes_and_leaves_no_destination(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    item = client.objects[(published.bucket, published.key)]
    item["payload"] = item["payload"][:-1] + b"x"
    item["ContentLength"] = len(item["payload"])

    destination = tmp_path / "recovered.db"
    with pytest.raises(ValueError, match="byte checksum mismatch"):
        restore(client, published, destination)
    assert not destination.exists()


def test_restore_refuses_event_count_metadata_tampering(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    client.objects[(published.bucket, published.key)]["Metadata"]["xami-event-count"] = "99"

    with pytest.raises(ValueError, match="event count mismatch"):
        restore(client, published, tmp_path / "recovered.db")


def test_restore_never_overwrites_existing_destination(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    destination = tmp_path / "keep.db"
    destination.write_bytes(b"keep-this-file")

    with pytest.raises(FileExistsError):
        restore(client, published, destination)
    assert destination.read_bytes() == b"keep-this-file"


def test_restore_requires_compliance_retention_metadata(tmp_path):
    source = make_source(tmp_path / "source.db")
    client = VersionedFakeS3()
    published = publish(source, client)
    client.objects[(published.bucket, published.key)]["ObjectLockMode"] = "GOVERNANCE"

    with pytest.raises(PermissionError, match="COMPLIANCE retention"):
        restore(client, published, tmp_path / "recovered.db")
