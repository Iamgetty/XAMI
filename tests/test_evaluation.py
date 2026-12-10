from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation.engine import CostAwareEvaluator, EvaluationConfig
from app.models import Tick


def quotes(prices, spread=0.2, source="feed-a"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(
            symbol="XAUUSD", source=source,
            timestamp=start + timedelta(minutes=i),
            bid=price - spread / 2, ask=price + spread / 2,
        )
        for i, price in enumerate(prices)
    ]


def test_buy_pays_ask_and_exits_at_bid_after_latency():
    data = quotes([2000, 2001, 2002, 2003], spread=0.2)
    result = CostAwareEvaluator(EvaluationConfig(initial_cash=10_000)).run(
        data, {0: 1, 2: 0}
    )
    trade = result.closed_trades[0]
    assert trade.entry_price == pytest.approx(2001.1)
    assert trade.exit_price == pytest.approx(2002.9)
    assert trade.gross_pnl == pytest.approx(1.8)


def test_sell_pays_bid_and_covers_at_ask():
    data = quotes([2000, 1999, 1998, 1997], spread=0.2)
    result = CostAwareEvaluator().run(data, {0: -1, 2: 0})
    trade = result.closed_trades[0]
    assert trade.side == "SHORT"
    assert trade.entry_price == pytest.approx(1998.9)
    assert trade.exit_price == pytest.approx(1997.1)
    assert trade.gross_pnl == pytest.approx(1.8)


def test_commission_slippage_and_financing_reduce_net_trade_result():
    data = quotes([2000, 2002, 2002], spread=0.2)
    result = CostAwareEvaluator(EvaluationConfig(
        initial_cash=10_000, commission_per_unit=0.1,
        slippage_bps=1, financing_per_unit_per_day=24,
    )).run(data, {0: 1})
    trade = result.closed_trades[0]
    assert trade.net_pnl < trade.gross_pnl
    assert result.commission_paid > 0
    assert result.financing_paid > 0


def test_latency_is_never_zero_and_partial_fills_continue():
    data = quotes([2000, 2001, 2002, 2003, 2004], spread=0.2)
    result = CostAwareEvaluator(EvaluationConfig(
        max_units_per_fill=0.5, liquidate_at_end=True,
    )).run(data, {0: 1})
    assert result.partial_fills >= 1
    assert result.fill_count >= 2
    assert result.closed_trades
    assert result.open_units == pytest.approx(0.5)
    assert result.unrealized_pnl > 0


def test_wide_spread_rejects_intent():
    data = quotes([2000, 2001, 2002], spread=0.2)
    data[1] = Tick(
        symbol="XAUUSD", source="feed-a", timestamp=data[1].timestamp,
        bid=1999, ask=2001,
    )
    result = CostAwareEvaluator(EvaluationConfig(max_spread=0.5)).run(data, {0: 1})
    assert result.rejected_intents == 1
    assert result.fill_count == 0


def test_rejects_mixed_feeds_and_out_of_order_quotes():
    data = quotes([2000, 2001, 2002])
    mixed = [data[0], data[1].model_copy(update={"source": "feed-b"}), data[2]]
    with pytest.raises(ValueError, match="one XAUUSD provider"):
        CostAwareEvaluator().run(mixed, {0: 1})
    out_of_order = [data[1], data[0], data[2]]
    with pytest.raises(ValueError, match="chronological"):
        CostAwareEvaluator().run(out_of_order, {0: 1})


def test_intent_validation_and_no_future_same_tick_fill():
    data = quotes([2000, 2001, 2002])
    result = CostAwareEvaluator().run(data, {0: 1})
    assert result.closed_trades[0].opened_at == data[1].timestamp
    with pytest.raises(ValueError, match="indexes"):
        CostAwareEvaluator().run(data, {3: 1})
