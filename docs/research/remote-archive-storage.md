# XAMI remote archive storage (AWS S3)

## Scope

This increment adds an opt-in S3 publication adapter. It does not create a
bucket, KMS key, IAM role, cloud account, schedule, or network connection.
Tests use an in-memory fake S3 client; no real XAMI data is uploaded.

## Required bucket controls

Before use, the destination bucket must have versioning enabled and S3 Object
Lock enabled. The caller must supply a customer-managed AWS KMS key identifier.
The publisher requires SSE-KMS and per-object COMPLIANCE retention. Retention
duration is explicit and must be a positive number of days. COMPLIANCE mode is
deliberately strict: protected object versions cannot be overwritten or deleted
until retention expires, including by privileged bucket administrators.

The caller should use a dedicated least-privilege IAM role, restrict KMS key
usage to the backup workload and recovery operators, enable CloudTrail data
events as appropriate, and keep the bucket in a separate account or security
boundary from the live archive where feasible. Bucket policy, KMS policy,
cross-account trust, lifecycle, region, cost and legal retention requirements
must be reviewed before operational use.

## Publication protocol

1. Create a verified local SQLite snapshot with the online backup API.
2. Calculate both the logical archive digest (event IDs and payload hashes) and
   SHA-256 of the complete SQLite backup file.
3. Derive a content-addressed S3 object key from the complete SQLite backup byte digest.
4. Require bucket versioning and Object Lock to be enabled.
5. Publish with conditional create, SSE-KMS, COMPLIANCE retention and metadata.
6. Pin the returned S3 VersionId, then download that exact version into a temporary file and independently verify its byte
   checksum, SQLite integrity, schema, append-only triggers, per-event payload
   hashes, logical archive digest and event count.
7. Return success only after read-back and remote encryption/retention checks.

A repeated identical snapshot is idempotent. If the key already exists, its
metadata, KMS key, COMPLIANCE mode, retention date and downloaded content must
match; otherwise publication fails closed. Temporary verification files are
removed after use.

## Operational limitations

This is an opt-in adapter, not an activated backup schedule or an actual remote
backup. It does not create cloud resources, assume an IAM role, manage KMS keys,
configure cross-account replication, monitor backup age, restore directly from
S3, or prove disaster recovery. A separate-account bucket and tested restore
drill remain necessary. S3 Object Lock COMPLIANCE retention is irreversible for
the retention period, so choose duration only after legal and operational review.
