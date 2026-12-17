import numpy as np
import pytest

from app.engines.leverage import levels_table

RAW = np.array([-40.0, -25.0, -10.0, 0.0, 5.0, 12.0] * 50)


def by(m, **kw):
    return {x.leverage: x for x in levels_table(RAW, [0.5, 1, 2, 3], **kw)}[m]


def test_results_scale_with_size_until_the_stake_is_gone():
    assert by(1).worst_day_pct == -40 and by(0.5).worst_day_pct == -20
    assert by(2).worst_day_pct == -80
    assert by(3).worst_day_pct == -100
    assert by(1).wipeout_days == 0 and by(2).wipeout_days == 0
    assert by(3).wipeout_days == 50 and by(3).wipeout_share_pct == pytest.approx(100 / 6, abs=0.01)
    assert by(2).es_99_pct == pytest.approx(2 * by(1).es_99_pct)


def test_a_stop_loss_caps_every_level_and_counts_its_days():
    x = by(2, stop_loss_pct=30)
    assert x.worst_day_pct == -30 and x.stop_days == 100
    assert by(2).stop_days is None


def test_wipe_out_move_and_past_returns_scale():
    x = by(2, loss_per_1pct=2.0, past_return_pct=4.0, past_rois=[-30.0, 10.0, -60.0])
    assert x.wipeout_move_pct == 25.0
    assert x.past_return_30d_pct == 8.0
    assert x.past_trades_wiped == 1
    assert by(1).wipeout_move_pct is None and by(1).past_return_30d_pct is None


def real_id(client, kind):
    s = next((s for s in client.get("/strategies?limit=200").json()
              if s["instrument_type"] == kind and not s["name"].startswith("TEST")), None)
    if s is None:
        pytest.skip("needs the Marketplace strategies in the database")
    return s["id"]


def test_leverage_api_on_a_futures_strategy(client):
    sid = real_id(client, "futures")
    r = client.post(f"/strategies/{sid}/leverage", json={"amount_usd": 2000, "levels": [3, 1, 0.5]})
    assert r.status_code == 200, r.text
    d = r.json()
    if not d["has_enough_data"]:
        pytest.skip(d["explanation"])
    lv = d["levels"]
    assert [x["leverage"] for x in lv] == [0.5, 1, 3]
    assert all(x["es_99_usd"] == pytest.approx(x["es_99_pct"] * 20, abs=0.02) for x in lv)
    assert lv[0]["es_99_usd"] >= lv[1]["es_99_usd"] >= lv[2]["es_99_usd"] >= -2000
    if lv[1]["wipeout_move_pct"] is not None:
        assert lv[2]["wipeout_move_pct"] == pytest.approx(lv[1]["wipeout_move_pct"] / 3, rel=0.01)
    assert "not advice" in d["explanation"]


def test_leverage_api_gives_no_wipe_out_move_for_options(client):
    d = client.post(f"/strategies/{real_id(client, 'options')}/leverage", json={}).json()
    assert all(x["wipeout_move_pct"] is None for x in d["levels"])


def test_leverage_input_checks(client):
    assert client.post("/strategies/987654321/leverage", json={}).status_code == 404
    sid = real_id(client, "futures")
    for bad in ({"levels": [0]}, {"levels": [200]}, {"levels": [2, 2]}, {"levels": []},
                {"amount_usd": -1}, {"stop_loss_pct": 2}, {"leverage": 3}):
        assert client.post(f"/strategies/{sid}/leverage", json=bad).status_code == 422, bad
