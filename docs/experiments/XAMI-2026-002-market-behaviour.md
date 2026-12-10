# XAMI-2026-002 — Causal market behaviour baseline

- **Status:** implementation baseline; empirical evaluation pending real licensed data.
- **Instrument:** XAUUSD only.
- **Purpose:** deterministic online movement descriptors and a breakout candidate/acceptance/rejection state machine.
- **Inputs:** one provider-labelled, strictly chronological bid/ask tick stream.
- **Features:** rolling net momentum, latest-return acceleration, directional persistence, return volatility, relative range expansion, simple direction/structure descriptors.
- **Event rule:** compare current mid against prior rolling high/low with a configurable basis-point buffer. Acceptance requires a configured number of subsequent observations beyond the boundary. Reclaiming the boundary marks rejection.
- **Offline labels:** future-horizon return labels are explicitly separate from causal runtime features.
- **Tests:** warm-up, direction, false breakout reclaim, acceptance confirmation, future-data invariance, provider isolation, timestamp order, offline label horizon.
- **Leakage control:** no future tick is read by the causal engine; the labeler is offline-only.
- **Limitations:** tick-count horizons, feed-specific price, mid-price rather than executable side, no costs/fills, no profitability claim.
- **Next:** M4 event-driven cost-aware evaluation after real data acquisition and validation.
