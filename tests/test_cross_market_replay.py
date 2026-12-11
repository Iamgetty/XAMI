from datetime import datetime, timedelta, timezone

import pytest

from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.cross_market_replay import (
    CrossMarketArchiveReplayer,
    ReplayIntegrityError,
    ReplayStream,
)

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def obs(source_seconds, received_seconds, *, provider="vendor-a", feed="gold",
        instrument="XAUUSD", market_type="broker_cfd", contract_month=None,
        price="2000.00"):
    return GoldMarketObservation(
        provider=provider,
        feed_id=feed,
        instrument=instrument,
        market_type=market_type,
        contract_month=contract_month,
        source_timestamp=T0 + timedelta(seconds=source_seconds),
        received_at=T0 + timedelta(seconds=received_seconds),
        bid=price,
        ask=str(float(price) + 0.1),
        currency="USD",
        quote_unit="USD/oz",
        rights_status="research_approved",
        rights_evidence_ref="approved-terms-review",
    )


def add(store, observation, payload):
    return store.append(observation, payload=payload)


def test_replay_is_deterministic_and_orders_late_archive_arrivals_by_event_time(tmp_path):
    store = CrossMarketEventStore(tmp_path / "replay.sqlite")
    # The later market event is appended first; the earlier one arrives later.
    second = add(store, obs(2, 2.1, price="2002.00"), b"second")
    first = add(store, obs(1, 2.2, price="2001.00"), b"late-first")
    replay = CrossMarketArchiveReplayer(store)
    kwargs = dict(
        streams=[ReplayStream("vendor-a", "gold")],
        event_time=T0 + timedelta(seconds=3),
        availability_time=T0 + timedelta(seconds=3),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    a = replay.replay(**kwargs)
    b = replay.replay(**kwargs)
    assert a == b
    assert a.eligible_event_ids == (first, second)
    assert a.states[0].status == "READY"
    assert a.states[0].change_bps == pytest.approx((2002.05 / 2001.05 - 1) * 10_000, abs=0.01)
    assert a.scanned_high_watermarks == ((ReplayStream("vendor-a", "gold"), second),)


def test_replay_excludes_future_market_events_and_late_arrivals_independently(tmp_path):
    store = CrossMarketEventStore(tmp_path / "cutoffs.sqlite")
    eligible = add(store, obs(1, 1.1), b"eligible")
    future = add(store, obs(3, 1.5), b"future-event")
    late = add(store, obs(1.5, 2.5), b"late-arrival")
    result = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("vendor-a", "gold")],
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    assert result.eligible_event_ids == (eligible,)
    assert result.excluded_future_event_ids == (future,)
    assert result.excluded_late_event_ids == (late,)


def test_replay_keeps_provider_and_instrument_streams_separate(tmp_path):
    store = CrossMarketEventStore(tmp_path / "separate.sqlite")
    add(store, obs(0, 0.1, price="2000"), b"cfd-0")
    add(store, obs(1, 1.1, price="2001"), b"cfd-1")
    add(store, obs(0, 0.1, provider="spot-vendor", feed="spot",
                    market_type="spot_otc", price="2050"), b"spot-0")
    add(store, obs(1, 1.1, provider="spot-vendor", feed="spot",
                    market_type="spot_otc", price="2052"), b"spot-1")
    add(store, obs(0, 0.1, feed="etf-feed", instrument="GLD", market_type="gold_etf",
                    price="190"), b"etf-0")
    add(store, obs(1, 1.1, feed="etf-feed", instrument="GLD", market_type="gold_etf",
                    price="191"), b"etf-1")
    result = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("vendor-a", "gold"), ReplayStream("spot-vendor", "spot")],
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    assert {state.instrument for state in result.states} == {"XAUUSD"}
    assert {state.provider for state in result.states} == {"vendor-a", "spot-vendor"}
    assert len(result.states) == 2


def test_replay_never_blends_futures_contract_months(tmp_path):
    store = CrossMarketEventStore(tmp_path / "rolls.sqlite")
    for month, symbol, base in (
        ("2026-12", "GCZ26", "4200"),
        ("2027-02", "GCG27", "4210"),
    ):
        add(store, obs(0, 0.1, instrument=symbol, market_type="gold_future",
                       contract_month=month, price=base), (symbol + "0").encode())
        add(store, obs(1, 1.1, instrument=symbol, market_type="gold_future",
                       contract_month=month, price=str(float(base) + 1)), (symbol + "1").encode())
    result = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("vendor-a", "gold")],
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    assert {state.contract_month for state in result.states} == {"2026-12", "2027-02"}
    assert len(result.states) == 2


def test_duplicate_source_timestamp_fails_closed(tmp_path):
    store = CrossMarketEventStore(tmp_path / "duplicate-time.sqlite")
    add(store, obs(1, 1.1, price="2000"), b"one")
    add(store, obs(1, 1.2, price="2001"), b"two")
    with pytest.raises(ReplayIntegrityError, match="duplicate source timestamp"):
        CrossMarketArchiveReplayer(store).replay(
            [ReplayStream("vendor-a", "gold")],
            event_time=T0 + timedelta(seconds=2),
            availability_time=T0 + timedelta(seconds=2),
        )


def test_replay_fails_closed_when_archived_payload_hash_is_corrupt(tmp_path):
    path = tmp_path / "corrupt.sqlite"
    store = CrossMarketEventStore(path)
    event_id = add(store, obs(1, 1.1), b"original")
    import sqlite3
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER cross_market_events_no_update")
        db.execute("UPDATE cross_market_raw_events SET payload=? WHERE event_id=?",
                   (b"tampered", event_id))
    with pytest.raises(ReplayIntegrityError, match="payload hash mismatch"):
        CrossMarketArchiveReplayer(store).replay(
            [ReplayStream("vendor-a", "gold")],
            event_time=T0 + timedelta(seconds=2),
            availability_time=T0 + timedelta(seconds=2),
        )


def test_receive_minus_source_is_reported_as_observed_clock_delta_not_latency(tmp_path):
    store = CrossMarketEventStore(tmp_path / "clock.sqlite")
    add(store, obs(0, 0.25), b"one")
    add(store, obs(1, 1.5), b"two")
    result = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("vendor-a", "gold")],
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    clock, = result.source_clock_diagnostics
    assert clock.observation_count == 2
    assert clock.min_receive_minus_source_ms == pytest.approx(250)
    assert clock.median_receive_minus_source_ms == pytest.approx(375)
    assert clock.max_receive_minus_source_ms == pytest.approx(500)


def test_reopened_archive_replays_identically_from_durable_event_ids(tmp_path):
    path = tmp_path / "restart.sqlite"
    first_store = CrossMarketEventStore(path)
    first_id = add(first_store, obs(0, 0.1), b"first")
    second_id = add(first_store, obs(1, 1.1, price="2001"), b"second")
    first = CrossMarketArchiveReplayer(first_store).replay(
        [ReplayStream("vendor-a", "gold")],
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    reopened = CrossMarketEventStore(path)
    after_restart = CrossMarketArchiveReplayer(reopened).replay(
        [ReplayStream("vendor-a", "gold")],
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    assert first.eligible_event_ids == (first_id, second_id)
    assert after_restart == first
