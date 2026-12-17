import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import BigInteger, Float, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from app.database.models import MarketData, Position, Scenario, Strategy
from app.engines import crash_test as ct

DEFAULT_VOL = 0.5
SAME_TRADE_WINDOW = timedelta(minutes=5)


@dataclass
class RunSettings:
    method: str = "expiry"
    capital_usd: float = 1000.0
    spot: float | None = None
    volatility_pct: float | None = None
    near_miss_window_days: int = 30
    interval: str = "1h"
    trades_to_test: int = 10
    stop_loss_pct: float | None = None
    use_position_model: bool = True


@dataclass
class ScenarioOutcome:
    scenario_id: int
    scenario_name: str
    has_enough_data: bool
    loss_pct: float | None
    loss_low_pct: float | None
    loss_high_pct: float | None
    pnl_usd: float | None
    near_miss_count: int
    near_miss_window_days: int
    near_misses: list[ct.NearMiss]
    explanation: str
    based_on: str | None


def symbol_for(asset: str) -> str:
    return f"{asset}USD"


SERIES_DAYS = 400

SHARED_SECONDS = 120
TAIL_DAYS = 3
FULL_RELOAD_SECONDS = 3600

_SHARED: dict = {}


def forget_prices() -> None:
    _SHARED.clear()


@dataclass
class _Series:
    times: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    iv_times: np.ndarray
    iv: np.ndarray


@dataclass
class _Raw:
    times: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    iv: np.ndarray

    def series(self) -> "_Series":
        close = self.close
        high = np.where(np.isnan(self.high), close, self.high)
        low = np.where(np.isnan(self.low), close, self.low)
        has_iv = ~np.isnan(self.iv)
        return _Series(self.times, high, low, close, self.times[has_iv], self.iv[has_iv])


@dataclass
class _Shared:
    full_at: float
    fresh_at: float
    raw: _Raw | None
    series: "_Series | None"


def merge_tail(cached: _Raw, tail: _Raw | None, tail_start: int, since: int) -> _Raw:
    keep = (cached.times < tail_start) & (cached.times >= since)
    parts = [cached] if tail is None else [cached, tail]
    masks = [keep] if tail is None else [keep, tail.times >= since]
    return _Raw(*(np.concatenate([getattr(p, f)[m] for p, m in zip(parts, masks)])
                  for f in ("times", "high", "low", "close", "iv")))


@dataclass
class Candle:
    observed_at: datetime
    close: float
    high: float
    low: float


class MarketCache:

    def __init__(self, db: Session, interval: str):
        self.db = db
        self.interval = interval
        self._series: dict[str, _Series | None] = {}
        self._history: dict = {}
        self._since = datetime.now(timezone.utc) - timedelta(days=SERIES_DAYS)
        self.engine_seconds = 0.0

    def _shareable(self) -> bool:
        from sqlalchemy.engine import Engine
        return isinstance(self.db.get_bind(), Engine)

    def _fetch(self, assets: list[str], since: datetime) -> dict[str, _Raw]:
        epoch = func.extract("epoch", MarketData.observed_at).cast(BigInteger)
        columns = [epoch] + [c.cast(Float) for c in (MarketData.high, MarketData.low, MarketData.close,
                                                     MarketData.implied_volatility)]
        rows = self.db.execute(
            select(MarketData.symbol,
                   *(func.array_agg(aggregate_order_by(c, MarketData.observed_at)) for c in columns))
            .where(MarketData.symbol.in_([symbol_for(a) for a in assets]),
                   MarketData.interval == self.interval, MarketData.observed_at >= since)
            .group_by(MarketData.symbol)
        ).all()
        by_symbol = {r[0]: r for r in rows}
        out = {}
        for asset in assets:
            r = by_symbol.get(symbol_for(asset))
            if r is not None:
                out[asset] = _Raw(np.array(r[1], dtype=np.int64), *(np.array(c, dtype=float) for c in r[2:]))
        return out

    def preload(self, assets) -> None:
        need = sorted({a for a in assets if a not in self._series})
        if not need:
            return
        now = time.monotonic()
        full, tail = list(need), []
        if self._shareable():
            full = []
            for asset in need:
                hit = _SHARED.get((self.interval, asset))
                if hit and now - hit.fresh_at < SHARED_SECONDS:
                    self._series[asset] = hit.series
                elif hit and hit.raw is not None and now - hit.full_at < FULL_RELOAD_SECONDS:
                    tail.append(asset)
                else:
                    full.append(asset)
        since = int(self._since.timestamp())
        if tail:
            tail_from = datetime.now(timezone.utc) - timedelta(days=TAIL_DAYS)
            fresh = self._fetch(tail, tail_from)
            for asset in tail:
                hit = _SHARED[(self.interval, asset)]
                raw = merge_tail(hit.raw, fresh.get(asset), int(tail_from.timestamp()), since)
                series = raw.series() if len(raw.times) else None
                self._series[asset] = series
                _SHARED[(self.interval, asset)] = _Shared(hit.full_at, now, raw, series)
        if full:
            loaded = self._fetch(full, self._since)
            for asset in full:
                raw = loaded.get(asset)
                series = raw.series() if raw is not None else None
                self._series[asset] = series
                if self._shareable():
                    _SHARED[(self.interval, asset)] = _Shared(now, now, raw, series)

    def _get(self, asset: str) -> _Series | None:
        if asset not in self._series:
            self.preload([asset])
        return self._series[asset]

    def candle_at(self, asset: str, at: datetime | None) -> Candle | None:
        s = self._get(asset)
        if s is not None:
            i = len(s.times) - 1 if at is None else int(np.searchsorted(s.times, ct.to_epoch_seconds(at), "right")) - 1
            if i >= 0:
                return Candle(datetime.fromtimestamp(int(s.times[i]), tz=timezone.utc),
                              float(s.close[i]), float(s.high[i]), float(s.low[i]))
        if at is not None and at < self._since:
            return self._candle_query(asset, at)
        return None

    def iv_at(self, asset: str, at: datetime | None) -> float | None:
        s = self._get(asset)
        if s is not None and len(s.iv_times):
            i = len(s.iv_times) - 1 if at is None else int(
                np.searchsorted(s.iv_times, ct.to_epoch_seconds(at), "right")) - 1
            if i >= 0:
                return float(s.iv[i])
        if at is not None and at < self._since:
            return self._iv_query(asset, at)
        return None

    def history(self, asset: str, days: int):
        key = (asset, days)
        if key not in self._history:
            s = self._get(asset)
            if s is None:
                self._history[key] = None
            elif days > SERIES_DAYS:
                self._history[key] = self._history_query(asset, days)
            else:
                first = int(np.searchsorted(s.times, s.times[-1] - days * 86400, "left"))
                self._history[key] = (s.times[first:], s.high[first:], s.low[first:], s.close[first:])
        return self._history[key]


    def _candle_query(self, asset: str, at: datetime) -> Candle | None:
        row = self.db.scalars(
            select(MarketData).where(MarketData.symbol == symbol_for(asset), MarketData.interval == self.interval,
                                     MarketData.observed_at <= at)
            .order_by(MarketData.observed_at.desc()).limit(1)
        ).first()
        if row is None:
            return None
        close = float(row.close)
        return Candle(row.observed_at, close, float(row.high or close), float(row.low or close))

    def _iv_query(self, asset: str, at: datetime) -> float | None:
        value = self.db.scalars(
            select(MarketData.implied_volatility).where(
                MarketData.symbol == symbol_for(asset), MarketData.interval == self.interval,
                MarketData.implied_volatility.is_not(None), MarketData.observed_at <= at)
            .order_by(MarketData.observed_at.desc()).limit(1)
        ).first()
        return float(value) if value is not None else None

    def _history_query(self, asset: str, days: int):
        latest = self.candle_at(asset, None)
        rows = self.db.execute(
            select(MarketData.observed_at, MarketData.high, MarketData.low, MarketData.close)
            .where(MarketData.symbol == symbol_for(asset), MarketData.interval == self.interval,
                   MarketData.observed_at >= latest.observed_at - timedelta(days=days))
            .order_by(MarketData.observed_at)
        ).all()
        times = np.array([ct.to_epoch_seconds(r[0]) for r in rows], dtype=np.int64)
        close = np.array([float(r[3]) for r in rows])
        high = np.array([float(r[1]) if r[1] is not None else float(r[3]) for r in rows])
        low = np.array([float(r[2]) if r[2] is not None else float(r[3]) for r in rows])
        return times, high, low, close


def load_strategies(db: Session, strategy_ids: list[int]) -> dict[int, Strategy]:
    from sqlalchemy.orm import selectinload

    rows = db.scalars(
        select(Strategy).where(Strategy.id.in_(strategy_ids)).options(selectinload(Strategy.positions))
    ).all()
    return {s.id: s for s in rows}


def load_scenarios(db: Session, scenario_ids: list[int] | None) -> list[Scenario]:
    query = select(Scenario).order_by(Scenario.id)
    if scenario_ids:
        query = query.where(Scenario.id.in_(scenario_ids))
    return list(db.scalars(query).all())


def pick_trades(positions: list[Position], how_many: int = 10) -> tuple[list[list[Position]], bool]:
    published = [p for p in positions if p.source == "published"] or positions
    still_open = [p for p in published if p.closed_at is None]
    if still_open:
        return [still_open], True
    dated = sorted((p for p in published if p.opened_at is not None),
                   key=lambda p: p.opened_at, reverse=True)
    trades: list[list[Position]] = []
    for p in dated:
        if trades and trades[-1][0].opened_at - p.opened_at <= SAME_TRADE_WINDOW:
            trades[-1].append(p)
        elif len(trades) < how_many:
            trades.append([p])
        else:
            break
    return trades, False


def pick_legs(positions: list[Position]) -> tuple[list[Position], str, datetime | None]:
    trades, is_open = pick_trades(positions, 1)
    if is_open:
        return trades[0], "its open positions", None
    if not trades:
        return [], "", None
    start = min(p.opened_at for p in trades[0])
    return trades[0], f"its latest trade ({start:%d %b %Y})", start


def typical_holding_hours(positions: list[Position]) -> float | None:
    held = sorted(
        (p.closed_at - p.opened_at).total_seconds() / 3600
        for p in positions
        if p.source == "published" and p.opened_at and p.closed_at and p.closed_at >= p.opened_at
    )
    if not held:
        return None
    mid = len(held) // 2
    return held[mid] if len(held) % 2 else (held[mid - 1] + held[mid]) / 2


def near_miss_hours(scenario_hours: int, holding_hours: float | None) -> int:
    if holding_hours is None:
        return scenario_hours
    return max(1, min(scenario_hours, math.ceil(holding_hours)))


def format_price(value: float) -> str:
    return f"{value:,.0f}" if value >= 100 else f"{value:,.4g}" if value < 1 else f"{value:,.2f}"


def _describe_legs(legs: list[Position], spot: dict[str, float]) -> str:
    parts = []
    for p in legs:
        strike = f" {float(p.strike):,.0f}" if p.strike is not None else ""
        parts.append(f"{p.side} {float(p.quantity_lots):g} lots {p.underlying} {p.contract_type}{strike}")
    prices = ", ".join(f"{a} at {format_price(v)}" for a, v in sorted(spot.items()))
    return "; ".join(parts) + (f" (reference price {prices})" if prices else "")


def _describe_shocks(shocks: dict) -> str:
    words = []
    for asset, move in shocks.items():
        if asset == "IV":
            words.append(f"volatility {'rises' if move > 0 else 'falls'} {abs(move):g}%")
        else:
            words.append(f"{asset} {'rises' if move > 0 else 'falls'} {abs(move):g}%")
    return " and ".join(words)


def _reference(
    legs: list[Position], ref_time: datetime, is_open: bool, strategy: Strategy,
    settings: RunSettings, cache: MarketCache,
) -> tuple[dict[str, float], dict[str, float], bool]:
    ref_spot: dict[str, float] = {}
    vol: dict[str, float] = {}
    assumed = False
    at = None if is_open else ref_time
    for asset in {p.underlying for p in legs}:
        if settings.spot is not None and asset == strategy.underlying:
            ref_spot[asset] = settings.spot
        else:
            candle = cache.candle_at(asset, at)
            if candle is not None:
                ref_spot[asset] = float(candle.close)
        if settings.volatility_pct is not None:
            vol[asset] = settings.volatility_pct / 100.0
        else:
            iv = cache.iv_at(asset, at)
            vol[asset] = iv / 100.0 if iv else DEFAULT_VOL
            assumed = assumed or not iv
    return ref_spot, vol, assumed


def _leg_inputs(legs: list[Position], from_today: bool = False) -> list[ct.LegInput]:
    return [ct.LegInput(
        asset=p.underlying, contract_type=p.contract_type, side=p.side,
        lots=float(p.quantity_lots),
        strike=float(p.strike) if p.strike is not None else None,
        expiry=p.expiry,
        entry_price=float(p.entry_price) if p.entry_price is not None and not from_today else None,
    ) for p in legs]


def scaled_copy(legs: list[Position], factor: float) -> list[Position]:
    columns = [c.key for c in Position.__table__.columns]
    out = []
    for p in legs:
        copy = Position(**{k: getattr(p, k) for k in columns})
        copy.quantity_lots = float(p.quantity_lots) * factor
        out.append(copy)
    return out


def select_trades(strategy: Strategy, settings: RunSettings) -> tuple[list[list[Position]], bool, str]:
    from app.ml.position_model import direction_of, trade_size

    positions = list(strategy.positions)
    trades, is_open = pick_trades(positions, settings.trades_to_test)
    note = ""
    side = getattr(strategy, "model_side", None)
    if settings.use_position_model and side and not is_open:
        everything, _ = pick_trades(positions, 100_000)
        same_side = [t for t in everything if direction_of(t) == int(side == "long")]
        if same_side:
            accuracy = strategy.model_side_accuracy_pct
            trades = same_side[:settings.trades_to_test]
            note = (f" The position model expects its next trade to be {side} (it guessed right "
                    f"{float(accuracy):.0f}% of the time on this strategy's newer trades), so only its "
                    f"{side} trades are tested; set use_position_model to false to test both sides.")
    size = getattr(strategy, "model_size_lots", None)
    if settings.use_position_model and size and not is_open:
        sizes = [trade_size(t) for t in trades]
        if all(sizes):
            trades = [scaled_copy(t, float(size) / s) for t, s in zip(trades, sizes)]
            how = {"model": "the position model's guess", "last trade": "the size of its latest trade",
                   "usual size": "its usual size"}.get(strategy.model_size_method, "the guessed size")
            note += (f" Each trade is tested at the size its next trade is expected to have: about "
                     f"{float(size):,.0f} lots ({how}, typically {float(strategy.model_size_error_pct):.0f}% "
                     f"off on its newer trades) instead of the size it had then.")
    return trades, is_open, note


def run_strategy(
    strategy: Strategy,
    scenarios: list[Scenario],
    settings: RunSettings,
    cache: MarketCache,
) -> list[ScenarioOutcome]:
    positions = list(strategy.positions)
    cache.preload({p.underlying for p in positions} | {strategy.underlying})
    trades, is_open, model_note = select_trades(strategy, settings)
    side = getattr(strategy, "model_side", None)
    inputs = [ct.ScenarioInput(s.id, s.name, dict(s.shocks), s.horizon_hours) for s in scenarios]
    floor = -min(100.0, settings.stop_loss_pct or 100.0)

    per_trade: list[list[ct.ScenarioLoss]] = []
    tested: list[list[Position]] = []
    errors: list[str] = []
    assumed_vol = False
    latest_spot: dict[str, float] = {}
    for legs_db in trades:
        ref_time = datetime.now(timezone.utc) if is_open else min(p.opened_at for p in legs_db)
        ref_spot, vol, assumed = _reference(legs_db, ref_time, is_open, strategy, settings, cache)
        try:
            started = time.perf_counter()
            legs = ct.build_legs(_leg_inputs(legs_db, from_today=is_open), ref_time, ref_spot, vol)
            per_trade.append(ct.run_scenarios(legs, inputs, ref_spot, vol,
                                              settings.capital_usd, settings.method))
            cache.engine_seconds += time.perf_counter() - started
        except ct.MissingDataError as error:
            errors.append(str(error))
            continue
        if not tested:
            latest_spot = ref_spot
        tested.append(legs_db)
        needs_vol = settings.method == "horizon" or (is_open and any(p.contract_type != "future" for p in legs_db)) or any(p.entry_price is None for p in legs_db)
        assumed_vol = assumed_vol or (assumed and needs_vol)

    reason = None
    if not positions:
        reason = "it has no positions yet"
    elif not trades:
        reason = "none of its positions has a trade time"
    elif not per_trade:
        reason = errors[0]

    if is_open:
        label = "its open positions"
    elif len(tested) == 1:
        label = f"its latest trade ({min(p.opened_at for p in tested[0]):%d %b %Y})"
    elif tested:
        first = min(p.opened_at for p in tested[-1])
        last = min(p.opened_at for p in tested[0])
        kind = f"{side} trades" if model_note and side else "trades"
        label = f"a typical one of its last {len(tested)} {kind} ({first:%d %b} – {last:%d %b %Y})"
    else:
        label = ""
    all_legs = [p for legs_db in tested for p in legs_db]
    based_on = None
    if tested:
        newest = _describe_legs(tested[0], latest_spot)
        based_on = (f"its open positions: {newest}" if is_open
                    else f"{label}; newest: {newest}" if len(tested) > 1 else f"{label}: {newest}")
    if all_legs and all(p.contract_type == "future" for p in all_legs):
        how = "held through the move"
    elif settings.method == "expiry":
        how = "held to expiry"
    else:
        how = None
    stop = (f"with your {settings.stop_loss_pct:g}% stop-loss" if settings.stop_loss_pct
            else "with no stop-loss")

    in_market = [(p.opened_at, p.closed_at) for p in positions if p.opened_at is not None]
    in_market_s = ct.interval_arrays(in_market)
    history = cache.history(strategy.underlying, settings.near_miss_window_days)
    days = settings.near_miss_window_days
    holding = typical_holding_hours(positions)

    outcomes = []
    for i, scenario in enumerate(scenarios):
        shock = float(scenario.shocks.get(strategy.underlying, 0.0))
        window = near_miss_hours(scenario.horizon_hours, holding)
        near = ct.NearMissResult()
        if history is not None and in_market and shock:
            started = time.perf_counter()
            near = ct.find_near_misses(*history, shock, window, in_market_s)
            cache.engine_seconds += time.perf_counter() - started

        loss = None
        if reason is None:
            raw = [t[i] for t in per_trade]
            capped = ct.cap_losses(raw, floor, settings.capital_usd)
            centre = float(np.median([c.loss_pct for c in capped]))
            loss = ct.ScenarioLoss(
                scenario_id=scenario.id, scenario_name=scenario.name,
                pnl_usd=centre * settings.capital_usd / 100.0, loss_pct=centre,
                loss_low_pct=min(c.loss_low_pct for c in capped),
                loss_high_pct=max(c.loss_high_pct for c in capped),
            )
            verb = "lose" if loss.loss_pct < 0 else "gain"
            held = f", {how}" if how else f", repriced {scenario.horizon_hours} hours later"
            spread = "across its trades and our estimates" if len(capped) > 1 else "allowing for our estimates"
            text = (
                f"If {_describe_shocks(scenario.shocks)} within {scenario.horizon_hours} hours, "
                f"{label} would {verb} about {abs(loss.loss_pct):.0f}% of a "
                f"${settings.capital_usd:,.0f} stake (range {loss.loss_low_pct:.0f}% to "
                f"{loss.loss_high_pct:.0f}% {spread}){held}, {stop}."
            )
            paper_worst = min(r.loss_pct for r in raw)
            if paper_worst < floor:
                if settings.stop_loss_pct:
                    text += (f" Without the stop-loss the worst trade would lose {abs(paper_worst):.0f}%;"
                             f" a very fast move can jump past a stop, so the real loss can be a bit bigger.")
                else:
                    text += (f" On paper the worst trade would lose {abs(paper_worst):.0f}%, but a"
                             f" subscription can't lose more than its stake: its positions would be"
                             f" liquidated first.")
            text += model_note
            if assumed_vol:
                text += f" Volatility was assumed at {DEFAULT_VOL:.0%} because there was no volatility data."
        else:
            text = (f"No number: {reason}. Q-Helios only shows a loss when it has "
                    f"the data to back it up.")

        if not shock:
            pass
        elif not in_market:
            text += " Near misses weren't counted: the strategy's trades have no times."
        elif history is None:
            text += f" Near misses weren't counted: there's no {symbol_for(strategy.underlying)} price history."
        else:
            times = "time" if len(near.events) == 1 else "times"
            within = ""
            if window < scenario.horizon_hours:
                hours = "hour" if window == 1 else "hours"
                within = f" within {window} {hours} (its usual holding time)"
            text += (f" In the last {days} days the market moved this far{within} {len(near.events)} "
                     f"{times} while the strategy was out.")

        outcomes.append(ScenarioOutcome(
            scenario_id=scenario.id,
            scenario_name=scenario.name,
            has_enough_data=reason is None,
            loss_pct=round(loss.loss_pct, 2) if loss else None,
            loss_low_pct=round(loss.loss_low_pct, 2) if loss else None,
            loss_high_pct=round(loss.loss_high_pct, 2) if loss else None,
            pnl_usd=round(loss.pnl_usd, 2) if loss else None,
            near_miss_count=len(near.events),
            near_miss_window_days=days,
            near_misses=near.events,
            explanation=text,
            based_on=based_on,
        ))
    return outcomes
