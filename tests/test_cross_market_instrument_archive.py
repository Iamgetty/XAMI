from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from app.data.cross_market_instrument_archive import CrossMarketInstrumentArchive
from app.intelligence.etf_sessions import ETFExchangeSession, ETFQuote
from app.intelligence.gold_futures_curve import GoldFutureContract, GoldFutureQuote

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 14, 30, tzinfo=UTC)


def etf_quote(second=0, *, received=None, price="100"):
    return ETFQuote(provider="etf-feed", feed_id="gld", instrument="GLD",
        source_timestamp=T0+timedelta(seconds=second),
        received_at=T0+timedelta(seconds=second if received is None else received),
        bid=price, ask=str(float(price)+0.1), currency="USD", quote_unit="USD/share",
        adjustment_factor="1.5", adjustment_evidence_ref="adjustment-grant",
        rights_status="research_approved", rights_evidence_ref="rights-grant")


def etf_session():
    return ETFExchangeSession("XNYS-2026-12-12",T0,T0+timedelta(hours=6,minutes=30),"calendar-grant")


def future_contract(month="2027-02"):
    return GoldFutureContract(instrument="GC",contract_month=month,
        last_trade_at=T0+timedelta(days=30),first_notice_at=T0+timedelta(days=28),
        currency="USD",quote_unit="USD/oz",tick_size="0.1",provider="futures-feed",
        metadata_evidence_ref="exchange-calendar-grant")


def future_quote(second=0, *, received=None, month="2027-02", price="2000"):
    return GoldFutureQuote(provider="futures-feed",instrument="GC",contract_month=month,
        source_timestamp=T0+timedelta(seconds=second),
        received_at=T0+timedelta(seconds=second if received is None else received),
        bid=price,ask=str(float(price)+0.2),currency="USD",quote_unit="USD/oz",
        rights_status="research_approved",rights_evidence_ref="futures-rights-grant")


def test_etf_archive_restarts_with_share_units_session_and_adjustment_metadata(tmp_path):
    path=tmp_path/"cross.sqlite"
    store=CrossMarketInstrumentArchive(path)
    event_id=store.append_etf(etf_quote(),etf_session(),raw_payload=b"original-gld-row")
    reopened=CrossMarketInstrumentArchive(path)
    assert reopened.verify_event(event_id)
    quotes,sessions=reopened.load_etf(event_time=T0,availability_time=T0+timedelta(seconds=1))
    assert len(quotes)==1 and len(sessions)==1
    assert quotes[0].quote_unit=="USD/share"
    assert quotes[0].adjustment_factor==pytest.approx(1.5)
    assert sessions[0].calendar_evidence_ref=="calendar-grant"
    assert reopened.integrity_check()==("ok",)


def test_etf_replay_excludes_future_and_late_quotes(tmp_path):
    store=CrossMarketInstrumentArchive(tmp_path/"causal.sqlite")
    store.append_etf(etf_quote(0),etf_session(),raw_payload=b"base")
    store.append_etf(etf_quote(10,received=20),etf_session(),raw_payload=b"late")
    store.append_etf(etf_quote(12),etf_session(),raw_payload=b"future")
    quotes,_=store.load_etf(event_time=T0+timedelta(seconds=10),
                            availability_time=T0+timedelta(seconds=11))
    assert len(quotes)==1 and quotes[0].source_timestamp==T0


def test_future_archive_preserves_contract_month_and_metadata_without_stitching(tmp_path):
    path=tmp_path/"futures.sqlite"
    store=CrossMarketInstrumentArchive(path)
    store.append_future(future_quote(),future_contract(),raw_payload=b"gc-feb")
    store.append_future(future_quote(month="2027-04",price="2010"),
                        future_contract("2027-04"),raw_payload=b"gc-apr")
    quotes,contracts=CrossMarketInstrumentArchive(path).load_futures(
        event_time=T0,availability_time=T0+timedelta(seconds=1))
    assert {q.contract_month for q in quotes}=={"2027-02","2027-04"}
    assert {c.contract_month for c in contracts}=={"2027-02","2027-04"}
    assert all(q.quote_unit=="USD/oz" for q in quotes)
    assert all(c.first_notice_at==T0+timedelta(days=28) for c in contracts)


def test_futures_metadata_must_match_quote_identity_and_remain_stable(tmp_path):
    store=CrossMarketInstrumentArchive(tmp_path/"metadata.sqlite")
    wrong=GoldFutureContract(instrument="GC",contract_month="2027-02",
        last_trade_at=T0+timedelta(days=31),first_notice_at=T0+timedelta(days=28),
        currency="USD",quote_unit="USD/oz",tick_size="0.1",provider="futures-feed",
        metadata_evidence_ref="different-calendar-grant")
    store.append_future(future_quote(),future_contract(),raw_payload=b"first")
    with pytest.raises(ValueError,match="conflicting"):
        store.append_future(future_quote(),wrong,raw_payload=b"conflict")


def test_duplicate_source_identity_is_idempotent_only_for_identical_payload(tmp_path):
    store=CrossMarketInstrumentArchive(tmp_path/"identity.sqlite")
    q=etf_quote()
    first=store.append_etf(q,etf_session(),raw_payload=b"same")
    assert store.append_etf(q,etf_session(),raw_payload=b"same")==first
    with pytest.raises(ValueError,match="conflicting"):
        store.append_etf(q,etf_session(),raw_payload=b"different")


def test_unapproved_rights_and_quotes_outside_session_fail_closed(tmp_path):
    store=CrossMarketInstrumentArchive(tmp_path/"rights.sqlite")
    with pytest.raises(PermissionError):
        store._append(event_type="etf",provider="p",feed_id="f",instrument="i",
            contract_month="",source_timestamp=T0,received_at=T0,normalized={},
            raw_payload=b"x",rights_status="pending",rights_evidence_ref="grant",
            retention_expires_at=None)
    with pytest.raises(ValueError,match="inside"):
        store.append_etf(etf_quote(-1),etf_session(),raw_payload=b"outside")


def test_retention_purge_is_audited_and_append_only(tmp_path):
    store=CrossMarketInstrumentArchive(tmp_path/"retention.sqlite")
    expired=store.append_etf(etf_quote(),etf_session(),raw_payload=b"expired",
        retention_expires_at=T0+timedelta(seconds=1))
    active=store.append_future(future_quote(),future_contract(),raw_payload=b"active",
        retention_expires_at=T0+timedelta(days=1))
    assert store.purge_expired(as_of=T0+timedelta(seconds=1))==(expired,)
    assert store.verify_event(active)
    with sqlite3.connect(store.path) as db:
        with pytest.raises(sqlite3.IntegrityError,match="append-only"):
            db.execute("DELETE FROM cross_market_instrument_events WHERE event_id=?",(active,))


def test_replay_capacity_rejects_instead_of_silently_truncating(tmp_path):
    store=CrossMarketInstrumentArchive(tmp_path/"capacity.sqlite")
    for second in range(2):
        store.append_etf(etf_quote(second),etf_session(),raw_payload=f"row-{second}".encode())
    with pytest.raises(ValueError,match="capacity"):
        store.load_etf(event_time=T0+timedelta(seconds=2),
                       availability_time=T0+timedelta(seconds=3),max_rows=1)
