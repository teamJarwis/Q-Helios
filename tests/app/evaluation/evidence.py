from __future__ import annotations

from dataclasses import dataclass

import numpy as np

DAY = 86400.0
WEEK = 7 * DAY
BAD_WEEK_PCT = -5.0
MIN_TRADES = 10


@dataclass
class HiddenWeeks:
    strategy: str
    trades: int
    days: int
    looked_fine_days: int
    hidden_bad_weeks: int
    worst_next_week_pct: float | None
    worst_next_week_day: float | None


def hidden_weeks(name: str, close_times: np.ndarray, rois: np.ndarray) -> HiddenWeeks | None:
    if len(rois) < MIN_TRADES:
        return None
    order = np.argsort(close_times)
    t, r = np.asarray(close_times, float)[order], np.asarray(rois, float)[order]
    days = np.arange(t[0] + WEEK, t[-1] - WEEK, DAY)
    if not len(days):
        return None
    csum = np.concatenate([[0.0], np.cumsum(r)])
    upto = lambda x: csum[np.searchsorted(t, x, side="right")]
    shown = upto(days) - upto(days - WEEK)
    after = upto(days + WEEK) - upto(days)
    fine = shown >= 0
    bad = fine & (after <= BAD_WEEK_PCT)
    worst = int(np.argmin(np.where(fine, after, np.inf))) if fine.any() else None
    return HiddenWeeks(
        strategy=name, trades=len(r), days=len(days), looked_fine_days=int(fine.sum()),
        hidden_bad_weeks=int(bad.sum()),
        worst_next_week_pct=None if worst is None else round(float(after[worst]), 2),
        worst_next_week_day=None if worst is None else float(days[worst]))


def strategy_results(strategy):
    from app.engines import crash_test as ct
    from app.engines.runner import pick_trades

    closed = [p for p in strategy.positions
              if p.source == "published" and p.closed_at and p.pnl_pct is not None]
    groups, _ = pick_trades(closed, 100_000)
    times = np.array([ct.to_epoch_seconds(max(p.closed_at for p in g)) for g in groups], float)
    rois = np.array([float(g[0].pnl_pct) for g in groups], float)
    return times, rois


def main() -> None:
    from sqlalchemy import select

    from app.database.connection import SessionLocal
    from app.database.models import Strategy
    from app.engines.runner import load_strategies

    with SessionLocal() as db:
        strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
        rows = [h for s in strategies.values() if (h := hidden_weeks(s.name, *strategy_results(s)))]
    for h in sorted(rows, key=lambda h: h.worst_next_week_pct or 0):
        print(f"{h.strategy:32s} looked fine {h.looked_fine_days:4d} days, then lost 5%+: {h.hidden_bad_weeks:3d}"
              f"   worst next week {h.worst_next_week_pct}%")
    fine, bad = sum(h.looked_fine_days for h in rows), sum(h.hidden_bad_weeks for h in rows)
    print(f"\n{sum(1 for h in rows if h.hidden_bad_weeks)} of {len(rows)} strategies; {bad} of {fine} days "
          f"({bad / fine * 100:.1f}%) that looked fine were followed by a week losing 5% or more.")





WARN_PCT = -10.0
CARD_DD_PCT = 5.0
BACK_TRADES = 10
YEAR = 365 * DAY


def card_drawdown(close_times: np.ndarray, rois: np.ndarray, day: float) -> float:
    mask = (close_times > day - WEEK) & (close_times <= day)
    run = np.concatenate([[0.0], np.cumsum(rois[mask])])
    return float(np.max(np.maximum.accumulate(run) - run))


def var99_on(day: float, paths: list[tuple[float, np.ndarray]], ends: np.ndarray) -> float | None:
    from app.engines import risk

    known = sorted((p for p in paths if p[0] <= day), key=lambda p: -p[0])[:BACK_TRADES]
    window = (ends <= day) & (ends > day - YEAR)
    if not known or window.sum() < risk.MIN_DAYS:
        return None
    median = np.maximum(np.median(np.vstack([p[1][window] for p in known]), axis=0), -100.0)
    return float(risk.var_es(median, 0.99)[0])


@dataclass
class WarnResult:
    strategy: str
    fine_days: int
    scored_days: int
    bad_weeks: int
    qh_warned_days: int
    qh_caught: int
    card_warned_days: int
    card_caught: int


def warn_backtest(name: str, close_times, rois, paths, ends) -> WarnResult | None:
    t = np.asarray(close_times, float)
    r = np.asarray(rois, float)
    if len(r) < MIN_TRADES:
        return None
    order = np.argsort(t)
    t, r = t[order], r[order]
    days = np.arange(t[0] + WEEK, t[-1] - WEEK, DAY)
    res = WarnResult(name, 0, 0, 0, 0, 0, 0, 0)
    for d in days:
        shown = r[(t > d - WEEK) & (t <= d)].sum()
        if shown < 0:
            continue
        res.fine_days += 1
        var = var99_on(d, paths, ends)
        if var is None:
            continue
        res.scored_days += 1
        bad = r[(t > d) & (t <= d + WEEK)].sum() <= BAD_WEEK_PCT
        qh, card = var <= WARN_PCT, card_drawdown(t, r, d) >= CARD_DD_PCT
        res.bad_weeks += bad
        res.qh_warned_days += qh
        res.qh_caught += bad and qh
        res.card_warned_days += card
        res.card_caught += bad and card
    return res


def trade_paths(strategy, cache, ends, moves) -> list[tuple[float, np.ndarray]]:
    from app.engines import crash_test as ct
    from app.engines import risk
    from app.engines.runner import RunSettings, _leg_inputs, _reference, pick_trades

    settings = RunSettings()
    closed = [p for p in strategy.positions
              if p.source == "published" and p.closed_at and p.pnl_pct is not None]
    groups, _ = pick_trades(closed, 100_000)
    out = []
    for legs in groups:
        if any(p.underlying not in moves for p in legs):
            continue
        ref_time = min(p.opened_at for p in legs)
        try:
            spot, vol, _ = _reference(legs, ref_time, False, strategy, settings, cache)
            built = ct.build_legs(_leg_inputs(legs), ref_time, spot, vol)
            path = risk.pnl_paths(built, spot, vol, moves, 24, settings.capital_usd)
        except ct.MissingDataError:
            continue
        out.append((ct.to_epoch_seconds(max(p.closed_at for p in legs)), path))
    return out


def run_backtest(db) -> list[WarnResult]:
    from sqlalchemy import select

    from app.database.models import Strategy
    from app.engines.risk_runner import load_moves
    from app.engines.runner import MarketCache, load_strategies

    strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
    cache = MarketCache(db, "1h")
    assets = {p.underlying for s in strategies.values() for p in s.positions}
    ends, moves = load_moves(cache, assets, 400, 24)
    out = []
    for s in strategies.values():
        res = warn_backtest(s.name, *strategy_results(s), trade_paths(s, cache, ends, moves), ends.astype(float))
        if res is not None:
            out.append(res)
    return out


def backtest_main() -> None:
    from app.database.connection import SessionLocal

    with SessionLocal() as db:
        rows = run_backtest(db)
    tot = lambda k: sum(getattr(x, k) for x in rows)
    for x in sorted(rows, key=lambda x: -x.bad_weeks):
        print(f"{x.strategy:32s} scored {x.scored_days:4d}/{x.fine_days:4d}  bad {x.bad_weeks:3d}  "
              f"Q-Helios warned {x.qh_warned_days:4d} caught {x.qh_caught:3d}  card warned {x.card_warned_days:4d} "
              f"caught {x.card_caught:3d}")
    days, bad = tot("scored_days"), tot("bad_weeks")
    for who in ("qh", "card"):
        w, c = tot(f"{who}_warned_days"), tot(f"{who}_caught")
        print(f"{who}: warned {w} of {days} days; caught {c} of {bad} bad weeks ({c / bad * 100:.0f}%); "
              f"bad week after a warning {c / w * 100 if w else 0:.0f}% vs {(bad - c) / (days - w) * 100:.0f}% without")


if __name__ == "__main__":
    import sys

    backtest_main() if "--backtest" in sys.argv else main()
