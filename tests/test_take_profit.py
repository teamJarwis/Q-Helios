import pytest

from app.api import autopilot as api
from app.integrations import autopilot as ap
from app.integrations.delta_orders import OpenPosition
from app.integrations.take_profit import target_for, tp_line
from app.main import app

CHART = [(49_000 + 10 * i, 49_600 + 10 * i) for i in range(50)]
LONG = OpenPosition(84, "BTCUSD", 2, 49_500.0, 40_000.0)


def tp(oid, price, size=2, side="sell"):
    return {"id": oid, "product_id": 84, "product_symbol": "BTCUSD", "side": side, "stop_price": str(price),
            "size": size, "unfilled_size": size, "reduce_only": True, "stop_order_type": "take_profit_order",
            "state": "pending"}


def test_each_style_sets_its_own_target():
    t, lots, _ = target_for("aggressive", LONG, 49_800, CHART, None)
    assert t == 50_090 and lots == 2
    t, _, why = target_for("aggressive", LONG, 50_500, CHART, None)
    assert t == pytest.approx(50_500 + 1_200) and "already past" in why
    t, _, _ = target_for("short_term", LONG, 49_700, CHART, None)
    assert t == pytest.approx(50_100)
    t, _, _ = target_for("short_term", LONG, 50_300, CHART, None)
    assert t == pytest.approx(50_450)
    t, lots, _ = target_for("balanced", LONG, 49_700, CHART, 49_000)
    assert t == pytest.approx(50_000) and lots == 1
    assert target_for("balanced", LONG, 49_700, CHART, None)[0] is None
    assert target_for("balanced", LONG, 49_700, CHART, 49_600)[0] is None
    t, _, _ = target_for("loss_cover", LONG, 49_300, CHART, None)
    assert t == pytest.approx(49_500 * 1.002)
    assert target_for("loss_cover", LONG, 49_800, CHART, None)[0] is None


def test_short_is_the_mirror_image():
    short = OpenPosition(84, "BTCUSD", -2, 49_500.0, 60_000.0)
    t, _, _ = target_for("aggressive", short, 49_300, CHART, None)
    assert t == 49_020
    line = tp_line("short_term", short, [], 49_300, CHART, None)
    assert line["plan"]["order"]["side"] == "buy" and float(line["plan"]["order"]["stop_price"]) < 49_300


def test_order_is_a_reduce_only_take_profit_and_is_kept_not_churned():
    line = tp_line("aggressive", LONG, [], 49_800, CHART, None)
    o = line["plan"]["order"]
    assert line["action"] == "place" and o["stop_order_type"] == "take_profit_order" and o["reduce_only"]
    assert o["side"] == "sell" and o["size"] == 2 and float(o["stop_price"]) == 50_090
    kept = tp_line("aggressive", LONG, [tp(5, 50_200)], 49_800, CHART, None)
    assert kept["action"] == "keep" and kept["plan"] is None
    moved = tp_line("aggressive", LONG, [tp(5, 52_000)], 49_800, CHART, None)
    assert moved["action"] == "replace" and moved["plan"]["old"][0]["id"] == 5
    resized = tp_line("aggressive", LONG, [tp(5, 50_090, size=1)], 49_800, CHART, None)
    assert resized["action"] == "replace"


def test_never_a_target_the_price_already_passed_and_off_means_nothing():
    assert tp_line("none", LONG, [], 49_800, CHART, None) is None
    stop_orders = [{"product_symbol": "BTCUSD", "side": "sell", "reduce_only": True,
                    "stop_order_type": "stop_loss_order", "state": "pending", "stop_price": "49000"}]
    line = tp_line("balanced", LONG, stop_orders, 50_200, CHART, 49_000)
    assert line["action"] == "blocked" and "already past" in line["text"]


class FakeDelta:
    def __init__(self):
        self.positions = [LONG]
        self.orders, self.placed, self.cancelled = [], [], []

    def open_positions(self): return self.positions
    def open_orders(self): return self.orders
    def mark_price(self, symbol): return 49_800.0
    def candles(self, symbol, hours): return CHART

    def place(self, order):
        self.placed.append(order)
        self.orders.append({**order, "id": 700 + len(self.placed), "state": "pending", "unfilled_size": order["size"]})
        return {"result": {"id": 700 + len(self.placed), "stop_price": order.get("stop_price")}}

    def cancel(self, order):
        self.cancelled.append(order["id"])
        self.orders = [o for o in self.orders if o["id"] != order["id"]]
        return {}


@pytest.fixture
def fake(client, tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "SETTINGS_FILE", tmp_path / "autopilot.json")
    ap._actions.clear()
    f = FakeDelta()
    app.dependency_overrides[api.client_dep] = lambda: f
    yield client, f
    app.dependency_overrides.pop(api.client_dep, None)


def test_cycle_places_stop_and_take_profit_together(fake):
    client, f = fake
    ap.save({**ap.DEFAULTS, "enabled": True, "default_kind": "swing_low", "default_value": 24, "tp_style": "balanced"})
    dry = client.post("/autopilot/dry-run").json()
    kinds = [(l["source"], l["action"]) for l in dry["lines"]]
    assert ("default rule", "place") in kinds and ("take-profit rule", "place") in kinds and f.placed == []
    run = client.post("/autopilot/run-now").json()
    assert [o["stop_order_type"] for o in f.placed] == ["stop_loss_order", "take_profit_order"]
    assert f.placed[1]["size"] == 1
    assert any("Placed take-profit" in d for d in run["done"])
    again = client.post("/autopilot/run-now").json()
    assert all(l["action"] == "keep" for l in again["lines"]) and len(f.placed) == 2
    assert client.put("/autopilot", json={"tp_style": "greedy"}).status_code == 422
