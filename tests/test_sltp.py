import pytest

from app.api.delta import get_delta_client
from tests.test_autopilot import FakeDelta


@pytest.fixture
def fake(client):
    from app.main import app
    f = FakeDelta()
    app.dependency_overrides[get_delta_client] = lambda: f
    return f


def body(**kw):
    return {"symbol": "BTCUSD", **kw}


def test_preview_then_send_places_both_reduce_only_orders(client, fake):
    p = client.post("/delta/sltp/preview", json=body(stop_price=48_000, take_profit_price=52_000)).json()
    assert p["can_send"] and [l["kind"] for l in p["lines"]] == ["stop", "take_profit"] and p["blockers"] == []
    assert p["lines"][0]["usd_if_filled"] == -4.0 and p["lines"][1]["usd_if_filled"] == 4.0
    r = client.post("/delta/sltp/send", json=body(stop_price=48_000, take_profit_price=52_000, confirm_token=p["confirm_token"]))
    assert r.status_code == 200 and len(r.json()["done"]) == 2
    kinds = [(o["stop_order_type"], o["stop_price"], o["reduce_only"], o["side"], o["size"]) for o in fake.placed]
    assert kinds == [("stop_loss_order", "48000", True, "sell", 2), ("take_profit_order", "52000", True, "sell", 2)]


def test_changing_a_stop_places_the_new_one_before_cancelling_the_old(client, fake):
    fake.orders = [{"id": 7, "product_id": 84, "product_symbol": "BTCUSD", "side": "sell", "stop_price": "47000", "size": 2,
                    "reduce_only": True, "stop_order_type": "stop_loss_order", "state": "pending"}]
    p = client.post("/delta/sltp/preview", json=body(stop_price=48_500)).json()
    assert p["lines"][0]["action"] == "replace" and p["lines"][0]["cancels"] == ["7"]
    client.post("/delta/sltp/send", json=body(stop_price=48_500, confirm_token=p["confirm_token"]))
    assert fake.placed[0]["stop_price"] == "48500" and fake.cancelled == [7]


@pytest.mark.parametrize("kw, words", [
    ({"stop_price": 50_500}, "already past today's price"),
    ({"stop_price": 39_000}, "liquidate"),
    ({"take_profit_price": 49_000}, "already past today's price"),
    ({"take_profit_price": 52_000, "take_profit_lots": 3}, "between 1 and 2"),
    ({}, "Enter a stop-loss price"),
])
def test_unsafe_prices_are_refused_and_nothing_is_sent(client, fake, kw, words):
    p = client.post("/delta/sltp/preview", json=body(**kw)).json()
    assert not p["can_send"] and p["confirm_token"] is None and words in " ".join(p["blockers"])
    r = client.post("/delta/sltp/send", json=body(**kw, confirm_token="x" * 24))
    assert r.status_code == 422 and fake.placed == []


def test_a_stale_preview_sends_nothing(client, fake):
    p = client.post("/delta/sltp/preview", json=body(stop_price=48_000)).json()
    r = client.post("/delta/sltp/send", json=body(stop_price=47_900, confirm_token=p["confirm_token"]))
    assert r.status_code == 409 and fake.placed == []


def test_no_position_on_that_coin(client, fake):
    r = client.post("/delta/sltp/preview", json={"symbol": "ETHUSD", "stop_price": 1000})
    assert r.status_code == 404 and "No open ETHUSD" in r.json()["detail"]


def test_suggest_lists_open_futures_positions(client, fake, monkeypatch):
    fake.candles = lambda symbol, hours: [(49_000.0 + i, 50_500.0 + i) for i in range(49)]
    r = client.get("/delta/sltp/suggest")
    assert r.status_code == 200 and r.json()[0]["symbol"] == "BTCUSD" and r.json()[0]["stop_price"] < 49_000
