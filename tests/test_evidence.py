import numpy as np

from app.evaluation import evidence as ev

DAY = ev.DAY


def test_counts_a_fine_week_followed_by_a_bad_one():
    t = np.arange(40) * DAY + DAY / 2
    r = np.where(np.arange(40) < 30, 1.0, -2.0)
    h = ev.hidden_weeks("TEST A", t, r)
    assert h.trades == 40 and h.days > 0
    assert h.hidden_bad_weeks > 0 and h.worst_next_week_pct <= ev.BAD_WEEK_PCT
    assert h.looked_fine_days >= h.hidden_bad_weeks


def test_a_steady_winner_has_no_hidden_bad_week():
    t = np.arange(40) * DAY
    h = ev.hidden_weeks("TEST B", t, np.full(40, 0.5))
    assert h.hidden_bad_weeks == 0 and h.looked_fine_days == h.days


def test_too_few_trades_is_no_number():
    assert ev.hidden_weeks("TEST C", np.arange(5) * DAY, np.ones(5)) is None


def test_evidence_api(client):
    d = client.get("/evidence").json()
    assert d["strategies_with_hidden_bad_week"] <= d["strategies"]
    assert d["hidden_bad_weeks"] == sum(h["hidden_bad_weeks"] for h in d["per_strategy"])
    assert all(t["returns_7d_pct"] >= 0 for t in d["today"])
    assert "fixed before counting" in d["method"]


def test_card_drawdown_is_the_biggest_fall_in_the_last_week():
    t = np.array([1, 2, 3, 4]) * DAY
    r = np.array([2.0, -3.0, -1.0, 5.0])
    assert ev.card_drawdown(t, r, 4 * DAY) == 4.0
    assert ev.card_drawdown(t, r, 0.5 * DAY) == 0.0


def test_var_uses_only_trades_and_moves_known_that_day():
    ends = np.arange(200) * DAY
    old = (10 * DAY, np.full(200, -50.0))
    new = (300 * DAY, np.full(200, -1.0))
    assert ev.var99_on(150 * DAY, [old, new], ends) == -50.0
    assert ev.var99_on(50 * DAY, [old], ends) is None


def test_backtest_counts_warnings_and_catches():
    t = np.arange(40) * DAY + DAY / 2
    r = np.where(np.arange(40) < 30, 1.0, -2.0)
    ends = np.arange(-200, 40) * DAY
    res = ev.warn_backtest("TEST D", t, r, [(-5 * DAY, np.full(240, -20.0))], ends)
    assert res.scored_days == res.fine_days and res.bad_weeks > 0
    assert res.qh_warned_days == res.scored_days and res.qh_caught == res.bad_weeks


def test_evidence_counts_people(client):
    d = client.get("/evidence").json()
    assert d["hidden_subscribers"] >= 0 and d["hidden_usd"] >= 0 and d["today_subscribers"] >= 0
