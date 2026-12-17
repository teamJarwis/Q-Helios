import pytest

from app.api import autopilot as api
from app.core import actions_log, autopilot_loop
from app.integrations import autopilot as ap
from app.integrations.delta_orders import OpenPosition
from app.main import app

SETTINGS = {**ap.DEFAULTS, "enabled": True, "default_kind": "max_loss_usd", "default_value": 5.0}


def stop(sym, side, price, size=1, oid=1, pid=84):
    return {"id": oid, "product_id": pid, "product_symbol": sym, "side": side, "stop_price": str(price), "size": size,
            "unfilled_size": size, "reduce_only": True, "stop_order_type": "stop_loss_order", "state": "pending"}


class FakeDelta:
    def __init__(self):
        self.positions = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
        self.orders, self.placed, self.cancelled = [], [], []
        self.fail = False

    def open_positions(self):
        if self.fail:
            raise RuntimeError("Delta refused GET /v2/positions/margined: ip_not_whitelisted_for_api_key")
        return self.positions

    def open_orders(self):
        return self.orders

    def mark_price(self, symbol):
        return 50_000.0

    def place(self, order):
        self.placed.append(order)
        o = stop(order["product_symbol"], order["side"], order.get("stop_price") or 0, order["size"], oid=900 + len(self.placed))
        if "trail_amount" in order:
            o["trail_amount"] = order["trail_amount"]
            o["stop_price"] = str(50_000.0 + float(order["trail_amount"]))
        self.orders.append(o)
        return {"result": {"id": 900 + len(self.placed), "stop_price": o["stop_price"]}}

    def cancel(self, order):
        self.cancelled.append(order["id"])
        self.orders = [o for o in self.orders if o["id"] != order["id"]]
        return {}


@pytest.fixture(autouse=True)
def tmp_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "SETTINGS_FILE", tmp_path / "autopilot.json")
    ap._actions.clear()
    ap.STATUS.update(last_run=None, last_result=None, errors_in_a_row=0, last_error=None)


@pytest.fixture
def fake(client):
    f = FakeDelta()
    app.dependency_overrides[api.client_dep] = lambda: f
    yield client, f
    app.dependency_overrides.pop(api.client_dep, None)


def test_default_rule_places_a_missing_stop_then_keeps_it():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 50_000.0}, SETTINGS, {})
    o = line["plan"]["order"]
    assert line["action"] == "place" and line["source"] == "default rule"
    assert o["side"] == "sell" and o["reduce_only"] and o["size"] == 2
    assert float(o["stop_price"]) == pytest.approx(47_500)
    [again] = ap.plan_cycle(held, [stop("BTCUSD", "sell", 47_500, size=2)], {"BTCUSD": 50_000.0}, SETTINGS, {})
    assert again["action"] == "keep" and again["plan"] is None
    [tighter] = ap.plan_cycle(held, [stop("BTCUSD", "sell", 48_000, size=2)], {"BTCUSD": 50_000.0}, SETTINGS, {})
    assert tighter["action"] == "keep" and "at 48000 is already on Delta" in tighter["text"]


def test_pct_rule_and_shorts():
    held = [OpenPosition(85, "ETHUSD", -3, 2_000.0, 2_600.0)]
    s = {**SETTINGS, "default_kind": "pct_from_entry", "default_value": 2}
    [line] = ap.plan_cycle(held, [], {"ETHUSD": 2_000.0}, s, {})
    assert line["plan"]["order"]["side"] == "buy" and float(line["plan"]["order"]["stop_price"]) == pytest.approx(2_040)


def test_a_fired_rule_decides_its_linked_contracts():
    held = [OpenPosition(84, "BTCUSD", 1, 50_000.0, 40_000.0), OpenPosition(86, "SOLUSD", 5, 100.0, 60.0)]
    fired = {"BTCUSD": (10.0, 10.0, "Your rule 'X' fired")}
    lines = {l["symbol"]: l for l in ap.plan_cycle(held, [], {"BTCUSD": 50_000.0, "SOLUSD": 100.0}, SETTINGS, fired)}
    assert lines["BTCUSD"]["source"] == "fired rule" and float(lines["BTCUSD"]["plan"]["order"]["stop_price"]) == pytest.approx(49_000)
    assert lines["SOLUSD"]["source"] == "default rule"
    assert float(lines["SOLUSD"]["plan"]["order"]["stop_price"]) == pytest.approx(99)


def test_more_lots_replace_but_never_loosen_a_tighter_stop():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    mine = stop("BTCUSD", "sell", 49_000, size=1)
    [line] = ap.plan_cycle(held, [mine], {"BTCUSD": 50_000.0}, SETTINGS, {})
    assert line["action"] == "replace" and line["plan"]["order"]["size"] == 2
    assert float(line["plan"]["order"]["stop_price"]) == 49_000 and "kept your tighter price" in line["text"]


def test_blocked_when_passed_or_beyond_liquidation():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 48_000.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 50_000.0}, SETTINGS, {})
    assert line["action"] == "blocked" and "never fire" in line["text"]
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 47_000.0}, SETTINGS, {})
    assert line["action"] == "blocked" and "already past" in line["text"]
    options_only = [OpenPosition(9, "C-BTC-50000-311226", 1, 300.0)]
    assert ap.plan_cycle(options_only, [], {}, SETTINGS, {}) == []


def test_switching_on_needs_the_tick_and_keys(fake, monkeypatch):
    client, f = fake
    monkeypatch.setenv("DELTA_API_KEY", "k"); monkeypatch.setenv("DELTA_API_SECRET", "s")
    r = client.put("/autopilot", json={"enabled": True})
    assert r.status_code == 422 and "tick" in r.text
    r = client.put("/autopilot", json={"enabled": True, "acknowledge": True, "default_value": 5})
    assert r.status_code == 200 and r.json()["enabled"] is True
    monkeypatch.delenv("DELTA_API_KEY")
    assert client.put("/autopilot", json={"enabled": True, "acknowledge": True}).status_code == 422
    bad = client.put("/autopilot", json={"links": [{"subscriber_id": 999999, "strategy_id": 1, "symbols": ["BTCUSD"]}]})
    assert bad.status_code == 422


def test_dry_run_sends_nothing_run_now_places_and_logs(fake, monkeypatch):
    client, f = fake
    dry = client.post("/autopilot/dry-run").json()
    assert dry["sent"] is False and dry["lines"][0]["action"] == "place" and f.placed == []
    assert client.post("/autopilot/run-now").status_code == 409
    ap.save({**SETTINGS})
    run = client.post("/autopilot/run-now").json()
    assert run["sent"] and run["lines"][0]["action"] == "done" and len(f.placed) == 1
    assert actions_log.read()[-1]["kind"] == "autopilot"
    assert "default rule" in actions_log.read()[-1]["why"]
    again = client.post("/autopilot/run-now").json()
    assert again["lines"][0]["action"] == "keep" and len(f.placed) == 1
    assert again["note"].startswith("Nothing was sent")
    f.positions = [OpenPosition(84, "BTCUSD", 3, 50_000.0, 40_000.0)]
    more = client.post("/autopilot/run-now").json()
    assert more["lines"][0]["action"] == "done" and f.cancelled and f.placed[-1]["size"] == 3


def test_hourly_cap_pauses(fake):
    client, f = fake
    ap.save({**SETTINGS})
    ap.count_action(ap.MAX_ACTIONS_PER_HOUR)
    run = client.post("/autopilot/run-now").json()
    assert run["lines"][0]["action"] == "paused" and f.placed == []


def test_loop_tick_switches_off_after_repeated_errors(monkeypatch):
    f = FakeDelta()
    f.fail = True
    monkeypatch.setattr(api, "client_dep", lambda: f)
    ap.save({**SETTINGS})
    for _ in range(ap.MAX_ERRORS):
        autopilot_loop.tick()
    s = ap.load()
    assert s["enabled"] is False and "ip_not_whitelisted" in s["switched_off_reason"]
    autopilot_loop.tick()
    assert f.placed == []


def test_delta_hiccups_become_plain_errors(monkeypatch):
    import httpx

    from app.integrations.delta_orders import DeltaClient

    c = DeltaClient("k", "s", "https://example.invalid")
    monkeypatch.setattr(c.http, "request", lambda *a, **k: httpx.Response(502, text="<html>Bad gateway</html>"))
    with pytest.raises(RuntimeError, match="HTTP 502 and no data"):
        c.open_positions()

    def down(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(c.http, "request", down)
    with pytest.raises(RuntimeError, match="couldn't be reached"):
        c.open_positions()


def test_delta_down_is_retried_never_switches_it_off(monkeypatch):
    class Down(FakeDelta):
        def open_positions(self):
            raise RuntimeError("Delta answered GET /v2/positions/margined with HTTP 503 and no data (busy or down for a moment)")
    f = Down()
    monkeypatch.setattr(api, "client_dep", lambda: f)
    ap.save({**SETTINGS})
    for _ in range(ap.MAX_ERRORS + 2):
        autopilot_loop.tick()
    assert ap.load()["enabled"] is True and "busy or down" in ap.STATUS["last_error"]


CHART = [(49_000 + 100 * i, 49_600 + 100 * i) for i in range(20)]


def test_chart_rule_sits_past_the_swing_low_by_half_the_hourly_range():
    s = {**SETTINGS, "default_kind": "swing_low", "default_value": 6}
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 51_500.0}, s, {}, {"BTCUSD": CHART})
    assert float(line["plan"]["order"]["stop_price"]) == pytest.approx(50_400 - 300)
    assert "chart rule" in line["text"]
    short = [OpenPosition(84, "BTCUSD", -2, 52_000.0, 60_000.0)]
    [line] = ap.plan_cycle(short, [], {"BTCUSD": 50_000.0}, s, {}, {"BTCUSD": CHART})
    assert line["plan"]["order"]["side"] == "buy" and float(line["plan"]["order"]["stop_price"]) == pytest.approx(51_500 + 300)


def test_chart_rule_trails_up_never_down():
    s = {**SETTINGS, "default_kind": "swing_low", "default_value": 6}
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    lower = stop("BTCUSD", "sell", 49_000, size=2)
    [up] = ap.plan_cycle(held, [lower], {"BTCUSD": 51_500.0}, s, {}, {"BTCUSD": CHART})
    assert up["action"] == "replace" and float(up["plan"]["order"]["stop_price"]) == pytest.approx(50_100)
    higher = stop("BTCUSD", "sell", 50_800, size=2)
    [kept] = ap.plan_cycle(held, [higher], {"BTCUSD": 51_500.0}, s, {}, {"BTCUSD": CHART})
    assert kept["action"] == "keep"


def test_chart_rule_without_enough_chart_sends_nothing():
    s = {**SETTINGS, "default_kind": "swing_low", "default_value": 24}
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 50_000.0}, s, {}, {"BTCUSD": CHART[:2]})
    assert line["action"] == "blocked" and "not enough" in line["text"]


def test_chart_rule_settings_are_checked(fake):
    client, f = fake
    assert client.put("/autopilot", json={"default_kind": "swing_low", "default_value": 2}).status_code == 422
    assert client.put("/autopilot", json={"default_kind": "swing_low", "default_value": 24}).status_code == 200
    f.candles = lambda sym, hours: CHART
    dry = client.post("/autopilot/dry-run").json()
    assert dry["lines"][0]["action"] == "place" and "chart rule" in dry["lines"][0]["text"]


TRAIL = {**SETTINGS, "default_kind": "swing_low", "default_value": 6, "trail_on_delta": True}


def test_delta_trailing_stop_sell_is_negative_buy_is_positive():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 51_500.0}, TRAIL, {}, {"BTCUSD": CHART})
    o = line["plan"]["order"]
    assert line["action"] == "place" and "stop_price" not in o and o["stop_order_type"] == "stop_loss_order"
    assert o["reduce_only"] and o["side"] == "sell" and float(o["trail_amount"]) == pytest.approx(-1_400)
    short = [OpenPosition(84, "BTCUSD", -2, 52_000.0, 60_000.0)]
    [line] = ap.plan_cycle(short, [], {"BTCUSD": 50_000.0}, TRAIL, {}, {"BTCUSD": CHART})
    assert line["plan"]["order"]["side"] == "buy" and float(line["plan"]["order"]["trail_amount"]) == pytest.approx(1_800)


def test_delta_trailing_stop_is_left_alone_and_starts_from_a_tighter_stop():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 40_000.0)]
    mine = stop("BTCUSD", "sell", 51_000, size=2)
    [line] = ap.plan_cycle(held, [mine], {"BTCUSD": 51_500.0}, TRAIL, {}, {"BTCUSD": CHART})
    assert line["action"] == "replace" and float(line["plan"]["order"]["trail_amount"]) == pytest.approx(-500)
    assert line["plan"]["old"] == [mine]
    trailing = {**stop("BTCUSD", "sell", 51_100, size=2, oid=7), "trail_amount": "-400"}
    [line] = ap.plan_cycle(held, [trailing], {"BTCUSD": 51_500.0}, TRAIL, {}, {"BTCUSD": CHART})
    assert line["action"] == "keep" and "Delta moves it" in line["text"]
    more = [OpenPosition(84, "BTCUSD", 3, 50_000.0, 40_000.0)]
    [line] = ap.plan_cycle(more, [trailing], {"BTCUSD": 51_500.0}, TRAIL, {}, {"BTCUSD": CHART})
    assert line["action"] == "replace" and line["plan"]["order"]["size"] == 3


def test_delta_trailing_stop_blocked_past_liquidation():
    held = [OpenPosition(84, "BTCUSD", 2, 50_000.0, 50_500.0)]
    [line] = ap.plan_cycle(held, [], {"BTCUSD": 51_500.0}, TRAIL, {}, {"BTCUSD": CHART})
    assert line["action"] == "blocked" and "liquidates" in line["text"]


def test_run_now_places_a_trailing_stop_then_leaves_it(fake):
    client, f = fake
    f.candles = lambda sym, hours: [(lo - 2_000, hi - 2_000) for lo, hi in CHART]
    ap.save({**TRAIL})
    run = client.post("/autopilot/run-now").json()
    assert run["lines"][0]["action"] == "done" and "trailing stop" in run["lines"][0]["text"]
    assert "stop_price" not in f.placed[0] and float(f.placed[0]["trail_amount"]) < 0
    again = client.post("/autopilot/run-now").json()
    assert again["lines"][0]["action"] == "keep" and len(f.placed) == 1
