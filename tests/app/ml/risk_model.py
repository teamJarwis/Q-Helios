from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.engines import drift

NEXT = drift.NEXT_TRADES
MIN_BEFORE = drift.RECENT + drift.MIN_BASELINE
TRAIN_SHARE = 0.7
ALARM_TOP = 0.20
PARAMS = {"objective": "binary:logistic", "max_depth": 3, "eta": 0.05, "subsample": 0.8, "seed": 0,
          "eval_metric": "logloss", "verbosity": 0}
ROUNDS = 200
FEATURES = ["recent_avg", "before_avg", "recent_win", "before_win", "p_value", "recent_std", "hold_ratio",
            "vol_24h", "ret_24h", "ret_7d", "futures"]


@dataclass
class Point:
    strategy: str
    at: float
    window_closed: float
    x: list[float]
    lost: bool
    next_avg: float


def strategy_points(name: str, trades: list[drift.Trade], futures: bool) -> list[Point]:
    out = []
    for i in range(len(trades) - NEXT + 1):
        nxt = trades[i:i + NEXT]
        now = nxt[0].opened_at
        known = [t for t in trades[:i] if t.closed_at <= now]
        if len(known) < MIN_BEFORE:
            continue
        recent, before = known[-drift.RECENT:], known[:-drift.RECENT]
        r = np.array([t.roi_pct for t in recent])
        b = np.array([t.roi_pct for t in before])
        check = drift.results_check(known, drift.RECENT)
        hold_r = np.median([t.hold_hours for t in recent])
        hold_b = np.median([t.hold_hours for t in before])
        first = nxt[0]
        x = [r.mean(), b.mean(), (r > 0).mean(), (b > 0).mean(),
             check.p_value if check.p_value is not None else np.nan, r.std(),
             hold_r / hold_b if hold_b > 0 else np.nan,
             first.vol_24h if first.vol_24h is not None else np.nan,
             first.ret_24h if first.ret_24h is not None else np.nan,
             first.ret_7d if first.ret_7d is not None else np.nan,
             float(futures)]
        res = np.array([t.roi_pct for t in nxt])
        out.append(Point(name, now, max(t.closed_at for t in nxt), [float(v) for v in x],
                         bool(res.sum() < 0), float(res.mean())))
    return out


def own_past_rate(p: Point, mine: list[Point], fallback: float) -> float:
    done = [q.lost for q in mine if q.window_closed <= p.at]
    return float(np.mean(done)) if done else fallback


def brier(prob: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean((prob - y) ** 2))


def auc(prob: np.ndarray, y: np.ndarray) -> float | None:
    pos, neg = prob[y == 1], prob[y == 0]
    if not len(pos) or not len(neg):
        return None
    wins = (pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()
    return float(wins / (len(pos) * len(neg)))


@dataclass
class Evaluation:
    train_points: int
    test_points: int
    test_from: float
    model_brier: float
    baseline_brier: float
    model_auc: float | None
    baseline_auc: float | None
    usable: bool
    alarms: int
    next_avg_when_alarm: float | None
    next_avg_otherwise: float | None
    lost_pct_when_alarm: float | None
    lost_pct_otherwise: float | None
    luck_p: float | None
    importance: dict[str, float]


def evaluate(points: list[Point]) -> Evaluation | None:
    import xgboost as xgb

    if len(points) < 100:
        return None
    times = np.array([p.at for p in points])
    cut = float(np.quantile(times, TRAIN_SHARE))
    train = [p for p in points if p.window_closed < cut]
    test = [p for p in points if p.at >= cut]
    if len(train) < 50 or len(test) < 30:
        return None
    xtr, ytr = np.array([p.x for p in train]), np.array([p.lost for p in train], float)
    xte, yte = np.array([p.x for p in test]), np.array([p.lost for p in test], float)
    booster = xgb.train(PARAMS, xgb.DMatrix(xtr, label=ytr, feature_names=FEATURES), ROUNDS)
    ptr = booster.predict(xgb.DMatrix(xtr, feature_names=FEATURES))
    pte = booster.predict(xgb.DMatrix(xte, feature_names=FEATURES))

    by_strategy: dict[str, list[Point]] = {}
    for p in points:
        by_strategy.setdefault(p.strategy, []).append(p)
    fallback = float(ytr.mean())
    base = np.array([own_past_rate(p, by_strategy[p.strategy], fallback) for p in test])

    threshold = float(np.quantile(ptr, 1 - ALARM_TOP))
    flags = pte >= threshold
    groups: dict[str, list[tuple[bool, float, float]]] = {}
    for p, f in zip(test, flags):
        groups.setdefault(p.strategy, []).append((bool(f), p.next_avg, float(p.lost)))
    nxt = np.array([p.next_avg for p in test])
    gain = booster.get_score(importance_type="gain")
    total = sum(gain.values()) or 1.0
    mb, bb = brier(pte, yte), brier(base, yte)
    return Evaluation(
        train_points=len(train), test_points=len(test), test_from=cut,
        model_brier=round(mb, 4), baseline_brier=round(bb, 4),
        model_auc=None if auc(pte, yte) is None else round(auc(pte, yte), 3),
        baseline_auc=None if auc(base, yte) is None else round(auc(base, yte), 3),
        usable=mb < bb, alarms=int(flags.sum()),
        next_avg_when_alarm=round(float(nxt[flags].mean()), 3) if flags.any() else None,
        next_avg_otherwise=round(float(nxt[~flags].mean()), 3) if (~flags).any() else None,
        lost_pct_when_alarm=round(float(yte[flags].mean()) * 100, 1) if flags.any() else None,
        lost_pct_otherwise=round(float(yte[~flags].mean()) * 100, 1) if (~flags).any() else None,
        luck_p=drift.luck_test(list(groups.values())),
        importance={k: round(v / total * 100, 1) for k, v in sorted(gain.items(), key=lambda kv: -kv[1])})


def all_points(db) -> list[Point]:
    from sqlalchemy import select

    from app.database.models import Strategy
    from app.engines.drift_runner import strategy_trades
    from app.engines.runner import MarketCache, load_strategies

    strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
    cache = MarketCache(db, "1h")
    cache.preload({s.underlying for s in strategies.values()})
    points = []
    for s in strategies.values():
        points += strategy_points(s.name, strategy_trades(s, cache), s.instrument_type == "futures")
    return points


def main() -> None:
    from datetime import datetime, timezone

    from app.database.connection import SessionLocal

    with SessionLocal() as db:
        points = all_points(db)
    e = evaluate(points)
    if e is None:
        print("Not enough points to train and test.")
        return
    day = datetime.fromtimestamp(e.test_from, timezone.utc).strftime("%d %b %Y")
    print(f"Points: {len(points)} ({e.train_points} train, {e.test_points} test from {day})")
    print(f"Brier (lower is better): model {e.model_brier} vs own past loss rate {e.baseline_brier}"
          f"  -> {'USABLE' if e.usable else 'NOT usable'}")
    print(f"AUC (0.5 = guessing): model {e.model_auc} vs baseline {e.baseline_auc}")
    print(f"Alarms on test points: {e.alarms}; next 5 trades {e.next_avg_when_alarm}% vs {e.next_avg_otherwise}%; "
          f"lost overall {e.lost_pct_when_alarm}% vs {e.lost_pct_otherwise}%; luck p = {e.luck_p}")
    print("What it learned from (share of gain):", e.importance)


if __name__ == "__main__":
    main()
