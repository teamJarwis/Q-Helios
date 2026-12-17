import math
from dataclasses import dataclass

import numpy as np

from app.engines import pricing

LEVELS = (0.95, 0.99)
MIN_DAYS = 100



def real_moves(series: dict[str, tuple[np.ndarray, np.ndarray]], hours: int = 24
               ) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    if not series:
        return np.array([], dtype=np.int64), {}
    lookup = {a: dict(zip(t.tolist(), c.tolist())) for a, (t, c) in series.items()}
    common = set.intersection(*(set(d) for d in lookup.values()))
    step = hours * 3600
    starts = sorted(t for t in common if t + step in common)
    ends = np.array([t + step for t in starts], dtype=np.int64)
    moves = {a: np.array([(d[t + step] / d[t] - 1.0) * 100.0 for t in starts]) for a, d in lookup.items()}
    return ends, moves



def pnl_paths(legs: pricing.Legs, ref_spot: dict[str, float], vol: dict[str, float],
              moves: dict[str, np.ndarray], horizon_hours: float, capital_usd: float) -> np.ndarray:
    n = len(next(iter(moves.values())))
    base = np.array([ref_spot[a] for a in legs.assets])
    shock = np.stack([moves[a] for a in legs.assets], axis=1) / 100.0
    spot = np.maximum(base * (1.0 + shock), 1e-9)[:, legs.asset_index]
    sigma = np.array([vol.get(a, 0.5) for a in legs.assets])[legs.asset_index]
    t = np.maximum(legs.expiry_years - horizon_hours / pricing.HOURS_PER_YEAR, 0.0)
    values = pricing.instrument_value(legs.kind, spot, legs.strike, t, sigma)
    pnl = pricing.profit_and_loss(legs, values)
    return pnl.reshape(n) / capital_usd * 100.0


def tail_size(n: int, level: float) -> int:
    return max(1, math.ceil(round((1.0 - level) * n, 9)))


def var_es(pnl: np.ndarray, level: float) -> tuple[float, float]:
    ordered = np.sort(np.asarray(pnl, dtype=float))
    var = float(np.quantile(ordered, 1.0 - level))
    es = float(ordered[:tail_size(len(ordered), level)].mean())
    return var, es


@dataclass
class Distribution:
    days: int
    var: dict[float, float]
    es: dict[float, float]
    worst: float
    worst_index: int
    best: float


def summarise(pnl: np.ndarray) -> Distribution:
    pairs = {level: var_es(pnl, level) for level in LEVELS}
    worst = int(np.argmin(pnl))
    return Distribution(len(pnl), {k: v[0] for k, v in pairs.items()}, {k: v[1] for k, v in pairs.items()},
                        float(pnl[worst]), worst, float(np.max(pnl)))



def _pdf(x):
    return np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


@dataclass
class Greeks:
    asset: str
    spot: float
    delta_usd_per_1pct: float
    gamma_usd_per_1pct: float
    vega_usd_per_vol_point: float
    theta_usd_per_day: float


def greeks(legs: pricing.Legs, ref_spot: dict[str, float], vol: dict[str, float]) -> list[Greeks]:
    s = np.array([ref_spot[a] for a in legs.assets])[legs.asset_index]
    sigma = np.array([vol.get(a, 0.5) for a in legs.assets])[legs.asset_index]
    t = np.maximum(legs.expiry_years, 0.0)
    is_option = legs.kind != pricing.FUTURE
    is_call = legs.kind == pricing.CALL
    live = is_option & (t > 0) & (sigma > 0) & (legs.strike > 0)

    sqrt_t = np.sqrt(np.where(live, t, 1.0))
    sig = np.where(live, sigma, 1.0)
    d1 = np.where(live, (np.log(s / np.where(legs.strike > 0, legs.strike, 1.0)) + 0.5 * sig * sig * t)
                  / (sig * sqrt_t), 0.0)
    n_d1, phi = pricing.norm_cdf(d1), _pdf(d1)

    expired_delta = np.where(is_call, (s > legs.strike).astype(float), -(s < legs.strike).astype(float))
    delta = np.where(~is_option, 1.0, np.where(live, np.where(is_call, n_d1, n_d1 - 1.0), expired_delta))
    gamma = np.where(live, phi / (s * sig * sqrt_t), 0.0)
    vega = np.where(live, s * phi * sqrt_t, 0.0)
    theta = np.where(live, -s * phi * sig / (2.0 * sqrt_t), 0.0)

    size = legs.sign * legs.units
    out = []
    for i, asset in enumerate(legs.assets):
        mine = legs.asset_index == i
        spot = float(ref_spot[asset])
        out.append(Greeks(
            asset=asset, spot=spot,
            delta_usd_per_1pct=float(np.sum(size[mine] * delta[mine]) * spot * 0.01),
            gamma_usd_per_1pct=float(np.sum(size[mine] * gamma[mine]) * (spot * 0.01) ** 2),
            vega_usd_per_vol_point=float(np.sum(size[mine] * vega[mine]) / 100.0),
            theta_usd_per_day=float(np.sum(size[mine] * theta[mine]) / 365.0),
        ))
    return out



@dataclass
class PortfolioRisk:
    days: int
    var: dict[float, float]
    es: dict[float, float]
    standalone_var_99_sum: float
    diversification_benefit_pct: float | None
    es_99_contribution: list[float]


def portfolio_risk(paths_usd: np.ndarray) -> PortfolioRisk:
    total = paths_usd.sum(axis=0)
    pairs = {level: var_es(total, level) for level in LEVELS}
    standalone = float(sum(var_es(row, 0.99)[0] for row in paths_usd))
    port_var = pairs[0.99][0]
    benefit = (1.0 - port_var / standalone) * 100.0 if standalone < 0 else None
    worst = np.argsort(total, kind="stable")[:tail_size(len(total), 0.99)]
    return PortfolioRisk(
        days=len(total), var={k: v[0] for k, v in pairs.items()}, es={k: v[1] for k, v in pairs.items()},
        standalone_var_99_sum=standalone, diversification_benefit_pct=benefit,
        es_99_contribution=[float(row[worst].mean()) for row in paths_usd],
    )
