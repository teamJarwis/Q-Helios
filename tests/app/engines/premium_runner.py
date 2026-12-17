from __future__ import annotations

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import crash_test as ct
from app.engines import premium
from app.engines.runner import MarketCache, load_strategies, pick_trades

HOUR = 3600


def sold_trades(db: Session) -> list[premium.SoldTrade]:
    from app.database.models import Strategy

    strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
    options = [s for s in strategies.values() if s.instrument_type == "options"]
    cache = MarketCache(db, "1h")
    cache.preload({s.underlying for s in options})
    out = []
    for s in options:
        hist = cache.history(s.underlying, 400)
        if hist is None:
            continue
        times, closes = hist[0], hist[3]
        closed = [p for p in s.positions if p.source == "published" and p.opened_at and p.closed_at
                  and p.pnl_pct is not None]
        groups, _ = pick_trades(closed, 100_000)
        for legs in groups:
            opts = [p for p in legs if p.contract_type in ("call", "put")]
            if not opts or any(p.side != "short" for p in opts):
                continue
            opened = min(p.opened_at for p in legs)
            t = ct.to_epoch_seconds(opened)
            i = int(np.searchsorted(times, t - HOUR, side="right")) - 1
            if i < 24 * 7 or t - (times[i] + HOUR) > 2 * HOUR:
                continue
            rv = premium.realised_vol(closes[i - 24:i + 1])
            iv = cache.iv_at(s.underlying, opened)
            if rv is None or rv <= 0 or iv is None or iv <= 0:
                continue
            if _iv_time(cache, s.underlying, opened) < t - premium.IV_MAX_AGE_H * HOUR:
                continue
            out.append(premium.SoldTrade(s.name, t, float(legs[0].pnl_pct), float(iv), rv))
    return sorted(out, key=lambda x: x.opened_at)


def _iv_time(cache: MarketCache, asset: str, at) -> float:
    s = cache._get(asset)
    if s is None or not len(s.iv_times):
        return float("-inf")
    i = int(np.searchsorted(s.iv_times, ct.to_epoch_seconds(at), "right")) - 1
    return float(s.iv_times[i]) if i >= 0 else float("-inf")


def main() -> None:
    from app.database.connection import SessionLocal

    with SessionLocal() as db:
        trades = sold_trades(db)
    r = premium.evaluate(trades)
    print(f"Short-option trades with IV and RV known: {r.trades}, warned (IV < RV): {r.warned}")
    for row in r.per_strategy:
        print("  ", row)
    if not r.has_enough_data:
        print("No number: needs at least 20 with and 20 without the warning.")
        return
    print(f"Lost after a warning {r.lost_pct_warned}% vs {r.lost_pct_otherwise}% otherwise (gap {r.gap_pts} pts); "
          f"average ROI {r.avg_roi_warned}% vs {r.avg_roi_otherwise}%")
    print(f"Luck test p = {r.luck_p} (must be < {premium.ALPHA}) → {'PASSES' if r.passes else 'FAILS'}")


if __name__ == "__main__":
    main()
