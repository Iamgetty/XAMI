from datetime import datetime, timedelta, timezone

import pytest

from app.data.cross_market_event_store import CrossMarketEventStore
from app.data.cross_market_replay_cursor import CrossMarketReplayCursorStore
from app.intelligence.cross_market import GoldMarketObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def observation(second=0, *, provider="vendor-a", feed="gold"):
    at = T0 + timedelta(seconds=second)
    return GoldMarketObservation(
        provider=provider, feed_id=feed, instrument="XAUUSD", market_type="broker_cfd",
        source_timestamp=at, received_at=at + timedelta(milliseconds=20),
        bid="2000.00", ask="2000.10", currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="approved-terms",
    )


def test_cursor_is_durable_across_store_restart(tmp_path):
    path = tmp_path / "archive.sqlite"
    archive = CrossMarketEventStore(path)
    event_id = archive.append(observation(), payload=b"event")
    cursors = CrossMarketReplayCursorStore(path)
    assert cursors.load("feature-builder-v1", "vendor-a", "gold") == 0
    assert cursors.advance("feature-builder-v1", "vendor-a", "gold", event_id, expected_event_id=0) == event_id
    reopened = CrossMarketReplayCursorStore(path)
    assert reopened.load("feature-builder-v1", "vendor-a", "gold") == event_id


def test_cursor_compare_and_set_prevents_concurrent_overwrite(tmp_path):
    path = tmp_path / "archive.sqlite"
    archive = CrossMarketEventStore(path)
    first = archive.append(observation(0), payload=b"one")
    second = archive.append(observation(1), payload=b"two")
    cursors = CrossMarketReplayCursorStore(path)
    cursors.advance("consumer", "vendor-a", "gold", first, expected_event_id=0)
    with pytest.raises(RuntimeError, match="compare-and-set conflict"):
        cursors.advance("consumer", "vendor-a", "gold", second, expected_event_id=0)
    assert cursors.load("consumer", "vendor-a", "gold") == first


def test_cursor_cannot_regress_or_reference_another_feed(tmp_path):
    path = tmp_path / "archive.sqlite"
    archive = CrossMarketEventStore(path)
    first = archive.append(observation(0), payload=b"one")
    other_feed_event = archive.append(observation(1, feed="other"), payload=b"two")
    cursors = CrossMarketReplayCursorStore(path)
    cursors.advance("consumer", "vendor-a", "gold", first, expected_event_id=0)
    with pytest.raises(ValueError, match="cannot move backwards"):
        cursors.advance("consumer", "vendor-a", "gold", 0, expected_event_id=first)
    with pytest.raises(ValueError, match="selected archive feed"):
        cursors.advance("consumer", "vendor-a", "gold", other_feed_event, expected_event_id=first)
    assert cursors.load("consumer", "vendor-a", "gold") == first


def test_cursor_isolated_by_consumer_and_provider_feed(tmp_path):
    path = tmp_path / "archive.sqlite"
    archive = CrossMarketEventStore(path)
    event_a = archive.append(observation(0), payload=b"a")
    event_b = archive.append(observation(0, provider="vendor-b", feed="spot"), payload=b"b")
    cursors = CrossMarketReplayCursorStore(path)
    cursors.advance("consumer-a", "vendor-a", "gold", event_a, expected_event_id=0)
    cursors.advance("consumer-a", "vendor-b", "spot", event_b, expected_event_id=0)
    assert cursors.load("consumer-a", "vendor-a", "gold") == event_a
    assert cursors.load("consumer-a", "vendor-b", "spot") == event_b
    assert cursors.load("consumer-b", "vendor-a", "gold") == 0


def test_cursor_rejects_invalid_identity_and_integer_values(tmp_path):
    path = tmp_path / "archive.sqlite"
    CrossMarketEventStore(path)
    cursors = CrossMarketReplayCursorStore(path)
    with pytest.raises(ValueError, match="consumer_id"):
        cursors.load("", "vendor-a", "gold")
    with pytest.raises(ValueError, match="event_id"):
        cursors.advance("consumer", "vendor-a", "gold", True, expected_event_id=0)
