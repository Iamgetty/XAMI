from datetime import datetime, timedelta, timezone

import pytest

from app.data.feed_health import FeedHealthMonitor, FeedHealthStatus

UTC = timezone.utc
T0 = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)


def monitor(**kwargs):
    kwargs.setdefault("source_clock_offset", timedelta(0))
    result = FeedHealthMonitor(**kwargs)
    result.register_feed("provider-a", "gold")
    return result


def observe(health, at, *, latency=timedelta(milliseconds=50)):
    return health.observe(
        "provider-a", "gold",
        source_timestamp=at - latency,
        received_at=at,
    )


def test_registered_feed_starts_unknown_then_becomes_healthy():
    health = monitor()
    unknown = health.snapshot("provider-a", "gold", now=T0)
    assert unknown.status is FeedHealthStatus.UNKNOWN
    healthy = observe(health, T0)
    assert healthy.status is FeedHealthStatus.HEALTHY
    assert healthy.observed_events == 1
    assert healthy.last_delivery_latency == timedelta(milliseconds=50)


def test_feed_transitions_to_stale_then_disconnected_by_age():
    health = monitor()
    observe(health, T0)
    stale = health.snapshot(
        "provider-a", "gold", now=T0 + timedelta(seconds=2)
    )
    assert stale.status is FeedHealthStatus.STALE
    disconnected = health.snapshot(
        "provider-a", "gold", now=T0 + timedelta(seconds=10)
    )
    assert disconnected.status is FeedHealthStatus.DISCONNECTED


def test_explicit_disconnect_requires_consecutive_healthy_recovery_events():
    health = monitor(recovery_events=3)
    observe(health, T0)
    health.mark_disconnected(
        "provider-a", "gold", observed_at=T0 + timedelta(seconds=1)
    )
    assert health.snapshot(
        "provider-a", "gold", now=T0 + timedelta(seconds=1)
    ).status is FeedHealthStatus.DISCONNECTED

    first = observe(health, T0 + timedelta(seconds=2))
    assert first.status is FeedHealthStatus.RECOVERING
    assert first.consecutive_recovery_events == 1
    second = observe(health, T0 + timedelta(seconds=3))
    assert second.status is FeedHealthStatus.RECOVERING
    assert second.consecutive_recovery_events == 2
    third = observe(health, T0 + timedelta(seconds=4))
    assert third.status is FeedHealthStatus.HEALTHY
    assert third.consecutive_recovery_events == 0


def test_latency_violation_marks_feed_degraded():
    health = monitor(max_delivery_latency=timedelta(milliseconds=100))
    result = observe(health, T0, latency=timedelta(milliseconds=150))
    assert result.status is FeedHealthStatus.DEGRADED
    assert result.last_issue == "delivery_latency_exceeded"


def test_negative_delivery_latency_is_flagged_as_clock_skew():
    health = monitor()
    result = observe(health, T0, latency=timedelta(milliseconds=-1))
    assert result.status is FeedHealthStatus.DEGRADED
    assert result.last_issue == "negative_delivery_latency_after_clock_alignment"


def test_out_of_order_receive_timestamp_is_counted_and_degraded():
    health = monitor()
    observe(health, T0 + timedelta(seconds=1))
    result = observe(health, T0 + timedelta(milliseconds=500))
    assert result.status is FeedHealthStatus.DEGRADED
    assert result.out_of_order_events == 1
    assert result.last_issue == "out_of_order_receive_timestamp"


def test_long_silence_then_new_event_enters_recovery():
    health = monitor(recovery_events=2)
    observe(health, T0)
    recovering = observe(health, T0 + timedelta(seconds=11))
    assert recovering.status is FeedHealthStatus.RECOVERING
    assert recovering.consecutive_recovery_events == 1
    healthy = observe(health, T0 + timedelta(seconds=12))
    assert healthy.status is FeedHealthStatus.HEALTHY


def test_feed_registry_has_global_capacity_and_never_evicts():
    health = FeedHealthMonitor(max_feeds=1)
    health.register_feed("provider-a", "gold")
    with pytest.raises(RuntimeError, match="no feed state was evicted"):
        health.register_feed("provider-b", "gold")
    assert health.registered_feed_count() == 1
    assert health.snapshot("provider-a", "gold", now=T0).status is FeedHealthStatus.UNKNOWN


def test_unregistered_feed_cannot_create_unbounded_state():
    health = FeedHealthMonitor(max_feeds=1)
    with pytest.raises(KeyError, match="must be registered"):
        health.snapshot("provider-a", "gold", now=T0)
    assert health.registered_feed_count() == 0


@pytest.mark.parametrize("kwargs", [
    {"max_feeds": 0},
    {"stale_after": timedelta(0)},
    {"stale_after": timedelta(seconds=5), "disconnect_after": timedelta(seconds=5)},
    {"max_delivery_latency": timedelta(seconds=-1)},
    {"recovery_events": True},
])
def test_invalid_monitor_configuration_is_rejected(kwargs):
    with pytest.raises(ValueError):
        FeedHealthMonitor(**kwargs)


def test_naive_observation_timestamps_are_rejected():
    health = monitor()
    with pytest.raises(ValueError, match="timezone-aware"):
        health.observe(
            "provider-a", "gold",
            source_timestamp=datetime(2026, 3, 1),
            received_at=T0,
        )


def test_unaligned_source_clock_does_not_claim_delivery_latency_or_degrade_feed():
    health = FeedHealthMonitor()
    health.register_feed("provider-a", "gold")
    result = health.observe(
        "provider-a", "gold",
        source_timestamp=T0 + timedelta(milliseconds=650),
        received_at=T0,
    )
    assert result.source_clock_aligned is False
    assert result.last_delivery_latency is None
    assert result.max_delivery_latency is None
    assert result.status is FeedHealthStatus.HEALTHY


def test_source_clock_offset_is_applied_before_delivery_latency_classification():
    health = monitor(
        source_clock_offset=timedelta(milliseconds=-650),
        max_delivery_latency=timedelta(milliseconds=100),
    )
    result = health.observe(
        "provider-a", "gold",
        source_timestamp=T0 + timedelta(milliseconds=650),
        received_at=T0 + timedelta(milliseconds=50),
    )
    assert result.last_delivery_latency == timedelta(milliseconds=50)
    assert result.status is FeedHealthStatus.HEALTHY
