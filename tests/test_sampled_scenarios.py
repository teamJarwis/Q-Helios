import numpy as np
import pytest

from app.data_sources.sampled_scenarios import tail_scenarios, to_scenario


def prices(n=2000, seed=1):
    rng = np.random.default_rng(seed)
    btc = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    return {"BTC": btc, "ETH": btc * 0.5, "XAUT": np.full(n, 50.0)}


def test_tails_are_ordered_and_every_coin_moves_with_btc():
    samples = tail_scenarios(prices())
    fall5, fall1, rise5, rise1 = samples
    assert fall1["shocks"]["BTC"] < fall5["shocks"]["BTC"] < 0 < rise5["shocks"]["BTC"] < rise1["shocks"]["BTC"]
    assert fall1["shocks"]["ETH"] == fall1["shocks"]["BTC"]
    assert fall1["shocks"]["XAUT"] == 0.0
    assert fall1["stretches"] < fall5["stretches"]


def test_too_little_data_gives_nothing():
    assert tail_scenarios(prices(n=20)) == []
    assert tail_scenarios(prices(n=200)) == []
    assert [s["tail"] for s in tail_scenarios(prices(n=600))] == [0.05, 0.05]


def test_to_scenario():
    fall1 = tail_scenarios(prices())[1]
    data = to_scenario(fall1, days=365)
    assert data["kind"] == "sampled" and data["horizon_hours"] == 24
    assert data["name"].startswith("Sampled: 1-in-100 day fall (BTC −")
    assert "median move" in data["description"]


def test_volatility_is_the_median_change_over_the_same_stretches():
    closes = prices()
    n = len(closes["BTC"])
    iv = 50 * closes["BTC"][0] / closes["BTC"]
    fall1 = tail_scenarios(closes, iv=iv)[1]
    btc = fall1["shocks"]["BTC"] / 100
    assert fall1["shocks"]["IV"] == pytest.approx((1 / (1 + btc) - 1) * 100, abs=0.5)
    assert fall1["iv_stretches"] == fall1["stretches"]
    data = to_scenario(fall1, days=365)
    assert data["shocks"]["IV"] == fall1["shocks"]["IV"]
    assert "implied volatility (from Delta's option prices)" in data["description"]
    assert "IV" not in data["description"].split("median move in those stretches:")[1].split(".")[0]


def test_too_few_known_volatilities_leave_it_out_and_say_so():
    closes = prices()
    iv = np.full(len(closes["BTC"]), np.nan)
    iv[-30:] = 60.0
    fall1 = tail_scenarios(closes, iv=iv)[1]
    assert "IV" not in fall1["shocks"]
    assert "Volatility isn't included" in to_scenario(fall1, days=365)["description"]
