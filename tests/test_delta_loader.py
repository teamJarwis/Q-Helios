from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.data_sources.delta import DeltaError, fetch_candles

START = datetime(2026, 11, 1, tzinfo=timezone.utc)


def fake_delta(handler):
    return httpx.Client(base_url="https://fake.delta", transport=httpx.MockTransport(handler))


def candle(t, close=100.0, **extra):
    return {"time": t, "open": close, "high": close + 1, "low": close - 1,
            "close": close, "volume": 5.0, **extra}


def test_converts_and_sorts_candles():
    t0 = int(START.timestamp())

    def handler(request):
        return httpx.Response(200, json={"success": True,
                                         "result": [candle(t0 + 3600, 101), candle(t0, 100)]})

    rows = fetch_candles("BTCUSD", START, START + timedelta(hours=2), client=fake_delta(handler))
    assert [r["close"] for r in rows] == [100, 101]
    assert rows[0]["observed_at"] == START
    assert rows[0]["symbol"] == "BTCUSD" and rows[0]["interval"] == "1h"
    assert rows[0]["source"] == "delta-india"


def test_asks_in_30_day_chunks_and_drops_duplicates():
    asked = []
    t0 = int(START.timestamp())

    def handler(request):
        asked.append((int(request.url.params["start"]), int(request.url.params["end"])))
        return httpx.Response(200, json={"success": True, "result": [candle(t0)]})

    rows = fetch_candles("ETHUSD", START, START + timedelta(days=75), client=fake_delta(handler))
    assert len(asked) == 3
    assert asked[0][1] == asked[1][0]
    assert len(rows) == 1


def test_skips_impossible_candles():
    t0 = int(START.timestamp())

    def handler(request):
        return httpx.Response(200, json={"success": True, "result": [
            candle(t0, 100), candle(t0 + 3600, 0), {"time": t0 + 7200, "close": 50, "high": 40},
        ]})

    rows = fetch_candles("BTCUSD", START, START + timedelta(hours=3), client=fake_delta(handler))
    assert [r["close"] for r in rows] == [100]


def test_delta_error_is_raised():
    def handler(request):
        return httpx.Response(200, json={"success": False, "error": {"code": "invalid_symbol"}})

    with pytest.raises(DeltaError):
        fetch_candles("NOPE", START, START + timedelta(hours=1), client=fake_delta(handler))



from app.data_sources.delta import atm_implied_vol, fetch_implied_vol, parse_expiry

NOW = datetime(2026, 12, 8, 18, tzinfo=timezone.utc)


def option(kind, strike, expiry, iv, spot=46800):
    return {"symbol": f"{kind}-BTC-{strike}-{expiry}", "strike_price": str(strike),
            "spot_price": str(spot), "quotes": {"mark_iv": str(iv)}}


def test_parse_expiry():
    assert parse_expiry("C-BTC-60000-271126") == datetime(2026, 11, 27, 12, tzinfo=timezone.utc)
    assert parse_expiry("BTCUSD") is None


def test_atm_iv_uses_nearest_expiry_and_strike_closest_to_spot():
    tickers = [
        option("C", 46800, "091226", 2.00),
        option("C", 46000, "101226", 0.70),
        option("C", 47000, "101226", 0.60),
        option("P", 47000, "101226", 0.64),
        option("C", 47000, "251226", 0.90),
    ]
    iv = atm_implied_vol(tickers, NOW)
    assert iv["iv_pct"] == 62.0
    assert iv["strike"] == 47000
    assert iv["expiry"] == datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def test_atm_iv_none_without_usable_options():
    assert atm_implied_vol([], NOW) is None
    assert atm_implied_vol([option("C", 47000, "101226", 0)], NOW) is None


def test_fetch_implied_vol_asks_delta_for_options():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        far = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%d%m%y")
        return httpx.Response(200, json={"success": True, "result": [option("C", 47000, far, 0.55)]})

    iv = fetch_implied_vol("BTC", client=fake_delta(handler))
    assert iv["iv_pct"] == 55.0
    assert seen["underlying_asset_symbols"] == "BTC"
    assert "call_options" in seen["contract_types"]
