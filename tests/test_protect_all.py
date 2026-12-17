import pytest

from app.api.delta import get_delta_client
from tests.test_autopilot import FakeDelta

CHART = [(49_000.0 + i, 50_500.0 + i) for i in range(49)]


@pytest.fixture
def fake(client):
    from app.main import app
    f = FakeDelta()
    f.candles = lambda symbol, hours: CHART
    app.dependency_overrides[get_delta_client] = lambda: f
    return f


def test_one_click_places_a_stop_and_take_profit_on_each_position(client, fake):
    r = client.post("/delta/sltp/auto", json={"tp_style": "short_term"}).json()
    assert [l["status"] for l in r["lines"]] == ["placed"]
    kinds = [o["stop_order_type"] for o in fake.placed]
    assert kinds == ["stop_loss_order", "take_profit_order"] and all(o["reduce_only"] for o in fake.placed)
    assert float(fake.placed[0]["stop_price"]) < 49_000


def test_an_existing_stop_is_kept_and_only_the_take_profit_is_added(client, fake):
    fake.orders = [{"id": 7, "product_id": 84, "product_symbol": "BTCUSD", "side": "sell", "stop_price": "48000", "size": 2,
                    "reduce_only": True, "stop_order_type": "stop_loss_order", "state": "pending"}]
    r = client.post("/delta/sltp/auto", json={"tp_style": "short_term"}).json()
    assert [o["stop_order_type"] for o in fake.placed] == ["take_profit_order"] and fake.cancelled == []
    assert "already there and was kept" in r["lines"][0]["text"]


def test_trailing_option_sends_delta_native_trailing_stop(client, fake):
    client.post("/delta/sltp/auto", json={"tp_style": "none", "trail": True})
    assert "trail_amount" in fake.placed[0] and "stop_price" not in fake.placed[0] and len(fake.placed) == 1


def test_no_positions_places_nothing(client, fake):
    fake.positions = []
    r = client.post("/delta/sltp/auto", json={}).json()
    assert r["lines"] == [] and "nothing was placed" in r["note"] and fake.placed == []
