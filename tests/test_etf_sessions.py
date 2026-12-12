from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.etf_sessions import ETFExchangeSession, ETFQuote, ETFSessions

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 14, 30, tzinfo=UTC)


def session():
    return ETFExchangeSession("XNYS-2026-12-12", T0, T0 + timedelta(hours=6, minutes=30),
                              "synthetic-calendar-fixture")


def quote(second, price, *, received_second=None, factor="1"):
    return ETFQuote(
        provider="etf-feed", feed_id="gld", instrument="GLD",
        source_timestamp=T0 + timedelta(seconds=second),
        received_at=T0 + timedelta(seconds=second if received_second is None else received_second),
        bid=price, ask=str(float(price) + 0.1), currency="USD", quote_unit="USD/share",
        adjustment_factor=factor, adjustment_evidence_ref="synthetic-adjustment-fixture",
        rights_status="research_approved", rights_evidence_ref="synthetic-rights-fixture",
    )


def test_open_session_reports_adjusted_return_instead_of_raw_share_price_return():
    result = ETFSessions(max_quote_age_seconds=60).snapshot(
        [quote(0, "100", factor="2"), quote(30, "101", factor="2")], [session()],
        event_time=T0 + timedelta(seconds=30),
        availability_time=T0 + timedelta(seconds=31), lookback_seconds=60,
    )
    assert result.session_status == "OPEN"
    assert result.quote_status == "READY"
    assert result.raw_mid == pytest.approx(101.05)
    assert result.adjusted_mid == pytest.approx(202.1)
    assert result.adjusted_change_bps == pytest.approx((202.1 / 200.1 - 1) * 10000)


def test_corporate_action_adjustment_factor_prevents_false_split_gap():
    result = ETFSessions(max_quote_age_seconds=60).snapshot(
        [quote(0, "200", factor="1"), quote(30, "100", factor="2")], [session()],
        event_time=T0 + timedelta(seconds=30),
        availability_time=T0 + timedelta(seconds=31), lookback_seconds=60,
    )
    assert result.raw_mid == pytest.approx(100.05)
    assert result.adjusted_mid == pytest.approx(200.1)
    assert abs(result.adjusted_change_bps) < 10


def test_stale_quote_is_not_carried_forward_as_current():
    result = ETFSessions(max_quote_age_seconds=5).snapshot(
        [quote(0, "100")], [session()],
        event_time=T0 + timedelta(seconds=20),
        availability_time=T0 + timedelta(seconds=21),
    )
    assert result.quote_status == "STALE"
    assert result.adjusted_change_bps is None


def test_future_and_late_quotes_are_excluded_by_both_clocks():
    result = ETFSessions().snapshot(
        [quote(10, "100"), quote(0, "101", received_second=20)], [session()],
        event_time=T0 + timedelta(seconds=5),
        availability_time=T0 + timedelta(seconds=5),
    )
    assert result.quote_status == "NO_DATA"


def test_closed_pre_market_and_post_market_are_distinguished():
    sessions = [session(), ETFExchangeSession(
        "XNYS-next", T0 + timedelta(days=1), T0 + timedelta(days=1, hours=6),
        "synthetic-calendar-fixture",
    )]
    builder = ETFSessions()
    before = builder.snapshot([quote(0, "100")], sessions,
                              event_time=T0 - timedelta(minutes=5),
                              availability_time=T0 - timedelta(minutes=4))
    after = builder.snapshot([quote(0, "100")], sessions,
                             event_time=T0 + timedelta(hours=7),
                             availability_time=T0 + timedelta(hours=7, seconds=1))
    closed = builder.snapshot([quote(0, "100")], sessions,
                              event_time=T0 + timedelta(days=2),
                              availability_time=T0 + timedelta(days=2, seconds=1))
    assert before.session_status == "PRE_MARKET"
    assert after.session_status == "POST_MARKET"
    assert closed.session_status == "CLOSED"


def test_outside_session_quotes_never_become_ready():
    result = ETFSessions().snapshot(
        [quote(0, "100")], [session()],
        event_time=T0 + timedelta(hours=7),
        availability_time=T0 + timedelta(hours=7, seconds=1),
    )
    assert result.quote_status == "OUTSIDE_SESSION"
    assert result.adjusted_change_bps is None


def test_unapproved_rights_bad_adjustment_and_overlapping_sessions_fail_closed():
    with pytest.raises(PermissionError):
        ETFQuote(
            provider="etf-feed", feed_id="gld", instrument="GLD",
            source_timestamp=T0, received_at=T0, bid="100", ask="100.1",
            currency="USD", quote_unit="USD/share", adjustment_factor="1",
            adjustment_evidence_ref="adj", rights_status="pending", rights_evidence_ref="rights",
        )
    with pytest.raises(ValueError, match="greater than zero"):
        quote(0, "100", factor="0")
    overlap = ETFExchangeSession("overlap", T0 + timedelta(hours=1),
                                 T0 + timedelta(hours=2), "calendar")
    with pytest.raises(ValueError, match="cannot overlap"):
        ETFSessions().snapshot([quote(0, "100")], [session(), overlap],
                               event_time=T0, availability_time=T0)
