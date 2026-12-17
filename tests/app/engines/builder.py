from dataclasses import dataclass

import numpy as np

from app.engines import risk
from app.engines.plans import min_es_weights, tidy_amounts

LEVEL = 0.99


@dataclass
class Point:
    amounts: np.ndarray
    var_99_usd: float
    es_99_usd: float
    past_return_usd: float
    past_return_pct: float


def measure(raw_pct: np.ndarray, mu_pct: np.ndarray, w: np.ndarray) -> Point:
    var, es = risk.var_es((w[:, None] * raw_pct / 100.0).sum(axis=0), LEVEL)
    ret = float(np.dot(w, mu_pct) / 100.0)
    budget = float(w.sum())
    return Point(w, round(var, 2), round(es, 2), round(ret, 2), round(100 * ret / budget, 3) if budget else 0.0)


def max_return_weights(raw_pct: np.ndarray, mu_pct: np.ndarray, budget: float, cap: float,
                       es_limit_usd: float | None = None) -> np.ndarray | None:
    from scipy.optimize import linprog
    from scipy.sparse import csr_matrix, hstack, identity, vstack

    s, n = raw_pct.shape
    if s == 0 or cap * s < budget - 1e-9:
        return None
    if es_limit_usd is None:
        w = np.zeros(s)
        left = budget
        for i in np.argsort(-mu_pct):
            w[i] = min(cap, left)
            left -= w[i]
            if left <= 1e-9:
                break
        return tidy_amounts(w, budget, cap)
    r = raw_pct / 100.0
    k = (1.0 - LEVEL) * n
    c = np.concatenate([-mu_pct / 100.0, [0.0], np.zeros(n)])
    tail = hstack([csr_matrix(-r.T), csr_matrix(-np.ones((n, 1))), -identity(n, format="csr")], format="csr")
    limit = csr_matrix(np.concatenate([np.zeros(s), [1.0], np.full(n, 1.0 / k)])[None, :])
    a_ub = vstack([tail, limit], format="csr")
    b_ub = np.concatenate([np.zeros(n), [es_limit_usd]])
    a_eq = csr_matrix(np.concatenate([np.ones(s), [0.0], np.zeros(n)])[None, :])
    bounds = [(0.0, cap)] * s + [(None, None)] + [(0.0, None)] * n
    result = linprog(c, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=[budget], bounds=bounds, method="highs")
    if not result.success:
        return None
    return tidy_amounts(result.x[:s], budget, cap)


def frontier(raw_pct: np.ndarray, mu_pct: np.ndarray, budget: float, cap: float, points: int = 8) -> list[Point]:
    raw_pct, mu_pct = np.asarray(raw_pct, float), np.asarray(mu_pct, float)
    w_low = min_es_weights(raw_pct, budget, cap, LEVEL)
    w_high = max_return_weights(raw_pct, mu_pct, budget, cap)
    if w_low is None or w_high is None:
        return []
    low, high = measure(raw_pct, mu_pct, w_low), measure(raw_pct, mu_pct, w_high)
    found = [low]
    loss_low, loss_high = -low.es_99_usd, -high.es_99_usd
    if loss_high > loss_low + 1e-6:
        for limit in np.linspace(loss_low, loss_high, points)[1:-1]:
            w = max_return_weights(raw_pct, mu_pct, budget, cap, float(limit))
            if w is not None:
                found.append(measure(raw_pct, mu_pct, w))
    found.append(high)
    found.sort(key=lambda p: -p.es_99_usd)
    unique: list[Point] = []
    for p in found:
        if not any(np.abs(p.amounts - q.amounts).sum() < budget * 0.01 for q in unique):
            unique.append(p)
    kept: list[Point] = []
    for p in unique:
        if not kept or p.past_return_usd > kept[-1].past_return_usd + 1e-9:
            kept.append(p)
    return kept
