from dataclasses import dataclass, field

import numpy as np

from app.engines import risk

STOP_LEVELS = (10.0, 20.0, 30.0, 50.0)


@dataclass
class Plan:
    kind: str
    title: str
    amounts: dict[int, float]
    stops: dict[int, float | None]
    var_99_usd: float
    es_99_usd: float
    es_99_change_usd: float
    past_trade_roi_pct: float | None
    notes: list[str] = field(default_factory=list)


def _measure(raw_pct: np.ndarray, amounts: np.ndarray, stops: list[float | None]) -> tuple[float, float]:
    floors = np.array([-(s if s else 100.0) for s in stops])[:, None]
    usd = np.maximum(raw_pct, floors) * amounts[:, None] / 100.0
    return risk.var_es(usd.sum(axis=0), 0.99)


def _roi(amounts: np.ndarray, roi: np.ndarray) -> float | None:
    ok = ~np.isnan(roi) & (amounts > 0)
    if not ok.any():
        return None
    return float(np.sum(amounts[ok] * roi[ok]) / np.sum(amounts[ok]))


def tidy_amounts(w: np.ndarray, budget: float, cap: float | None = None) -> np.ndarray:
    original = np.maximum(np.asarray(w, dtype=float), 0.0)
    w = original.copy()
    w[w < budget * 0.01] = 0.0
    if w.sum() <= 0:
        return w
    if cap is None:
        return w * budget / w.sum()
    w = np.minimum(w, cap)
    for _ in range(len(w)):
        short = budget - w.sum()
        if abs(short) <= 1e-9:
            return w
        room = (w > 0) & (w < cap - 1e-9)
        if not room.any():
            break
        w[room] = np.minimum(w[room] + short * w[room] / w[room].sum(), cap)
    return w if abs(budget - w.sum()) <= 1e-6 else original


def min_es_weights(raw_pct: np.ndarray, budget: float, cap: float, level: float = 0.99) -> np.ndarray | None:
    from scipy.optimize import linprog
    from scipy.sparse import csr_matrix, hstack, identity

    s, n = raw_pct.shape
    if s == 0 or cap * s < budget - 1e-9:
        return None
    r = raw_pct / 100.0
    k = (1.0 - level) * n
    c = np.concatenate([np.zeros(s), [1.0], np.full(n, 1.0 / k)])
    a_ub = hstack([csr_matrix(-r.T), csr_matrix(-np.ones((n, 1))), -identity(n, format="csr")], format="csr")
    b_ub = np.zeros(n)
    a_eq = csr_matrix(np.concatenate([np.ones(s), [0.0], np.zeros(n)])[None, :])
    bounds = [(0.0, cap)] * s + [(None, None)] + [(0.0, None)] * n
    result = linprog(c, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=[budget], bounds=bounds, method="highs")
    if not result.success:
        return None
    w = np.maximum(result.x[:s], 0.0)
    return tidy_amounts(w, budget, cap)


def make_plans(
    ids: list[int], raw_pct: np.ndarray, amounts: list[float], stops: list[float | None],
    roi: list[float | None], held: int, max_share_pct: float = 50.0, names: dict[int, str] | None = None,
) -> list[Plan]:
    raw_pct = np.asarray(raw_pct, dtype=float)
    roi_arr = np.array([np.nan if v is None else v for v in roi], dtype=float)
    held_ids = ids[:held]
    amt = np.array(amounts, dtype=float)
    budget = float(amt.sum())
    held_raw = raw_pct[:held]

    def plan(kind, title, a, st, sub_raw, sub_roi, sub_ids, notes=()):
        var, es = _measure(sub_raw, a, st)
        return Plan(kind, title, {i: round(float(x), 2) for i, x in zip(sub_ids, a) if x > 0},
                    dict(zip(sub_ids, st)), round(var, 2), round(es, 2), 0.0, _roi(a, sub_roi), list(notes))

    current = plan("current", "As you hold it now", amt, stops, held_raw, roi_arr[:held], held_ids)
    plans = [current]

    for level in STOP_LEVELS:
        new_stops = [min(level, s) if s else level for s in stops]
        if new_stops != stops:
            plans.append(plan("stop_loss", f"A {level:g}% stop-loss on every holding", amt, new_stops,
                              held_raw, roi_arr[:held], held_ids,
                              ["A very fast move can jump past a stop, so real losses can be a bit bigger."]))

    cap = budget * max_share_pct / 100.0
    floors = np.array([-(s if s else 100.0) for s in stops])[:, None]
    if held >= 2:
        w = min_es_weights(np.maximum(held_raw, floors), budget, cap)
        if w is not None:
            plans.append(plan("safer_mix", f"Same strategies, amounts with the smallest ES 99 "
                                           f"(at most {max_share_pct:g}% in one)",
                              w, stops, held_raw, roi_arr[:held], held_ids))

    if len(ids) > held:
        all_stops = list(stops) + [None] * (len(ids) - held)
        all_floors = np.array([-(s if s else 100.0) for s in all_stops])[:, None]
        w = min_es_weights(np.maximum(raw_pct, all_floors), budget, cap)
        if w is not None:
            added = [i for i, x in zip(ids[held:], w[held:]) if x > 0]
            plans.append(plan("wider_mix", f"Any of the {len(ids)} strategies, amounts with the smallest ES 99 "
                                           f"(at most {max_share_pct:g}% in one)",
                              w, all_stops, raw_pct, roi_arr, ids,
                              [f"Uses {len(added)} strateg{'y' if len(added) == 1 else 'ies'} you don't hold now."]
                              if added else []))

    if held >= 2:
        for k, sid in enumerate(held_ids):
            keep = [j for j in range(held) if j != k]
            plans.append(plan("leave_out", f"Without {(names or {}).get(sid, f'strategy {sid}')}", amt[keep], [stops[j] for j in keep],
                              held_raw[keep], roi_arr[:held][keep], [held_ids[j] for j in keep],
                              [f"${amt[k]:,.0f} less invested."]))

    for p in plans:
        p.es_99_change_usd = round(p.es_99_usd - current.es_99_usd, 2)
    return [current] + sorted(plans[1:], key=lambda p: p.es_99_usd, reverse=True)
