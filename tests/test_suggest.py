from app.integrations.delta_orders import OpenPosition
from app.integrations.suggest import suggestions

CHART = [(44_800.0 + i * 5, 45_200.0 + i * 5) for i in range(48)]


def test_long_gets_a_stop_under_the_swing_low_and_three_targets():
    p = OpenPosition(84, "BTCUSD", 1, 45_000.0, 40_000.0)
    [s] = suggestions([p], [], {"BTCUSD": 45_100.0}, {"BTCUSD": CHART})
    assert s["side"] == "long" and s["stop_price"] < 44_800 + 23 * 5 and s["stop_price"] == int(s["stop_price"])
    assert s["stop_loss_usd"] < 0 and s["warning"] is None
    assert [t["style"] for t in s["targets"]] == ["short_term", "balanced", "aggressive"]
    assert all(t["price"] > 45_000 and t["gain_usd"] > 0 for t in s["targets"])


def test_short_mirrors_it():
    p = OpenPosition(84, "BTCUSD", -2, 45_000.0, 50_000.0)
    [s] = suggestions([p], [], {"BTCUSD": 44_900.0}, {"BTCUSD": CHART})
    assert s["side"] == "short" and s["stop_price"] > 45_200 and s["lots"] == 2
    assert all(t["price"] < 45_000 for t in s["targets"])


def test_warns_when_the_price_is_already_past_the_stop_or_liquidation_comes_first():
    p = OpenPosition(84, "BTCUSD", 1, 45_000.0, 40_000.0)
    [s] = suggestions([p], [], {"BTCUSD": 40_000.0}, {"BTCUSD": CHART})
    assert "already past" in s["warning"]
    q = OpenPosition(84, "BTCUSD", 1, 45_000.0, 44_900.0)
    [s] = suggestions([q], [], {"BTCUSD": 45_100.0}, {"BTCUSD": CHART})
    assert "liquidate" in s["warning"]


def test_existing_stop_is_shown_and_options_are_skipped():
    p = OpenPosition(84, "BTCUSD", 1, 45_000.0, 40_000.0)
    opt = OpenPosition(99, "C-BTC-50000-171226", 1, 100.0, None)
    held = {"id": 1, "product_symbol": "BTCUSD", "stop_order_type": "stop_loss_order", "reduce_only": True,
            "stop_price": "44100", "side": "sell", "state": "pending"}
    out = suggestions([p, opt], [held], {"BTCUSD": 45_100.0}, {"BTCUSD": CHART})
    assert len(out) == 1 and out[0]["current_stop"] == 44_100.0


def test_too_little_chart_says_so_instead_of_guessing():
    p = OpenPosition(84, "BTCUSD", 1, 45_000.0, 40_000.0)
    [s] = suggestions([p], [], {"BTCUSD": 45_100.0}, {"BTCUSD": CHART[:2]})
    assert s["stop_price"] is None and "No stop worked out" in s["stop_why"] and s["targets"] == []
