from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.engines import crash_test as ct
from app.evaluation.check_accuracy import (
    TradeCheck, choose_method, learn_margin_share, price_at, split_and_score, summary,
)

START = datetime(2026, 11, 1, tzinfo=timezone.utc)


def trade(day, predicted_usd, roi, notional=1000.0, low=None, high=None):
    return TradeCheck(
        strategy="TEST", opened_at=START + timedelta(days=day), closed_at=START + timedelta(days=day, hours=5),
        hours=5, move_pct=1.0, method="expiry", notional_usd=notional,
        predicted_usd=predicted_usd, low_usd=predicted_usd if low is None else low,
        high_usd=predicted_usd if high is None else high, actual_roi_pct=roi,
    )


def test_price_at_uses_the_last_finished_candle():
    times = np.array([ct.to_epoch_seconds(START + timedelta(hours=h)) for h in range(5)])
    closes = np.array([10.0, 11.0, 12.0, 13.0, 14.0])
    assert price_at(times, closes, START + timedelta(hours=2, minutes=30)) == 11.0
    assert price_at(times, closes, START + timedelta(minutes=30)) is None
    assert price_at(times, closes, START + timedelta(days=3)) is None


def test_choose_method():
    expiry = START + timedelta(hours=12)
    option = ct.LegInput("BTC", "call", "short", 1, strike=100, expiry=expiry)
    future = ct.LegInput("BTC", "future", "long", 1)
    assert choose_method([option], expiry) == "expiry"
    assert choose_method([option], expiry - timedelta(hours=3)) == "horizon"
    assert choose_method([future], expiry) == "expiry"


def test_margin_share_ignores_tiny_and_disagreeing_trades():
    trades = [trade(0, 5.0, 5.0), trade(1, -3.0, -3.0), trade(2, 2.0, 2.0),
              trade(3, 4.0, -1.0),
              trade(4, 0.01, 0.1)]
    assert learn_margin_share(trades) == pytest.approx(0.1)
    assert learn_margin_share(trades[:2]) is None


def test_learns_on_older_trades_and_scores_newer_ones():
    older = [trade(d, 5.0, 5.0) for d in range(4)]
    newer = [trade(10, 2.0, 2.1, low=1.5, high=2.5),
             trade(11, -4.0, -9.0, low=-5.0, high=-3.0),
             trade(12, 1.0, -2.0, low=0.5, high=1.5),
             trade(13, 0.0, 0.0)]
    tested = split_and_score(newer + older)
    assert [t.role for t in tested] == ["test"] * 4
    assert all(t.role == "learn" for t in older)
    assert tested[0].predicted_roi_pct == pytest.approx(2.0)
    s = summary(tested)
    assert s["trades"] == 4
    assert s["in_range_pct"] == 50.0
    assert s["direction_right_pct"] == 75.0


def test_no_score_without_enough_history():
    assert split_and_score([trade(0, 5.0, 5.0), trade(1, 5.0, 5.0)]) == []
    assert summary([]) == {"trades": 0}



from app.evaluation.check_accuracy import calibration_band, minute_price


def test_minute_price_is_the_candle_finished_by_then():
    t0 = ct.to_epoch_seconds(START)
    minutes = {t0 + 60 * k: 100.0 + k for k in range(10)}
    assert minute_price(minutes, START + timedelta(minutes=5, seconds=30)) == 104.0
    assert minute_price(minutes, START + timedelta(minutes=5)) == 104.0
    assert minute_price(minutes, START + timedelta(hours=3)) is None
    assert minute_price(None, START) is None


def test_calibration_band_is_the_middle_80_percent_of_older_misses():
    learn = []
    for k in range(11):
        t = trade(k, 10.0, 10.0 + (k - 5))
        t.predicted_roi_pct = 10.0
        learn.append(t)
    lo, hi = calibration_band(learn)
    assert lo == pytest.approx(-4) and hi == pytest.approx(4)
    assert calibration_band(learn[:2]) is None


def test_calibrated_range_is_learned_on_older_trades_only():
    older = [trade(d, 10.0, roi) for d, roi in enumerate([10, 8, 12, 9, 11, 10, 9.5, 10.5, 8.5, 11.5])]
    newer = [trade(20 + d, 10.0, roi) for d, roi in enumerate([10, 30, 9, 11, 10.5, 9.5, 10, 11.5, 8.5, 10])]
    tested = split_and_score(older + newer)
    assert {t.role for t in tested} == {"test"} and len(tested) == 10
    first = tested[0]
    assert first.calibrated_low_pct < first.predicted_roi_pct < first.calibrated_high_pct
    s = summary(tested)
    assert s["in_calibrated_pct"] == 90.0
    assert s["minute_prices_pct"] == 0.0



from app.evaluation.check_accuracy import RECENT, recent_share


def test_recent_share_follows_a_drifting_margin():
    trades = [trade(d, 5.0, 5.0) for d in range(10)] + [trade(10 + d, 5.0, 2.5) for d in range(10)]
    assert recent_share(trades[-1], trades) == pytest.approx(0.2)
    assert recent_share(trades[10], trades) == pytest.approx(0.1)
    assert recent_share(trades[1], trades) is None
    late = trade(25, 5.0, 2.5)
    late.closed_at = trades[-1].opened_at + timedelta(hours=1)
    assert recent_share(trades[-1], trades[:10] + [late]) == pytest.approx(0.1)


def test_scoring_uses_the_recent_share():
    trades = [trade(d, 5.0, 5.0) for d in range(10)] + [trade(10 + d, 5.0, 2.5) for d in range(RECENT + 10)]
    tested = split_and_score(trades)
    assert tested[-1].predicted_roi_pct == pytest.approx(2.5)
    assert summary(tested[-5:])["in_range_pct"] == 100.0



from types import SimpleNamespace

from app.evaluation.check_accuracy import check_strategy


class FakeCache:

    def __init__(self, iv_open, iv_close):
        self.iv_open, self.iv_close = iv_open, iv_close

    def history(self, asset, days):
        times = np.array([ct.to_epoch_seconds(START + timedelta(hours=h)) for h in range(48)])
        closes = np.full(48, 50_000.0)
        return times, closes, closes, closes

    def iv_at(self, asset, at):
        return self.iv_open if at < START + timedelta(hours=6) else self.iv_close


def short_call_closed_early():
    leg = SimpleNamespace(
        source="published", opened_at=START + timedelta(hours=2), closed_at=START + timedelta(hours=8),
        pnl_pct=-1.0, underlying="BTC", contract_type="call", side="short", quantity_lots=10,
        strike=51_000.0, expiry=START + timedelta(hours=20), entry_price=200.0)
    return SimpleNamespace(name="TEST short call", underlying="BTC", positions=[leg])


def test_option_closed_early_is_repriced_with_the_real_volatility_at_the_close():
    flat = check_strategy(short_call_closed_early(), FakeCache(40.0, 40.0))[0]
    spike = check_strategy(short_call_closed_early(), FakeCache(40.0, 80.0))[0]
    assert flat.method == spike.method == "horizon"
    assert spike.predicted_usd < flat.predicted_usd
