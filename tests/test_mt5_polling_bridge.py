from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.data.mt5_polling import MT5IncrementalTickCollector
from app.data.mt5_readonly import MT5ReadOnlyQuoteSource
from app.data.mt5_checkpoint import MT5CheckpointStore
from app.intelligence.mt5_polling_bridge import MT5PollingIntelligenceBridge

UTC = timezone.utc
START = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)


class ScriptedMT5:
    COPY_TICKS_ALL = 0

    def __init__(self, responses):
        self.responses = list(responses)

    def symbol_info(self, symbol):
        return SimpleNamespace(name=symbol)

    def symbol_select(self, symbol, enabled):
        return True

    def copy_ticks_range(self, symbol, start, end, flags):
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_bridge(responses, *, overlap=timedelta(seconds=5)):
    mt5 = ScriptedMT5(responses)
    source = MT5ReadOnlyQuoteSource(
        mt5, clock=lambda: START + timedelta(seconds=50)
    )
    times = iter([0, 10, 20, 30, 40, 50, 60, 70])
    collector = MT5IncrementalTickCollector(
        source, start=START, overlap=overlap, monotonic_ns=times.__next__
    )
    return MT5PollingIntelligenceBridge(collector), collector


def quote(ms, bid=4200.10, ask=4200.20):
    return SimpleNamespace(time_msc=ms, bid=bid, ask=ask)


def test_bridge_hands_new_quotes_to_paper_engine_and_exposes_collection_metrics():
    bridge, collector = make_bridge([[
        quote(1796904009100), quote(1796904009200), quote(1796904009300)
    ]])
    result = bridge.poll_once(end=START + timedelta(seconds=10))
    assert len(result.decisions) == 3
    assert all(decision.paper_only for decision in result.decisions)
    assert result.collection.emitted_count == 3
    assert result.late_or_non_increasing_count == 0
    assert bridge.last_processed_timestamp == result.decisions[-1].observed_at
    assert collector.totals.successful_polls == 1


def test_bridge_skips_late_overlap_event_without_rewinding_engine():
    bridge, _ = make_bridge([
        [quote(1796904009100), quote(1796904009300)],
        [quote(1796904009100), quote(1796904009200), quote(1796904009300),
         quote(1796904009400)],
    ])
    first = bridge.poll_once(end=START + timedelta(seconds=10))
    second = bridge.poll_once(end=START + timedelta(seconds=11))
    assert len(first.decisions) == 2
    assert len(second.decisions) == 1
    assert second.decisions[0].observed_at == datetime(
        2026, 12, 10, 12, 0, 9, 400000, tzinfo=UTC
    )
    assert second.late_or_non_increasing_count == 1
    assert second.latest_skipped_timestamp == datetime(
        2026, 12, 10, 12, 0, 9, 200000, tzinfo=UTC
    )


def test_bridge_does_not_claim_historical_query_time_is_event_receive_latency():
    bridge, _ = make_bridge([[quote(1796904009100)]])
    result = bridge.poll_once(end=START + timedelta(seconds=10))
    assert result.decisions[0].observed_at == datetime(
        2026, 12, 10, 12, 0, 9, 100000, tzinfo=UTC
    )
    assert not hasattr(result, "delivery_latency")


def test_bridge_checkpoint_restores_collector_and_engine_together(tmp_path):
    store = MT5CheckpointStore(tmp_path / "bridge.sqlite")
    first_bridge, _ = make_bridge([[
        quote(1796904009100), quote(1796904009200), quote(1796904009300)
    ]])
    first_bridge.poll_once(end=START + timedelta(seconds=10))
    first_bridge.save_checkpoint(store)

    resumed, collector = make_bridge([[
        quote(1796904009100), quote(1796904009200), quote(1796904009300),
        quote(1796904009400),
    ]])
    assert resumed.load_checkpoint(store) is True
    assert resumed.last_processed_timestamp == datetime(
        2026, 12, 10, 12, 0, 9, 300000, tzinfo=UTC
    )
    result = resumed.poll_once(end=START + timedelta(seconds=11))
    assert len(result.decisions) == 1
    assert result.decisions[0].observed_at == datetime(
        2026, 12, 10, 12, 0, 9, 400000, tzinfo=UTC
    )
    assert collector.totals.successful_polls == 2


def test_bridge_checkpoint_rejects_engine_and_bridge_cursor_mismatch(tmp_path):
    store = MT5CheckpointStore(tmp_path / "bridge.sqlite")
    bridge, _ = make_bridge([[quote(1796904009100)]])
    bridge.poll_once(end=START + timedelta(seconds=10))
    bridge.save_checkpoint(store)
    state = store.load(feed_id=bridge.collector.source.feed_id, symbol="XAUUSD")
    state["last_processed_timestamp"] = (START + timedelta(seconds=8)).isoformat()
    store.save(feed_id=bridge.collector.source.feed_id, symbol="XAUUSD", state=state)

    fresh, _ = make_bridge([[]])
    with pytest.raises(ValueError, match="does not match decision-engine"):
        fresh.load_checkpoint(store)



def test_bridge_flags_extended_poll_gap_as_continuity_break():
    bridge, _ = make_bridge([
        [quote(1796904009100)],
        [quote(1796904019100)],
    ])
    first = bridge.poll_once(end=START + timedelta(seconds=10))
    assert first.poll_gap_seconds is None
    assert first.continuity_break is False

    resumed = bridge.poll_once(end=START + timedelta(seconds=20))
    assert resumed.poll_gap_seconds == 10.0
    assert resumed.continuity_break is True
    assert len(resumed.decisions) == 1
    assert resumed.decisions[0].action == "NO_TRADE"
    assert "Warming up" in resumed.decisions[0].reason
    assert all(decision.paper_only for decision in resumed.decisions)
    assert bridge.engine._last_timestamp == resumed.decisions[0].observed_at



def test_repeated_terminal_failures_do_not_advance_cursor_and_recovery_resets_engine():
    bridge, collector = make_bridge([
        [quote(1796904009100)],
        RuntimeError("terminal disconnected"),
        RuntimeError("terminal still unavailable"),
        [quote(1796904019100)],
    ])
    first = bridge.poll_once(end=START + timedelta(seconds=10))
    assert len(first.decisions) == 1
    original_cursor = collector.last_poll_end

    with pytest.raises(RuntimeError, match="terminal disconnected"):
        bridge.poll_once(end=START + timedelta(seconds=15))
    with pytest.raises(RuntimeError, match="still unavailable"):
        bridge.poll_once(end=START + timedelta(seconds=19))

    assert collector.last_poll_end == original_cursor
    assert collector.totals.successful_polls == 1
    assert collector.totals.failed_polls == 2
    assert bridge.last_processed_timestamp == first.decisions[-1].observed_at

    recovered = bridge.poll_once(end=START + timedelta(seconds=20))
    assert recovered.continuity_break is True
    assert recovered.poll_gap_seconds == 10.0
    assert recovered.decisions[0].action == "NO_TRADE"
    assert "Warming up" in recovered.decisions[0].reason
    assert collector.totals.successful_polls == 2
    assert collector.totals.failed_polls == 2



def test_failed_engine_batch_rolls_back_collector_and_engine_atomically(monkeypatch):
    bridge, collector = make_bridge([[
        quote(1796904009100), quote(1796904009200), quote(1796904009300)
    ]])
    original_update = __import__(
        "app.intelligence.decision_engine", fromlist=["IntegratedDecisionEngine"]
    ).IntegratedDecisionEngine.update
    calls = {"count": 0}

    def fail_on_second(self, tick):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("synthetic engine processing failure")
        return original_update(self, tick)

    with monkeypatch.context() as patch:
        patch.setattr(
            "app.intelligence.decision_engine.IntegratedDecisionEngine.update",
            fail_on_second,
        )
        with pytest.raises(RuntimeError, match="synthetic engine processing failure"):
            bridge.poll_once(end=START + timedelta(seconds=10))

    assert collector.last_poll_end is None
    assert collector.totals.successful_polls == 0
    assert bridge.last_processed_timestamp is None
    assert bridge.engine._last_timestamp is None

    # The scripted terminal returns the same history batch on retry.
    collector.source.mt5.responses.append([
        quote(1796904009100), quote(1796904009200), quote(1796904009300)
    ])
    retry = bridge.poll_once(end=START + timedelta(seconds=10))
    assert len(retry.decisions) == 3
    assert collector.last_poll_end == START + timedelta(seconds=10)
    assert bridge.last_processed_timestamp == retry.decisions[-1].observed_at


def test_suffixed_exness_symbol_uses_canonical_checkpoint_key_and_restores(tmp_path):
    store = MT5CheckpointStore(tmp_path / "suffixed-bridge.sqlite")
    first, _ = make_bridge([[quote(1796904009100), quote(1796904009200)]])
    first.collector.source.symbol = "XAUUSDm"
    first.poll_once(end=START + timedelta(seconds=10))
    first.save_checkpoint(store)
    state = store.load(feed_id="exness-mt5", symbol="XAUUSD")
    assert state["collector"]["symbol"] == "XAUUSDm"
    assert store.load(feed_id="exness-mt5", symbol="XAUUSDm") is None
    resumed, collector = make_bridge([[quote(1796904009100), quote(1796904009200), quote(1796904009300)]])
    resumed.collector.source.symbol = "XAUUSDm"
    assert resumed.load_checkpoint(store) is True
    result = resumed.poll_once(end=START + timedelta(seconds=11))
    assert len(result.decisions) == 1
    assert collector.totals.successful_polls == 2


def test_suffixed_checkpoint_rejects_different_broker_symbol(tmp_path):
    store = MT5CheckpointStore(tmp_path / "mismatched-symbol.sqlite")
    first, _ = make_bridge([[quote(1796904009100)]])
    first.collector.source.symbol = "XAUUSDm"
    first.poll_once(end=START + timedelta(seconds=10))
    first.save_checkpoint(store)
    resumed, _ = make_bridge([[]])
    with pytest.raises(ValueError, match="configuration mismatch"):
        resumed.load_checkpoint(store)
