from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np

from app.evaluation.check_accuracy import RESULTS_CSV, read_csv

LAST_TRADES = 10
_cache: dict = {"mtime": None, "factors": {}}


@dataclass
class StakeFactor:
    factor: float
    trades: int
    low: float
    high: float
    newest: datetime


def factors_from(rows) -> dict[str, StakeFactor]:
    by: dict[str, list] = {}
    for r in rows:
        if r.predicted_roi_pct is None or not r.predicted_usd or abs(r.predicted_usd) < 0.01:
            continue
        by.setdefault(r.strategy, []).append(r)
    out = {}
    for name, rs in by.items():
        rs = sorted(rs, key=lambda r: r.opened_at)[-LAST_TRADES:]
        f = np.array([r.predicted_roi_pct / (r.predicted_usd / 1000 * 100) for r in rs])
        f = f[np.isfinite(f) & (f > 0)]
        if len(f) >= 3:
            out[name] = StakeFactor(round(float(np.median(f)), 4), len(f), round(float(np.percentile(f, 10)), 3),
                                    round(float(np.percentile(f, 90)), 3), rs[-1].opened_at)
    return out


def factors() -> dict[str, StakeFactor]:
    try:
        mtime = RESULTS_CSV.stat().st_mtime
    except OSError:
        return {}
    if _cache["mtime"] != mtime:
        _cache["factors"], _cache["mtime"] = factors_from(read_csv(RESULTS_CSV)), mtime
    return _cache["factors"]


CAPPED = -99.5


def in_delta_terms(loss_pct: float | None, factor: float | None) -> float | None:
    if loss_pct is None or factor is None:
        return None
    if loss_pct <= CAPPED:
        return -100.0
    return round(max(loss_pct * factor, -100.0), 2)


CRASH_WORDS = ((-99.5, "Can lose everything on a big crash day"), (-50.0, "Loses more than half on a crash day"),
               (-20.0, "Loses 20–50% on a crash day"))
CRASH_ELSE = "Loses under 20% on a crash day"
ORDINARY_WORDS = ((-10.0, "large swings on ordinary bad days"), (-3.0, "moderate swings on ordinary bad days"))
ORDINARY_ELSE = "small swings on ordinary bad days"


def plain_summary(worst_pct: float | None, one_in_20_pct: float | None) -> str | None:
    if worst_pct is None or one_in_20_pct is None:
        return None
    crash = next((w for limit, w in CRASH_WORDS if worst_pct <= limit), CRASH_ELSE)
    ordinary = next((w for limit, w in ORDINARY_WORDS if one_in_20_pct <= limit), ORDINARY_ELSE)
    return (f"{crash}; {ordinary} (worst tested day {worst_pct:.1f}%, 1-in-20 day {one_in_20_pct:.1f}%).")
