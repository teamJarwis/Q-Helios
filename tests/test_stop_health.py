import pytest

from app.api.delta import get_delta_client
from app.integrations.delta_orders import OpenPosition, stop_health
from app.main import app


def stop(sym, side, price, size=1, oid=1, state="pending", reduce_only=True):
    return {"id": oid, "product_symbol": sym, "side": side, "stop_price": str(price), "size": size, "unfilled_size": size,
            "reduce_only": reduce_only, "stop_order_type": "stop_loss_order", "state": state}


def by_symbol(lines):
    return {(l["symbol"], l.get("order_id")): l for l in lines}


def test_each_case_gets_its_own_status():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000, 45_000), OpenPosition(85, "ETHUSD", -3, 2_000, 2_400),
            OpenPosition(86, "SOLUSD", 5, 100, 80)]
    orders = [stop("BTCUSD", "sell", 49_000, size=1, oid=1),
              stop("ETHUSD", "buy", 2_500, size=3, oid=2),
              stop("XRPUSD", "sell", 1.0, oid=3),
              stop("BTCUSD", "sell", 48_000, oid=4, reduce_only=False)]
    marks = {"BTCUSD": 50_000, "ETHUSD": 2_000, "SOLUSD": 100, "XRPUSD": 1.1}
    recent = {"BTCUSD": [(49_400, 50_500), (48_900, 50_000), (49_800, 50_100)]}
    lines = by_symbol(stop_health(held, orders, marks, recent))
    btc = lines[("BTCUSD", 1)]
    assert btc["status"] == "partial" and btc["distance_pct"] == 2.0 and "1 lot(s) have no stop" in btc["text"]
    assert btc["near_hours"] == 2 and btc["reached_hours"] == 1 and btc["hours_looked_at"] == 3
    assert lines[("ETHUSD", 2)]["status"] == "beyond_liquidation" and "never fires" in lines[("ETHUSD", 2)]["text"]
    assert lines[("XRPUSD", 3)]["status"] == "orphan"
    sol = lines[("SOLUSD", None)]
    assert sol["status"] == "no_stop" and "liquidates it at 80.00" in sol["text"]
    assert ("BTCUSD", 4) not in lines


def test_near_and_passed():
    held = [OpenPosition(84, "BTCUSD", 1, 50_000)]
    near = stop_health(held, [stop("BTCUSD", "sell", 49_800)], {"BTCUSD": 50_000}, {})[0]
    assert near["status"] == "near" and "ordinary hour" in near["text"]
    gone = stop_health(held, [stop("BTCUSD", "sell", 50_100)], {"BTCUSD": 50_000}, {})[0]
    assert gone["status"] == "passed"


class FakeDelta:
    def open_positions(self):
        return [OpenPosition(84, "BTCUSD", 1, 50_000, 40_000)]

    def open_orders(self):
        return [stop("BTCUSD", "sell", 45_000, oid=9)]

    def mark_price(self, symbol):
        return 50_000.0


@pytest.fixture
def fake(client):
    app.dependency_overrides[get_delta_client] = lambda: FakeDelta()
    yield client
    app.dependency_overrides.pop(get_delta_client, None)


def test_endpoint_reads_only(fake):
    r = fake.get("/delta/stop-health")
    assert r.status_code == 200, r.text
    [line] = r.json()["lines"]
    assert line["status"] == "ok" and line["distance_pct"] == 10.0 and line["hours_looked_at"] > 0
    assert "Read only" in r.json()["note"]
