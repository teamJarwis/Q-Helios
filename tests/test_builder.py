import numpy as np
import pytest

from app.engines import builder, risk
from app.engines.risk_runner import past_monthly_return

N = 1000
rng = np.random.default_rng(7)
RISKY = rng.normal(0, 3, N); RISKY[:20] = -70.0
MIDDLE = rng.normal(0, 2, N); MIDDLE[:20] = -25.0
CALM = rng.normal(0, 0.5, N)
PATHS = np.vstack([RISKY, MIDDLE, CALM])
MU = np.array([12.0, 5.0, 1.0])


def es(w):
    return risk.var_es((np.asarray(w)[:, None] * PATHS / 100).sum(axis=0), 0.99)[1]


def test_frontier_goes_from_least_risk_to_most_past_return():
    curve = builder.frontier(PATHS, MU, budget=1000, cap=600)
    assert len(curve) >= 3
    for p in curve:
        assert p.amounts.sum() == pytest.approx(1000)
        assert (p.amounts <= 600 + 1e-6).all() and (p.amounts >= 0).all()
    assert all(a.es_99_usd >= b.es_99_usd for a, b in zip(curve, curve[1:]))
    assert all(a.past_return_usd < b.past_return_usd for a, b in zip(curve, curve[1:]))
    assert curve[0].es_99_usd == pytest.approx(builder.measure(PATHS, MU, builder.min_es_weights(PATHS, 1000, 600)).es_99_usd)
    assert curve[-1].amounts[0] == pytest.approx(600) and curve[-1].past_return_usd == pytest.approx(600 * .12 + 400 * .05)


def test_a_risk_limit_is_kept_and_buys_the_most_past_return():
    w = builder.max_return_weights(PATHS, MU, 1000, 600, es_limit_usd=250)
    assert -es(w) <= 250 * 1.01 + 0.5
    best = float(w @ MU)
    for a in range(0, 601, 50):
        for b in range(0, 601, 50):
            c = 1000 - a - b
            if 0 <= c <= 600 and -es([a, b, c]) <= 250:
                assert a * 12 + b * 5 + c * 1 <= best + 1e-6 + 1000 * 0.01 * 12


def test_a_limit_below_the_safest_mix_has_no_answer():
    assert builder.max_return_weights(PATHS, MU, 1000, 600, es_limit_usd=0.01) is None


def test_a_cap_too_small_for_the_budget_has_no_answer():
    assert builder.max_return_weights(PATHS, MU, 1000, 300) is None
    assert builder.frontier(PATHS, MU, 1000, 300) == []


class Leg:
    def __init__(self, opened, closed, roi):
        self.source, self.opened_at, self.closed_at, self.pnl_pct = "published", opened, closed, roi


def test_past_monthly_return_counts_each_trade_once_and_needs_three():
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    t = lambda d, s=0: now - timedelta(days=d, seconds=-s)
    legs = [Leg(t(10), t(9), 2.0), Leg(t(10, 30), t(9), 2.0),
            Leg(t(40), t(39), -1.0), Leg(t(70), t(69), 4.0),
            Leg(t(200), t(199), 50.0)]

    class S: positions = legs
    ret, n = past_monthly_return(S, now=now)
    assert n == 3 and ret == pytest.approx((2 - 1 + 4) / 3)
    class Few: positions = legs[:3]
    assert past_monthly_return(Few, now=now) == (None, 2)


def test_dropping_tiny_amounts_never_breaks_the_cap():
    from app.engines.plans import tidy_amounts
    w = tidy_amounts(np.array([1200.0, 790.0, 10.0]), budget=2000, cap=1200)
    assert w.tolist() == [1200.0, 800.0, 0.0]
    assert w.sum() == pytest.approx(2000)
    w = tidy_amounts(np.array([1200.0, 400.0, 390.0, 10.0]), budget=2000, cap=1200)
    assert w.max() <= 1200 + 1e-9 and w.sum() == pytest.approx(2000) and w[3] == 0
    w = tidy_amounts(np.array([1000.0, 1000.0, 15.0, 5.0]), budget=2020, cap=1000)
    assert w.tolist() == [1000.0, 1000.0, 15.0, 5.0]
    assert tidy_amounts(np.array([500.0, 495.0, 5.0]), budget=1000).sum() == pytest.approx(1000)


def test_leaning_side_uses_the_guess_else_the_recent_futures_trades():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace as NS
    from app.engines.risk_runner import leaning_side

    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    def legs(sides, kind="future"):
        return [NS(source="published", contract_type=kind, side=s, opened_at=t0 + timedelta(hours=k))
                for k, s in enumerate(sides)]
    assert leaning_side(NS(model_side="short", positions=legs(["long"] * 5))) == "short"
    assert leaning_side(NS(model_side=None, positions=legs(["short"] * 7 + ["long"] * 3))) == "short"
    assert leaning_side(NS(model_side=None, positions=legs(["short"] * 12 + ["long"] * 8 + ["short"] * 2))) == "long"
    assert leaning_side(NS(model_side=None, positions=legs(["long", "short"]))) is None
    assert leaning_side(NS(model_side=None, positions=legs(["short"] * 4, kind="call"))) is None
