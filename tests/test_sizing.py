import pytest

from app.engines import sizing


def test_amount_is_limit_divided_by_the_loss():
    line = sizing.size_line("worst_tested_day", -12.5, 50, None, None)
    assert line.max_amount_usd == 400 and line.fits is None


def test_fits_and_too_big():
    assert sizing.size_line("w", -10, 50, 500, None).fits is True
    assert sizing.size_line("w", -10, 50, 501, None).fits is False


def test_stop_loss_caps_the_loss_and_100_is_the_floor():
    assert sizing.capped(-60, 20) == -20
    assert sizing.capped(-5, 20) == -5
    assert sizing.capped(-250, None) == -100
    assert sizing.size_line("w", -60, 50, None, 20).max_amount_usd == 250


def test_no_loss_sets_no_ceiling_and_no_number_stays_no_number():
    gain = sizing.size_line("w", 3, 50, 1000, None)
    assert gain.max_amount_usd is None and gain.fits is True
    none = sizing.size_line("w", None, 50, 1000, None)
    assert none.loss_pct is None and none.max_amount_usd is None and none.fits is None


def test_tightest_is_the_smallest_ceiling():
    lines = [sizing.size_line("a", -10, 50, None, None), sizing.size_line("b", -25, 50, None, None),
             sizing.size_line("c", 2, 50, None, None)]
    assert sizing.tightest(lines) == 200
    assert sizing.tightest([sizing.size_line("c", 2, 50, None, None)]) is None


def _card_strategy(client):
    cards = [c for c in client.get("/risk-cards").json() if c["worst_scenario_loss_pct"] is not None
             and c["worst_scenario_loss_pct"] < 0]
    if not cards:
        pytest.skip("no risk card with a loss yet")
    return cards[0]


def test_api_resize_and_fit_on_a_real_card(client):
    c = _card_strategy(client)
    sid = c["strategy_id"]
    d = client.get(f"/strategies/{sid}/size", params={"max_loss_usd": 50}).json()
    assert d["max_amount_usd"] is not None and d["max_amount_usd"] > 0
    assert d["max_amount_usd"] == pytest.approx(min(l["max_amount_usd"] for l in d["lines"] if l["max_amount_usd"]))
    too_big = client.get(f"/strategies/{sid}/size", params={"max_loss_usd": 50, "amount_usd": d["max_amount_usd"] * 2}).json()
    assert too_big["decision"] == "resize" and "not advice" in too_big["explanation"]
    small = client.get(f"/strategies/{sid}/size", params={"max_loss_usd": 50, "amount_usd": d["max_amount_usd"] / 2}).json()
    assert small["decision"] == "fits"
    stopped = client.get(f"/strategies/{sid}/size", params={"max_loss_usd": 50, "stop_loss_pct": 5}).json()
    assert all(l["loss_pct"] is None or l["loss_pct"] >= -5 for l in stopped["lines"])
    assert "jump past a stop" in stopped["explanation"]


def test_api_bad_input(client):
    assert client.get("/strategies/987654321/size", params={"max_loss_usd": 50}).status_code == 404
    c = _card_strategy(client)
    assert client.get(f"/strategies/{c['strategy_id']}/size", params={"max_loss_usd": 0}).status_code == 422
    assert client.get(f"/strategies/{c['strategy_id']}/size", params={"max_loss_usd": 50, "stop_loss_pct": 99}).status_code == 422
