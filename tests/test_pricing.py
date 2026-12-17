import math

import numpy as np
import pytest

from app.engines.pricing import (
    CALL,
    FUTURE,
    PUT,
    instrument_value,
    norm_cdf,
    option_price,
)


def test_norm_cdf_matches_python_math():
    xs = np.linspace(-6, 6, 241)
    exact = np.array([0.5 * (1 + math.erf(x / math.sqrt(2))) for x in xs])
    assert np.max(np.abs(norm_cdf(xs) - exact)) < 2e-7


def test_known_black_scholes_price():
    assert option_price(100, 100, 1.0, 0.2, True) == pytest.approx(7.9656, abs=1e-3)


def test_put_call_parity():
    spot, strike = np.array([50.0, 59500.0, 3000.0]), np.array([60.0, 60400.0, 2800.0])
    t, vol = np.array([0.1, 1 / 365, 2.0]), np.array([0.3, 0.5, 0.9])
    call = option_price(spot, strike, t, vol, True)
    put = option_price(spot, strike, t, vol, False)
    np.testing.assert_allclose(call - put, spot - strike, atol=1e-3)


def test_expiry_is_intrinsic_value():
    assert option_price(65450, 60400, 0.0, 0.5, True) == pytest.approx(5050)
    assert option_price(65450, 60400, 0.0, 0.5, False) == 0
    assert option_price(50000, 58600, 0.0, 0.5, False) == pytest.approx(8600)


def test_instrument_value_handles_all_kinds_at_once():
    kind = np.array([FUTURE, CALL, PUT])
    values = instrument_value(kind, 60000.0, np.array([0.0, 59000.0, 61000.0]), 0.0, 0.5)
    np.testing.assert_allclose(values, [60000.0, 1000.0, 1000.0])


def test_prices_a_big_grid_quickly():
    import time
    spot = np.linspace(40000, 80000, 1000)[:, None]
    strike = np.linspace(50000, 70000, 50)[None, :]
    start = time.perf_counter()
    prices = option_price(spot, strike, 7 / 365, 0.5, True)
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert prices.shape == (1000, 50)
    assert elapsed_ms < 100
