import argparse
import time
from datetime import datetime, timedelta, timezone

import httpx

from app.schemas.market_data import CandleCreate

BASE_URL = "https://api.india.delta.exchange"
SOURCE = "delta-india"
CHUNK_DAYS = 30
DEFAULT_SYMBOLS = ["BTCUSD", "ETHUSD", "XRPUSD", "SOLUSD", "XAUTUSD"]
OPTION_ASSETS = {"BTC", "ETH"}
RESOLUTION_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


class DeltaError(RuntimeError):
    pass


def fetch_candles(
    symbol: str,
    start: datetime,
    end: datetime,
    resolution: str = "1h",
    client: httpx.Client | None = None,
) -> list[dict]:
    own_client = client is None
    client = client or httpx.Client(base_url=BASE_URL, timeout=30)
    candles: dict[int, dict] = {}
    try:
        chunk_start = start
        while chunk_start < end:
            chunk_end = min(chunk_start + timedelta(days=CHUNK_DAYS), end)
            response = client.get("/v2/history/candles", params={
                "resolution": resolution,
                "symbol": symbol,
                "start": int(chunk_start.timestamp()),
                "end": int(chunk_end.timestamp()),
            })
            response.raise_for_status()
            body = response.json()
            if not body.get("success"):
                raise DeltaError(f"Delta returned an error for {symbol}: {body.get('error')}")
            for raw in body.get("result") or []:
                candles[int(raw["time"])] = raw
            chunk_start = chunk_end
    finally:
        if own_client:
            client.close()

    rows = []
    for t in sorted(candles):
        raw = candles[t]
        try:
            candle = CandleCreate(
                symbol=symbol,
                observed_at=datetime.fromtimestamp(t, tz=timezone.utc),
                interval=resolution,
                open=raw.get("open"),
                high=raw.get("high"),
                low=raw.get("low"),
                close=raw.get("close"),
                volume=raw.get("volume"),
                source=SOURCE,
            )
        except ValueError:
            continue
        rows.append(candle.model_dump())
    return rows


def parse_expiry(symbol: str) -> datetime | None:
    try:
        return datetime.strptime(symbol.rsplit("-", 1)[1], "%d%m%y").replace(
            hour=12, tzinfo=timezone.utc)
    except (IndexError, ValueError):
        return None


def atm_implied_vol(tickers: list[dict], now: datetime, min_hours: float = 24) -> dict | None:
    options = []
    for t in tickers:
        expiry = parse_expiry(t.get("symbol", ""))
        try:
            iv = float((t.get("quotes") or {}).get("mark_iv") or 0)
            strike = float(t["strike_price"])
            spot = float(t["spot_price"])
        except (KeyError, TypeError, ValueError):
            continue
        if expiry is None or iv <= 0 or spot <= 0:
            continue
        if expiry - now < timedelta(hours=min_hours):
            continue
        options.append((expiry, strike, spot, iv))
    if not options:
        return None

    nearest = min(o[0] for o in options)
    same_expiry = [o for o in options if o[0] == nearest]
    spot = same_expiry[0][2]
    closest = min(abs(o[1] - spot) for o in same_expiry)
    atm = [o for o in same_expiry if abs(o[1] - spot) == closest]
    strike = atm[0][1]
    ivs = [o[3] for o in atm if o[1] == strike]
    return {"iv_pct": round(100 * sum(ivs) / len(ivs), 4),
            "expiry": nearest, "strike": strike, "spot": spot}


def fetch_implied_vol(asset: str, client: httpx.Client | None = None) -> dict | None:
    own_client = client is None
    client = client or httpx.Client(base_url=BASE_URL, timeout=30)
    try:
        response = client.get("/v2/tickers", params={
            "contract_types": "call_options,put_options",
            "underlying_asset_symbols": asset,
        })
        response.raise_for_status()
        body = response.json()
        if not body.get("success"):
            raise DeltaError(f"Delta returned an error for {asset} options: {body.get('error')}")
        return atm_implied_vol(body.get("result") or [], datetime.now(timezone.utc))
    finally:
        if own_client:
            client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Load Delta Exchange price candles into Neon.")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--resolution", default="1h", choices=list(RESOLUTION_SECONDS))
    parser.add_argument("--no-iv", action="store_true", help="skip the live implied volatility")
    args = parser.parse_args()

    from app.database.candles import upsert_candles
    from app.database.connection import SessionLocal

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)
    with SessionLocal() as db:
        for symbol in args.symbols:
            started = time.perf_counter()
            rows = fetch_candles(symbol, start, end, args.resolution)
            iv = None
            wants_iv = not args.no_iv and symbol.removesuffix("USD") in OPTION_ASSETS
            if rows and wants_iv:
                iv = fetch_implied_vol(symbol.removesuffix("USD"))
                if iv:
                    rows[-1]["implied_volatility"] = iv["iv_pct"]
            saved = upsert_candles(db, rows)
            if rows:
                first, last = rows[0]["observed_at"], rows[-1]["observed_at"]
                print(f"{symbol}: saved {saved} {args.resolution} candles "
                      f"({first:%d %b %Y} → {last:%d %b %Y %H:%M} UTC, "
                      f"last close {rows[-1]['close']:,.2f}) in {time.perf_counter() - started:.1f}s")
                if iv:
                    print(f"   implied volatility {iv['iv_pct']:.1f}% (options expiring "
                          f"{iv['expiry']:%d %b %Y}, strike {iv['strike']:,.0f}), saved on the {last:%H:%M} candle")
                elif wants_iv:
                    print("   no implied volatility: Delta had no usable options for it")
            else:
                print(f" {symbol}: Delta returned no candles")


if __name__ == "__main__":
    main()
