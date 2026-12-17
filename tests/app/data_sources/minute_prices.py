import argparse
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone

import httpx

from app.data_sources.delta import BASE_URL, fetch_candles

MINUTE = 60
DAY = 86_400


def minute_before(moment: datetime) -> int:
    t = int(moment.timestamp())
    return t - t % MINUTE - MINUTE


def plan(moments: dict[str, set[int]], stored: dict[str, set[int]]) -> dict[tuple[str, int], list[int]]:
    groups: dict[tuple[str, int], list[int]] = defaultdict(list)
    for asset, minutes in moments.items():
        for m in sorted(minutes - stored.get(asset, set())):
            groups[(asset, m - m % DAY)].append(m)
    return dict(groups)


def fetch_with_retries(client, symbol: str, start: int, end: int, tries: int = 6) -> list[dict]:
    for attempt in range(tries):
        try:
            return fetch_candles(symbol, datetime.fromtimestamp(start, tz=timezone.utc),
                                 datetime.fromtimestamp(end, tz=timezone.utc), "1m", client)
        except (httpx.TransportError, httpx.HTTPStatusError):
            time.sleep(min(30, 2 ** attempt))
    raise RuntimeError(f"Delta didn't answer for {symbol} after {tries} tries")


def load_moments(db) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    from sqlalchemy import BigInteger, func, select

    from app.database.models import MarketData, Position

    moments: dict[str, set[int]] = defaultdict(set)
    for asset, opened, closed in db.execute(
            select(Position.underlying, Position.opened_at, Position.closed_at).where(Position.source == "published")):
        for moment in (opened, closed):
            if moment is not None:
                moments[asset].add(minute_before(moment))
    stored: dict[str, set[int]] = defaultdict(set)
    for symbol, t in db.execute(
            select(MarketData.symbol, func.extract("epoch", MarketData.observed_at).cast(BigInteger))
            .where(MarketData.interval == "1m")):
        stored[symbol.removesuffix("USD")].add(int(t))
    return moments, stored


def main() -> None:
    parser = argparse.ArgumentParser(description="1-minute prices at every published trade's open and close.")
    parser.add_argument("--plan", action="store_true", help="count the requests only")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    from app.database.candles import upsert_candles
    from app.database.connection import SessionLocal

    with SessionLocal() as db:
        moments, stored = load_moments(db)
    groups = plan(moments, stored)
    print(f"{sum(len(v) for v in moments.values())} trade minutes, {sum(len(v) for v in groups.values())} "
          f"still missing → {len(groups)} requests (one per coin per day)")
    if args.plan:
        return
    started, saved, missing, batch = time.perf_counter(), 0, 0, []
    with httpx.Client(base_url=BASE_URL, timeout=60) as client:
        for n, ((asset, _day), minutes) in enumerate(sorted(groups.items()), start=1):
            rows = fetch_with_retries(client, f"{asset}USD", minutes[0], minutes[-1] + MINUTE)
            wanted = set(minutes)
            found = [r for r in rows if int(r["observed_at"].timestamp()) in wanted]
            missing += len(wanted) - len(found)
            batch += found
            time.sleep(0.1)
            if len(batch) >= 500 or n == len(groups):
                with SessionLocal() as db:
                    saved += upsert_candles(db, batch) if batch else 0
                batch = []
                print(f"   {n}/{len(groups)} requests, {saved} minutes saved", end="\r", flush=True)
    print(f"\nSaved {saved} one-minute candles; {missing} minutes had no candle at Delta "
          f"(those trades keep using the hourly price). {time.perf_counter() - started:.0f}s")


if __name__ == "__main__":
    main()
