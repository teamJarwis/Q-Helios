import numpy as np
import pytest

from app.engines.portfolio import analyse

SCENARIOS = [1, 2, 3, 4]
NAMES = ["BTC +10%", "BTC −10%", "ETH +10%", "ETH −10%"]

BTC_STRANGLE = [-60, -60, 3, 3]
ETH_STRANGLE = [-55, -55, -58, -58]
BTC_LONG = [20, -20, 0, 0]


def run(rows, amounts, candidate=None, threshold=10):
    ids = list(range(101, 101 + len(rows)))
    names = [f"S{i}" for i in ids]
    return analyse(ids, names, amounts, np.array(rows, dtype=float),
                   SCENARIOS, NAMES, threshold, candidate)


def test_portfolio_adds_up_in_usd():
    report = run([BTC_STRANGLE, BTC_LONG], [300, 700])
    assert report.pnl_usd[0] == pytest.approx(-40)
    assert report.worst_scenario_id == 2
    assert report.worst_pnl_usd == pytest.approx(-320)
    assert report.pnl_pct[1] == pytest.approx(-32)


def test_twins_trigger_fall_together_warning():
    report = run([BTC_STRANGLE, ETH_STRANGLE], [300, 300], candidate=1)
    assert len(report.fall_together) == 1
    assert report.fall_together[0].scenario_ids == [1, 2]
    assert "would both lose" in report.candidate_warning


def test_different_strategies_dont_trigger_a_warning():
    report = run([BTC_STRANGLE, [5, 5, 5, -15]], [300, 300], candidate=1)
    assert report.fall_together == []
    assert report.candidate_warning is None


def test_diversification_ratio():
    together = run([BTC_STRANGLE, BTC_STRANGLE], [100, 100])
    apart = run([[-50, 0, 0, 0], [0, -50, 0, 0]], [100, 100])
    assert together.diversification_ratio == pytest.approx(1.0)
    assert apart.diversification_ratio == pytest.approx(0.5)


def test_strategy_without_data_is_reported_not_guessed():
    report = run([BTC_STRANGLE, [np.nan] * 4], [300, 300], candidate=1)
    assert 102 not in report.strategy_worst_pct
    assert "isn't enough data" in report.candidate_warning
    assert report.pnl_pct[0] == pytest.approx(-60)


def test_fall_together_pairs_are_ranked_and_limited():
    import numpy as np

    from app.engines.portfolio import analyse

    loss = np.array([[-90.0], [-50.0], [-30.0], [-25.0]])
    report = analyse([1, 2, 3, 4], ["A", "B", "C", "D"], [100, 100, 100, 100], loss,
                     [7], ["Crash"], threshold_pct=20, max_pairs=2)
    assert report.fall_together_total == 6
    assert [(p.strategy_a, p.strategy_b) for p in report.fall_together] == [(1, 2), (1, 3)]
    assert report.fall_together[0].together_usd == -140
    assert "Together that's about $140" in report.fall_together[0].message


def test_small_losses_are_not_a_warning():
    import numpy as np

    from app.engines.portfolio import analyse

    loss = np.array([[-15.0], [-12.0]])
    report = analyse([1, 2], ["A", "B"], [100, 100], loss, [7], ["Dip"])
    assert report.fall_together == [] and report.fall_together_total == 0
