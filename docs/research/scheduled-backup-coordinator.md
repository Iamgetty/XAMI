# Scheduled backup coordinator and freshness guard

## Purpose

XAMI now has verified local SQLite backup/restore and an S3 publisher/restore adapter. This module adds persistent orchestration state without embedding a daemon or choosing a deployment platform.

## Operation

- A scheduler outside XAMI (for example, cron or AWS EventBridge) invokes `BackupCoordinator.run_once` on its chosen cadence.
- The coordinator stores state in a dedicated SQLite database, separate from the raw event archive.
- `claim_if_due` uses `BEGIN IMMEDIATE` and a durable lease to prevent overlapping runs across threads or processes sharing the same local state database.
- Successful completion records the verified archive digest, event count and timestamp.
- Failure releases the lease, records a bounded error message and preserves the last successful backup metadata.
- Retry backoff is measured from the failed attempt; an expired lease may be reclaimed, and an expired worker cannot complete a newer worker's lease.
- `status(now)` exposes due/stale state and last-success age for an external monitor to alert on.

## Publisher contract

Pass a callable that performs the existing verified publication workflow and returns a report exposing `archive_sha256` and `event_count` (the remote publisher report already exposes these fields). The coordinator does not treat a merely attempted upload as success.

## Safety and limits

- No timer, infinite loop, background daemon, EventBridge rule, cron entry, AWS account, credentials or notification service is configured here.
- The state database must be on a local filesystem with SQLite WAL semantics; this is not a distributed lease service and is not appropriate for shared network filesystems.
- A lease prevents overlapping runs while valid. If a publisher exceeds the lease duration, another invocation may reclaim it; configure lease duration above the expected worst-case backup duration. The old worker is fenced from committing scheduler state, but an external publisher may already have performed its own idempotent/content-addressed write.
- A crash after remote publication but before success state is committed can cause a later retry. The S3 publisher's content-addressed conditional write and verification are expected to make this safe; this coordinator does not claim exactly-once remote publication.
- Freshness is a status signal only. No alert delivery is implemented.
- No real AWS request or market data was used; tests use local SQLite and fake publisher callbacks.

## Validation

See the PR for exact-head GitHub Actions evidence. Tests cover due scheduling, retry backoff, concurrent claims, expired leases, stale status, process-reopen persistence, success/failure and invalid metadata.
