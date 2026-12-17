import argparse
import json
import math
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np

from app.data_sources.delta import BASE_URL, OPTION_ASSETS, parse_expiry
from app.engines import pricing

MIN_HOURS = 24
VOL_LOW, VOL_HIGH = 0.01, 5.0
PAUSE = 0.1
MAX_GAP_PCT = 1.0
DATA_DIR = Path(__file__).resolve().parents[2] / "data"



def implied_vol(price, spot, strike, t_years, is_call, iterations: int = 60) -> np.ndarray:
    price, spot, strike, t, is_call = np.broadcast_arrays(
        *(np.asarray(x, dtype=float) for x in (price, spot, strike, t_years)), np.asarray(is_call, dtype=bool))
    low = np.full(price.shape, VOL_LOW)
    high = np.full(price.shape, VOL_HIGH)
    p_low = pricing.option_price(spot, strike, t, low, is_call)
    p_high = pricing.option_price(spot, strike, t, high, is_call)
    ok = (t > 0) & (price > p_low) & (price < p_high)
    for _ in range(iterations):
        mid = (low + high) / 2
        too_cheap = pricing.option_price(spot, strike, t, mid, is_call) < price
        low = np.where(too_cheap, mid, low)
        high = np.where(too_cheap, high, mid)
    return np.where(ok, (low + high) / 2, np.nan)


def choose_options(times: np.ndarray, closes: np.ndarray, strikes_by_expiry: dict[datetime, list[float]],
                   max_gap_pct: float = MAX_GAP_PCT):
    expiries = sorted(strikes_by_expiry)
    exp_epoch = np.array([e.timestamp() for e in expiries])
    chosen = []
    previous = None
    for t, spot in zip(times, closes):
        moment = t + 3600
        i = int(np.searchsorted(exp_epoch, moment + MIN_HOURS * 3600, "left"))
        if i >= len(expiries) or not np.isfinite(spot):
            chosen.append(None)
            continue
        strikes = strikes_by_expiry[expiries[i]]
        if previous is not None and previous[0] == expiries[i] and abs(previous[1] - spot) <= spot * max_gap_pct / 100:
            strike = previous[1]
        else:
            strike = min(strikes, key=lambda k: (abs(k - spot), k))
        previous = (expiries[i], strike)
        chosen.append(previous)
    return chosen


def symbol(kind: str, asset: str, strike: float, expiry: datetime) -> str:
    return f"{kind}-{asset}-{int(strike) if float(strike).is_integer() else strike}-{expiry:%d%m%y}"



def get_json(client: httpx.Client, path: str, params: dict, tries: int = 6) -> dict:
    for attempt in range(tries):
        try:
            response = client.get(path, params=params)
            if response.status_code == 200:
                time.sleep(PAUSE)
                return response.json()
            if response.status_code not in (429, 500, 502, 503, 504):
                return response.json() if "json" in response.headers.get("content-type", "") else {}
        except httpx.TransportError:
            pass
        time.sleep(min(30, 2 ** attempt))
    raise RuntimeError(f"Delta didn't answer {path} after {tries} tries")


def expired_strikes(client: httpx.Client, asset: str, since: datetime) -> dict[datetime, list[float]]:
    cache = DATA_DIR / f"delta_expired_calls_{asset}.json"
    state = json.loads(cache.read_text()) if cache.exists() else {"rows": [], "after": None, "done": False}
    since_iso = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    while not state["done"]:
        params = {"contract_types": "call_options", "states": "expired", "page_size": 500,
                  "underlying_asset_symbols": asset}
        if state["after"]:
            params["after"] = state["after"]
        body = get_json(client, "/v2/products", params)
        page = body.get("result") or []
        state["rows"] += [[p["symbol"], float(p["strike_price"])] for p in page]
        state["after"] = (body.get("meta") or {}).get("after")
        settled = [p.get("settlement_time") or "" for p in page]
        state["done"] = not state["after"] or not page or max(settled) < since_iso
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(json.dumps(state))
        print(f"   {asset}: {len(state['rows'])} expired calls listed", end="\r", flush=True)
    print()
    live = get_json(client, "/v2/products", {"contract_types": "call_options", "states": "live",
                                             "page_size": 500, "underlying_asset_symbols": asset})
    current = [[p["symbol"], float(p["strike_price"])] for p in live.get("result") or []]
    out: dict[datetime, set] = defaultdict(set)
    for sym, strike in state["rows"] + current:
        expiry = parse_expiry(sym)
        if expiry is not None and expiry >= since:
            out[expiry].add(strike)
    return {e: sorted(s) for e, s in out.items()}


def mark_closes(client: httpx.Client, sym: str, start: int, end: int) -> dict[int, float]:
    body = get_json(client, "/v2/history/candles",
                    {"symbol": f"MARK:{sym}", "resolution": "1h", "start": start, "end": end})
    return {int(c["time"]): float(c["close"]) for c in body.get("result") or [] if c.get("close")}



def load_prices(asset: str, since: datetime):
    from app.database.connection import SessionLocal
    from app.engines.runner import MarketCache

    with SessionLocal() as db:
        return MarketCache(db, "1h")._fetch([asset], since).get(asset)


def rebuild(asset: str, days: int, client: httpx.Client, only_empty: bool, plan_only: bool = False):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    strikes = expired_strikes(client, asset, since)
    raw = load_prices(asset, since)
    if raw is None:
        return {}, 0
    keep = np.isnan(raw.iv) if only_empty else np.ones(len(raw.times), dtype=bool)
    times, closes = raw.times[keep], raw.close[keep]
    chosen = choose_options(times, closes, strikes)
    groups: dict[tuple, list[int]] = defaultdict(list)
    for k, pick in enumerate(chosen):
        if pick is not None:
            groups[pick].append(k)
    print(f"   {asset}: {len(times)} hours to fill, {len(groups)} options → {2 * len(groups)} price requests")
    if plan_only:
        return {}, 2 * len(groups)
    out: dict[int, float] = {}
    for n, ((expiry, strike), ks) in enumerate(sorted(groups.items())):
        start, end = int(times[ks[0]]), int(times[ks[-1]]) + 3600
        prices = {kind: mark_closes(client, symbol(kind, asset, strike, expiry), start, end) for kind in "CP"}
        hours = np.array([int(times[k]) for k in ks])
        spot = np.array([closes[k] for k in ks])
        t_years = (expiry.timestamp() - (hours + 3600)) / pricing.SECONDS_PER_YEAR
        vols = []
        for kind in "CP":
            price = np.array([prices[kind].get(int(h), np.nan) for h in hours])
            vols.append(implied_vol(price, spot, strike, t_years, kind == "C"))
        both = np.vstack(vols)
        count = np.sum(~np.isnan(both), axis=0)
        mean = np.where(count > 0, np.nansum(both, axis=0) / np.maximum(count, 1), np.nan)
        for h, v in zip(hours, mean):
            if np.isfinite(v):
                out[int(h)] = round(float(v) * 100, 4)
        if n % 50 == 0:
            print(f"   {asset}: {n + 1}/{len(groups)} options, {len(out)} hours with a reading", end="\r", flush=True)
    print(f"   {asset}: {len(groups)}/{len(groups)} options, {len(out)} hours with a reading        ")
    return out, 2 * len(groups)


def save(asset: str, readings: dict[int, float]) -> int:
    from sqlalchemy import text

    from app.database.connection import SessionLocal
    from app.engines.runner import forget_prices, symbol_for

    with SessionLocal() as db:
        return _save(db, asset, readings, text, forget_prices, symbol_for)


def _save(db, asset, readings, text, forget_prices, symbol_for) -> int:
    rows = [{"t": datetime.fromtimestamp(t, tz=timezone.utc), "iv": v} for t, v in readings.items()]
    changed = 0
    for i in range(0, len(rows), 1000):
        batch = rows[i:i + 1000]
        values = ", ".join(f"(:t{j}, :iv{j})" for j in range(len(batch)))
        params = {"symbol": symbol_for(asset)}
        for j, r in enumerate(batch):
            params[f"t{j}"], params[f"iv{j}"] = r["t"], r["iv"]
        result = db.execute(text(
            f"UPDATE market_data m SET implied_volatility = v.iv::numeric "
            f"FROM (VALUES {values}) AS v(t, iv) "
            f"WHERE m.symbol = :symbol AND m.interval = '1h' AND m.observed_at = v.t::timestamptz "
            f"AND m.implied_volatility IS NULL"), params)
        changed += result.rowcount
    db.commit()
    forget_prices()
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild past implied volatility from Delta's option prices.")
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--assets", nargs="+", default=sorted(OPTION_ASSETS))
    parser.add_argument("--plan", action="store_true", help="count the requests only")
    parser.add_argument("--check", action="store_true", help="compare with saved live readings, save nothing")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    started = time.perf_counter()
    with httpx.Client(base_url=BASE_URL, timeout=60) as client:
        for asset in args.assets:
            if args.check:
                raw = load_prices(asset, datetime.now(timezone.utc) - timedelta(days=args.days))
                live = {int(t): v for t, v in zip(raw.times, raw.iv) if np.isfinite(v)}
                rebuilt, _ = rebuild(asset, args.days, client, only_empty=False)
                pairs = [(live[t], rebuilt[t]) for t in live if t in rebuilt]
                print(f"{asset}: {len(live)} saved live readings, {len(pairs)} rebuilt for the same hour")
                for t in sorted(live):
                    if t in rebuilt:
                        print(f"   {datetime.fromtimestamp(t, tz=timezone.utc):%d %b %H:%M}  live {live[t]:6.2f}%  "
                              f"rebuilt {rebuilt[t]:6.2f}%  difference {rebuilt[t] - live[t]:+.2f} pts")
                continue
            readings, requests = rebuild(asset, args.days, client, only_empty=True, plan_only=args.plan)
            if args.plan:
                continue
            print(f"{asset}: saved {save(asset, readings)} hourly volatility readings ({requests} requests)")
    print(f"Done in {time.perf_counter() - started:.0f}s")


if __name__ == "__main__":
    main()
