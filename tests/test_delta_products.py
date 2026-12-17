<<<<<<< HEAD
from types import SimpleNamespace as NS

import numpy as np
import pytest

from app.engines import desk, regime



def test_desk_day_counts_who_loses_together():
    rows = [(1, "TEST A", -100.0, 10, 1000.0),
            (2, "TEST B", -60.0, 5, 2000.0),
            (3, "TEST C", -1.0, 7, 500.0),
            (4, "TEST D", 3.0, 9, 100.0),
            (5, "TEST E", None, 4, 100.0)]
    d = desk.desk_day(9, "TEST day", rows)
    assert (d.strategies, d.strategies_losing, d.no_number) == (5, 3, 1)
    assert (d.subscriptions_losing, d.subscriptions_half, d.subscriptions_wiped) == (22, 15, 10)
    assert d.wiped_usd == 1000.0
    assert d.pnl_usd == pytest.approx(-1000 - 1200 - 5 + 3)
    assert d.lines[0].strategy_name == "TEST B"


def test_risk_desk_api(client):
    d = client.get("/risk-desk").json()
    if not d["days"]:
        pytest.skip("no risk cards stored")
    assert d["days"] == sorted(d["days"], key=lambda x: x["pnl_usd"])
    first = d["days"][0]
    one = client.get(f"/risk-desk/{first['scenario_id']}").json()
    assert one["subscriptions_losing"] == first["subscriptions_losing"] and one["lines"]
    assert client.get("/risk-desk/999999999").status_code == 404



def test_label_api(client):
    cards = client.get("/risk-cards").json()
    if not cards:
        pytest.skip("no risk cards stored")
    sid = cards[0]["strategy_id"]
    lab = client.get(f"/label/strategies/{sid}").json()
    assert lab["spec"] == "q-helios-label/1" and lab["strategy_id"] == sid
    assert "not advice" in lab["note"] and len(lab["falls_together_with"]) <= 3
    if lab["worst_tested_day_pct"] is not None:
        assert lab["can_lose_everything"] == (lab["worst_tested_day_pct"] <= -99.5)
    assert client.get("/label/strategies/999999999").status_code == 404



HEADER = "symbol,underlying,contract_type,side,strike,expiry,quantity_lots,entry_price,opened_at,closed_at,pnl_pct"


def test_provider_csv_errors_name_the_row():
    from fastapi import HTTPException

    from app.api.provider import parse_legs
    with pytest.raises(HTTPException) as e:
        parse_legs("symbol,side\nX,long")
    assert "missing column" in e.value.detail
    with pytest.raises(HTTPException) as e:
        parse_legs(HEADER + "\nBTCUSD,BTC,future,sideways,,,1,100,2026-01-01T00:00:00Z,2026-01-01T05:00:00Z,1")
    assert "Row 2" in e.value.detail and "side" in e.value.detail
    with pytest.raises(HTTPException) as e:
        parse_legs(HEADER + "\nBTCUSD,BTC,future,long,,,1,100,2026-01-01T00:00:00,2026-01-01T05:00:00Z,1")
    assert "time zone" in e.value.detail
    legs = parse_legs(HEADER + "\nBTCUSD,BTC,future,long,,,2,100,2026-01-01T00:00:00Z,2026-01-01T05:00:00Z,1.5")
    assert legs[0].quantity_lots == 2 and legs[0].strategy_id is None


def test_provider_check_saves_nothing(client):
    cards = client.get("/risk-cards").json()
    if not cards:
        pytest.skip("no strategies stored")
    sample = client.get(f"/provider/sample.csv?strategy_id={cards[0]['strategy_id']}").text
    assert sample.startswith(HEADER)
    before = len(client.get("/strategies?limit=200").json())
    r = client.post("/provider/check", json={"name": "TEST provider upload", "underlying": "BTC", "csv": sample,
                                             "min_trades": 1})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["legs"] == len(sample.strip().splitlines()) - 1 and len(d["limits"]) == 3
    assert d["meets_all_limits"] == all(x["met"] is True for x in d["limits"])
    after = client.get("/strategies?limit=200").json()
    assert len(after) == before and not any(s["name"] == "TEST provider upload" for s in after)
    assert client.post("/provider/check", json={"name": "TEST", "underlying": "DOGE", "csv": sample}).status_code == 422



def trade(roi, ret_7d, vol):
    return NS(roi_pct=roi, ret_7d=ret_7d, vol_24h=vol)


def test_market_type_names():
    assert regime.market_type(6, 0.9, 0.5) == "trending, volatile"
    assert regime.market_type(-2, 0.1, 0.5) == "choppy, calm"


def test_market_type_learns_a_real_pattern_and_scores_on_newer_trades():
    rng = np.random.default_rng(1)
    trades = []
    for i in range(200):
        trending = rng.random() < 0.5
        trades.append(trade(-1.0 if not trending else 1.0, 8.0 if trending else 1.0, rng.random()))
    r = regime.strategy_regime("TEST R", trades)
    assert r.train == 140 and r.test == 60
    assert r.usable and r.model_brier < r.baseline_brier
    assert regime.luck_test([r], shuffles=50) < 0.1


def test_market_type_with_no_pattern_is_not_better_than_luck():
    rng = np.random.default_rng(2)
    trades = [trade(rng.choice([-1.0, 1.0]), rng.normal(0, 6), rng.random()) for _ in range(200)]
    r = regime.strategy_regime("TEST N", trades)
    assert regime.luck_test([r], shuffles=50) > 0.05


def test_too_few_trades_is_no_number():
    assert regime.strategy_regime("TEST S", [trade(1, 1, 1)] * 5) is None



def test_stake_factor_from_rechecked_trades():
    from datetime import datetime, timedelta, timezone

    from app.evaluation import stake
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [NS(strategy="TEST S", opened_at=t0 + timedelta(days=i), predicted_usd=10.0 * (i + 1),
               predicted_roi_pct=1.5 * (i + 1)) for i in range(12)]
    f = stake.factors_from(rows)["TEST S"]
    assert f.factor == 1.5 and f.trades == stake.LAST_TRADES
    assert stake.in_delta_terms(-10.0, 1.5) == -15.0
    assert stake.in_delta_terms(-80.0, 1.5) == -100.0
    assert stake.in_delta_terms(-100.0, 0.9) == -100.0
    assert stake.in_delta_terms(-10.0, None) is None


def test_desk_uses_delta_terms_when_known():
    rows = [(1, "TEST A", -100.0, 10, 1000.0), (2, "TEST B", -20.0, 5, 2000.0), (3, "TEST C", -20.0, 5, 2000.0)]
    d = desk.desk_day(9, "TEST day", rows, {1: 0.9, 2: 1.5})
    by = {x.strategy_name: x for x in d.lines}
    assert by["TEST A"].loss_pct == -100.0 and d.subscriptions_wiped == 10
    assert by["TEST B"].loss_pct == -30.0 and by["TEST B"].in_delta_terms and by["TEST B"].stake_1000_pct == -20.0
    assert by["TEST C"].loss_pct == -20.0 and not by["TEST C"].in_delta_terms


def test_plain_summary_words():
    from app.evaluation.stake import plain_summary
    assert plain_summary(-100.0, -2.0).startswith("Can lose everything on a big crash day; small swings")
    assert plain_summary(-60.0, -12.0).startswith("Loses more than half on a crash day; large swings")
    assert plain_summary(-25.0, -5.0).startswith("Loses 20–50% on a crash day; moderate swings")
    assert plain_summary(-8.0, -1.0).startswith("Loses under 20% on a crash day")
    assert plain_summary(None, -1.0) is None
    for bad in ("should", "safe", "recommend", "avoid"):
        assert bad not in plain_summary(-100.0, -20.0).lower()
=======
from types import SimpleNamespace as NS

import numpy as np
import pytest

from app.engines import desk, regime



def test_desk_day_counts_who_loses_together():
    rows = [(1, "TEST A", -100.0, 10, 1000.0),
            (2, "TEST B", -60.0, 5, 2000.0),
            (3, "TEST C", -1.0, 7, 500.0),
            (4, "TEST D", 3.0, 9, 100.0),
            (5, "TEST E", None, 4, 100.0)]
    d = desk.desk_day(9, "TEST day", rows)
    assert (d.strategies, d.strategies_losing, d.no_number) == (5, 3, 1)
    assert (d.subscriptions_losing, d.subscriptions_half, d.subscriptions_wiped) == (22, 15, 10)
    assert d.wiped_usd == 1000.0
    assert d.pnl_usd == pytest.approx(-1000 - 1200 - 5 + 3)
    assert d.lines[0].strategy_name == "TEST B"


def test_risk_desk_api(client):
    d = client.get("/risk-desk").json()
    if not d["days"]:
        pytest.skip("no risk cards stored")
    assert d["days"] == sorted(d["days"], key=lambda x: x["pnl_usd"])
    first = d["days"][0]
    one = client.get(f"/risk-desk/{first['scenario_id']}").json()
    assert one["subscriptions_losing"] == first["subscriptions_losing"] and one["lines"]
    assert client.get("/risk-desk/999999999").status_code == 404



def test_label_api(client):
    cards = client.get("/risk-cards").json()
    if not cards:
        pytest.skip("no risk cards stored")
    sid = cards[0]["strategy_id"]
    lab = client.get(f"/label/strategies/{sid}").json()
    assert lab["spec"] == "q-helios-label/1" and lab["strategy_id"] == sid
    assert "not advice" in lab["note"] and len(lab["falls_together_with"]) <= 3
    if lab["worst_tested_day_pct"] is not None:
        assert lab["can_lose_everything"] == (lab["worst_tested_day_pct"] <= -99.5)
    assert client.get("/label/strategies/999999999").status_code == 404



HEADER = "symbol,underlying,contract_type,side,strike,expiry,quantity_lots,entry_price,opened_at,closed_at,pnl_pct"


def test_provider_csv_errors_name_the_row():
    from fastapi import HTTPException

    from app.api.provider import parse_legs
    with pytest.raises(HTTPException) as e:
        parse_legs("symbol,side\nX,long")
    assert "missing column" in e.value.detail
    with pytest.raises(HTTPException) as e:
        parse_legs(HEADER + "\nBTCUSD,BTC,future,sideways,,,1,100,2026-01-01T00:00:00Z,2026-01-01T05:00:00Z,1")
    assert "Row 2" in e.value.detail and "side" in e.value.detail
    with pytest.raises(HTTPException) as e:
        parse_legs(HEADER + "\nBTCUSD,BTC,future,long,,,1,100,2026-01-01T00:00:00,2026-01-01T05:00:00Z,1")
    assert "time zone" in e.value.detail
    legs = parse_legs(HEADER + "\nBTCUSD,BTC,future,long,,,2,100,2026-01-01T00:00:00Z,2026-01-01T05:00:00Z,1.5")
    assert legs[0].quantity_lots == 2 and legs[0].strategy_id is None


def test_provider_check_saves_nothing(client):
    cards = client.get("/risk-cards").json()
    if not cards:
        pytest.skip("no strategies stored")
    sample = client.get(f"/provider/sample.csv?strategy_id={cards[0]['strategy_id']}").text
    assert sample.startswith(HEADER)
    before = len(client.get("/strategies?limit=200").json())
    r = client.post("/provider/check", json={"name": "TEST provider upload", "underlying": "BTC", "csv": sample,
                                             "min_trades": 1})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["legs"] == len(sample.strip().splitlines()) - 1 and len(d["limits"]) == 3
    assert d["meets_all_limits"] == all(x["met"] is True for x in d["limits"])
    after = client.get("/strategies?limit=200").json()
    assert len(after) == before and not any(s["name"] == "TEST provider upload" for s in after)
    assert client.post("/provider/check", json={"name": "TEST", "underlying": "DOGE", "csv": sample}).status_code == 422



def trade(roi, ret_7d, vol):
    return NS(roi_pct=roi, ret_7d=ret_7d, vol_24h=vol)


def test_market_type_names():
    assert regime.market_type(6, 0.9, 0.5) == "trending, volatile"
    assert regime.market_type(-2, 0.1, 0.5) == "choppy, calm"


def test_market_type_learns_a_real_pattern_and_scores_on_newer_trades():
    rng = np.random.default_rng(1)
    trades = []
    for i in range(200):
        trending = rng.random() < 0.5
        trades.append(trade(-1.0 if not trending else 1.0, 8.0 if trending else 1.0, rng.random()))
    r = regime.strategy_regime("TEST R", trades)
    assert r.train == 140 and r.test == 60
    assert r.usable and r.model_brier < r.baseline_brier
    assert regime.luck_test([r], shuffles=50) < 0.1


def test_market_type_with_no_pattern_is_not_better_than_luck():
    rng = np.random.default_rng(2)
    trades = [trade(rng.choice([-1.0, 1.0]), rng.normal(0, 6), rng.random()) for _ in range(200)]
    r = regime.strategy_regime("TEST N", trades)
    assert regime.luck_test([r], shuffles=50) > 0.05


def test_too_few_trades_is_no_number():
    assert regime.strategy_regime("TEST S", [trade(1, 1, 1)] * 5) is None



def test_stake_factor_from_rechecked_trades():
    from datetime import datetime, timedelta, timezone

    from app.evaluation import stake
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [NS(strategy="TEST S", opened_at=t0 + timedelta(days=i), predicted_usd=10.0 * (i + 1),
               predicted_roi_pct=1.5 * (i + 1)) for i in range(12)]
    f = stake.factors_from(rows)["TEST S"]
    assert f.factor == 1.5 and f.trades == stake.LAST_TRADES
    assert stake.in_delta_terms(-10.0, 1.5) == -15.0
    assert stake.in_delta_terms(-80.0, 1.5) == -100.0
    assert stake.in_delta_terms(-100.0, 0.9) == -100.0
    assert stake.in_delta_terms(-10.0, None) is None


def test_desk_uses_delta_terms_when_known():
    rows = [(1, "TEST A", -100.0, 10, 1000.0), (2, "TEST B", -20.0, 5, 2000.0), (3, "TEST C", -20.0, 5, 2000.0)]
    d = desk.desk_day(9, "TEST day", rows, {1: 0.9, 2: 1.5})
    by = {x.strategy_name: x for x in d.lines}
    assert by["TEST A"].loss_pct == -100.0 and d.subscriptions_wiped == 10
    assert by["TEST B"].loss_pct == -30.0 and by["TEST B"].in_delta_terms and by["TEST B"].stake_1000_pct == -20.0
    assert by["TEST C"].loss_pct == -20.0 and not by["TEST C"].in_delta_terms


def test_plain_summary_words():
    from app.evaluation.stake import plain_summary
    assert plain_summary(-100.0, -2.0).startswith("Can lose everything on a big crash day; small swings")
    assert plain_summary(-60.0, -12.0).startswith("Loses more than half on a crash day; large swings")
    assert plain_summary(-25.0, -5.0).startswith("Loses 20–50% on a crash day; moderate swings")
    assert plain_summary(-8.0, -1.0).startswith("Loses under 20% on a crash day")
    assert plain_summary(None, -1.0) is None
    for bad in ("should", "safe", "recommend", "avoid"):
        assert bad not in plain_summary(-100.0, -20.0).lower()
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
