# M5 — Supervised quote-processing worker

## Purpose
Provide a supervised background consumer for the existing bounded normalized-quote queue, without coupling it to any provider transport.

## Worker behavior
- A thread waits on a queue event rather than polling continuously.
- Submission wakes the worker immediately.
- Each drain is capped by configurable `batch_size`.
- If more events remain, the pending event stays signalled and another bounded batch runs.
- Idle waiting uses a configurable timeout so lifecycle checks remain bounded.
- The worker exposes CREATED, RUNNING, STOPPING, STOPPED and FAILED states plus processed-event/batch counters and the last error.
- A downstream exception moves the worker to FAILED and preserves the failing queue head for investigation/retry.
- `stop(drain=True)` wakes an idle worker and drains pending work in bounded batches before exit.
- `stop(drain=False)` exits without consuming pending items; the queue remains available if the worker is restarted.
- A stop timeout returns false while the thread remains alive; it does not report successful shutdown or imply queued work was dropped.

## Concurrency contract
The existing processor lock serializes queue submission and each downstream processing operation. The worker consumes through the same `drain` API; no second queue or copy is introduced. External callers should not concurrently drain the processor while the supervised worker owns it, even though individual processor operations are lock-protected.

## Tests
Synthetic tests cover event-driven wakeup, bounded batch drain, graceful shutdown, stop without drain, restart with pending work, downstream failure retention, idle shutdown and configuration validation.

## Limitations
This worker does not own a provider connection, reconnect loop, heartbeat, scheduler, process supervisor or persistent queue. The raw archive remains the recovery source. The worker itself is an in-process thread and does not survive process termination. Replay-before-new-live-events orchestration, process-level supervision, health alerting and provider adapters remain future work. No broker, order routing or deployment is included.
