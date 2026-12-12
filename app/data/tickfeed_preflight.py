"""Credential-safe, read-only TickFeed account preflight.

Default checks use free account/symbol endpoints. --live-price checks the live
XAUUSD quote endpoint. --sample-tick makes one billable historical-tick
request (one started 1,000-tick unit) and must be explicit.
"""
from __future__ import annotations

import argparse
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://api.tickfeed.pro"


class TickFeedPreflightError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None,
                 provider_code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.provider_code = provider_code


def _get_json(path: str, api_key: str, *, params: dict[str, str] | None = None, timeout: float = 15.0):
    query = f"?{urlencode(params)}" if params else ""
    request = Request(
        f"{BASE_URL}{path}{query}",
        headers={
            "X-API-Key": api_key,
            "Accept": "application/json",
            "User-Agent": "XAMI/0.1 TickFeed read-only preflight",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
            headers = response.headers
    except HTTPError as exc:
        # Report only an allowlisted provider code; never echo body, URL or key.
        safe_codes = {
            "unauthorized", "insufficient_balance", "account_inactive",
            "two_factor_required", "ip_rate_limited", "unsupported_symbol",
            "invalid_parameters", "invalid_range", "rate_limited",
            "upstream_unavailable", "data_unavailable",
            "upstream_symbol_missing", "busy",
        }
        provider_code = None
        try:
            error_payload = json.loads(exc.read(8192))
            candidate = error_payload.get("error", {}).get("code")
            if isinstance(candidate, str) and candidate in safe_codes:
                provider_code = candidate
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError):
            pass
        suffix = f" ({provider_code})" if provider_code else ""
        raise TickFeedPreflightError(
            f"TickFeed {path} HTTP {exc.code}{suffix}",
            status_code=exc.code,
            provider_code=provider_code,
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise TickFeedPreflightError(f"TickFeed transport failure: {type(exc).__name__}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TickFeedPreflightError("TickFeed returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise TickFeedPreflightError("TickFeed returned an unexpected response shape")
    return payload, headers


def run_preflight(*, api_key: str, sample_tick: bool = False, live_price: bool = False) -> dict:
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Set TICKFEED_API_KEY in the process environment")
    usage, usage_headers = _get_json("/v1/usage", api_key)
    symbols, _ = _get_json("/v1/symbols", api_key)
    result = {
        "status": "authenticated",
        "provider": "TickFeed",
        "execution_instrument": "XAUUSD",
        "account_usage_response_fields": sorted(usage.keys()),
        "balance_header_present": bool(usage_headers.get("X-Balance")),
        "symbols_response_fields": sorted(symbols.keys()),
        "xauusd_listed": "XAUUSD" in json.dumps(symbols).upper(),
        "live_price_requested": False,
        "live_price": None,
        "sample_tick_requested": False,
        "sample_tick_count": 0,
        "sample_tick_time": None,
    }
    if live_price:
        quote, _ = _get_json("/v1/price/XAUUSD", api_key)
        bid, ask = quote.get("bid"), quote.get("ask")
        if (
            quote.get("symbol") != "XAUUSD"
            or isinstance(bid, bool) or not isinstance(bid, (int, float))
            or isinstance(ask, bool) or not isinstance(ask, (int, float))
            or bid <= 0 or ask < bid
            or not isinstance(quote.get("tick_time"), str)
        ):
            raise TickFeedPreflightError("TickFeed returned an invalid live XAUUSD quote")
        age = quote.get("age_seconds")
        if isinstance(age, bool) or not isinstance(age, (int, float)) or age < 0:
            raise TickFeedPreflightError("TickFeed returned an invalid live quote age")
        result["live_price_requested"] = True
        result["live_price"] = {
            "symbol": "XAUUSD",
            "bid": bid,
            "ask": ask,
            "spread": quote.get("spread"),
            "tick_time": quote["tick_time"],
            "age_seconds": age,
            "freshness": quote.get("freshness"),
            "market_open": quote.get("market_open"),
            "source": quote.get("source"),
        }
    if sample_tick:
        page, headers = _get_json("/v1/ticks/XAUUSD", api_key, params={"limit": "1"})
        ticks = page.get("ticks")
        if page.get("symbol") != "XAUUSD" or not isinstance(ticks, list):
            raise TickFeedPreflightError("TickFeed returned an invalid XAUUSD tick sample")
        result.update({
            "sample_tick_requested": True,
            "sample_tick_count": len(ticks),
            "sample_tick_time": ticks[0].get("time") if ticks else None,
            "sample_request_cost_header": headers.get("X-Request-Cost"),
        })
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live-price", action="store_true",
        help="check the live XAUUSD quote endpoint",
    )
    parser.add_argument(
        "--sample-tick", action="store_true",
        help="make one billable historical XAUUSD tick request; default checks are free",
    )
    args = parser.parse_args()
    try:
        result = run_preflight(
            api_key=os.environ.get("TICKFEED_API_KEY", ""),
            sample_tick=args.sample_tick,
            live_price=args.live_price,
        )
    except (ValueError, TickFeedPreflightError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
