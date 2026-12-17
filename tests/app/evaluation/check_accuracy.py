import csv
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from app.engines import crash_test as ct
from app.engines.runner import DEFAULT_VOL, _leg_inputs, pick_trades

HOUR = 3600
MIN_ROI = 0.5
MIN_LEARN = 3
RECENT = 10
LONG_TRADE_HOURS = 4
SLACK = 0.25
CALIBRATION = 0.80
MINUTE = 60
RESULTS_CSV = Path(__file__).resolve().parents[2] / "data" / "accuracy.csv"


@dataclass
class TradeCheck:
    strategy: str
    opened_at: datetime
    closed_at: datetime
    hours: float
    move_pct: float
    method: str
    notional_usd: float
    predicted_usd: float
    low_usd: float
    high_usd: float
    actual_roi_pct: float
    role: str = ""
    prices: str = "1h"
    predicted_roi_pct: float | None = None
    low_roi_pct: float | None = None
    high_roi_pct: float | None = None
    calibrated_low_pct: float | None = None
    calibrated_high_pct: float | None = None


def price_at(times: np.ndarray, closes: np.ndarray, at: datetime) -> float | None:
    t = ct.to_epoch_seconds(at)
    i = int(np.searchsorted(times, t - HOUR, side="right")) - 1
    if i < 0 or t - (times[i] + HOUR) > 2 * HOUR:
        return None
    return float(closes[i])


def minute_price(minutes: dict[int, float] | None, at: datetime) -> float | None:
    if not minutes:
        return None
    t = ct.to_epoch_seconds(at)
    return minutes.get(t - t % MINUTE - MINUTE)


def choose_method(legs: list[ct.LegInput], closed_at: datetime) -> str:
    expiries = [leg.expiry for leg in legs if leg.contract_type != "future"]
    if expiries and all(e is not None and e <= closed_at + timedelta(minutes=5) for e in expiries):
        return "expiry"
    return "horizon" if expiries else "expiry"


def learn_margin_share(trades: list[TradeCheck]) -> float | None:
    shares = [x for x in map(share_of, trades) if x is not None]
    return float(np.median(shares)) if len(shares) >= MIN_LEARN else None


def share_of(t: TradeCheck) -> float | None:
    if abs(t.actual_roi_pct) < MIN_ROI or t.notional_usd <= 0 or t.predicted_usd * t.actual_roi_pct <= 0:
        return None
    return t.predicted_usd / (t.actual_roi_pct / 100.0 * t.notional_usd)


def recent_share(trade: TradeCheck, trades: list[TradeCheck]) -> float | None:
    finished = sorted((t for t in trades if t.closed_at <= trade.opened_at), key=lambda t: t.closed_at)
    shares = [x for x in map(share_of, finished) if x is not None][-RECENT:]
    return float(np.median(shares)) if len(shares) >= MIN_LEARN else None


def apply_share(trade: TradeCheck, share: float) -> None:
    stake = share * trade.notional_usd
    trade.predicted_roi_pct = trade.predicted_usd / stake * 100.0
    trade.low_roi_pct = trade.low_usd / stake * 100.0
    trade.high_roi_pct = trade.high_usd / stake * 100.0


def calibration_band(learn: list[TradeCheck]) -> tuple[float, float] | None:
    misses = [t.actual_roi_pct - t.predicted_roi_pct for t in learn if t.predicted_roi_pct is not None]
    if len(misses) < MIN_LEARN:
        return None
    lo, hi = np.quantile(misses, [(1 - CALIBRATION) / 2, (1 + CALIBRATION) / 2])
    return float(lo), float(hi)


def split_and_score(trades: list[TradeCheck]) -> list[TradeCheck]:
    trades.sort(key=lambda t: t.opened_at)
    half = len(trades) // 2
    learn, test = trades[:half], trades[half:]
    for t in learn:
        t.role = "learn"
    share = learn_margin_share(learn)
    if share is None or share <= 0:
        return []
    for t in trades:
        apply_share(t, recent_share(t, trades) or share)
    band = calibration_band(learn)
    for t in test:
        t.role = "test"
        if band is not None:
            t.calibrated_low_pct = t.predicted_roi_pct + band[0]
            t.calibrated_high_pct = t.predicted_roi_pct + band[1]
    return test


def summary(tested: list[TradeCheck]) -> dict:
    if not tested:
        return {"trades": 0}
    inside = [t.low_roi_pct - SLACK <= t.actual_roi_pct <= t.high_roi_pct + SLACK for t in tested]
    close = [abs(t.predicted_roi_pct - t.actual_roi_pct) <= 1.0 for t in tested]
    same_sign = [t.predicted_roi_pct * t.actual_roi_pct > 0 or abs(t.actual_roi_pct) < MIN_ROI
                 for t in tested]
    errors = [abs(t.predicted_roi_pct - t.actual_roi_pct) for t in tested]
    calibrated = [t for t in tested if t.calibrated_low_pct is not None]
    in_calibrated = [t.calibrated_low_pct - SLACK <= t.actual_roi_pct <= t.calibrated_high_pct + SLACK
                     for t in calibrated]
    widths = [t.calibrated_high_pct - t.calibrated_low_pct for t in calibrated]
    return {
        "trades": len(tested),
        "in_range_pct": round(100.0 * sum(inside) / len(tested), 1),
        "in_calibrated_pct": round(100.0 * sum(in_calibrated) / len(calibrated), 1) if calibrated else None,
        "calibrated_width_pts": round(float(np.median(widths)), 2) if widths else None,
        "minute_prices_pct": round(100.0 * sum(t.prices == "1m" for t in tested) / len(tested), 1),
        "within_1pt_pct": round(100.0 * sum(close) / len(tested), 1),
        "direction_right_pct": round(100.0 * sum(same_sign) / len(tested), 1),
        "median_error_pts": round(float(np.median(errors)), 2),
    }



def check_strategy(strategy, cache, minutes: dict[str, dict[int, float]] | None = None) -> list[TradeCheck]:
    minutes = minutes or {}
    closed = [p for p in strategy.positions
              if p.source == "published" and p.closed_at is not None and p.pnl_pct is not None]
    groups, _ = pick_trades(closed, how_many=10_000)
    checks = []
    for legs_db in groups:
        opened = min(p.opened_at for p in legs_db)
        closed_at = max(p.closed_at for p in legs_db)
        assets = sorted({p.underlying for p in legs_db})
        spot_open, spot_close, vol, vol_close = {}, {}, {}, {}
        exact = True
        for asset in assets:
            history = cache.history(asset, 400)
            if history is None:
                break
            times, _high, _low, closes = history
            future = next((p for p in legs_db if p.underlying == asset and p.contract_type == "future"
                           and p.entry_price is not None), None)
            m_open, m_close = minute_price(minutes.get(asset), opened), minute_price(minutes.get(asset), closed_at)
            exact = exact and m_close is not None and (future is not None or m_open is not None)
            a = float(future.entry_price) if future else (m_open or price_at(times, closes, opened))
            b = m_close or price_at(times, closes, closed_at)
            if a is None or b is None:
                break
            spot_open[asset], spot_close[asset] = a, b
            iv = cache.iv_at(asset, opened)
            vol[asset] = iv / 100.0 if iv else DEFAULT_VOL
            iv_end = cache.iv_at(asset, closed_at)
            if iv and iv_end:
                vol_close[asset] = iv_end / 100.0
        if len(spot_open) != len(assets):
            continue
        legs_in = _leg_inputs(legs_db)
        method = choose_method(legs_in, closed_at)
        hours = (closed_at - opened).total_seconds() / HOUR
        moves = {a: (spot_close[a] / spot_open[a] - 1.0) * 100.0 for a in assets}
        if len(assets) == 1 and assets[0] in vol_close:
            moves["IV"] = (vol_close[assets[0]] / vol[assets[0]] - 1.0) * 100.0
        scenario = ct.ScenarioInput(0, "real move", moves, max(1, math.ceil(hours)))
        try:
            legs = ct.build_legs(legs_in, opened, spot_open, vol)
            result = ct.run_scenarios(legs, [scenario], spot_open, vol, 1.0, method)[0]
        except ct.MissingDataError:
            continue
        notional = float(np.sum(np.abs(legs.units) * np.array([spot_open[a] for a in legs.assets])[legs.asset_index]))
        main = strategy.underlying if strategy.underlying in moves else assets[0]
        checks.append(TradeCheck(
            strategy=strategy.name, opened_at=opened, closed_at=closed_at, hours=round(hours, 2),
            move_pct=round(moves[main], 3), method=method, notional_usd=round(notional, 2),
            predicted_usd=result.pnl_usd, low_usd=result.loss_low_pct / 100.0,
            high_usd=result.loss_high_pct / 100.0,
            actual_roi_pct=float(legs_db[0].pnl_pct), prices="1m" if exact else "1h",
        ))
    return checks


def load_minutes(db) -> dict[str, dict[int, float]]:
    from sqlalchemy import BigInteger, Float, func, select

    from app.database.models import MarketData

    out: dict[str, dict[int, float]] = {}
    for symbol, t, close in db.execute(
            select(MarketData.symbol, func.extract("epoch", MarketData.observed_at).cast(BigInteger),
                   MarketData.close.cast(Float)).where(MarketData.interval == "1m")):
        out.setdefault(symbol.removesuffix("USD"), {})[int(t)] = close
    return out


def write_csv(rows: list[TradeCheck], path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def read_csv(path: Path) -> list[TradeCheck]:
    floats = {"hours", "move_pct", "notional_usd", "predicted_usd", "low_usd", "high_usd", "actual_roi_pct",
              "predicted_roi_pct", "low_roi_pct", "high_roi_pct", "calibrated_low_pct", "calibrated_high_pct"}
    rows = []
    with path.open(newline="", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            row = {}
            for key, value in raw.items():
                if key in ("opened_at", "closed_at"):
                    row[key] = datetime.fromisoformat(value)
                elif key in floats:
                    row[key] = float(value) if value not in ("", None) else None
                else:
                    row[key] = value
            rows.append(TradeCheck(**row))
    return rows


def main() -> None:
    from sqlalchemy import select

    from app.database.connection import SessionLocal
    from app.database.models import Strategy
    from app.engines.runner import MarketCache, load_strategies

    everything: list[TradeCheck] = []
    all_tested: list[TradeCheck] = []
    with SessionLocal() as db:
        ids = list(db.scalars(select(Strategy.id)).all())
        strategies = load_strategies(db, ids)
        cache = MarketCache(db, "1h")
        minutes = load_minutes(db)
        print(f"{'strategy':34} {'trades':>6} {'tested':>6} {'in range':>9} {'calibrated':>10} {'±1 pt':>6} "
              f"{'direction':>9} {'typ. error':>10}")
        for strategy in sorted(strategies.values(), key=lambda s: s.name):
            checks = check_strategy(strategy, cache, minutes)
            tested = split_and_score(checks)
            everything += checks
            all_tested += tested
            s = summary(tested)
            if s["trades"]:
                cal = f"{s['in_calibrated_pct']:.0f}%" if s["in_calibrated_pct"] is not None else "—"
                print(f"{strategy.name[:34]:34} {len(checks):6} {s['trades']:6} {s['in_range_pct']:8.0f}% {cal:>10} "
                      f"{s['within_1pt_pct']:5.0f}% {s['direction_right_pct']:8.0f}% {s['median_error_pts']:8.1f} pts")
            else:
                print(f"{strategy.name[:34]:34} {len(checks):6}      —  not enough trades to learn its margin")
    total = summary(all_tested)
    longer = summary([t for t in all_tested if t.hours >= LONG_TRADE_HOURS])
    print()
    if total["trades"]:
        print(f"All strategies: {total['trades']} unseen trades. Delta's real result was inside our range "
              f"{total['in_range_pct']:.0f}% of the time; within 1 point {total['within_1pt_pct']:.0f}%; direction right {total['direction_right_pct']:.0f}%; "
              f"typical error {total['median_error_pts']:.1f} percentage points.")
        if total["in_calibrated_pct"] is not None:
            print(f"Calibrated range (learned on older trades, aiming for {CALIBRATION:.0%}): held Delta's result "
                  f"{total['in_calibrated_pct']:.0f}% of the time; typical width {total['calibrated_width_pts']:.1f} points.")
        print(f"1-minute prices used for {total['minute_prices_pct']:.0f}% of the scored trades (the rest: hourly).")
    if longer["trades"]:
        print(f"Trades held {LONG_TRADE_HOURS}+ hours ({longer['trades']}): in range {longer['in_range_pct']:.0f}%, within 1 point {longer['within_1pt_pct']:.0f}%, "
              f"direction {longer['direction_right_pct']:.0f}%, typical error {longer['median_error_pts']:.1f} pts.")
    if everything:
        out = RESULTS_CSV
        write_csv(everything, out)
        print(f"Every trade, with what we predicted and what really happened: {out}")


if __name__ == "__main__":
    main()
