from datetime import datetime, timezone

import numpy as np

from app.database.models import Strategy
from app.engines import crash_test as ct
from app.engines import drift
from app.engines.runner import MarketCache, pick_trades
from app.ml.position_model import HOUR, direction_of, market_features, trade_size

HISTORY_DAYS = 400


def strategy_trades(strategy: Strategy, cache: MarketCache) -> list[drift.Trade]:
    closed = [p for p in strategy.positions
              if p.source == "published" and p.opened_at and p.closed_at and p.pnl_pct is not None]
    groups, _ = pick_trades(closed, 100_000)
    history = cache.history(strategy.underlying, HISTORY_DAYS)
    out = []
    for legs in groups:
        opened, closed_at = min(p.opened_at for p in legs), max(p.closed_at for p in legs)
        feats = market_features(history[0], history[3], opened) if history is not None else None
        d = direction_of(legs)
        out.append(drift.Trade(
            ct.to_epoch_seconds(opened), ct.to_epoch_seconds(closed_at), float(legs[0].pnl_pct),
            (closed_at - opened).total_seconds() / 3600, trade_size(legs), None if d is None else bool(d),
            feats["vol_24h"] if feats else None, feats["ret_24h"] if feats else None,
            feats["ret_7d"] if feats else None))
    return sorted(out, key=lambda t: t.opened_at)


def market_now(strategy: Strategy, cache: MarketCache) -> tuple[tuple | None, float | None]:
    history = cache.history(strategy.underlying, HISTORY_DAYS)
    if history is None or len(history[0]) == 0:
        return None, None
    as_of = float(history[0][-1] + HOUR)
    feats = market_features(history[0], history[3], datetime.fromtimestamp(as_of, timezone.utc))
    if feats is None:
        return None, None
    return (feats["vol_24h"], feats["ret_24h"], feats["ret_7d"]), as_of


def day(epoch: float | None) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%d %b %Y") if epoch else "?"


def p_text(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def results_text(r: drift.ResultsCheck) -> str:
    if not r.has_enough_data:
        return (f"No number: it has {r.recent_trades + r.baseline_trades} finished trades; comparing needs "
                f"{drift.RECENT} recent ones and {drift.MIN_BASELINE} before them.")
    text = (f"Its last {r.recent_trades} trades (since {day(r.recent_from)}) averaged {r.recent_avg_pct:+.2f}% "
            f"per trade, against {r.baseline_avg_pct:+.2f}% over its {r.baseline_trades} trades before; it won "
            f"{r.recent_win_pct:.0f}% of them, against {r.baseline_win_pct:.0f}% before.")
    chance = f"about {r.p_value * 100:.0f} in 100" if r.p_value >= 0.01 else "less than 1 in 100"
    if r.status == "changed":
        text += (f" A drop this big would come by chance only {chance} times ({p_text(r.p_value)}): "
                 f"its results have CHANGED.")
    elif r.status == "watch":
        text += f" Worse, but chance could explain it ({chance} times, {p_text(r.p_value)}): worth watching."
    else:
        text += " No sign that its results have changed."
    if r.slide_started_at and r.status != "normal":
        text += f" The slide began with its trade of {day(r.slide_started_at)}."
    return text


def behaviour_text(b: drift.BehaviourChange) -> str:
    fmt = {"holding time": lambda v: f"{v:.1f} h", "size": lambda v: f"{v:,.0f} lots",
           "trades per week": lambda v: f"{v:.1f}", "long share": lambda v: f"{v:.0f}%"}[b.what]
    if not b.counts:
        return (f"{b.what.capitalize()}: {fmt(b.recent)} recently vs {fmt(b.before)} before (sizes follow the money "
                f"subscribed, so this is shown for information and never raises the alarm).")
    verdict = "changed" if b.changed else "no clear change"
    return f"{b.what.capitalize()}: {fmt(b.recent)} recently vs {fmt(b.before)} before ({verdict}, {p_text(b.p_value)})."


def conditions_text(c: drift.ConditionsCheck, coin: str, as_of: float | None) -> str:
    if not c.has_enough_data:
        return f"No number: {c.reason}."
    vol, r24, r7 = c.now
    text = (f"Market as of {datetime.fromtimestamp(as_of, timezone.utc):%d %b %H:%M} UTC: {coin} moved {r24:+.1f}% "
            f"in 24 h and {r7:+.1f}% in 7 days, hourly swings {vol:.2f}% (jumpier than {c.vol_percentile:.0f}% of "
            f"the markets it opened trades in).")
    if c.vol_percentile > drift.UNUSUAL_PCT:
        text += " It has rarely traded in a market this jumpy, so its past results say little about today."
    lost = sum(n.roi_pct < 0 for n in c.neighbours)
    text += (f" Of the {len(c.neighbours)} past trades opened in markets most like today's, it lost {lost} "
             f"({c.similar_loss_pct:.0f}%); over all its trades it lost {c.usual_loss_pct:.0f}%.")
    if c.usable:
        text += (f" This similar-markets guess passed a fair test on {c.tested_on} newer trades (Brier "
                 f"{c.knn_brier:.3f} vs {c.usual_brier:.3f} for its usual loss rate), so it counts.")
    elif c.knn_brier is not None:
        text += (f" In a fair test on {c.tested_on} newer trades it did NOT beat its usual loss rate (Brier "
                 f"{c.knn_brier:.3f} vs {c.usual_brier:.3f}), so it is shown as facts only, never as a warning.")
    else:
        text += " Too few newer trades to test this guess fairly, so it is shown as facts only."
    return text


def alarm_text(h: drift.AlarmHistory) -> str:
    if h.points == 0:
        return "Not enough history to check the alarm against its own past."
    if h.alarms == 0:
        return f"Replayed through {h.points} points of its past, the results alarm never went off."
    return (f"Replayed through {h.points} points of its past (only trades known at each point), the results alarm "
            f"went off {h.alarms} times. The next {drift.NEXT_TRADES} trades after an alarm averaged "
            f"{h.next_avg_when_alarm:+.2f}% (lost overall {h.next_loss_pct_when_alarm:.0f}% of the time), against "
            f"{h.next_avg_otherwise:+.2f}% ({h.next_loss_pct_otherwise:.0f}%) without one." + luck_text(h))


def luck_text(h: drift.AlarmHistory) -> str:
    if h.luck_p is None:
        return ""
    if h.next_avg_when_alarm is not None and h.next_avg_otherwise is not None             and h.next_avg_when_alarm >= h.next_avg_otherwise:
        return (" Trades after an alarm did NOT do worse here, so in this history the alarm didn't point at "
                "worse trades.")
    verdict = ("unlikely to be luck" if h.luck_p < drift.ALPHA
               else "could well be luck: this history doesn't prove the alarm works")
    return (f" Luck test: sliding the alarm dates to random other dates ({drift.LUCK_SHIFTS:,} times, runs kept "
            f"whole) gave a gap at least this big {h.luck_p * 100:.0f}% of the time, so the gap {verdict}.")


def headline(status: str, r: drift.ResultsCheck, behaviour: list[drift.BehaviourChange],
             c: drift.ConditionsCheck) -> str:
    if status == "no number":
        return "Not enough trades to compare it with its own past."
    if status == "changed":
        return (f"Results changed: last {r.recent_trades} trades {r.recent_avg_pct:+.2f}% vs "
                f"{r.baseline_avg_pct:+.2f}% before.")
    parts = []
    if r.status == "watch":
        parts.append(f"recent results weaker ({r.recent_avg_pct:+.2f}% vs {r.baseline_avg_pct:+.2f}%)")
    parts += [f"{b.what} changed" for b in behaviour if b.changed]
    if c.status == "watch":
        parts.append("today's market is unlike most it traded in" if c.vol_percentile > drift.UNUSUAL_PCT
                     else f"lost {c.similar_loss_pct:.0f}% of trades in markets like today's")
    if parts:
        return "Watch: " + "; ".join(parts) + "."
    return "Acting like its usual self."


def check_strategy(strategy: Strategy, cache: MarketCache, recent: int = drift.RECENT) -> dict:
    trades = strategy_trades(strategy, cache)
    now, as_of = market_now(strategy, cache)
    results = drift.results_check(trades, recent)
    behaviour = drift.behaviour_checks(trades, recent)
    conditions = drift.conditions_check(trades, now)
    points = drift.alarm_points(trades, recent)
    history = drift.summarise_alarms(points)
    history.luck_p = drift.luck_test([points])
    status = drift.overall_status(results, behaviour, conditions)
    return dict(trades=trades, now_as_of=as_of, results=results, behaviour=behaviour, conditions=conditions,
                alarm_points=points, history=history, status=status,
                headline=headline(status, results, behaviour, conditions))


def returns_series(trades: list[drift.Trade]) -> list[tuple[float, float]]:
    return [(t.opened_at, round(t.roi_pct, 3)) for t in trades]


def mean_or_none(xs) -> float | None:
    return round(float(np.mean(xs)), 3) if len(xs) else None
