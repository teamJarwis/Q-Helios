from __future__ import annotations

from dataclasses import dataclass

import numpy as np

THRESHOLD = 1.0
ALPHA = 0.01
SHUFFLES = 5000
SEED = 0
MIN_EACH = 20
IV_MAX_AGE_H = 2
YEAR_HOURS = 8760


@dataclass
class SoldTrade:
    strategy: str
    opened_at: float
    roi_pct: float
    iv: float
    rv: float

    @property
    def underpaid(self) -> bool:
        return self.iv / self.rv < THRESHOLD


@dataclass
class PremiumResult:
    trades: int
    warned: int
    lost_pct_warned: float | None
    lost_pct_otherwise: float | None
    avg_roi_warned: float | None
    avg_roi_otherwise: float | None
    gap_pts: float | None
    luck_p: float | None
    passes: bool
    has_enough_data: bool
    per_strategy: list[dict]


def realised_vol(closes_24h_plus_1: np.ndarray) -> float | None:
    c = np.asarray(closes_24h_plus_1, float)
    if len(c) < 25 or np.any(c <= 0):
        return None
    return float(np.std(np.diff(np.log(c))) * np.sqrt(YEAR_HOURS) * 100)


def _gap(groups: np.ndarray, warn: np.ndarray, lost: np.ndarray) -> float:
    if warn.all() or not warn.any():
        return 0.0
    return float(lost[warn].mean() - lost[~warn].mean())


def evaluate(trades: list[SoldTrade]) -> PremiumResult:
    names = sorted({t.strategy for t in trades})
    per = []
    for n in names:
        ts = [t for t in trades if t.strategy == n]
        w = [t for t in ts if t.underpaid]
        per.append({"strategy": n, "trades": len(ts), "warned": len(w),
                    "lost_pct_warned": round(100 * np.mean([t.roi_pct < 0 for t in w]), 1) if w else None,
                    "lost_pct_otherwise": round(100 * np.mean([t.roi_pct < 0 for t in ts if not t.underpaid]), 1)
                    if len(w) < len(ts) else None})
    warn = np.array([t.underpaid for t in trades], bool)
    lost = np.array([t.roi_pct < 0 for t in trades], float)
    roi = np.array([t.roi_pct for t in trades], float)
    n_w = int(warn.sum())
    enough = n_w >= MIN_EACH and len(trades) - n_w >= MIN_EACH
    if not enough:
        return PremiumResult(len(trades), n_w, None, None, None, None, None, None, False, False, per)
    groups = np.array([names.index(t.strategy) for t in trades])
    real = _gap(groups, warn, lost)
    rng = np.random.default_rng(SEED)
    hits = 0
    for _ in range(SHUFFLES):
        shuffled = warn.copy()
        for g in range(len(names)):
            idx = np.flatnonzero(groups == g)
            shuffled[idx] = rng.permutation(warn[idx])
        hits += _gap(groups, shuffled, lost) >= real - 1e-12
    p = (hits + 1) / (SHUFFLES + 1)
    return PremiumResult(
        len(trades), n_w, round(100 * lost[warn].mean(), 1), round(100 * lost[~warn].mean(), 1),
        round(float(roi[warn].mean()), 3), round(float(roi[~warn].mean()), 3), round(100 * real, 1),
        round(p, 4), bool(real > 0 and p < ALPHA), True, per)
