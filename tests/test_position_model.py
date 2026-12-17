from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Leg

import numpy as np
import pytest

from app.engines import crash_test as ct
from app.ml.position_model import (
    Sample, direction_of, fit_and_score, market_features, score_direction, split, strike_width,
)

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def candles(n=24 * 30, seed=3):
    rng = np.random.default_rng(seed)
    times = np.array([ct.to_epoch_seconds(START + timedelta(hours=h)) for h in range(n)])
    return times, 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))


def test_features_never_see_the_future():
    times, closes = candles()
    at = START + timedelta(days=10, minutes=30)
    before = market_features(times, closes, at)
    changed = closes.copy()
    changed[24 * 10:] *= 3
    assert market_features(times, changed, at) == before
    assert before["hour"] == 0 and before["spot"] == pytest.approx(closes[24 * 10 - 1])


def test_no_features_without_a_week_of_prices():
    times, closes = candles()
    assert market_features(times, closes, START + timedelta(days=3)) is None


def test_targets():
    assert direction_of([Leg(contract_type="future", side="long")]) == 1
    assert direction_of([Leg(contract_type="future", side="short")]) == 0
    assert direction_of([Leg(contract_type="future", side="long"), Leg(contract_type="future", side="short")]) is None
    strangle = [Leg(contract_type="call", strike=105), Leg(contract_type="put", strike=97)]
    assert strike_width(strangle, 100) == pytest.approx(4.0)
    assert strike_width(strangle[:1], 100) is None


def sample(i, target, previous, **feats):
    base = dict(hour=0, weekday=0, ret_1h=0, ret_4h=0, ret_24h=0, ret_7d=0, vol_24h=1, pos_24h=0.5)
    return Sample("TEST", START + timedelta(days=i), target, previous, {**base, **feats})


def test_split_keeps_the_newest_for_testing():
    older, newer = split([sample(i, 1, 1) for i in (5, 1, 9, 3, 7, 0, 2, 4, 6, 8)])
    assert max(s.opened_at for s in older) < min(s.opened_at for s in newer)
    assert len(newer) == 3


def test_must_beat_every_simple_guess():
    test = [sample(i, i % 2, 1 - i % 2) for i in range(10)]
    perfect_flip = score_direction("TEST", test, [s.target for s in test][:9] + [0.5], 20, 1.0)
    assert perfect_flip.flip_guess == 100 and not perfect_flip.usable


def test_learns_a_real_pattern():
    rng = np.random.default_rng(0)
    samples, previous = [], 1.0
    for i in range(300):
        move = float(rng.normal())
        target = float(move > 0)
        samples.append(sample(i, target, previous, ret_4h=move))
        previous = target
    score = fit_and_score({"TEST": samples}, "long/short")[0]
    assert score.model > 90 and score.usable



import math

from app.ml.position_model import StrategyScore, choose_sizes, score_size, size_error_pct, trade_size


def test_trade_size_is_the_median_leg_size():
    assert trade_size([Leg(quantity_lots=125), Leg(quantity_lots=125)]) == 125
    assert trade_size([Leg(quantity_lots=10), Leg(quantity_lots=20), Leg(quantity_lots=90)]) == 20
    assert trade_size([Leg(quantity_lots=10), Leg(quantity_lots=None)]) is None
    assert trade_size([]) is None


def test_size_error_is_a_percent_of_the_real_size():
    assert size_error_pct([math.log(110)], [math.log(100)]) == pytest.approx(10)
    assert size_error_pct([math.log(50)], [math.log(100)]) == pytest.approx(50)


def sized(n, sizes):
    out = []
    for i in range(1, n):
        out.append(Sample("TEST", START + timedelta(hours=i), math.log(sizes[i]), math.log(sizes[i - 1]),
                          {f: 0.0 for f in ("hour", "weekday", "ret_1h", "ret_4h", "ret_24h", "ret_7d",
                                            "vol_24h", "pos_24h")}))
    return out


def test_slowly_growing_sizes_are_best_guessed_by_the_last_trade():
    sizes = [100 * 1.01 ** i for i in range(60)]
    samples = {"TEST": sized(60, sizes)}
    score = fit_and_score(samples, "size (lots)")[0]
    assert score.task == "size (lots)" and score.last_trade_guess == pytest.approx(1.0, abs=0.05)
    assert score.most_common_guess > 10
    lots, method, error = choose_sizes([score], samples, {}, {"TEST": math.log(sizes[-1])})["TEST"]
    assert method == "last trade" and lots == pytest.approx(sizes[-1]) and error == score.last_trade_guess


def test_too_few_newer_trades_give_no_size():
    score = StrategyScore("TEST", "size (lots)", 20, 5, 1.0, 1.0, 1.0, None, False)
    assert choose_sizes([score], {"TEST": sized(30, [100.0] * 30)}, {}, {"TEST": math.log(100)}) == {}


def test_score_size_is_usable_only_when_it_beats_both_simple_guesses():
    test = sized(15, [100.0] * 15)
    assert not score_size("TEST", test, [math.log(100)] * 14, 30, math.log(100)).usable
