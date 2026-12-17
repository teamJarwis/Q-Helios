import numpy as np

from app.engines import drift
from app.engines.drift import Trade

DAY = 86400


def trades_from(rois, hold=10.0, sizes=None, longs=None, conditions=None, gap_days=2.0):
    out = []
    for i, r in enumerate(rois):
        opened = i * gap_days * DAY
        c = conditions[i] if conditions else (None, None, None)
        out.append(Trade(opened, opened + (hold[i] if isinstance(hold, list) else hold) * 3600, float(r),
                         hold[i] if isinstance(hold, list) else hold,
                         sizes[i] if sizes else 10.0, longs[i] if longs else None, *c))
    return out


def steady(n, seed=1):
    rng = np.random.default_rng(seed)
    return list(rng.normal(0.5, 1.0, n))


def test_results_change_is_found_and_dated():
    rois = steady(40) + [-2.0] * 10
    r = drift.results_check(trades_from(rois))
    assert r.status == "changed" and r.p_value < 0.05
    assert r.recent_avg_pct == -2.0 and r.recent_win_pct == 0
    assert r.slide_started_at is not None and r.slide_started_at >= r.recent_from


def test_steady_results_stay_normal_and_better_results_never_alarm():
    assert drift.results_check(trades_from(steady(50))).status == "normal"
    assert drift.results_check(trades_from(steady(40) + [3.0] * 10)).status == "normal"


def test_too_few_trades_is_no_number():
    r = drift.results_check(trades_from(steady(25)))
    assert not r.has_enough_data and r.status == "no number"
    assert drift.behaviour_checks(trades_from(steady(25))) == []


def test_behaviour_holding_time_counts_but_size_never_does():
    holds = [10.0] * 40 + [1.0] * 10
    sizes = [10.0] * 40 + [100.0] * 10
    found = {b.what: b for b in drift.behaviour_checks(trades_from(steady(50), hold=holds, sizes=sizes))}
    assert found["holding time"].changed and found["holding time"].recent == 1.0
    assert found["size"].p_value < 0.001 and not found["size"].changed and not found["size"].counts


def test_conditions_neighbours_and_fair_test():
    rng = np.random.default_rng(3)
    conds, rois = [], []
    for i in range(80):
        vol = 2.0 if i % 3 == 0 else 0.5
        conds.append((vol + rng.normal(0, 0.05), rng.normal(0, 1), rng.normal(0, 3)))
        rois.append(-1.0 if vol > 1 else 1.0)
    trades = trades_from(rois, conditions=conds)
    c = drift.conditions_check(trades, (2.0, 0.0, 0.0))
    assert c.has_enough_data and c.similar_loss_pct == 100.0
    assert c.usable and c.knn_brier < c.usual_brier
    assert c.status == "watch"
    calm = drift.conditions_check(trades, (0.5, 0.0, 0.0))
    assert calm.similar_loss_pct == 0.0 and calm.status == "normal"
    assert drift.conditions_check(trades, (9.0, 0.0, 0.0)).vol_percentile == 100.0


def test_conditions_need_data():
    assert drift.conditions_check(trades_from(steady(50)), None).status == "no number"
    few = trades_from(steady(10), conditions=[(1.0, 0.0, 0.0)] * 10)
    assert drift.conditions_check(few, (1.0, 0.0, 0.0)).status == "no number"


def test_alarm_history_only_uses_the_past():
    rois = steady(40) + [-2.0] * 15
    points = drift.alarm_points(trades_from(rois))
    assert points and any(alarm for alarm, _, _ in points)
    h = drift.summarise_alarms(points)
    assert h.alarms > 0 and h.next_avg_when_alarm < h.next_avg_otherwise
    assert drift.summarise_alarms([]).points == 0


def test_overall_status():
    no = drift.ConditionsCheck(False, "no number")
    changed = drift.results_check(trades_from(steady(40) + [-2.0] * 10))
    assert drift.overall_status(changed, [], no) == "changed"
    calm = drift.results_check(trades_from(steady(50)))
    assert drift.overall_status(calm, [], no) == "normal"
    assert drift.overall_status(drift.results_check(trades_from(steady(5))), [], no) == "no number"



def test_drift_api(client):
    strategies = client.get("/strategies", params={"limit": 200}).json()
    busiest = strategies[0]["id"]
    r = client.get(f"/strategies/{busiest}/drift")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in ("normal", "watch", "changed", "no number")
    assert "not a forecast" in body["explanation"]
    assert len(body["trades"]) >= 0 and body["recent_trades"] == 10
    assert client.get("/strategies/999999999/drift").status_code == 404
    assert client.get(f"/strategies/{busiest}/drift", params={"recent": 2}).status_code == 422

    summary = client.get("/drift").json()
    assert sum(summary["counts"].values()) == len(summary["strategies"]) == len(strategies)
    order = [x["status"] for x in summary["strategies"]]
    rank = {"changed": 0, "watch": 1, "normal": 2, "no number": 3}
    assert order == sorted(order, key=rank.get)


def test_luck_test_tells_a_real_signal_from_noise():
    rng = np.random.default_rng(3)
    flags = np.zeros(200, bool)
    for start in (20, 70, 120, 170):
        flags[start:start + 8] = True
    nxt = np.where(flags, -1.0, 0.5) + rng.normal(0, 0.3, 200)
    real = [[(bool(f), float(a), 0.0) for f, a in zip(flags, nxt)]]
    assert drift.luck_test(real, shifts=500) < 0.05
    noise = [[(bool(f), float(a), 0.0) for f, a in zip(flags, rng.normal(0, 1, 200))]]
    assert drift.luck_test(noise, shifts=500) > 0.05
    assert drift.luck_test([[(False, 0.1, 0.0)] * 30]) is None
    assert drift.luck_test([]) is None


def test_luck_words():
    from app.engines import drift_runner as dr
    h = drift.AlarmHistory(points=100, alarms=10, next_avg_when_alarm=-0.5, next_avg_otherwise=0.1,
                           next_loss_pct_when_alarm=60, next_loss_pct_otherwise=50, luck_p=0.3)
    assert "could well be luck" in dr.alarm_text(h)
    h.luck_p = 0.01
    assert "unlikely to be luck" in dr.alarm_text(h)
    h.next_avg_when_alarm = 0.2
    assert "did NOT do worse" in dr.alarm_text(h)
