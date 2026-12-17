import numpy as np
import pytest

from app.engines import risk
from app.engines.plans import make_plans, min_es_weights

N = 1000
rng = np.random.default_rng(5)
CRASHY = rng.normal(0, 2, N)
CRASHY[:20] = -60.0
HEDGE = rng.normal(0, 2, N)
HEDGE[:20] = 30.0
CALM = rng.normal(0, 1, N)


def test_min_es_finds_the_hedge():
    paths = np.vstack([CRASHY, HEDGE])
    w = min_es_weights(paths, budget=1000, cap=1000)
    assert w.sum() == pytest.approx(1000)
    es = lambda a: risk.var_es((np.array(a)[:, None] * paths / 100).sum(axis=0), 0.99)[1]
    best = es(w)
    assert all(best >= es([x, 1000 - x]) - 1e-6 for x in range(0, 1001, 10))
    assert 250 < w[0] < 450
    assert best > -60 and es([1000, 0]) < -550


def test_cap_is_respected():
    w = min_es_weights(np.vstack([CRASHY, CALM]), budget=1000, cap=600)
    assert w.max() <= 600 + 1e-6
    assert min_es_weights(np.vstack([CRASHY, CALM]), budget=1000, cap=400) is None


def test_plans_are_measured_and_sorted():
    plans = make_plans([1, 2, 3], np.vstack([CRASHY, CALM, HEDGE]), [500, 500], [None, None],
                       [2.0, 0.5, 1.0], held=2, max_share_pct=60)
    current = plans[0]
    assert current.kind == "current" and current.es_99_change_usd == 0
    kinds = {p.kind for p in plans}
    assert {"stop_loss", "safer_mix", "wider_mix", "leave_out"} <= kinds
    rest = [p.es_99_usd for p in plans[1:]]
    assert rest == sorted(rest, reverse=True)
    stop10 = next(p for p in plans if p.title.startswith("A 10%"))
    assert stop10.es_99_usd >= -0.10 * 1000 - 1e-6
    wider = next(p for p in plans if p.kind == "wider_mix")
    assert 3 in wider.amounts and "you don't hold now" in wider.notes[0]
    assert current.past_trade_roi_pct == pytest.approx(1.25)
    leave = next(p for p in plans if p.title == "Without strategy 1")
    assert leave.amounts == {2: 500.0}


def test_tighter_existing_stop_is_kept():
    plans = make_plans([1], CRASHY[None, :], [1000], [15.0], [None], held=1)
    titles = [p.title for p in plans]
    assert "A 10% stop-loss on every holding" in titles
    assert "A 20% stop-loss on every holding" not in titles
