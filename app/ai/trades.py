from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from app.engines import crash_test as ct
from app.engines import drift
from app.engines.drift_runner import strategy_trades
from app.evaluation.check_accuracy import RESULTS_CSV, TradeCheck, read_csv
from app.engines.runner import pick_trades

TOLERANCE_PTS = 0.25
MOSTLY_PTS = 1.0
MOSTLY_SHARE = 0.35
MATCH_S = 300


@dataclass
class TradeStory:
    index: int
    opened_at: datetime
    closed_at: datetime
    hours: float
    roi_pct: float
    legs_text: str
    move_pct: float | None
    engine_pct: float | None
    engine_low_pct: float | None
    engine_high_pct: float | None
    explained: str
    verdict: str
    facts: list[str]


def _day(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%d %b %Y %H:%M")


def _num(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:g}"


def describe_legs(legs, coin: str) -> str:
    futures = [p for p in legs if p.contract_type == "future"]
    options = [p for p in legs if p.contract_type in ("call", "put")]
    if futures and not options:
        sides = {p.side for p in futures}
        lots = sum(float(p.quantity_lots) for p in futures)
        if len(sides) == 1:
            side = sides.pop()
            way = "rises" if side == "long" else "falls"
            return (f"It was {side} {lots:g} lot(s) of {coin} futures, so it gains when the price of {coin} {way}.")
        return f"It held both long and short {coin} futures."
    parts = []
    for p in sorted(options, key=lambda p: (p.contract_type, float(p.strike or 0))):
        verb = "sold" if p.side == "short" else "bought"
        strike = f" at {_num(float(p.strike))}" if p.strike is not None else ""
        parts.append(f"{verb} a {coin} {p.contract_type}{strike}")
    text = "It " + " and ".join(parts) + "."
    calls = [p for p in options if p.contract_type == "call" and p.side == "short"]
    puts = [p for p in options if p.contract_type == "put" and p.side == "short"]
    if len(options) == 2 and len(calls) == 1 and len(puts) == 1 and not futures:
        text = text[:-1] + f", so it gains when the price of {coin} stays between those two strikes."
    return text


def _explained(actual: float, low: float | None, high: float | None, engine: float | None) -> tuple[str, str]:
    if engine is None or low is None or high is None:
        return "not re-run", ("In short: Q-Helios hasn't re-run this trade yet (it is newer than the last "
                              "accuracy check).")
    if low - TOLERANCE_PTS <= actual <= high + TOLERANCE_PTS:
        return "yes", "In short: the price move explains this result: Q-Helios' re-run lands in the same place."
    gap = abs(actual - engine)
    if (actual >= 0) == (engine >= 0) and gap <= max(MOSTLY_PTS, MOSTLY_SHARE * abs(actual)):
        return "mostly", (f"In short: the price move explains most of it; the other {gap:.2f} points come from "
                          f"things Q-Helios can't see, like fees, slippage or the exact exit price.")
    return "no", (f"In short: the price move does not explain this result ({gap:.2f} points apart): something "
                  f"Q-Helios can't see, like a stop-loss exit, fees or slippage, made the difference.")


def _alarm_on(trades: list[drift.Trade], opened: float) -> str:
    known = [t for t in trades if t.closed_at <= opened]
    check = drift.results_check(known, drift.RECENT)
    if not check.has_enough_data:
        return "Behaviour alarm when it opened: not enough earlier trades to check."
    if check.status == "changed":
        return "Behaviour alarm when it opened: ON (its recent results had changed against its own past)."
    return f"Behaviour alarm when it opened: off (results check said '{check.status}')."


def _moved(x: float) -> str:
    if abs(x) < 0.05:
        return "barely moved"
    return f"{'risen' if x >= 0 else 'fallen'} {abs(x):.1f}%"


def trade_stories(strategy, cache, limit: int = 10, checks: list[TradeCheck] | None = None) -> list[TradeStory]:
    coin = strategy.underlying
    closed = [p for p in strategy.positions
              if p.source == "published" and p.opened_at and p.closed_at and p.pnl_pct is not None]
    groups, _ = pick_trades(closed, 100_000)
    groups = sorted(groups, key=lambda legs: min(p.opened_at for p in legs), reverse=True)[:limit]
    market = {round(t.opened_at): t for t in strategy_trades(strategy, cache)}
    all_trades = sorted(market.values(), key=lambda t: t.opened_at)
    if checks is None:
        checks = read_csv(RESULTS_CSV) if RESULTS_CSV.exists() else []
    mine = [c for c in checks if c.strategy == strategy.name]

    stories = []
    for k, legs in enumerate(groups):
        opened, closed_at = min(p.opened_at for p in legs), max(p.closed_at for p in legs)
        o = ct.to_epoch_seconds(opened)
        roi = float(legs[0].pnl_pct)
        rerun = min((c for c in mine if abs(ct.to_epoch_seconds(c.opened_at) - o) <= MATCH_S),
                    key=lambda c: abs(ct.to_epoch_seconds(c.opened_at) - o), default=None)
        hours = (closed_at - opened).total_seconds() / 3600
        legs_text = describe_legs(legs, coin)
        facts = [f"Trade: opened {_day(opened)} UTC, closed {_day(closed_at)} UTC, open for {hours:.1f} hours.",
                 legs_text]
        t = market.get(round(o))
        if t is not None and t.ret_24h is not None and t.ret_7d is not None:
            facts.append(f"Just before it opened, the price of {coin} had {_moved(t.ret_24h)} over 24 hours and "
                         f"{_moved(t.ret_7d)} over 7 days.")
        if rerun is not None:
            way = "rose" if rerun.move_pct >= 0 else "fell"
            facts.append(f"While it was open, the price of {coin} {way} {abs(rerun.move_pct):.1f}%.")
        facts.append(f"Delta reports that the trade {'made' if roi >= 0 else 'lost'} {abs(roi):.2f}% of the "
                     f"money put in.")
        engine = rerun.predicted_roi_pct if rerun else None
        if engine is not None:
            facts.append(f"Re-running the trade with that real price move, Q-Helios works out a "
                         f"{'gain' if engine >= 0 else 'loss'} of about {abs(engine):.2f}%.")
        explained, verdict = _explained(roi, rerun.low_roi_pct if rerun else None,
                                        rerun.high_roi_pct if rerun else None, engine)
        facts.append(verdict)
        facts.append(_alarm_on(all_trades, o))
        stories.append(TradeStory(
            index=k, opened_at=opened, closed_at=closed_at, hours=round(hours, 2), roi_pct=round(roi, 3),
            legs_text=legs_text, move_pct=round(rerun.move_pct, 3) if rerun else None,
            engine_pct=round(engine, 3) if engine is not None else None,
            engine_low_pct=round(rerun.low_roi_pct, 3) if rerun and rerun.low_roi_pct is not None else None,
            engine_high_pct=round(rerun.high_roi_pct, 3) if rerun and rerun.high_roi_pct is not None else None,
            explained=explained, verdict=verdict, facts=facts))
    return stories
