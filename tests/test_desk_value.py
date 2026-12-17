import pytest

from app.engines import desk


def _day():
    rows = [(1, "A", -100.0, 10, 1000.0),
            (2, "B", -60.0, 5, 500.0),
            (3, "C", -8.0, 20, 2000.0),
            (4, "D", 4.0, 7, 700.0),
            (5, "E", None, 3, 300.0)]
    return desk.desk_day(9, "TEST day", rows)


def test_a_stop_caps_every_loss_and_counts_the_orders():
    v = desk.with_stops(_day(), 20)
    assert (v.subscriptions_wiped_before, v.subscriptions_wiped_after, v.subscriptions_kept_from_wipeout) == (10, 0, 10)
    assert (v.subscriptions_half_before, v.subscriptions_half_after) == (15, 0)
    assert v.stop_orders_fired == 15
    assert v.pnl_before_usd == pytest.approx(-1000 - 300 - 160 + 28)
    assert v.pnl_after_usd == pytest.approx(-200 - 100 - 160 + 28)
    assert v.money_kept_usd == pytest.approx(1000)


def test_a_wide_stop_changes_less():
    v = desk.with_stops(_day(), 95)
    assert v.subscriptions_wiped_after == 0 and v.subscriptions_half_after == 15 and v.stop_orders_fired == 10


def test_api_only_shows_assumptions_the_trader_typed(client):
    days = client.get("/risk-desk").json()["days"]
    if not days:
        pytest.skip("no risk cards yet")
    sid = days[0]["scenario_id"]
    plain = client.get(f"/risk-desk/{sid}/value", params={"stop_pct": 20}).json()
    assert plain["subscriptions_kept_on_marketplace"] is None and plain["fees_usd"] is None
    assert "assumption" not in plain["explanation"] and plain["money_kept_usd"] >= 0
    typed = client.get(f"/risk-desk/{sid}/value", params={"stop_pct": 20, "leave_pct": 50, "order_fee_usd": 0.5}).json()
    assert typed["subscriptions_kept_on_marketplace"] == pytest.approx(typed["subscriptions_kept_from_wipeout"] * 0.5, abs=0.1)
    assert typed["fees_usd"] == pytest.approx(typed["stop_orders_fired"] * 0.5)
    assert "your assumption" in typed["explanation"]
    assert client.get(f"/risk-desk/{sid}/value", params={"stop_pct": 2}).status_code == 422
    assert client.get("/risk-desk/987654321/value").status_code == 404
