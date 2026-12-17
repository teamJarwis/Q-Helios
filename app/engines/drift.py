from dataclasses import dataclass, field

import numpy as np
from scipy import stats

ALPHA = 0.05
RECENT = 10
MIN_BASELINE = 20
CUSUM_K = 0.5
CUSUM_H = 3.0
K_NEIGHBOURS = 15
MIN_FOR_CONDITIONS = 30
TRAIN_SHARE = 0.7
UNUSUAL_PCT = 95.0
NEXT_TRADES = 5


@dataclass
class Trade:
    opened_at: float
    closed_at: float
    roi_pct: float
    hold_hours: float
    size_lots: float | None = None
    long: bool | None = None
    vol_24h: float | None = None
    ret_24h: float | None = None
    ret_7d: float | None = None

    @property
    def conditions(self) -> tuple | None:
        if self.vol_24h is None or self.ret_24h is None or self.ret_7d is None:
            return None
        return (self.vol_24h, self.ret_24h, self.ret_7d)



@dataclass
class ResultsCheck:
    has_enough_data: bool
    status: str
    recent_trades: int = 0
    baseline_trades: int = 0
    recent_from: float | None = None
    recent_avg_pct: float | None = None
    baseline_avg_pct: float | None = None
    recent_win_pct: float | None = None
    baseline_win_pct: float | None = None
    p_value: float | None = None
    slide_started_at: float | None = None


def cusum_start(recent: np.ndarray, mean: float, std: float) -> int | None:
    if std <= 0:
        return None
    s, start = 0.0, None
    for i, x in enumerate((recent - mean) / std):
        s = min(0.0, s + x + CUSUM_K)
        if s == 0.0:
            start = None
        elif start is None:
            start = i
        if s <= -CUSUM_H:
            return start
    return None


def results_check(trades: list[Trade], recent: int = RECENT) -> ResultsCheck:
    if len(trades) < recent + MIN_BASELINE:
        return ResultsCheck(False, "no number", recent_trades=min(len(trades), recent),
                            baseline_trades=max(len(trades) - recent, 0))
    roi = np.array([t.roi_pct for t in trades])
    base, new = roi[:-recent], roi[-recent:]
    p = float(stats.mannwhitneyu(new, base, alternative="less").pvalue)
    worse = new.mean() < base.mean()
    start = cusum_start(new, float(base.mean()), float(base.std(ddof=1)))
    status = ("changed" if p < ALPHA and worse else
              "watch" if worse and (p < 2 * ALPHA or start is not None) else "normal")
    return ResultsCheck(
        True, status, recent, len(base), trades[-recent].opened_at,
        round(float(new.mean()), 3), round(float(base.mean()), 3),
        round(float(np.mean(new > 0) * 100), 1), round(float(np.mean(base > 0) * 100), 1),
        round(p, 4), trades[-recent + start].opened_at if start is not None else None)



@dataclass
class BehaviourChange:
    what: str
    unit: str
    recent: float
    before: float
    p_value: float
    changed: bool
    counts: bool = True


def _rate_per_week(trades: list[Trade]) -> float | None:
    if len(trades) < 2:
        return None
    weeks = (trades[-1].opened_at - trades[0].opened_at) / (7 * 86400)
    return (len(trades) - 1) / weeks if weeks > 0 else None


def behaviour_checks(trades: list[Trade], recent: int = RECENT) -> list[BehaviourChange]:
    if len(trades) < recent + MIN_BASELINE:
        return []
    base, new = trades[:-recent], trades[-recent:]
    found: list[tuple[str, str, float, float, float]] = []

    hb, hn = np.array([t.hold_hours for t in base]), np.array([t.hold_hours for t in new])
    found.append(("holding time", "hours", float(np.median(hn)), float(np.median(hb)),
                  float(stats.mannwhitneyu(hn, hb, alternative="two-sided").pvalue)))

    sb = np.array([t.size_lots for t in base if t.size_lots])
    sn = np.array([t.size_lots for t in new if t.size_lots])
    if len(sb) >= MIN_BASELINE and len(sn) >= recent // 2:
        found.append(("size", "lots", float(np.median(sn)), float(np.median(sb)),
                      float(stats.mannwhitneyu(np.log(sn), np.log(sb), alternative="two-sided").pvalue)))

    gaps = np.diff([t.opened_at for t in trades]) / 86400
    gb, gn = gaps[:-recent], gaps[-recent:]
    rb, rn = _rate_per_week(base), _rate_per_week(trades[-recent - 1:])
    if rb and rn and len(gb) >= MIN_BASELINE - 1:
        found.append(("trades per week", "trades", rn, rb,
                      float(stats.mannwhitneyu(gn, gb, alternative="two-sided").pvalue)))

    lb = [t.long for t in base if t.long is not None]
    ln = [t.long for t in new if t.long is not None]
    if len(lb) >= MIN_BASELINE and len(ln) >= recent // 2:
        share = float(np.mean(lb))
        p = float(stats.binomtest(int(sum(ln)), len(ln), min(max(share, 1e-6), 1 - 1e-6)).pvalue)
        found.append(("long share", "% of trades", float(np.mean(ln) * 100), share * 100, p))

    cut = ALPHA / sum(w != "size" for w, *_ in found)
    return [BehaviourChange(w, u, round(r, 3), round(b, 3), round(p, 4), w != "size" and p < cut, w != "size")
            for w, u, r, b, p in found]



@dataclass
class Neighbour:
    opened_at: float
    roi_pct: float
    vol_24h: float
    ret_24h: float
    ret_7d: float
    distance: float


@dataclass
class ConditionsCheck:
    has_enough_data: bool
    status: str
    now: tuple | None = None
    vol_percentile: float | None = None
    neighbours: list[Neighbour] = field(default_factory=list)
    similar_loss_pct: float | None = None
    usual_loss_pct: float | None = None
    usable: bool = False
    tested_on: int = 0
    knn_brier: float | None = None
    usual_brier: float | None = None
    reason: str = ""


def _scale(points: np.ndarray) -> np.ndarray:
    s = points.std(axis=0, ddof=1)
    return np.where(s > 0, s, 1.0)


def knn_loss_rate(past: np.ndarray, lost: np.ndarray, at: np.ndarray, k: int = K_NEIGHBOURS):
    scale = _scale(past)
    d = np.sqrt((((past - at) / scale) ** 2).sum(axis=1))
    k = min(k, len(past))
    idx = np.argsort(d, kind="stable")[:k]
    return float(lost[idx].mean()), idx, d[idx]


def knn_fair_test(trades: list[Trade]) -> tuple[int, float | None, float | None]:
    usable = [t for t in trades if t.conditions is not None]
    cut = int(len(usable) * TRAIN_SHARE)
    knn_err, base_err = [], []
    for t in usable[cut:]:
        known = [u for u in usable if u.closed_at <= t.opened_at]
        if len(known) < MIN_BASELINE:
            continue
        pts = np.array([u.conditions for u in known])
        lost = np.array([u.roi_pct < 0 for u in known], dtype=float)
        guess, _, _ = knn_loss_rate(pts, lost, np.array(t.conditions))
        actual = float(t.roi_pct < 0)
        knn_err.append((guess - actual) ** 2)
        base_err.append((lost.mean() - actual) ** 2)
    if len(knn_err) < RECENT:
        return len(knn_err), None, None
    return len(knn_err), round(float(np.mean(knn_err)), 4), round(float(np.mean(base_err)), 4)


def conditions_check(trades: list[Trade], now: tuple | None) -> ConditionsCheck:
    usable = [t for t in trades if t.conditions is not None]
    if now is None:
        return ConditionsCheck(False, "no number", reason="no recent prices for its coin")
    if len(usable) < MIN_FOR_CONDITIONS:
        return ConditionsCheck(False, "no number", now=now,
                               reason=f"only {len(usable)} past trades with market data (needs {MIN_FOR_CONDITIONS})")
    pts = np.array([t.conditions for t in usable])
    lost = np.array([t.roi_pct < 0 for t in usable], dtype=float)
    rate, idx, dist = knn_loss_rate(pts, lost, np.array(now))
    pct = float(stats.percentileofscore(pts[:, 0], now[0], kind="weak"))
    tested, knn_b, base_b = knn_fair_test(trades)
    good = knn_b is not None and knn_b < base_b
    usual = float(lost.mean() * 100)
    unusual = pct > UNUSUAL_PCT
    riskier = good and rate * 100 >= usual + 15
    return ConditionsCheck(
        True, "watch" if unusual or riskier else "normal", now, round(pct, 1),
        [Neighbour(usable[i].opened_at, usable[i].roi_pct, *usable[i].conditions, round(float(dd), 3))
         for i, dd in zip(idx, dist)],
        round(rate * 100, 1), round(usual, 1), good, tested, knn_b, base_b)



@dataclass
class AlarmHistory:
    points: int = 0
    alarms: int = 0
    next_avg_when_alarm: float | None = None
    next_avg_otherwise: float | None = None
    next_loss_pct_when_alarm: float | None = None
    next_loss_pct_otherwise: float | None = None
    luck_p: float | None = None


def alarm_points(trades: list[Trade], recent: int = RECENT) -> list[tuple[bool, float, float]]:
    out = []
    for end in range(recent + MIN_BASELINE, len(trades) - NEXT_TRADES + 1):
        now = trades[end - 1].closed_at
        known = [t for t in trades[:end] if t.closed_at <= now]
        later = [t for t in trades[end:] if t.opened_at >= now][:NEXT_TRADES]
        if len(known) < recent + MIN_BASELINE or len(later) < NEXT_TRADES:
            continue
        alarm = results_check(known, recent).status == "changed"
        nxt = np.array([t.roi_pct for t in later])
        out.append((alarm, float(nxt.mean()), float(nxt.sum() < 0)))
    return out


def summarise_alarms(points: list[tuple[bool, float, float]]) -> AlarmHistory:
    if not points:
        return AlarmHistory()
    on = [(a, l) for flag, a, l in points if flag]
    off = [(a, l) for flag, a, l in points if not flag]
    avg = lambda xs, j: round(float(np.mean([x[j] for x in xs])) * (100 if j else 1), 3) if xs else None
    return AlarmHistory(len(points), len(on), avg(on, 0), avg(off, 0), avg(on, 1), avg(off, 1))


LUCK_SHIFTS = 2000


def _gap(groups: list[tuple[np.ndarray, np.ndarray]]) -> float | None:
    flags = np.concatenate([f for f, _ in groups])
    nxt = np.concatenate([n for _, n in groups])
    if flags.all() or not flags.any():
        return None
    return float(nxt[~flags].mean() - nxt[flags].mean())


def luck_test(groups: list[list[tuple[bool, float, float]]], shifts: int = LUCK_SHIFTS, seed: int = 0) -> float | None:
    data = [(np.array([f for f, _, _ in g], bool), np.array([a for _, a, _ in g], float)) for g in groups if len(g) > 1]
    real = _gap(data) if data else None
    if real is None:
        return None
    rng = np.random.default_rng(seed)
    at_least = 0
    for _ in range(shifts):
        slid = [(np.roll(f, int(rng.integers(1, len(f)))), n) for f, n in data]
        g = _gap(slid)
        at_least += g is not None and g >= real
    return round((at_least + 1) / (shifts + 1), 4)



def overall_status(results: ResultsCheck, behaviour: list[BehaviourChange], conditions: ConditionsCheck) -> str:
    if results.status == "changed":
        return "changed"
    if results.status == "watch" or any(b.changed for b in behaviour) or conditions.status == "watch":
        return "watch"
    if not results.has_enough_data and not conditions.has_enough_data:
        return "no number"
    return "normal"
