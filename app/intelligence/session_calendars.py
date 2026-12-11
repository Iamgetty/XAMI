"""Provider-specific market-session calendars used by causal replay."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.intelligence.cross_market import GoldMarketObservation


class MarketSessionClosed(ValueError):
    """An observation timestamp falls outside the configured market session."""


class TickFeedMetalsSessionCalendar:
    """TickFeed-documented metals schedule in the America/New_York timezone.

    Sunday 18:00 through Friday 17:00 New York, with a daily 17:00-18:00
    break. The provider says exchange holidays are not modelled; this calendar
    therefore does not claim holiday completeness.
    """

    timezone = ZoneInfo("America/New_York")
    open_time = time(18, 0)
    close_time = time(17, 0)

    def __call__(self, observation: GoldMarketObservation) -> str:
        if observation.provider.lower() != "tickfeed":
            raise ValueError("TickFeed calendar requires provider=tickfeed")
        if observation.instrument.upper() != "XAUUSD" or observation.market_type != "spot_otc":
            raise ValueError("TickFeed metals calendar only supports spot/OTC XAUUSD")
        local = observation.source_timestamp.astimezone(self.timezone)
        weekday = local.weekday()  # Monday=0, Sunday=6
        current_time = local.timetz().replace(tzinfo=None)

        if weekday == 5:
            raise MarketSessionClosed("TickFeed metals market is closed on Saturday")
        if weekday == 6:
            if current_time < self.open_time:
                raise MarketSessionClosed("TickFeed metals market opens Sunday at 18:00 New York")
            session_sunday = local.date()
        else:
            if current_time >= self.close_time and current_time < self.open_time:
                raise MarketSessionClosed("TickFeed metals daily break is 17:00-18:00 New York")
            if weekday == 4 and current_time >= self.close_time:
                raise MarketSessionClosed("TickFeed metals market closes Friday at 17:00 New York")
            days_since_sunday = (weekday + 1) % 7
            session_sunday = local.date() - timedelta(days=days_since_sunday)

        return f"tickfeed-metals-week-{session_sunday.isoformat()}"
