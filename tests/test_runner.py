from datetime import datetime, timedelta, timezone

from app.database.models import Position
from app.engines.runner import pick_legs

T = datetime(2026, 11, 27, 17, 45, tzinfo=timezone.utc)


def leg(symbol, opened, closed=True):
    return Position(symbol=symbol, underlying="BTC", contract_type="put", side="short",
                    quantity_lots=125, opened_at=opened, source="published",
                    closed_at=opened + timedelta(hours=18) if closed else None)


def test_latest_trade_keeps_legs_opened_moments_apart():
    put = leg("P-BTC-58600-281126", T + timedelta(microseconds=862091))
    call = leg("C-BTC-60400-281126", T + timedelta(microseconds=829709))
    older = leg("P-BTC-57600-261126", T - timedelta(days=2))
    legs, label, ref_time = pick_legs([older, put, call])
    assert {p.symbol for p in legs} == {put.symbol, call.symbol}
    assert ref_time == call.opened_at
    assert label == "its latest trade (27 Nov 2026)"


def test_open_positions_win_over_closed_trades():
    open_leg = leg("BTCUSD", T - timedelta(days=5), closed=False)
    legs, label, ref_time = pick_legs([leg("P-BTC-58600-281126", T), open_leg])
    assert legs == [open_leg] and label == "its open positions" and ref_time is None



from app.engines.runner import near_miss_hours, typical_holding_hours


def held_for(hours):
    return Position(symbol="BTCUSD", underlying="BTC", contract_type="future", side="long",
                    quantity_lots=1, source="published",
                    opened_at=T, closed_at=T + timedelta(hours=hours))


def test_typical_holding_hours_is_the_median():
    assert typical_holding_hours([held_for(1), held_for(2), held_for(30)]) == 2
    assert typical_holding_hours([held_for(1), held_for(2)]) == 1.5
    still_open = leg("BTCUSD", T, closed=False)
    assert typical_holding_hours([still_open]) is None


def test_near_miss_hours_uses_holding_time_when_shorter():
    assert near_miss_hours(24, 1.3) == 2
    assert near_miss_hours(24, 0.4) == 1
    assert near_miss_hours(24, 17.8) == 18
    assert near_miss_hours(24, 72) == 24
    assert near_miss_hours(24, None) == 24


def test_format_price_keeps_small_prices_readable():
    from app.engines.runner import format_price
    assert format_price(59686.4) == "59,686"
    assert format_price(60.853) == "60.85"
    assert format_price(0.78398) == "0.784"



import numpy as np

from app.engines import runner
from app.engines.runner import _Raw, merge_tail


def raw(times, close, iv=None):
    t = np.array(times, dtype=np.int64)
    c = np.array(close, dtype=float)
    return _Raw(t, c.copy(), c.copy(), c, np.array(iv if iv is not None else [np.nan] * len(t), dtype=float))


def test_merge_tail_replaces_everything_from_the_tail_start():
    cached = raw([0, 10, 20, 30], [1, 2, 3, 4], iv=[np.nan, 50, np.nan, 60])
    tail = raw([20, 40], [9, 8], iv=[70, np.nan])
    merged = merge_tail(cached, tail, tail_start=20, since=10)
    assert merged.times.tolist() == [10, 20, 40]
    assert merged.close.tolist() == [2, 9, 8]
    series = merged.series()
    assert series.iv_times.tolist() == [10, 20] and series.iv.tolist() == [50, 70]


def test_merge_tail_with_nothing_new_keeps_the_older_part():
    merged = merge_tail(raw([0, 10, 20], [1, 2, 3]), None, tail_start=20, since=0)
    assert merged.times.tolist() == [0, 10]


def test_series_fills_a_missing_high_or_low_with_the_close():
    r = _Raw(np.array([0]), np.array([np.nan]), np.array([np.nan]), np.array([5.0]), np.array([np.nan]))
    s = r.series()
    assert s.high.tolist() == [5.0] and s.low.tolist() == [5.0] and len(s.iv) == 0


def test_saving_candles_forgets_reused_prices(client):
    runner._SHARED[("1h", "QHTEST")] = "stale"
    response = client.post("/market-data/bulk", json={"candles": [
        {"symbol": "QHTESTUSD", "interval": "1h", "observed_at": "2026-11-01T00:00:00Z", "close": 1.0}]})
    assert response.status_code in (200, 201), response.text
    assert runner._SHARED == {}



from app.database.models import Strategy
from app.engines.runner import RunSettings, scaled_copy, select_trades


def test_scaled_copy_never_changes_the_stored_legs():
    put = leg("P-BTC-58600-281126", T)
    copies = scaled_copy([put], 2.0)
    assert float(copies[0].quantity_lots) == 250 and float(put.quantity_lots) == 125
    assert copies[0] is not put and copies[0].symbol == put.symbol


def strangles(sizes):
    legs = []
    for k, size in enumerate(sizes):
        opened = T - timedelta(days=2 * k)
        for symbol in ("P-BTC-58600-281126", "C-BTC-60400-281126"):
            p = leg(symbol, opened)
            p.quantity_lots = size
            legs.append(p)
    return legs


def test_trades_are_tested_at_the_guessed_size():
    strategy = Strategy(name="TEST", model_size_lots=200, model_size_method="last trade", model_size_error_pct=2)
    strategy.positions = strangles([100, 50, 100])
    trades, is_open, note = select_trades(strategy, RunSettings(trades_to_test=3))
    assert not is_open and len(trades) == 3
    assert {float(p.quantity_lots) for t in trades for p in t} == {200.0}
    assert {float(p.quantity_lots) for p in strategy.positions} == {100.0, 50.0}
    assert "about 200 lots (the size of its latest trade, typically 2% off" in note
    same, _, plain = select_trades(strategy, RunSettings(trades_to_test=3, use_position_model=False))
    assert {float(p.quantity_lots) for t in same for p in t} == {100.0, 50.0} and plain == ""
