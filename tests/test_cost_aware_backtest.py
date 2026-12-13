from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace

import pytest

from app.intelligence.cost_aware_backtest import BacktestConfig, backtest_csv, run_backtest
from app.models import Tick


class ScriptedEngine:
    def __init__(self, actions):
        self.actions = iter(actions)

    def update(self, tick):
        return SimpleNamespace(action=next(self.actions, "NO_TRADE"))


def ticks(prices, spread=1.0):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(
            symbol="XAUUSD",
            timestamp=start + timedelta(seconds=i),
            bid=price,
            ask=price + spread,
            source="approved-test-feed",
        )
        for i, price in enumerate(prices)
    ]


def test_signal_enters_on_next_quote_and_long_exits_at_bid():
    data = ticks([100.0, 101.0, 103.0, 104.0])
    result = run_backtest(
        data,
        config=BacktestConfig(holding_ticks=2),
        engine=ScriptedEngine(["BUY", "NO_TRADE", "NO_TRADE", "NO_TRADE"]),
    )
    assert result.trades_closed == 1
    trade = result.trades[0]
    assert trade.signal_timestamp.endswith("00:00:00Z")
    assert trade.entry_timestamp.endswith("00:00:01Z")
    assert trade.exit_timestamp.endswith("00:00:03Z")
    assert trade.entry_price == pytest.approx(102.0)
    assert trade.exit_price == pytest.approx(104.0)
    assert trade.net_return_bps > 0


def test_short_uses_bid_entry_and_ask_exit():
    data = ticks([100.0, 99.0, 97.0])
    result = run_backtest(
        data,
        config=BacktestConfig(holding_ticks=1),
        engine=ScriptedEngine(["SELL", "NO_TRADE", "NO_TRADE"]),
    )
    trade = result.trades[0]
    assert trade.entry_price == pytest.approx(99.0)
    assert trade.exit_price == pytest.approx(98.0)
    assert trade.net_return_bps > 0


def test_commission_slippage_and_financing_reduce_net_return():
    data = ticks([100.0, 101.0, 103.0])
    free = run_backtest(
        data, config=BacktestConfig(holding_ticks=1),
        engine=ScriptedEngine(["BUY", "NO_TRADE", "NO_TRADE"]),
    )
    costly = run_backtest(
        data,
        config=BacktestConfig(
            holding_ticks=1,
            commission_bps_per_side=1.0,
            slippage_bps_per_side=1.0,
            financing_bps_per_tick=0.5,
        ),
        engine=ScriptedEngine(["BUY", "NO_TRADE", "NO_TRADE"]),
    )
    assert costly.trades[0].net_return_bps < free.trades[0].net_return_bps
    assert costly.total_costs_bps > 0.5


def test_incomplete_final_position_is_not_fabricated_as_closed_trade():
    result = run_backtest(
        ticks([100.0, 101.0, 102.0]),
        config=BacktestConfig(holding_ticks=5),
        engine=ScriptedEngine(["BUY", "NO_TRADE", "NO_TRADE"]),
    )
    assert result.trades_closed == 0
    assert result.trades_unclosed_at_end == 1
    assert result.expectancy_bps is None


def test_mixed_feeds_and_nonchronological_quotes_fail_closed():
    data = ticks([100.0, 101.0])
    data[1] = data[1].model_copy(update={"source": "other-feed"})
    with pytest.raises(ValueError, match="exactly one"):
        run_backtest(data, engine=ScriptedEngine(["NO_TRADE", "NO_TRADE"]))

    data = ticks([100.0, 101.0])
    data[1] = data[0]
    with pytest.raises(ValueError, match="chronological"):
        run_backtest(data, engine=ScriptedEngine(["NO_TRADE", "NO_TRADE"]))


def test_backtest_config_rejects_negative_or_invalid_costs():
    with pytest.raises(ValueError):
        BacktestConfig(holding_ticks=0)
    with pytest.raises(ValueError):
        BacktestConfig(commission_bps_per_side=-1)



def write_approved_dataset(tmp_path, *, rights_status="research_approved", invalid_row=False):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = ["timestamp,bid,ask"]
    for i in range(65):
        stamp = (start + timedelta(seconds=i)).isoformat()
        price = 2000 + i * 0.2
        rows.append(f"{stamp},{price},{price + 0.1}")
    if invalid_row:
        rows.insert(4, "not-a-time,broken,row")
    data = ("\n".join(rows) + "\n").encode()
    dataset = tmp_path / "gold.csv"
    dataset.write_bytes(data)
    manifest = {
        "dataset_id": "paper-backtest-fixture",
        "instrument": "XAUUSD",
        "market_type": "spot_otc",
        "provider": "test-provider",
        "feed_id": "test-feed",
        "source_description": "Synthetic test fixture only",
        "file_format": "csv",
        "timestamp_timezone": "UTC",
        "timestamp_precision": "second",
        "coverage_start": start.isoformat(),
        "coverage_end_exclusive": (start + timedelta(days=1)).isoformat(),
        "bid_field": "bid",
        "ask_field": "ask",
        "license_name": "Synthetic fixture",
        "license_url": "https://example.com/test",
        "rights_status": rights_status,
        "rights_evidence": "Synthetic fixture; no third-party market data",
        "attribution_required": False,
        "redistribution_allowed": False,
        "source_file": "gold.csv",
        "source_sha256": hashlib.sha256(data).hexdigest(),
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


def test_backtest_csv_requires_approved_rights_and_verified_manifest(tmp_path):
    manifest = write_approved_dataset(tmp_path, rights_status="pending_review")
    with pytest.raises(PermissionError, match="not approved"):
        backtest_csv(manifest)


def test_backtest_csv_runs_hash_verified_manifest_dataset(tmp_path):
    manifest = write_approved_dataset(tmp_path)
    result = backtest_csv(manifest, config=BacktestConfig(holding_ticks=2))
    assert result.quotes_seen == 65
    assert result.source == "test-provider:test-feed"
    assert result.paper_only is True


def test_backtest_csv_fails_closed_on_malformed_rows(tmp_path):
    manifest = write_approved_dataset(tmp_path, invalid_row=True)
    with pytest.raises(ValueError, match="invalid CSV quote"):
        backtest_csv(manifest)
