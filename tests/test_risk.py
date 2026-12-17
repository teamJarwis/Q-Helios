from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.engines import crash_test as ct
from app.engines import pricing, risk
from tests.test_crash_test_api import ASSET, START, add_long_future, iso, market


@pytest.fixture(autouse=True)
def lot_size_for_test_asset(monkeypatch):
    monkeypatch.setitem(ct.CONTRACT_SIZES, ASSET, 0.001)



def test_real_moves_only_use_hours_every_coin_has():
    t = np.arange(0, 30) * 3600
    a = np.linspace(100, 129, 30)
    b_times = np.delete(t, 5)
    ends, moves = risk.real_moves({"A": (t, a), "B": (b_times, np.delete(a, 5))}, hours=24)
    starts = ends - 24 * 3600
    assert 5 * 3600 not in starts and len(starts) == 5
    assert moves["A"][0] == pytest.approx((a[24] / a[0] - 1) * 100)
    np.testing.assert_allclose(moves["A"], moves["B"])


def test_var_and_es():
    pnl = np.arange(-50.0, 50.0)
    var99, es99 = risk.var_es(pnl, 0.99)
    assert var99 == pytest.approx(-49.01) and es99 == -50.0
    var95, es95 = risk.var_es(pnl, 0.95)
    assert var95 == pytest.approx(-45.05) and es95 == -48.0
    assert es95 <= var95 and es99 <= var99


def legs_for(inputs, spot=100.0, vol=0.5, when=START):
    return ct.build_legs(inputs, when, {"BTC": spot}, {"BTC": vol}, {"BTC": 1.0})


def test_pnl_paths_for_a_long_future():
    legs = legs_for([ct.LegInput("BTC", "future", "long", 1, entry_price=100)])
    pnl = risk.pnl_paths(legs, {"BTC": 100.0}, {"BTC": 0.5}, {"BTC": np.array([10.0, -5.0, 0.0])}, 24, 100)
    np.testing.assert_allclose(pnl, [10.0, -5.0, 0.0])


def test_greeks_match_repricing():
    expiry = START + timedelta(days=7)
    inputs = [ct.LegInput("BTC", "call", "short", 1, strike=105, expiry=expiry),
              ct.LegInput("BTC", "put", "short", 1, strike=95, expiry=expiry)]
    g = risk.greeks(legs_for(inputs), {"BTC": 100.0}, {"BTC": 0.5})[0]

    def value(spot=100.0, vol=0.5, days=7.0):
        legs = legs_for(inputs)
        vals = pricing.instrument_value(legs.kind, spot, legs.strike, days / 365.0, vol)
        return float(np.sum(legs.sign * legs.units * vals))

    h = 0.01
    delta = (value(100 * (1 + h / 100)) - value(100 * (1 - h / 100))) / (2 * h / 100) * 0.01
    assert g.delta_usd_per_1pct == pytest.approx(delta, rel=1e-3)
    gamma = (value(101) - 2 * value(100) + value(99))
    assert g.gamma_usd_per_1pct == pytest.approx(gamma, rel=1e-2)
    assert g.vega_usd_per_vol_point == pytest.approx((value(vol=0.505) - value(vol=0.495)) / 1.0, rel=1e-3)
    step = 0.001
    assert g.theta_usd_per_day == pytest.approx((value(days=7 - step) - value(days=7.0)) / step, rel=1e-2)
    assert g.delta_usd_per_1pct < 0.05 and g.gamma_usd_per_1pct < 0 < g.theta_usd_per_day


def test_future_greeks():
    g = risk.greeks(legs_for([ct.LegInput("BTC", "future", "short", 2)]), {"BTC": 100.0}, {"BTC": 0.5})[0]
    assert g.delta_usd_per_1pct == -2.0 and g.gamma_usd_per_1pct == 0 and g.theta_usd_per_day == 0


def test_portfolio_risk_and_contributions():
    a = np.array([-10.0, 5.0, 0.0, 3.0] * 50)
    hedged = risk.portfolio_risk(np.vstack([a, -a]))
    assert hedged.var[0.99] == 0 and hedged.diversification_benefit_pct == 100
    same = risk.portfolio_risk(np.vstack([a, a]))
    assert same.diversification_benefit_pct == pytest.approx(0)
    assert sum(same.es_99_contribution) == pytest.approx(same.es[0.99])



def test_strategy_risk_on_known_moves(client, market):
    sid = add_long_future(client)
    body = client.post(f"/strategies/{sid}/risk", json={"days": 60}).json()
    assert body["has_enough_data"] and body["days_used"] == 696
    fall = (59500 / 66045 - 1) * 100 * 5.95
    assert body["var_99_pct"] == pytest.approx(fall, abs=0.01)
    assert body["es_99_pct"] == pytest.approx(fall, abs=0.01)
    assert body["var_95_pct"] == 0
    assert body["es_95_pct"] == pytest.approx(fall * 24 / 35, abs=0.01)
    assert body["worst_pct"] == pytest.approx(fall, abs=0.01) and body["best_pct"] == pytest.approx(65.45, abs=0.01)
    assert body["greeks"][0]["delta_usd_per_1pct"] == pytest.approx(59.5)
    assert "VaR 99%" in body["explanation"] and "its open positions" in body["explanation"]


def test_stop_loss_caps_the_tail(client, market):
    sid = add_long_future(client)
    capped = client.post(f"/strategies/{sid}/risk", json={"days": 60, "stop_loss_pct": 30}).json()
    assert capped["var_99_pct"] == -30 and capped["worst_pct"] == -30


def test_portfolio_risk_api(client, market):
    long_id = add_long_future(client)
    short_id = client.post("/strategies", json={"name": "TEST QH Short", "provider": "Test", "underlying": ASSET,
                                                "instrument_type": "futures"}).json()["id"]
    client.post(f"/strategies/{short_id}/positions", json={
        "symbol": f"{ASSET}USD", "underlying": ASSET, "contract_type": "future", "side": "short",
        "quantity_lots": 100, "entry_price": 59500, "opened_at": iso(START + timedelta(days=29))})
    body = client.post("/portfolio/risk", json={"days": 60, "holdings": [
        {"strategy_id": long_id, "amount_usd": 300}, {"strategy_id": short_id, "amount_usd": 300}]}).json()
    assert body["var_99_usd"] == 0 and body["diversification_benefit_pct"] == 100
    alone = client.post("/portfolio/risk", json={"days": 60, "holdings": [
        {"strategy_id": long_id, "amount_usd": 300}]}).json()
    assert alone["var_99_usd"] == pytest.approx(-58.97 * 3, abs=0.1)
    assert alone["contributions"][0]["share_of_es_pct"] == 100


def test_no_data_and_errors(client):
    empty = client.post("/strategies", json={"name": "TEST empty risk", "provider": "Test", "underlying": ASSET,
                                             "instrument_type": "futures"}).json()["id"]
    body = client.post(f"/strategies/{empty}/risk", json={}).json()
    assert body["has_enough_data"] is False and body["var_99_pct"] is None
    assert body["explanation"].startswith("No number")
    assert client.post("/strategies/999999999/risk", json={}).status_code == 404
    assert client.post(f"/strategies/{empty}/risk", json={"horizon_hours": 0}).status_code == 422
    assert client.post("/portfolio/risk", json={"holdings": [{"strategy_id": empty, "amount_usd": 1}] * 2}
                       ).status_code == 422
