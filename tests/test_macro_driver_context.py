from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.macro_driver_context import MacroDriverContext, MacroDriverObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def observation(kind, value, second, *, provider="provider-a", instrument=None, unit=None):
    units = {
        "dxy": "index_points",
        "us10y_nominal_yield": "percent",
        "us10y_real_yield": "percent",
        "silver": "usd_per_oz",
    }
    return MacroDriverObservation(
        provider=provider, feed_id=kind, instrument=instrument or kind.upper(),
        driver_kind=kind, source_timestamp=T0 + timedelta(seconds=second),
        received_at=T0 + timedelta(seconds=second, milliseconds=100),
        value=value, unit=unit or units[kind], rights_status="research_approved",
        rights_evidence_ref="synthetic-test-only",
    )


def snapshot(context, *, second=10, **kwargs):
    return context.snapshot(
        event_time=T0 + timedelta(seconds=second),
        availability_time=T0 + timedelta(seconds=second, milliseconds=200),
        lookback=timedelta(seconds=10), **kwargs,
    )


def test_driver_changes_preserve_units_and_do_not_mix_yield_and_price_returns():
    context = MacroDriverContext()
    context.ingest(observation("dxy", "100", 0))
    context.ingest(observation("dxy", "101", 10))
    context.ingest(observation("us10y_real_yield", "2.00", 0))
    context.ingest(observation("us10y_real_yield", "2.05", 10))
    result = snapshot(context)
    dxy, real_yield = result.features
    assert dxy.change_unit == "percent"
    assert dxy.change == pytest.approx(1.0)
    assert real_yield.change_unit == "basis_points"
    assert real_yield.change == pytest.approx(5.0)
    assert result.diagnostic_only is True


def test_future_or_not_yet_available_observations_are_excluded():
    context = MacroDriverContext()
    context.ingest(observation("silver", "30", 0))
    context.ingest(observation("silver", "31", 10))
    result = snapshot(context, second=5)
    feature = result.features[0]
    assert feature.latest_value == 30.0
    assert feature.observation_count == 1
    assert feature.status == "WARMING_UP"


def test_stale_driver_does_not_get_forward_filled():
    context = MacroDriverContext()
    context.ingest(observation("dxy", "100", 0))
    context.ingest(observation("dxy", "101", 1))
    result = snapshot(context, second=10, max_source_age=timedelta(seconds=2))
    assert result.features[0].status == "STALE"
    assert result.features[0].change is None


def test_late_arrival_is_excluded_by_availability_cutoff():
    context = MacroDriverContext()
    context.ingest(observation("silver", "30", 0))
    late = observation("silver", "31", 10)
    late = MacroDriverObservation(
        provider=late.provider, feed_id=late.feed_id, instrument=late.instrument,
        driver_kind=late.driver_kind, source_timestamp=late.source_timestamp,
        received_at=T0 + timedelta(seconds=20), value=late.value, unit=late.unit,
        rights_status=late.rights_status, rights_evidence_ref=late.rights_evidence_ref,
    )
    context.ingest(late)
    result = snapshot(context, second=10)
    assert result.features[0].latest_value == 30.0


def test_wrong_units_and_unapproved_rights_fail_closed():
    with pytest.raises(ValueError, match="unit does not match"):
        observation("dxy", "100", 0, unit="usd_per_oz")
    with pytest.raises(PermissionError):
        MacroDriverObservation(
            provider="p", feed_id="f", instrument="DXY", driver_kind="dxy",
            source_timestamp=T0, received_at=T0, value="100", unit="index_points",
            rights_status="pending", rights_evidence_ref="evidence",
        )


def test_macro_streams_are_bounded_and_chronological():
    context = MacroDriverContext(max_observations_per_stream=2)
    for second in (0, 1, 2):
        context.ingest(observation("dxy", str(100 + second), second))
    assert len(context._streams[("provider-a", "dxy", "DXY", "dxy")]) == 2
    with pytest.raises(ValueError, match="strictly chronological"):
        context.ingest(observation("dxy", "105", 2))
