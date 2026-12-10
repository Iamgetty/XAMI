"""Publish verified XAMI SQLite archives to retention-protected S3.

No credentials are accepted as function arguments. Callers may inject an S3
client for testing or use create_s3_client and the AWS SDK default credential
chain in an explicitly configured environment.
"""
from __future__ import annotations

import base64
import hashlib
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.data.archive_backup import backup_archive, verify_archive


@dataclass(frozen=True, slots=True)
class RemoteArchiveReport:
    bucket: str
    key: str
    version_id: str | None
    event_count: int
    archive_sha256: str
    object_sha256: str
    retained_until: datetime
    encryption: str
    object_lock_mode: str
    already_present: bool


def create_s3_client(*, region_name: str | None = None):
    """Create an S3 client using boto3's standard credential chain."""
    try:
        import boto3
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise RuntimeError("install XAMI's cloud extra to use S3 archive storage") from exc
    return boto3.client("s3", region_name=region_name)


def _validate_target(bucket: str, prefix: str, kms_key_id: str, retention_days: int) -> str:
    if not isinstance(bucket, str) or not bucket.strip():
        raise ValueError("S3 bucket is required")
    if not isinstance(kms_key_id, str) or not kms_key_id.strip():
        raise ValueError("a customer-managed KMS key ID is required")
    if not isinstance(retention_days, int) or isinstance(retention_days, bool) or retention_days < 1:
        raise ValueError("retention_days must be a positive integer")
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError("S3 key prefix is required")
    clean = prefix.strip("/")
    if not clean or any(part in {".", ".."} for part in clean.split("/")):
        raise ValueError("S3 key prefix must be a safe relative prefix")
    return clean


def _assert_bucket_protections(client: Any, bucket: str) -> None:
    versioning = client.get_bucket_versioning(Bucket=bucket)
    if versioning.get("Status") != "Enabled":
        raise PermissionError("S3 bucket versioning must be enabled")
    lock = client.get_object_lock_configuration(Bucket=bucket).get("ObjectLockConfiguration", {})
    if lock.get("ObjectLockEnabled") != "Enabled":
        raise PermissionError("S3 Object Lock must be enabled on the bucket")


def _object_sha256(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(8 * 1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _download_and_verify(client: Any, *, bucket: str, key: str, version_id: str,
                         expected_archive_sha: str, expected_object_sha: str,
                         expected_event_count: int) -> None:
    if not isinstance(version_id, str) or not version_id or version_id == "null":
        raise ValueError("S3 publication did not return a concrete object version")
    response = client.get_object(Bucket=bucket, Key=key, VersionId=version_id)
    body = response["Body"]
    fd, temporary_name = tempfile.mkstemp(prefix="xami-s3-verify-", suffix=".sqlite")
    os.close(fd)
    temporary = Path(temporary_name)
    digest = hashlib.sha256()
    try:
        with temporary.open("wb") as output:
            if hasattr(body, "iter_chunks"):
                iterator = body.iter_chunks(chunk_size=8 * 1024 * 1024)
            else:
                iterator = iter(lambda: body.read(8 * 1024 * 1024), b"")
            for chunk in iterator:
                if chunk:
                    digest.update(chunk)
                    output.write(chunk)
        if hasattr(body, "close"):
            body.close()
        if digest.hexdigest() != expected_object_sha:
            raise ValueError("remote S3 object checksum does not match uploaded archive")
        verified = verify_archive(temporary)
        if verified.archive_sha256 != expected_archive_sha:
            raise ValueError("remote S3 archive digest does not match source archive")
        if verified.event_count != expected_event_count:
            raise ValueError("remote S3 event count does not match source archive")
    finally:
        temporary.unlink(missing_ok=True)


def publish_archive_to_s3(
    store,
    client: Any,
    *,
    bucket: str,
    kms_key_id: str,
    retention_days: int,
    prefix: str = "xami/archives",
    now: datetime | None = None,
) -> RemoteArchiveReport:
    """Publish and read-back verify an immutable S3 recovery point."""
    clean_prefix = _validate_target(bucket, prefix, kms_key_id, retention_days)
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    instant = instant.astimezone(timezone.utc)
    retained_until = instant + timedelta(days=retention_days)

    _assert_bucket_protections(client, bucket)

    with tempfile.TemporaryDirectory(prefix="xami-s3-backup-") as directory:
        local_backup = Path(directory) / "archive.sqlite"
        local_report = backup_archive(store, local_backup)
        object_sha, object_size = _object_sha256(local_backup)
        key = f"{clean_prefix}/{object_sha}.sqlite"

        try:
            with local_backup.open("rb") as stream:
                put = client.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=stream,
                    ContentLength=object_size,
                    ContentType="application/vnd.sqlite3",
                    Metadata={
                        "xami-archive-sha256": local_report.archive_sha256,
                        "xami-object-sha256": object_sha,
                        "xami-event-count": str(local_report.event_count),
                    },
                    ChecksumSHA256=base64.b64encode(bytes.fromhex(object_sha)).decode("ascii"),
                    ServerSideEncryption="aws:kms",
                    SSEKMSKeyId=kms_key_id,
                    ObjectLockMode="COMPLIANCE",
                    ObjectLockRetainUntilDate=retained_until,
                    IfNoneMatch="*",
                )
            already_present = False
            version_id = put.get("VersionId")
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = str(response.get("Error", {}).get("Code", ""))
            status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code not in {"PreconditionFailed", "412"} and status != 412:
                raise
            head = client.head_object(Bucket=bucket, Key=key)
            metadata = head.get("Metadata", {})
            if (
                metadata.get("xami-archive-sha256") != local_report.archive_sha256
                or metadata.get("xami-object-sha256") != object_sha
                or metadata.get("xami-event-count") != str(local_report.event_count)
                or head.get("ServerSideEncryption") != "aws:kms"
                or head.get("SSEKMSKeyId") != kms_key_id
                or head.get("ObjectLockMode") != "COMPLIANCE"
            ):
                raise ValueError("existing content-addressed S3 object does not match required archive controls") from exc
            version_id = head.get("VersionId")
            if not isinstance(version_id, str) or not version_id or version_id == "null":
                raise ValueError("existing S3 archive has no concrete version ID") from exc
            existing_retention = head.get("ObjectLockRetainUntilDate")
            if existing_retention is None or existing_retention < retained_until:
                raise PermissionError("existing S3 archive object has insufficient retention") from exc
            already_present = True

        _download_and_verify(
            client,
            bucket=bucket,
            key=key,
            version_id=version_id,
            expected_archive_sha=local_report.archive_sha256,
            expected_object_sha=object_sha,
            expected_event_count=local_report.event_count,
        )
        head = client.head_object(Bucket=bucket, Key=key)
        if (
            head.get("ServerSideEncryption") != "aws:kms"
            or head.get("SSEKMSKeyId") != kms_key_id
            or head.get("ObjectLockMode") != "COMPLIANCE"
            or head.get("ObjectLockRetainUntilDate") is None
            or head["ObjectLockRetainUntilDate"] < retained_until
        ):
            raise PermissionError("remote S3 archive failed encryption or retention verification")

        return RemoteArchiveReport(
            bucket=bucket,
            key=key,
            version_id=version_id or head.get("VersionId"),
            event_count=local_report.event_count,
            archive_sha256=local_report.archive_sha256,
            object_sha256=object_sha,
            retained_until=head["ObjectLockRetainUntilDate"],
            encryption="aws:kms",
            object_lock_mode="COMPLIANCE",
            already_present=already_present,
        )
