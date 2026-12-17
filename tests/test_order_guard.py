import pytest

from app.api.delta import get_delta_client
from app.core import actions_log
from app.integrations.delta_orders import OpenPosition
from app.main import app


class FakeGuardDelta:
    def __init__(self):
        self.positions = [OpenPosition(84, "BTCUSD", 10, 50_000.0, 40_000.0)]
        self.orders, self.placed = [], []

    def open_positions(self):
        return self.positions

    def open_orders(self):
        return self.orders

    def mark_price(self, symbol):
        return {"BTCUSD": 50_000.0, "ETHUSD": 2_000.0}.get(symbol, 100.0)

    def product_id(self, symbol):
        return {"BTCUSD": 84, "ETHUSD": 85}.get(symbol, 99)

    def place(self, order):
        self.placed.append(order)
        return {"result": {"id": 777, "size": order["size"], "unfilled_size": 0, "average_fill_price": "50001"}}


@pytest.fixture
def fake(client):
    f = FakeGuardDelta()
    app.dependency_overrides[get_delta_client] = lambda: f
    yield client, f
    app.dependency_overrides.pop(get_delta_client, None)


def body(**kw):
    return {"symbol": "BTCUSD", "side": "buy", "lots": 10, "max_loss_usd": 1_000_000, **kw}


def test_inside_the_limit_is_allowed_then_placed_after_confirm(fake):
    client, f = fake
    plan = client.post("/delta/guard/preview", json=body()).json()
    assert plan["decision"] == "allowed" and plan["can_send"] and plan["max_lots_that_fit"] == 10
    assert plan["worst_after_usd"] < plan["worst_before_usd"] < 0
    assert f.placed == []
    assert client.post("/delta/guard/send", json={**body(), "confirm_token": "not-the-code"}).status_code == 409
    sent = client.post("/delta/guard/send", json={**body(), "confirm_token": plan["confirm_token"]}).json()
    [o] = f.placed
    assert o["side"] == "buy" and o["size"] == 10 and o["product_id"] == 84 and o["order_type"] == "market_order"
    assert "Bought 10 of 10" in sent["done"][0]
    assert actions_log.read()[-1]["kind"] == "order"


def test_beyond_the_limit_is_blocked_with_the_most_lots_that_fit(fake):
    client, f = fake
    before = client.post("/delta/guard/preview", json=body()).json()["worst_before_usd"]
    limit = round(-before * 1.5, 2)
    plan = client.post("/delta/guard/preview", json=body(max_loss_usd=limit)).json()
    assert plan["decision"] == "blocked" and not plan["can_send"] and plan["confirm_token"] is None
    assert 0 < plan["max_lots_that_fit"] < 10 and "Blocked" in plan["explanation"]
    fit = client.post("/delta/guard/preview", json=body(max_loss_usd=limit, lots=plan["max_lots_that_fit"])).json()
    assert fit["decision"] == "allowed"
    sent = client.post("/delta/guard/send", json={**body(max_loss_usd=limit), "confirm_token": "whatever-code"}).json()
    assert f.placed == [] and sent["done"][0].startswith("Nothing sent")


def test_already_beyond_the_limit_fits_nothing_but_closing_is_allowed(fake):
    client, f = fake
    plan = client.post("/delta/guard/preview", json=body(max_loss_usd=0.01, lots=1)).json()
    assert plan["decision"] == "blocked" and plan["max_lots_that_fit"] == 0
    assert "already beyond your limit" in plan["explanation"]
    close = client.post("/delta/guard/preview", json=body(max_loss_usd=0.01, side="sell")).json()
    assert close["decision"] == "allowed"


def test_no_positions_and_bad_symbols(fake):
    client, f = fake
    f.positions = []
    plan = client.post("/delta/guard/preview", json=body(symbol="ETHUSD", lots=1)).json()
    assert plan["decision"] == "allowed" and plan["worst_before_usd"] is None and "no open positions" in plan["explanation"]
    assert client.post("/delta/guard/preview", json=body(symbol="C-BTC-50000-311226")).status_code == 422
    assert client.post("/delta/guard/preview", json=body(lots=0)).status_code == 422
