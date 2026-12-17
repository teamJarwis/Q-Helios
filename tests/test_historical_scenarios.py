from datetime import datetime, timedelta, timezone

import numpy as np

from app.data_sources.historical_scenarios import pick_big_days, to_scenario

START = datetime(2026, 11, 1, tzinfo=timezone.utc)


def series(n=120):
    times = [START + timedelta(hours=h) for h in range(n)]
    btc = np.full(n, 100.0)
    btc[30:] = 80.0
    btc[90:] = 92.0
    eth = btc * 0.5
    gold = np.full(n, 50.0)
    return times, {"BTC": btc, "ETH": eth, "XAUT": gold}


def test_finds_the_fall_and_the_rise_with_every_coin():
    times, closes = series()
    falls_then_rises = pick_big_days(times, closes, per_direction=1, min_gap_days=1)
    fall, rise = falls_then_rises
    assert fall["shocks"] == {"BTC": -20.0, "ETH": -20.0, "XAUT": 0.0}
    assert rise["shocks"]["BTC"] == 15.0
    assert fall["end"] - fall["start"] == timedelta(hours=24)


def test_chosen_days_dont_overlap():
    times, closes = series()
    days = pick_big_days(times, closes, per_direction=3, min_gap_days=1)
    starts = sorted(d["start"] for d in days)
    assert all(b - a >= timedelta(hours=24) for a, b in zip(starts, starts[1:]))
    assert len(days) == 2


def test_to_scenario_is_a_valid_historical_scenario():
    times, closes = series()
    fall = pick_big_days(times, closes, per_direction=1, min_gap_days=1)[0]
    data = to_scenario(fall)
    assert data["kind"] == "historical" and data["horizon_hours"] == 24
    assert data["name"] == f"Real day {fall['end']:%d %b %Y}: BTC −20.0%"
    assert data["historical_date"] == fall["end"].date()
    assert "ETH -20.0%" in data["description"]


def test_not_enough_data():
    times, closes = series(10)
    assert pick_big_days(times, closes) == []


def test_one_rough_week_gives_one_scenario():
    times, closes = series()
    days = pick_big_days(times, closes, per_direction=3)
    assert len(days) == 1 and days[0]["shocks"]["BTC"] == -20.0


def test_volatility_only_when_known():
    times, closes = series()
    day = pick_big_days(times, closes, per_direction=1, min_gap_days=1)[0]
    unknown = to_scenario(day)
    assert "IV" not in unknown["shocks"] and "isn't known" in unknown["description"]
    known = to_scenario({**day, "iv_change": 35.0})
    assert known["shocks"]["IV"] == 35.0 and "changed +35.0%" in known["description"]
