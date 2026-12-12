from datetime import datetime, timedelta, timezone

from app.data.cross_market_event_store import CrossMarketEventStore
from app.data.cross_market_instrument_archive import CrossMarketInstrumentArchive
from app.data.macro_context_archive import MacroContextArchive
from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.cross_market_replay import CrossMarketArchiveReplayer, ReplayStream
from app.intelligence.etf_sessions import ETFExchangeSession, ETFQuote
from app.intelligence.gold_futures_curve import GoldFutureContract, GoldFutureQuote
from app.intelligence.macro_driver_context import MacroDriverObservation
from app.intelligence.macro_event_context import MacroCalendarEvent
from app.intelligence.research_archive_bundle import ResearchArchiveBundle
from app.intelligence.research_context_features import ResearchContextPipeline

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def test_real_sqlite_archives_replay_through_end_to_end_research_pipeline(tmp_path):
    gold_store = CrossMarketEventStore(tmp_path / "gold.sqlite")
    macro_store = MacroContextArchive(tmp_path / "macro.sqlite")
    instruments = CrossMarketInstrumentArchive(tmp_path / "instruments.sqlite")

    for second, price in ((0, "2000.0"), (1, "2001.0")):
        observation = GoldMarketObservation(
            provider="broker-a",
            feed_id="exness-readonly-test",
            instrument="XAUUSD",
            market_type="broker_cfd",
            source_timestamp=T0 + timedelta(seconds=second),
            received_at=T0 + timedelta(seconds=second, milliseconds=100),
            bid=price,
            ask=str(float(price) + 0.2),
            currency="USD",
            quote_unit="USD/oz",
            rights_status="research_approved",
            rights_evidence_ref="synthetic-integration-fixture",
        )
        gold_store.append(
            observation,
            payload=f"gold-{second}".encode(),
            content_type="application/json",
        )

    for second, value in ((0, "100"), (1, "101")):
        driver = MacroDriverObservation(
            provider="macro-vendor",
            feed_id="dxy-history",
            instrument="DXY",
            driver_kind="dxy",
            source_timestamp=T0 + timedelta(seconds=second),
            received_at=T0 + timedelta(seconds=second, milliseconds=100),
            value=value,
            unit="index_points",
            rights_status="research_approved",
            rights_evidence_ref="synthetic-integration-fixture",
        )
        macro_store.append_driver(
            driver,
            raw_payload=f"dxy-{second}".encode(),
        )

    calendar = MacroCalendarEvent(
        provider="calendar-vendor",
        event_id="policy-event-1",
        region="US",
        category="central_bank",
        title="Policy rate decision",
        scheduled_at=T0 + timedelta(seconds=30),
        published_at=None,
        received_at=T0 - timedelta(minutes=1),
        importance="high",
        rights_status="research_approved",
        rights_evidence_ref="synthetic-integration-fixture",
    )
    macro_store.append_calendar(calendar, raw_payload=b"calendar-event")

    session = ETFExchangeSession(
        "XNYS-2026-12-12",
        T0 - timedelta(hours=1),
        T0 + timedelta(hours=6),
        "synthetic-calendar-fixture",
    )
    etf = ETFQuote(
        provider="etf-vendor",
        feed_id="gld-feed",
        instrument="GLD",
        source_timestamp=T0 + timedelta(seconds=1),
        received_at=T0 + timedelta(seconds=1, milliseconds=100),
        bid="200",
        ask="200.1",
        currency="USD",
        quote_unit="USD/share",
        adjustment_factor="1",
        adjustment_evidence_ref="synthetic-adjustment-fixture",
        rights_status="research_approved",
        rights_evidence_ref="synthetic-integration-fixture",
    )
    instruments.append_etf(etf, session, raw_payload=b"gld-row")

    contract = GoldFutureContract(
        instrument="GC",
        contract_month="2027-02",
        last_trade_at=T0 + timedelta(days=30),
        first_notice_at=T0 + timedelta(days=28),
        currency="USD",
        quote_unit="USD/oz",
        tick_size="0.1",
        provider="futures-vendor",
        metadata_evidence_ref="synthetic-exchange-calendar",
    )
    future = GoldFutureQuote(
        provider="futures-vendor",
        instrument="GC",
        contract_month="2027-02",
        source_timestamp=T0 + timedelta(seconds=1),
        received_at=T0 + timedelta(seconds=1, milliseconds=100),
        bid="2000",
        ask="2000.2",
        currency="USD",
        quote_unit="USD/oz",
        rights_status="research_approved",
        rights_evidence_ref="synthetic-integration-fixture",
    )
    instruments.append_future(future, contract, raw_payload=b"gc-feb-row")

    bundle = ResearchArchiveBundle(
        gold_replayer=CrossMarketArchiveReplayer(gold_store),
        macro_archive=macro_store,
        instrument_archive=instruments,
    )
    pipeline = ResearchContextPipeline(archive_bundle=bundle)
    result = pipeline.run(
        (ReplayStream("broker-a", "exness-readonly-test"),),
        event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=3),
        replay_options={
            "max_source_age": timedelta(seconds=5),
            "max_receive_age": timedelta(seconds=5),
        },
        feature_options={
            "macro_lookback": timedelta(seconds=30),
            "macro_max_source_age": timedelta(seconds=5),
            "macro_max_receive_age": timedelta(seconds=5),
        },
    )

    assert result.diagnostic_only is True
    assert result.archive.diagnostic_only is True
    assert result.archive.event_time == T0 + timedelta(seconds=2)
    assert result.archive.availability_time == T0 + timedelta(seconds=3)
    assert len(result.archive.gold.states) == 1
    assert len(result.archive.etf_quotes) == 1
    assert result.archive.etf_quotes[0].session_id == session.session_id
    assert len(result.archive.futures_quotes) == 1
    assert len(result.archive.futures_contracts) == 1
    assert result.features.macro_drivers.features[0].change == 1.0
    assert len(result.features.etfs) == 1
    assert len(result.features.futures) == 1
    assert result.features.diagnostic_only is True
    assert result.features.gold.event_time == T0 + timedelta(seconds=2)
    assert result.features.volatility.diagnostic_only is True
    assert len(result.features.volatility.streams) == 1
    assert result.features.volatility.streams[0].status == "INSUFFICIENT_OBSERVATIONS"
