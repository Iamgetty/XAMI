# M5 — Provider/feed health monitoring primitive

## Purpose
Expose whether an individual XAUUSD provider feed is fresh, stale, delayed, disconnected or recovering. This is an observation component for a future stream service; it does not open connections or infer the state of the global OTC gold market.

## Feed identity and memory bound
Feeds must be explicitly registered by provider and feed ID. The registry has a configurable global maximum (default 32). Registration beyond capacity raises an error and never evicts another feed's state. Each feed retains only fixed-size counters, timestamps, latency values and state flags.

## Health states
- `UNKNOWN`: registered feed has not delivered an observation.
- `HEALTHY`: recent observations meet configured delivery-latency and chronology checks.
- `DEGRADED`: an event has negative delivery latency, exceeds the configured latency threshold or arrives with an out-of-order receive timestamp.
- `STALE`: age of the last received observation reaches `stale_after` (default 2 seconds).
- `DISCONNECTED`: explicit transport disconnect was reported or silence reaches `disconnect_after` (default 10 seconds).
- `RECOVERING`: a previously disconnected/silent feed has resumed; it must deliver a configured number of consecutive healthy observations (default 3) before returning to healthy.

The thresholds are configurable examples, not universal provider guarantees. They must be calibrated to each provider's documented delivery behavior and observed latency.

## Timestamp semantics
Source and local receive timestamps must be timezone-aware and are normalized to UTC. Delivery latency is receive time minus source time. Negative latency is flagged as possible clock skew, not rewritten. Receive-time regressions are counted and marked degraded; the maximum observed receive time remains the freshness anchor.

## Integration contract
A transport adapter should register its provider/feed before delivering events, call `observe` for normalized observations, call `mark_disconnected` on a confirmed transport disconnect, and periodically call `snapshot(now=...)` to evaluate freshness. This module does not own a timer; snapshots are evaluated when requested.

## Tests
Synthetic tests cover unknown/healthy/stale/disconnected transitions, explicit and silence-triggered recovery, consecutive healthy recovery, latency violations, negative latency, receive-time regression, global feed capacity and invalid timestamps/configuration.

## Limitations
No real provider feed has been connected or measured. This does not perform DNS/network health checks, reconnect, heartbeat, alerting, clock synchronization, durable health persistence, provider failover or market-wide aggregation. A provider's silence is not proof that the gold market itself is inactive. No broker, order routing or deployment is included.
