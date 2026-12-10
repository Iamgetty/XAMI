# XAMI-2026-001 — Data Pipeline Acceptance

- Status: implementation validation
- Scope: parser, data quality monitor, SQLite store, deterministic replay and causal tick features.
- Dataset: synthetic unit-test fixtures only; no market-performance claim.

## Acceptance checks
- Reject non-XAUUSD instruments and malformed bid/ask/timestamp records.
- Require explicit source/provider metadata for imported CSV.
- Preserve provider identity in storage and replay one provider at a time.
- Make duplicate imports idempotent.
- Detect but do not silently discard duplicate, out-of-order, gap, jump and spread anomalies.
- Ensure features use only present and past ticks.
- Reject out-of-order data in replay and feature generation.

## Limitations
Synthetic fixtures verify code behaviour, not market validity. Real historical tick data with documented provenance and licensing is still required before research conclusions.
