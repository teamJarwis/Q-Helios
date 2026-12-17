import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from app.database.models import Position, Strategy
from app.engines import crash_test as ct
from app.engines import risk
from app.engines.runner import (
    DEFAULT_VOL, MarketCache, RunSettings, _describe_legs, _leg_inputs, _reference, select_trades,
)


def load_moves(cache: MarketCache, assets: set[str], days: int, hours: int):
    cache.preload(assets)
    series = {}
    for asset in sorted(assets):
        history = cache.history(asset, days)
        if history is None:
            return np.array([], dtype=np.int64), {}
        times, _high, _low, close = history
        series[asset] = (times, close)
    return risk.real_moves(series, hours)


def strategy_assets(strategy: Strategy, settings: RunSettings) -> set[str]:
    trades, _, _ = select_trades(strategy, settings)
    return {p.underlying for legs in trades for p in legs} or {strategy.underlying}


@dataclass
class StrategyPaths:
    path: np.ndarray | None
    reason: str | None
    per_trade: list[np.ndarray] = field(default_factory=list)
    greeks: list[risk.Greeks] = field(default_factory=list)
    label: str = ""
    based_on: str | None = None
    notes: str = ""


def strategy_paths(strategy: Strategy, settings: RunSettings, cache: MarketCache,
                   moves: dict[str, np.ndarray], horizon_hours: int, uncapped: bool = False) -> StrategyPaths:
    trades, is_open, model_note = select_trades(strategy, settings)
    if not strategy.positions:
        return StrategyPaths(None, "it has no positions yet")
    if not trades:
        return StrategyPaths(None, "none of its positions has a trade time")
    if not moves or len(next(iter(moves.values()))) < risk.MIN_DAYS:
        return StrategyPaths(None, f"fewer than {risk.MIN_DAYS} real price moves are stored for its coins")

    floor = -np.inf if uncapped else -min(100.0, settings.stop_loss_pct or 100.0)
    per_trade, greeks_by_trade, tested, errors = [], [], [], []
    assumed_any, newest_spot = False, {}
    vol_matters = False
    for legs_db in trades:
        ref_time = datetime.now(timezone.utc) if is_open else min(p.opened_at for p in legs_db)
        ref_spot, vol, assumed = _reference(legs_db, ref_time, is_open, strategy, settings, cache)
        if any(p.underlying not in moves for p in legs_db):
            errors.append(f"no price moves for {', '.join(sorted({p.underlying for p in legs_db} - set(moves)))}")
            continue
        try:
            started = time.perf_counter()
            legs = ct.build_legs(_leg_inputs(legs_db, from_today=is_open), ref_time, ref_spot, vol)
            path = risk.pnl_paths(legs, ref_spot, vol, moves, horizon_hours, settings.capital_usd)
            per_trade.append(np.maximum(path, floor))
            greeks_by_trade.append(risk.greeks(legs, ref_spot, vol))
            cache.engine_seconds += time.perf_counter() - started
        except ct.MissingDataError as error:
            errors.append(str(error))
            continue
        if not tested:
            newest_spot = ref_spot
        tested.append(legs_db)
        ends_at = ref_time + timedelta(hours=horizon_hours)
        alive = any(p.contract_type != "future" and (p.expiry is None or p.expiry > ends_at) for p in legs_db)
        vol_matters = vol_matters or alive
        assumed_any = assumed_any or (assumed and alive)
    if not per_trade:
        return StrategyPaths(None, errors[0] if errors else "no trade could be priced")

    label = _label(tested, is_open, model_note, getattr(strategy, "model_side", None))
    newest = _describe_legs(tested[0], newest_spot)
    notes = model_note
    if vol_matters:
        notes += (" Volatility is held where it was when each trade opened (each real day replays the price"
                  " moves, not that day's volatility change), so days when volatility jumped may be a bit"
                  " worse than shown.")
    elif any(p.contract_type != "future" for legs in tested for p in legs):
        notes += (f" Its options expire within {horizon_hours} hours of opening, so they are valued at expiry"
                  f" and volatility doesn't change the result.")
    if assumed_any:
        notes += f" Volatility was assumed at {DEFAULT_VOL:.0%} where none was saved."
    return StrategyPaths(
        path=np.median(np.vstack(per_trade), axis=0),
        reason=None, per_trade=per_trade, greeks=_median_greeks(greeks_by_trade),
        label=label, based_on=f"{label}; newest: {newest}", notes=notes,
    )


def _label(tested: list[list[Position]], is_open: bool, model_note: str, side: str | None) -> str:
    if is_open:
        return "its open positions"
    if len(tested) == 1:
        return f"its latest trade ({min(p.opened_at for p in tested[0]):%d %b %Y})"
    first, last = min(p.opened_at for p in tested[-1]), min(p.opened_at for p in tested[0])
    kind = f"{side} trades" if model_note and side else "trades"
    return f"a typical one of its last {len(tested)} {kind} ({first:%d %b} – {last:%d %b %Y})"


def _median_greeks(by_trade: list[list[risk.Greeks]]) -> list[risk.Greeks]:
    out = []
    for asset in sorted({g.asset for trade in by_trade for g in trade}):
        rows = [g for trade in by_trade for g in trade if g.asset == asset]
        med = lambda attr: float(np.median([getattr(g, attr) for g in rows]))
        out.append(risk.Greeks(asset, rows[0].spot, med("delta_usd_per_1pct"), med("gamma_usd_per_1pct"),
                               med("vega_usd_per_vol_point"), med("theta_usd_per_day")))
    return out


def explain(name: str, p: StrategyPaths, dist: risk.Distribution, worst_at: datetime,
            capital: float, horizon: int, days: int, stop_loss_pct: float | None) -> str:
    stake = f"${capital:,.0f}"
    stop = f" with your {stop_loss_pct:g}% stop-loss" if stop_loss_pct else ""
    text = (
        f"We replayed every real {horizon}-hour move of the last {days} days ({dist.days:,} of them) on "
        f"{p.label}{stop}. On 1 day in 20 it would lose at least {abs(min(dist.var[0.95], 0)):.1f}% of a "
        f"{stake} stake (VaR 95%), and on 1 day in 100 at least {abs(min(dist.var[0.99], 0)):.1f}% (VaR 99%). "
        f"On those worst 1-in-100 days it lost {abs(min(dist.es[0.99], 0)):.1f}% on average (Expected Shortfall 99%). "
        f"Its worst real day was the one ending {worst_at:%d %b %Y %H:%M} UTC: {dist.worst:+.1f}%."
    )
    return text + p.notes


def average_trade_roi(strategy: Strategy, last: int = 30) -> float | None:
    from app.engines.runner import pick_trades

    closed = [p for p in strategy.positions if p.source == "published" and p.closed_at and p.pnl_pct is not None]
    trades, _ = pick_trades(closed, last)
    rois = [float(legs[0].pnl_pct) for legs in trades]
    return float(np.mean(rois)) if rois else None


def leaning_side(strategy: Strategy, last: int = 10) -> str | None:
    if strategy.model_side:
        return strategy.model_side
    legs = sorted((p for p in strategy.positions if p.source == "published" and p.contract_type == "future"
                   and p.opened_at), key=lambda p: p.opened_at, reverse=True)[:last]
    longs = sum(p.side == "long" for p in legs)
    shorts = len(legs) - longs
    if longs == shorts:
        return None
    return "long" if longs > shorts else "short"


def past_trade_rois(strategy: Strategy, days: int = 90, now: datetime | None = None) -> list[float]:
    from app.engines.runner import SAME_TRADE_WINDOW

    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    legs = sorted((p for p in strategy.positions if p.source == "published" and p.closed_at and p.opened_at
                   and p.pnl_pct is not None and p.closed_at >= since), key=lambda p: p.opened_at)
    rois, last_open = [], None
    for p in legs:
        if last_open is None or p.opened_at - last_open > SAME_TRADE_WINDOW:
            rois.append(float(p.pnl_pct))
        last_open = p.opened_at
    return rois


def past_monthly_return(strategy: Strategy, days: int = 90, now: datetime | None = None,
                        min_trades: int = 3) -> tuple[float | None, int]:
    rois = past_trade_rois(strategy, days, now)
    if len(rois) < min_trades:
        return None, len(rois)
    return float(sum(rois) / (days / 30.0)), len(rois)


def holdings_paths(strategies: list[Strategy], settings: RunSettings, cache: MarketCache,
                   days: int, hours: int):
    plain = RunSettings(capital_usd=settings.capital_usd, volatility_pct=settings.volatility_pct,
                        trades_to_test=settings.trades_to_test, use_position_model=settings.use_position_model)
    assets = set().union(*(strategy_assets(s, plain) for s in strategies))
    ends, moves = load_moves(cache, assets, days, hours)
    kept, rows, left_out = [], [], {}
    for s in strategies:
        paths = strategy_paths(s, plain, cache, moves, hours)
        if paths.path is None:
            left_out[s.id] = paths.reason
            continue
        kept.append(s)
        rows.append(paths.path)
    matrix = np.vstack(rows) if rows else np.zeros((0, len(ends)))
    return kept, matrix, len(ends), left_out
