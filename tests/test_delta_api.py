import pytest

from app.api import rules as rules_api
from app.api.delta import get_delta_client
from app.core.response_cache import classify
from app.integrations.delta_orders import OpenPosition
from app.main import app
from app.schemas.rule import RuleCheckRead, RuleCheckResponse


class FakeDelta:
    def __init__(self, mark=50_000.0, orders=None):
        self.positions = [OpenPosition(84, "BTCUSD", 10, 50_000.0, 40_000.0)]
        self.mark, self.orders, self.placed, self.cancelled = mark, orders or [], [], []

    def open_positions(self):
        return self.positions

    def mark_price(self, symbol):
        return self.mark

    def open_orders(self):
        return self.orders

    def cancel(self, order):
        self.cancelled.append(order)

    stores_at = None

    def place(self, order):
        self.placed.append(order)
        stored = order["stop_price"] if self.stores_at is None else str(self.stores_at)
        self.orders = self.orders + [{**order, "id": 777, "stop_price": stored, "unfilled_size": order["size"],
                                      "state": "pending"}]
        return {"result": {"id": 777, "stop_price": stored}}


@pytest.fixture
def setup(client, monkeypatch):
    sid = client.post("/strategies", json={"name": "TEST QH stop", "provider": "TEST", "underlying": "QHTEST",
                                           "instrument_type": "futures"}).json()["id"]
    sub = client.post("/subscribers", json={"name": "TEST stop trader"}).json()["id"]
    client.post(f"/subscribers/{sub}/subscriptions", json={"strategy_id": sid, "amount_usd": 100})
    fired = {"value": True}

    def fake_check(body, db):
        results = [RuleCheckRead(rule_id=1, rule_name="TEST stop", strategy_id=sid, strategy_name="TEST QH stop",
                                 scenario_id=1, scenario_name="TEST", status="triggered", value=-30,
                                 loss_with_stop_pct=-20, message="TEST rule fired", slider_pct=20)]
        return RuleCheckResponse(checked=1, triggered=1, results=results if fired["value"] else [], not_tested=[])

    monkeypatch.setattr(rules_api, "check_rules", fake_check)
    fake = FakeDelta()
    app.dependency_overrides[get_delta_client] = lambda: fake
    yield client, {"subscriber_id": sub, "strategy_id": sid, "symbols": ["BTCUSD"]}, fake, fired
    app.dependency_overrides.pop(get_delta_client, None)


def test_preview_then_confirmed_send(setup):
    client, body, fake, _ = setup
    plan = client.post("/delta/stop-loss/preview", json=body).json()
    [order] = plan["orders"]
    assert plan["max_loss_usd"] == 20 and order["stop_price"] == 48_000
    assert order["action"] == "place" and order["distance"] == "ok" and order["distance_pct"] == 4.0
    assert plan["can_send"] and plan["confirm_token"] and plan["account"] == "demo"
    assert fake.placed == []

    wrong = client.post("/delta/stop-loss/send", json={**body, "confirm_token": "not-the-code"})
    assert wrong.status_code == 409 and fake.placed == []

    sent = client.post("/delta/stop-loss/send", json={**body, "confirm_token": plan["confirm_token"]}).json()
    [placed] = fake.placed
    assert placed["reduce_only"] is True and placed["side"] == "sell" and placed["stop_price"] == "48000"
    assert "order id 777" in sent["done"][0]


def test_send_refused_when_delta_changed_since_preview(setup):
    client, body, fake, _ = setup
    token = client.post("/delta/stop-loss/preview", json=body).json()["confirm_token"]
    fake.orders = [{"id": 5, "product_id": 84, "product_symbol": "BTCUSD", "side": "sell", "reduce_only": True,
                    "stop_order_type": "stop_loss_order", "state": "open", "stop_price": "47000", "size": 10}]
    assert client.post("/delta/stop-loss/send", json={**body, "confirm_token": token}).status_code == 409
    assert fake.placed == [] and fake.cancelled == []


def test_existing_identical_stop_is_kept(setup):
    client, body, fake, _ = setup
    fake.orders = [{"id": 5, "product_id": 84, "side": "sell", "reduce_only": True, "stop_order_type":
                    "stop_loss_order", "state": "open", "stop_price": "48000", "size": 10}]
    plan = client.post("/delta/stop-loss/preview", json=body).json()
    assert plan["nothing_to_send"] and not plan["can_send"] and plan["orders"][0]["action"] == "keep" and plan["orders"][0]["cancels"] == []


def test_stop_already_passed_is_refused(setup):
    client, body, fake, _ = setup
    fake.mark = 47_500.0
    plan = client.post("/delta/stop-loss/preview", json=body).json()
    assert not plan["can_send"] and plan["confirm_token"] is None and "already past" in plan["blockers"][0]
    r = client.post("/delta/stop-loss/send", json={**body, "confirm_token": "x" * 24})
    assert r.status_code == 422 and fake.placed == []


def test_stop_beyond_liquidation_is_refused(setup):
    client, body, fake, _ = setup
    fake.positions = [OpenPosition(84, "BTCUSD", 10, 50_000.0, 49_000.0)]
    plan = client.post("/delta/stop-loss/preview", json=body).json()
    assert not plan["can_send"] and "liquidates" in plan["blockers"][0]


def test_needs_a_fired_rule_a_subscription_and_open_positions(setup):
    client, body, fake, fired = setup
    assert client.post("/delta/stop-loss/preview", json={**body, "symbols": ["ETHUSD"]}).status_code == 422
    other = client.post("/subscribers", json={"name": "TEST not subscribed"}).json()["id"]
    assert client.post("/delta/stop-loss/preview", json={**body, "subscriber_id": other}).status_code == 422
    fired["value"] = False
    r = client.post("/delta/stop-loss/preview", json=body)
    assert r.status_code == 422 and "no stop_loss rule" in r.json()["detail"]


def test_says_why_nothing_fired(setup):
    client, body, fake, fired = setup
    fired["value"] = False
    rule = client.post("/rules", json={"name": "TEST off stop", "subscriber_id": body["subscriber_id"],
                                       "strategy_id": body["strategy_id"], "metric": "near_miss_count",
                                       "threshold": 1, "action": "stop_loss", "stop_loss_pct": 20,
                                       "enabled": False})
    assert rule.status_code == 201, rule.text
    detail = client.post("/delta/stop-loss/preview", json=body).json()["detail"]
    assert "switched off" in detail and "TEST off stop" in detail
    client.patch(f"/rules/{rule.json()['id']}", json={"enabled": True})
    detail = client.post("/delta/stop-loss/preview", json=body).json()["detail"]
    assert "switched-on stop_loss rules fired" in detail and "positions were read fine" in detail


def test_no_keys_means_no_button(client, monkeypatch):
    monkeypatch.delenv("DELTA_API_KEY", raising=False)
    monkeypatch.delenv("DELTA_API_SECRET", raising=False)
    assert client.get("/delta/status").json()["configured"] is False
    assert client.get("/delta/positions").status_code == 401
    r = client.post("/delta/stop-loss/preview", json={"subscriber_id": 1, "strategy_id": 1, "symbols": ["BTCUSD"]})
    assert r.status_code == 401 and "Connect your Delta demo key" in r.json()["detail"]


def test_delta_answers_are_never_cached():
    assert classify("GET", "/delta/positions", b"") == "pass"
    assert classify("POST", "/delta/stop-loss/send", b"{}") == "pass"



from app.api import delta as delta_api
from app.api.delta import get_live_client


def test_legs_from_delta_reads_symbols():
    held = [OpenPosition(1, "BTCUSD", 10, 50_000.0, None), OpenPosition(2, "C-ETH-4000-311227", -5, 20.0, None),
            OpenPosition(3, "TESTQHUSD", 1, 1.0, None), OpenPosition(4, "P-BTC-1000-010120", 1, 5.0, None)]
    legs, skipped = delta_api.legs_from_delta(held)
    assert [(l.symbol, l.underlying, l.contract_type, l.side, float(l.quantity_lots)) for l in legs] == [
        ("BTCUSD", "BTC", "future", "long", 10.0), ("C-ETH-4000-311227", "ETH", "call", "short", 5.0)]
    assert len(skipped) == 2 and "TESTQHUSD" in skipped[0] and "already passed" in skipped[1]


def test_account_risk_reads_and_never_saves(client):
    fake = FakeDelta()
    app.dependency_overrides[delta_api.get_delta_client] = lambda: fake
    try:
        before = client.get("/strategies").json()
        r = client.get("/delta/account-risk").json()
    finally:
        app.dependency_overrides.pop(delta_api.get_delta_client, None)
    assert r["account"] == "demo" and r["legs"][0]["symbol"] == "BTCUSD" and r["scenarios"]
    assert r["worst"]["pnl_usd"] < 0 and "nothing is saved" in r["note"]
    assert len(client.get("/strategies").json()) == len(before) and fake.placed == []


def test_live_is_locked_by_default(client, monkeypatch):
    for k in ("QH_LIVE_STOPS", "DELTA_LIVE_API_KEY", "DELTA_LIVE_API_SECRET"):
        monkeypatch.delenv(k, raising=False)
    st = client.get("/delta/live/status").json()
    assert st["allowed"] is False and len(st["reasons"]) == 3
    r = client.get("/delta/live/positions")
    assert r.status_code == 403 and "locked" in r.json()["detail"]


def test_live_send_needs_the_typed_phrase(setup):
    client, body, fake, _ = setup
    app.dependency_overrides[get_live_client] = lambda: fake
    try:
        plan = client.post("/delta/live/stop-loss/preview", json=body).json()
        assert plan["account"] == "live" and "REAL account" in plan["explanation"]
        no = client.post("/delta/live/stop-loss/send", json={**body, "confirm_token": plan["confirm_token"],
                                                             "typed_confirmation": "yes"})
        assert no.status_code == 422 and fake.placed == []
        ok = client.post("/delta/live/stop-loss/send", json={**body, "confirm_token": plan["confirm_token"],
                                                             "typed_confirmation": "PLACE REAL ORDERS"})
        assert ok.status_code == 200 and len(fake.placed) == 1
        demo_plan = client.post("/delta/stop-loss/preview", json=body).json()
        assert demo_plan["confirm_token"] != plan["confirm_token"]
    finally:
        app.dependency_overrides.pop(get_live_client, None)


def test_delta_storing_a_closer_stop_is_reported_and_not_resent(setup):
    client, body, fake, _ = setup
    fake.stores_at = 49_250
    plan = client.post("/delta/stop-loss/preview", json=body).json()
    sent = client.post("/delta/stop-loss/send", json={**body, "confirm_token": plan["confirm_token"]}).json()
    assert "Delta stored it at 49250 instead" in sent["done"][0]

    again = client.post("/delta/stop-loss/preview", json=body).json()
    [order] = again["orders"]
    assert order["action"] == "keep" and again["nothing_to_send"] and not again["can_send"]
    assert "Delta holds it at 49250" in order["text"]
    assert order["distance_pct"] == 1.5
    resend = client.post("/delta/stop-loss/send", json={**body, "confirm_token": "anything-at-all"}).json()
    assert resend["done"] == ["Everything is already in place: nothing sent."]
    assert len(fake.placed) == 1 and fake.cancelled == []
