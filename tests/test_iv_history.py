from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.data_sources.iv_history import choose_options, implied_vol, symbol
from app.engines.pricing import option_price

UTC = timezone.utc


def test_implied_vol_gives_back_the_volatility_a_price_came_from():
    spot, strike, t = 60_000.0, np.array([58_000.0, 60_000.0, 62_000.0]), 2 / 365
    for vol in (0.3, 0.8, 1.5):
        for is_call in (True, False):
            price = option_price(spot, strike, t, vol, is_call)
            assert implied_vol(price, spot, strike, t, is_call) == pytest.approx(vol, abs=1e-6)


def test_impossible_prices_give_no_number():
    vols = implied_vol(np.array([500.0, 70_000.0, 100.0]), 60_000.0, 59_000.0, np.array([1 / 365, 1 / 365, 0.0]), True)
    assert np.isnan(vols).all()


def hours(start, n):
    return np.array([int((start + timedelta(hours=h)).timestamp()) for h in range(n)])


def test_choose_options_uses_the_nearest_expiry_at_least_a_day_away():
    start = datetime(2026, 11, 1, 0, tzinfo=UTC)
    day1, day2 = datetime(2026, 11, 2, 12, tzinfo=UTC), datetime(2026, 11, 3, 12, tzinfo=UTC)
    strikes = {day1: [59_000.0, 60_000.0, 61_000.0], day2: [59_000.0, 60_000.0, 61_000.0]}
    picks = choose_options(hours(start, 14), np.full(14, 60_100.0), strikes, max_gap_pct=0)
    assert picks[0] == (day1, 60_000.0)
    assert picks[11] == (day1, 60_000.0)
    assert picks[12] == (day2, 60_000.0)
    late = choose_options(hours(datetime(2026, 11, 3, 0, tzinfo=UTC), 1), np.array([60_000.0]), strikes)
    assert late == [None]


def test_choose_options_keeps_a_strike_while_it_stays_close():
    start = datetime(2026, 11, 1, 0, tzinfo=UTC)
    expiry = datetime(2026, 11, 5, 12, tzinfo=UTC)
    strikes = {expiry: [float(k) for k in range(58_000, 62_001, 200)]}
    prices = np.array([60_000.0, 60_300.0, 60_550.0, 60_700.0])
    kept = choose_options(hours(start, 4), prices, strikes, max_gap_pct=1.0)
    assert [k for _, k in kept] == [60_000.0, 60_000.0, 60_000.0, 60_600.0]
    closest = choose_options(hours(start, 4), prices, strikes, max_gap_pct=0)
    assert [k for _, k in closest] == [60_000.0, 60_200.0, 60_600.0, 60_600.0]


def test_symbol_matches_deltas_names():
    assert symbol("C", "BTC", 61_200.0, datetime(2026, 12, 3, 12, tzinfo=UTC)) == "C-BTC-61200-031226"
    assert symbol("P", "ETH", 1410.0, datetime(2026, 12, 8, 12, tzinfo=UTC)) == "P-ETH-1410-081226"
