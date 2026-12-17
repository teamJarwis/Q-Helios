from dataclasses import dataclass

import numpy as np
from scipy.special import ndtr

HOURS_PER_YEAR = 365.0 * 24.0
SECONDS_PER_YEAR = HOURS_PER_YEAR * 3600.0

FUTURE, CALL, PUT = 0, 1, 2
KIND_CODES = {"future": FUTURE, "call": CALL, "put": PUT}

def norm_cdf(x) -> np.ndarray:
    return ndtr(np.asarray(x, dtype=float))


def intrinsic_value(spot, strike, is_call) -> np.ndarray:
    spot = np.asarray(spot, dtype=float)
    strike = np.asarray(strike, dtype=float)
    return np.where(is_call, np.maximum(spot - strike, 0.0), np.maximum(strike - spot, 0.0))


def option_price(spot, strike, t_years, vol, is_call, rate: float = 0.0) -> np.ndarray:
    spot, strike, t, vol, is_call = np.broadcast_arrays(
        np.asarray(spot, dtype=float),
        np.asarray(strike, dtype=float),
        np.asarray(t_years, dtype=float),
        np.asarray(vol, dtype=float),
        np.asarray(is_call, dtype=bool),
    )
    t = np.maximum(t, 0.0)
    sig_sqrt_t = vol * np.sqrt(t)
    live = (sig_sqrt_t > 0) & (strike > 0) & (spot > 0)

    safe_s = np.where(live, sig_sqrt_t, 1.0)
    ratio = np.where(live, spot / np.where(strike > 0, strike, 1.0), 1.0)
    d1 = (np.log(ratio) + (rate + 0.5 * vol * vol) * t) / safe_s
    d2 = d1 - safe_s
    discount = np.exp(-rate * t)

    call = spot * norm_cdf(d1) - strike * discount * norm_cdf(d2)
    put = strike * discount * norm_cdf(-d2) - spot * norm_cdf(-d1)
    price = np.maximum(np.where(is_call, call, put), 0.0)
    return np.where(live, price, intrinsic_value(spot, strike, is_call))


def instrument_value(kind, spot, strike, t_years, vol) -> np.ndarray:
    kind = np.asarray(kind)
    option = option_price(spot, np.where(kind == FUTURE, 1.0, strike), t_years, vol, kind == CALL)
    return np.where(kind == FUTURE, np.asarray(spot, dtype=float), option)


@dataclass(frozen=True)
class Legs:

    kind: np.ndarray
    sign: np.ndarray
    strike: np.ndarray
    units: np.ndarray
    expiry_years: np.ndarray
    basis: np.ndarray
    asset_index: np.ndarray
    assets: tuple[str, ...]


def profit_and_loss(legs: Legs, values: np.ndarray) -> np.ndarray:
    per_leg = legs.sign * legs.units * (values - legs.basis)
    return per_leg.sum(axis=-1)
