# XAMI restore from remote S3 archives

## Restore protocol

The S3 restore path is explicit and destination-oriented. It does not mutate or
delete the remote object or the source archive.

1. Require bucket versioning and Object Lock to remain enabled.
2. Read object metadata and pin the exact S3 VersionId.
3. Require SSE-KMS with the expected customer-managed KMS key and COMPLIANCE
   retention metadata.
4. Stream that exact object version to a temporary local file.
5. Verify downloaded byte length and complete-file SHA-256.
6. Run the local archive verifier: SQLite integrity, schema, append-only
   triggers, per-event payload checksums, logical archive digest and event count.
7. Restore through SQLite's online backup API to a separate, previously
   nonexistent destination. The restored working archive is verified again.

The destination is never overwritten. A failed verification does not create a
usable restored database. Temporary download files are removed after the
operation. The caller must have permission to read the selected object version
and use the KMS key for decryption.

## Recovery limitations

The adapter requires a concrete S3 version ID and does not silently fall back
to the latest object version. It does not automatically choose a recovery point,
create cloud resources, change IAM/KMS policies, or perform a full application
failover. A separate-account bucket, periodic restore drills, measured recovery
time/recovery point objectives, and independent operational approval are still
required. Fake-client tests are not a substitute for a controlled real AWS
integration and disaster-recovery exercise.
