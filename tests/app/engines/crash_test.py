from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

from app.engines import pricing

ENGINE_VERSION = "crash-v1"

CONTRACT_SIZES: dict[str, float] = {"BTC": 0.001, "ETH": 0.01, "XRP": 1.0, "SOL": 1.0, "XAUT": 0.001}

SHOCK_SCALES = np.array([0.8, 1.0, 1.2])
VOL_SCALES = np.array([0.75, 1.0, 1.25])

Method = str


@dataclass(frozen=True)
class LegInput:
    asset: str
    contract_type: str
    side: str
    lots: float
    strike: float | None = None
    expiry: datetime | None = None
    entry_price: float | None = None


@dataclass(frozen=True)
class ScenarioInput:
    id: int
    name: str
    shocks: dict[str, float]
    horizon_hours: int = 24


@dataclass
class ScenarioLoss:
    scenario_id: int
    scenario_name: str
    pnl_usd: float
    loss_pct: float
    loss_low_pct: float
    loss_high_pct: float


class MissingDataError(ValueError):
    pass


def build_legs(
    legs: list[LegInput],
    ref_time: datetime,
    ref_spot: dict[str, float],
    vol: dict[str, float],
    contract_sizes: dict[str, float] = CONTRACT_SIZES,
) -> pricing.Legs:
    if not legs:
        raise MissingDataError("no positions to test")
    assets = tuple(sorted({leg.asset for leg in legs}))
    for asset in assets:
        if asset not in ref_spot:
            raise MissingDataError(f"no {asset} price")
        if asset not in contract_sizes:
            raise MissingDataError(f"unknown lot size for {asset}")

    kind = np.array([pricing.KIND_CODES[leg.contract_type] for leg in legs])
    sign = np.array([1.0 if leg.side == "long" else -1.0 for leg in legs])
    strike = np.array([leg.strike or 0.0 for leg in legs])
    units = np.array([leg.lots * contract_sizes[leg.asset] for leg in legs])
    expiry_years = np.array([
        max((leg.expiry - ref_time).total_seconds(), 0.0) / pricing.SECONDS_PER_YEAR
        if leg.expiry else 0.0
        for leg in legs
    ])
    asset_index = np.array([assets.index(leg.asset) for leg in legs])
    spot = np.array([ref_spot[a] for a in assets])[asset_index]
    sigma = np.array([vol.get(a, 0.5) for a in assets])[asset_index]

    model_price = pricing.instrument_value(kind, spot, strike, expiry_years, sigma)
    entry = np.array([np.nan if leg.entry_price is None else leg.entry_price for leg in legs])
    basis = np.where(np.isnan(entry), model_price, entry)

    return pricing.Legs(kind, sign, strike, units, expiry_years, basis, asset_index, assets)


def run_scenarios(
    legs: pricing.Legs,
    scenarios: list[ScenarioInput],
    ref_spot: dict[str, float],
    vol: dict[str, float],
    capital_usd: float,
    method: Method = "expiry",
) -> list[ScenarioLoss]:
    if not scenarios:
        return []

    shock = np.array([[sc.shocks.get(a, 0.0) / 100.0 for a in legs.assets] for sc in scenarios])
    iv = np.array([sc.shocks.get("IV", 0.0) / 100.0 for sc in scenarios])
    horizon_years = np.array([sc.horizon_hours / pricing.HOURS_PER_YEAR for sc in scenarios])

    base_spot = np.array([ref_spot[a] for a in legs.assets])
    base_vol = np.array([vol.get(a, 0.5) for a in legs.assets])

    spot = base_spot * (1.0 + shock[:, None, None, :] * SHOCK_SCALES[None, :, None, None])
    sigma = base_vol * (1.0 + iv[:, None, None, None]) * VOL_SCALES[None, None, :, None]
    spot, sigma = np.broadcast_arrays(np.maximum(spot, 1e-9), np.maximum(sigma, 0.0))

    spot_l = spot[..., legs.asset_index]
    sigma_l = sigma[..., legs.asset_index]
    if method == "horizon":
        t = np.maximum(legs.expiry_years - horizon_years[:, None, None, None], 0.0)
    else:
        t = np.zeros(1)
    values = pricing.instrument_value(legs.kind, spot_l, legs.strike, t, sigma_l)
    pnl = pricing.profit_and_loss(legs, values)
    pct = pnl / capital_usd * 100.0

    flat = pct.reshape(len(scenarios), -1)
    centre = pct[:, 1, 1]
    return [
        ScenarioLoss(
            scenario_id=sc.id,
            scenario_name=sc.name,
            pnl_usd=float(pnl[i, 1, 1]),
            loss_pct=float(centre[i]),
            loss_low_pct=float(flat[i].min()),
            loss_high_pct=float(flat[i].max()),
        )
        for i, sc in enumerate(scenarios)
    ]


def cap_losses(losses: list[ScenarioLoss], floor_pct: float, capital_usd: float) -> list[ScenarioLoss]:
    capped = []
    for loss in losses:
        pct = max(loss.loss_pct, floor_pct)
        capped.append(ScenarioLoss(
            scenario_id=loss.scenario_id,
            scenario_name=loss.scenario_name,
            pnl_usd=pct * capital_usd / 100.0,
            loss_pct=pct,
            loss_low_pct=max(loss.loss_low_pct, floor_pct),
            loss_high_pct=max(loss.loss_high_pct, floor_pct),
        ))
    return capped


def to_epoch_seconds(moment: datetime) -> int:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def interval_arrays(in_market: list[tuple[datetime, datetime | None]]) -> tuple[np.ndarray, np.ndarray]:
    never = np.iinfo(np.int64).max
    opens = np.array([to_epoch_seconds(o) for o, _ in in_market], dtype=np.int64)
    closes = np.array([to_epoch_seconds(c) if c else never for _, c in in_market], dtype=np.int64)
    return opens, closes


@dataclass
class NearMiss:
    at: datetime
    move_pct: float


@dataclass
class NearMissResult:
    events: list[NearMiss] = field(default_factory=list)
    total_moves: int = 0


def find_near_misses(
    times: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    shock_pct: float,
    horizon_hours: float,
    in_market,
) -> NearMissResult:
    result = NearMissResult()
    n = len(close)
    if n < 2 or shock_pct == 0:
        return result

    seconds = np.asarray(times, dtype=np.int64)
    step = float(np.median(np.diff(seconds)))
    k = max(1, int(round(horizon_hours * 3600.0 / step)))
    if n <= k:
        return result

    windows_high = np.lib.stride_tricks.sliding_window_view(high[1:], k)[: n - k]
    windows_low = np.lib.stride_tricks.sliding_window_view(low[1:], k)[: n - k]
    base = close[: n - k]
    if shock_pct > 0:
        move = windows_high.max(axis=1) / base - 1.0
        hit = move >= shock_pct / 100.0
    else:
        move = windows_low.min(axis=1) / base - 1.0
        hit = move <= shock_pct / 100.0

    hit_idx = np.flatnonzero(hit)
    if hit_idx.size == 0:
        return result

    breaks = np.flatnonzero(np.diff(hit_idx) > k) + 1
    groups = np.split(hit_idx, breaks)
    result.total_moves = len(groups)

    opens, closes = in_market if isinstance(in_market, tuple) else interval_arrays(in_market)
    for group in groups:
        span_start = seconds[int(group[0])]
        span_end = seconds[min(int(group[-1]) + k, n - 1)]
        covered = bool(np.any((opens <= span_end) & (closes >= span_start)))
        if not covered:
            best = int(group[np.argmax(move[group])] if shock_pct > 0 else group[np.argmin(move[group])])
            result.events.append(NearMiss(
                at=datetime.fromtimestamp(int(seconds[best]), tz=timezone.utc),
                move_pct=round(float(move[best]) * 100.0, 2),
            ))
    return result
