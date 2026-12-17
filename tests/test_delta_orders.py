import hashlib
import hmac

import pytest

from app.integrations.delta_orders import OpenPosition, signature, plan_changes, stop_distance, stop_orders


def test_one_long_future_stops_where_it_loses_the_slider_share():
    [order] = stop_orders([OpenPosition(27, "BTCUSD", 100, 60_000)], amount_usd=300, slider_pct=20)
    assert float(order["stop_price"]) == pytest.approx(60_000 - 60 / 0.1)
    assert order["side"] == "sell" and order["size"] == 100
    assert order["reduce_only"] is True and order["stop_order_type"] == "stop_loss_order"


def test_short_options_share_the_allowed_loss_by_size():
    call = OpenPosition(1, "C-BTC-61200-031226", -126, 200.0)
    put = OpenPosition(2, "P-BTC-57600-031226", -126, 200.0)
    orders = stop_orders([call, put], amount_usd=1000, slider_pct=10)
    assert [o["side"] for o in orders] == ["buy", "buy"]
    assert [o["_allowed_loss_usd"] for o in orders] == [50.0, 50.0]
    assert float(orders[0]["stop_price"]) == pytest.approx(200 + 50 / 0.126)


def test_bad_inputs_send_nothing():
    pos = OpenPosition(27, "BTCUSD", 100, 60_000)
    with pytest.raises(ValueError):
        stop_orders([pos], 300, 2)
    with pytest.raises(ValueError):
        stop_orders([], 300, 20)
    with pytest.raises(ValueError):
        stop_orders([OpenPosition(9, "DOGEUSD", 10, 1.0)], 300, 20)
    with pytest.raises(ValueError):
        stop_orders([OpenPosition(27, "BTCUSD", 1, 60_000)], 300, 95)


def test_signature_follows_deltas_recipe():
    expected = hmac.new(b"secret", b"POST1700000000/v2/orders{\"a\":1}", hashlib.sha256).hexdigest()
    assert signature("secret", "POST", "1700000000", "/v2/orders", "", '{"a":1}') == expected


def test_a_stop_past_the_liquidation_price_is_flagged():
    long = OpenPosition(27, "BTCUSD", 1, 50_000, liquidation_price=45_000)
    [far] = stop_orders([long], amount_usd=100, slider_pct=20)
    assert far["_beyond_liquidation"] and float(far["stop_price"]) == 30_000
    [near] = stop_orders([long], amount_usd=10, slider_pct=20)
    assert not near["_beyond_liquidation"] and float(near["stop_price"]) == 48_000
    short = OpenPosition(27, "BTCUSD", -1, 50_000, liquidation_price=55_000)
    assert stop_orders([short], 100, 20)[0]["_beyond_liquidation"]
    assert not stop_orders([OpenPosition(27, "BTCUSD", 1, 50_000)], 100, 20)[0]["_beyond_liquidation"]


def _open(id_, price, side="sell", size=1, product_id=27, **kw):
    return {"id": id_, "product_id": product_id, "product_symbol": "BTCUSD", "side": side, "size": size,
            "unfilled_size": size, "stop_order_type": "stop_loss_order", "stop_price": str(price),
            "reduce_only": True, "state": "pending", **kw}


def test_running_twice_never_stacks_two_stops():
    [order] = stop_orders([OpenPosition(27, "BTCUSD", 1, 50_000)], amount_usd=10, slider_pct=20)
    assert plan_changes([order], [])[0]["action"] == "place"
    same = plan_changes([order], [_open(1, 48000)])[0]
    assert same["action"] == "keep" and same["old"][0]["id"] == 1
    moved = plan_changes([order], [_open(2, 47000)])[0]
    assert moved["action"] == "replace" and [o["id"] for o in moved["old"]] == [2]
    doubled = plan_changes([order], [_open(3, 48000), _open(4, 48000)])[0]
    assert doubled["action"] == "replace" and len(doubled["old"]) == 2


def test_stop_delta_moved_closer_is_kept_not_resent():
    [order] = stop_orders([OpenPosition(84, "BTCUSD", 1, 46_888)], amount_usd=10, slider_pct=10)
    assert float(order["stop_price"]) == 45_888
    moved_closer = _open(2182102547, 46191.1, product_id=84)
    marks = {"BTCUSD": 46_856.5}
    assert plan_changes([order], [moved_closer], marks)[0]["action"] == "keep"
    assert plan_changes([order], [moved_closer])[0]["action"] == "replace"
    assert plan_changes([order], [_open(3, 45_000, product_id=84)], marks)[0]["action"] == "replace"
    assert plan_changes([order], [_open(4, 47_000, product_id=84)], marks)[0]["action"] == "replace"
    assert plan_changes([order], [_open(5, 46191.1, product_id=84, size=2)], marks)[0]["action"] == "replace"


def test_short_stop_moved_closer_is_kept():
    [order] = stop_orders([OpenPosition(27, "BTCUSD", -1, 50_000)], amount_usd=10, slider_pct=20)
    assert order["side"] == "buy" and float(order["stop_price"]) == 52_000
    marks = {"BTCUSD": 50_100}
    assert plan_changes([order], [_open(1, 50_850, side="buy")], marks)[0]["action"] == "keep"
    assert plan_changes([order], [_open(2, 53_000, side="buy")], marks)[0]["action"] == "replace"
    assert plan_changes([order], [_open(3, 50_000, side="buy")], marks)[0]["action"] == "replace"


def test_other_orders_are_never_touched():
    [order] = stop_orders([OpenPosition(27, "BTCUSD", 1, 50_000)], amount_usd=10, slider_pct=20)
    others = [_open(5, 48000, side="buy"),
              _open(6, 48000, product_id=99),
              _open(7, 48000, reduce_only=False),
              _open(8, 48000, stop_order_type="take_profit_order"),
              _open(9, 48000, state="closed")]
    assert plan_changes([order], others)[0]["action"] == "place"


def test_how_close_a_stop_is_to_todays_price():
    sell = {"side": "sell", "stop_price": "49791"}
    assert stop_distance(sell, 50_791) == ("ok", 1.97)
    assert stop_distance(sell, 50_000)[0] == "near"
    assert stop_distance(sell, 49_720) == ("passed", -0.14)
    buy = {"side": "buy", "stop_price": "52000"}
    assert stop_distance(buy, 50_000) == ("ok", 4.0)
    assert stop_distance(buy, 52_500)[0] == "passed"
    assert stop_distance(sell, 50_791, near_pct=3)[0] == "near"
    with pytest.raises(ValueError):
        stop_distance(sell, 0)
