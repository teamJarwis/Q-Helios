import numpy as np

from app.engines import premium


def make(n, warned_lose, other_lose, name="TEST S"):
    out = []
    for i in range(n):
        w = i % 2 == 0
        lose = (i // 2) % 10 < (warned_lose if w else other_lose)
        out.append(premium.SoldTrade(name, float(i), -1.0 if lose else 1.0, 40.0 if w else 80.0, 60.0))
    return out


def test_realised_vol_units():
    closes = 100 * np.exp(np.cumsum(np.r_[0, np.tile([0.01, -0.01], 12)]))
    assert abs(premium.realised_vol(closes) - 0.01 * np.sqrt(8760) * 100) < 1e-6
    assert premium.realised_vol(closes[:10]) is None


def test_clear_signal_passes():
    r = premium.evaluate(make(200, 9, 2))
    assert r.has_enough_data and r.lost_pct_warned == 90.0 and r.lost_pct_otherwise == 20.0
    assert r.luck_p < premium.ALPHA and r.passes


def test_no_signal_fails():
    r = premium.evaluate(make(200, 5, 5))
    assert r.gap_pts == 0.0 and not r.passes


def test_too_few_is_no_number():
    r = premium.evaluate(make(30, 9, 2))
    assert not r.has_enough_data and r.luck_p is None and not r.passes
