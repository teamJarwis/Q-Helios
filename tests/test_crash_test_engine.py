from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.engines.crash_test import (
    LegInput,
    MissingDataError,
    ScenarioInput,
    build_legs,
    find_near_misses,
    interval_arrays,
    run_scenarios,
)

UTC = timezone.utc
OPENED = datetime(2026, 11, 27, 12, tzinfo=UTC)
EXPIRY = datetime(2026, 11, 28, 12, tzinfo=UTC)

STRANGLE = [
    LegInput("BTC", "call", "short", lots=125, strike=60400, expiry=EXPIRY, entry_price=120),
    LegInput("BTC", "put", "short", lots=125, strike=58600, expiry=EXPIRY, entry_price=120),
]
SPOT = {"BTC": 59500.0}
VOL = {"BTC": 0.5}


def scenario(i, move, asset="BTC", hours=24):
    return ScenarioInput(id=i, name=f"{asset} {move:+}%", shocks={asset: move}, horizon_hours=hours)


def test_reproduces_the_slide_numbers():
    legs = build_legs(STRANGLE, OPENED, SPOT, VOL)
    results = run_scenarios(legs, [scenario(1, 5), scenario(2, 10)], SPOT, VOL,
                            capital_usd=1000, method="expiry")
    assert results[0].loss_pct == pytest.approx(-23, abs=0.5)
    assert results[1].loss_pct == pytest.approx(-60, abs=0.5)


def test_a_strangle_loses_on_big_moves_both_ways():
    legs = build_legs(STRANGLE, OPENED, SPOT, VOL)
    up, down = run_scenarios(legs, [scenario(1, 10), scenario(2, -10)], SPOT, VOL, 1000)
    assert up.loss_pct == pytest.approx(down.loss_pct, abs=0.01)


def test_small_move_keeps_the_premium():
    legs = build_legs(STRANGLE, OPENED, SPOT, VOL)
    [result] = run_scenarios(legs, [scenario(1, 0.5)], SPOT, VOL, 1000)
    assert result.loss_pct == pytest.approx(3.0)


def test_range_brackets_the_estimate():
    legs = build_legs(STRANGLE, OPENED, SPOT, VOL)
    [r] = run_scenarios(legs, [scenario(1, 10)], SPOT, VOL, 1000)
    assert r.loss_low_pct < r.loss_pct < r.loss_high_pct
    assert r.loss_low_pct == pytest.approx(-75.0, abs=0.01)
    assert r.loss_high_pct == pytest.approx(-45.25, abs=0.01)


def test_scenario_that_moves_another_asset_does_nothing():
    legs = build_legs(STRANGLE, OPENED, SPOT, VOL)
    [r] = run_scenarios(legs, [scenario(1, -10, asset="ETH")], SPOT, VOL, 1000)
    assert r.loss_pct == pytest.approx(3.0)


def test_horizon_method_reprices_before_expiry():
    expiry_in_a_week = OPENED + timedelta(days=7)
    legs_in = [LegInput("BTC", "call", "short", 125, 60400, expiry_in_a_week, 600)]
    legs = build_legs(legs_in, OPENED, SPOT, VOL)
    [r] = run_scenarios(legs, [scenario(1, 10)], SPOT, VOL, 1000, method="horizon")
    assert r.pnl_usd < -(5050 - 600) * 0.125


def test_future_is_linear():
    legs = build_legs([LegInput("BTC", "future", "long", lots=1000, entry_price=59500)],
                      OPENED, SPOT, VOL)
    [r] = run_scenarios(legs, [scenario(1, -10)], SPOT, VOL, 1000)
    assert r.pnl_usd == pytest.approx(-5950 * 1.0)


def test_missing_data_is_refused():
    with pytest.raises(MissingDataError):
        build_legs([], OPENED, SPOT, VOL)
    with pytest.raises(MissingDataError):
        build_legs(STRANGLE, OPENED, {}, VOL)
    with pytest.raises(MissingDataError):
        build_legs([LegInput("QHTEST", "future", "long", 1)], OPENED, {"QHTEST": 2.0}, {})


def test_many_scenarios_at_once_is_fast():
    import time
    legs = build_legs(STRANGLE * 25, OPENED, SPOT, VOL)
    many = [scenario(i, m) for i, m in enumerate(np.linspace(-30, 30, 500))]
    start = time.perf_counter()
    results = run_scenarios(legs, many, SPOT, VOL, 1000, method="horizon")
    assert len(results) == 500
    assert (time.perf_counter() - start) * 1000 < 250



def hourly_prices(n=24 * 30):
    start = datetime(2026, 11, 1, tzinfo=UTC)
    times = np.array([int((start + timedelta(hours=h)).timestamp()) for h in range(n)])
    close = np.full(n, 100.0)
    return start, times, close


def test_counts_a_move_while_out_of_the_market():
    start, times, close = hourly_prices()
    close[100:] = 111.0
    result = find_near_misses(times, close.copy(), close.copy(), close, 10, 24, in_market=[])
    assert result.total_moves == 1
    assert len(result.events) == 1
    assert result.events[0].move_pct == pytest.approx(11.0)


def test_move_while_in_the_market_is_not_a_near_miss():
    start, times, close = hourly_prices()
    close[100:] = 111.0
    covering = [(start + timedelta(hours=70), start + timedelta(hours=120))]
    result = find_near_misses(times, close.copy(), close.copy(), close, 10, 24, covering)
    assert result.total_moves == 1
    assert result.events == []


def test_long_stretch_is_one_event_dated_at_its_biggest_move():
    start, times, close = hourly_prices()
    close[100:124] = np.linspace(100, 89, 24)
    close[124:135] = 95.0
    close[135:159] = np.linspace(95, 75, 24)
    close[159:] = 75.0
    result = find_near_misses(times, close.copy(), close.copy(), close, -10, 24, in_market=[])
    assert result.total_moves == 1
    [event] = result.events
    assert event.move_pct == pytest.approx(-21.05, abs=0.1)
    assert event.at == start + timedelta(hours=134)


def test_in_market_during_part_of_the_stretch_is_not_a_near_miss():
    start, times, close = hourly_prices()
    close[100:] = 111.0
    covering = [(start + timedelta(hours=95), start + timedelta(hours=98))]
    result = find_near_misses(times, close.copy(), close.copy(), close, 10, 24, covering)
    assert result.events == []


def test_down_moves_and_small_moves():
    start, times, close = hourly_prices()
    close[200:] = 93.0
    low = close.copy()
    assert len(find_near_misses(times, close, low, close, -5, 24, []).events) == 1
    assert find_near_misses(times, close, low, close, -10, 24, []).events == []
    assert find_near_misses(times, close, low, close, 5, 24, []).events == []


def test_interval_arrays_give_the_same_near_misses_as_pairs():
    start, times, close = hourly_prices()
    close[100:] = 111.0
    close[400:] = 125.0
    pairs = [(start + timedelta(hours=70), start + timedelta(hours=120)),
             (start + timedelta(hours=600), None)]
    opens, closes = interval_arrays(pairs)
    assert closes[1] == np.iinfo(np.int64).max
    as_pairs = find_near_misses(times, close.copy(), close.copy(), close, 10, 24, pairs)
    as_arrays = find_near_misses(times, close.copy(), close.copy(), close, 10, 24, (opens, closes))
    assert as_pairs == as_arrays
    assert as_arrays.total_moves == 2 and len(as_arrays.events) == 1
