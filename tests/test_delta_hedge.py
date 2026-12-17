from datetime import datetime, timedelta, timezone

import pytest

from app.api.delta import get_delta_client
from app.integrations import delta_hedge
from app.integrations.delta_orders import OpenPosition
from app.main import app

NOW = datetime.now(timezone.utc)


def opt(kind, coin, strike, days, ask=300.0, pid=None):
    expiry = (NOW + timedelta(days=days)).strftime("%d%m%y")
    return {"symbol": f"{'P' if kind == 'put' else 'C'}-{coin}-{strike}-{expiry}", "product_id": pid or strike + days,
            "strike_price": str(strike), "contract_type": f"{kind}_options",
            "quotes": {"best_ask": None if ask is None else str(ask)}}


TICKERS = [opt("put", "BTC", s, 3) for s in (45_000, 47_000, 47_500, 48_000)] + \
          [opt("put", "BTC", 47_500, 10, pid=9)] + [opt("call", "BTC", s, 3) for s in (52_000, 52_500, 55_000)] + \
          [opt("put", "BTC", 47_500, 0.2, pid=8)]


def test_net_lots_leave_options_out():
    held = [OpenPosition(1, "BTCUSD", 3, 1), OpenPosition(2, "BTCUSD", -1, 1), OpenPosition(3, "ETHUSD", -4, 1),
            OpenPosition(4, "C-BTC-50000-311226", 5, 1)]
    assert delta_hedge.net_futures_lots(held) == {"BTC": 2, "ETH": -4}


def test_long_gets_the_nearest_put_at_or_below_the_line():
    t, why = delta_hedge.pick_option(TICKERS, "BTC", "put", 50_000, 5, NOW)
    assert t["strike_price"] == "47500" and t["product_id"] != 9 and t["product_id"] != 8
    assert "5.0%" in why


def test_short_gets_the_nearest_call_at_or_above_the_line():
    t, _ = delta_hedge.pick_option(TICKERS, "BTC", "call", 50_000, 5, NOW)
    assert t["strike_price"] == "52500"


def test_no_option_is_said_never_guessed():
    t, why = delta_hedge.pick_option(TICKERS, "BTC", "put", 50_000, 20, NOW)
    assert t is None and "40,000" in why
    t, why = delta_hedge.pick_option([opt("put", "BTC", 47_000, 3, ask=None)], "BTC", "put", 50_000, 5, NOW)
    assert t is None and "price to buy" in why
    [sol] = delta_hedge.choose([OpenPosition(1, "SOLUSD", 5, 1)], {}, {}, 5, NOW)
    assert sol.ticker is None and "no SOL options" in sol.reason


def test_order_buys_only_and_never_rests_in_the_book():
    [c] = delta_hedge.choose([OpenPosition(1, "BTCUSD", 10, 50_000)], {"BTC": TICKERS}, {"BTC": 50_000}, 5, NOW)
    o = delta_hedge.order_for(c)
    assert o["side"] == "buy" and o["time_in_force"] == "ioc" and o["size"] == 10 and o["limit_price"] == "300.0"
    assert delta_hedge.cost_usd(c) == pytest.approx(300 * 10 * 0.001)


class FakeHedgeDelta:
    def __init__(self):
        self.positions = [OpenPosition(84, "BTCUSD", 10, 50_000.0, 40_000.0)]
        self.placed, self.orders = [], []

    def open_orders(self):
        return self.orders

    def open_positions(self):
        return self.positions

    def mark_price(self, symbol):
        return 50_000.0

    def option_tickers(self, coin):
        return TICKERS if coin == "BTC" else []

    def place(self, order):
        self.placed.append(order)
        return {"result": {"id": 555, "size": order["size"], "unfilled_size": 0, "average_fill_price": order["limit_price"]}}


@pytest.fixture
def fake(client):
    f = FakeHedgeDelta()
    app.dependency_overrides[get_delta_client] = lambda: f
    yield client, f
    app.dependency_overrides.pop(get_delta_client, None)


def test_inside_the_limit_means_no_hedge(fake):
    client, f = fake
    plan = client.post("/delta/hedge/preview", json={"max_loss_usd": 1_000_000}).json()
    assert plan["decision"] == "inside_limit" and not plan["can_send"] and plan["orders"] == []
    sent = client.post("/delta/hedge/send", json={"max_loss_usd": 1_000_000, "confirm_token": "whatever-code"}).json()
    assert f.placed == [] and sent["done"][0].startswith("Nothing sent")


def test_beyond_the_limit_previews_then_buys_after_confirm(fake):
    client, f = fake
    plan = client.post("/delta/hedge/preview", json={"max_loss_usd": 1}).json()
    assert plan["decision"] == "hedge" and plan["can_send"] and plan["worst_before_usd"] < -1
    [row] = plan["orders"]
    assert row["symbol"].startswith("P-BTC-47500-") and row["lots"] == 10 and row["cost_usd"] == 3.0
    assert plan["worst_after_usd"] is not None and plan["worst_after_usd"] > plan["worst_before_usd"]
    assert f.placed == []

    assert client.post("/delta/hedge/send", json={"max_loss_usd": 1, "confirm_token": "not-the-code"}).status_code == 409
    assert f.placed == []
    sent = client.post("/delta/hedge/send", json={"max_loss_usd": 1, "confirm_token": plan["confirm_token"]})
    assert sent.status_code == 200, sent.text
    sent = sent.json()
    assert f.placed, sent
    [o] = f.placed
    assert o["side"] == "buy" and o["product_symbol"] == row["symbol"]
    assert "Bought 10 of 10" in sent["done"][0]


def test_positions_changed_since_preview_sends_nothing(fake):
    client, f = fake
    plan = client.post("/delta/hedge/preview", json={"max_loss_usd": 1}).json()
    f.positions = [OpenPosition(84, "BTCUSD", 20, 50_000.0, 40_000.0)]
    r = client.post("/delta/hedge/send", json={"max_loss_usd": 1, "confirm_token": plan["confirm_token"]})
    assert r.status_code == 409 and f.placed == []


def test_no_positions(fake):
    client, f = fake
    f.positions = []
    assert client.post("/delta/hedge/preview", json={"max_loss_usd": 10}).json()["decision"] == "no_positions"


def test_a_later_expiry_is_used_when_the_nearest_lists_no_strike_that_far():
    near_only = [opt("put", "BTC", s, 2) for s in (49_000, 49_500)] + [opt("put", "BTC", 47_000, 9, pid=7)]
    t, why = delta_hedge.pick_option(near_only, "BTC", "put", 50_000, 5, NOW)
    assert t["product_id"] == 7 and "47,000" in why


def test_stop_orders_are_counted():
    from app.integrations.delta_orders import futures_pnl, stops_by_symbol

    held = [OpenPosition(84, "BTCUSD", 2, 50_000), OpenPosition(85, "ETHUSD", -3, 2_000)]
    orders = [{"product_symbol": "BTCUSD", "side": "sell", "reduce_only": True, "stop_order_type": "stop_loss_order",
               "state": "pending", "stop_price": "48000"},
              {"product_symbol": "BTCUSD", "side": "sell", "reduce_only": True, "stop_order_type": "stop_loss_order",
               "state": "pending", "stop_price": "47000"},
              {"product_symbol": "ETHUSD", "side": "sell", "reduce_only": True, "stop_order_type": "stop_loss_order",
               "state": "pending", "stop_price": "2100"},
              {"product_symbol": "BTCUSD", "side": "sell", "reduce_only": False, "stop_order_type": "stop_loss_order",
               "state": "pending", "stop_price": "49000"}]
    assert stops_by_symbol(orders, held) == {"BTCUSD": 48_000}
    assert futures_pnl(2, "BTC", 50_000, -10) == pytest.approx(-10.0)
    assert futures_pnl(2, "BTC", 50_000, -10, 48_000) == pytest.approx(-4.0)
    assert futures_pnl(2, "BTC", 50_000, -2, 48_000) == pytest.approx(-2.0)
    assert futures_pnl(-3, "ETH", 2_000, 10, 2_100) == pytest.approx(-3.0)


def test_a_stop_can_make_a_hedge_unneeded(fake):
    client, f = fake
    without = client.post("/delta/hedge/preview", json={"max_loss_usd": 3}).json()
    assert without["decision"] == "hedge"
    f.orders = [{"product_symbol": "BTCUSD", "side": "sell", "reduce_only": True, "stop_order_type": "stop_loss_order",
                 "state": "pending", "stop_price": "49900"}]
    with_stop = client.post("/delta/hedge/preview", json={"max_loss_usd": 3}).json()
    assert with_stop["decision"] == "inside_limit" and with_stop["worst_before_usd"] == pytest.approx(-1.0)
    assert "stop at 49900" in with_stop["explanation"]
