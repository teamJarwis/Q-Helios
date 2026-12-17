from datetime import datetime, timedelta, timezone

import pytest

from app.evaluation import check_accuracy as ca

START = datetime(2026, 11, 1, tzinfo=timezone.utc)


def row(strategy, day, actual, low, high, role="test", hours=5.0, cal=None):
    return ca.TradeCheck(
        strategy=strategy, opened_at=START + timedelta(days=day), closed_at=START + timedelta(days=day, hours=hours),
        hours=hours, move_pct=1.0, method="expiry", notional_usd=1000.0, predicted_usd=1.0, low_usd=0.5,
        high_usd=1.5, actual_roi_pct=actual, role=role, prices="1m",
        predicted_roi_pct=(low + high) / 2, low_roi_pct=low, high_roi_pct=high,
        calibrated_low_pct=None if cal is None else cal[0], calibrated_high_pct=None if cal is None else cal[1],
    )


@pytest.fixture
def results(tmp_path, monkeypatch):
    path = tmp_path / "accuracy.csv"
    monkeypatch.setattr(ca, "RESULTS_CSV", path)
    rows = [
        row("TEST A", 0, 9.0, 0.0, 1.0, role="learn"),
        row("TEST A", 1, 1.1, 0.5, 1.5, cal=(0.0, 2.0)),
        row("TEST A", 2, 3.0, 0.5, 1.5, cal=(0.0, 2.0)),
        row("TEST B", 3, -2.0, -2.2, -1.8, hours=10.0),
        row("TEST B", 4, -1.0, -0.5, 0.5, hours=1.0),
    ]
    ca.write_csv(rows, path)
    return path


def test_csv_round_trip(results):
    back = ca.read_csv(results)
    assert len(back) == 5
    assert back[1].opened_at == START + timedelta(days=1)
    assert back[1].calibrated_low_pct == 0.0 and back[3].calibrated_low_pct is None
    assert back[0].role == "learn" and back[0].hours == 5.0


def test_accuracy_summary(client, results):
    r = client.get("/accuracy")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True and body["target_pct"] == 80.0 and body["checked_at"]
    assert body["overall"]["trades"] == 4
    assert body["overall"]["in_range_pct"] == 50.0
    assert body["longer_trades"]["trades"] == 3
    a, b = body["strategies"]
    assert (a["strategy"], a["trades_checked"], a["trades"]) == ("TEST A", 3, 2)
    assert a["in_calibrated_pct"] == 50.0
    assert b["in_range_pct"] == 50.0 and b["in_calibrated_pct"] is None


def test_accuracy_trades(client, results):
    trades = client.get("/accuracy/trades").json()
    assert len(trades) == 4
    assert trades[0]["opened_at"].startswith("2026-11-05")
    assert [t["inside_range"] for t in trades] == [False, True, False, True]
    only_a = client.get("/accuracy/trades", params={"strategy": "TEST A", "limit": 1}).json()
    assert len(only_a) == 1 and only_a[0]["strategy"] == "TEST A"
    assert client.get("/accuracy/trades", params={"strategy": "TEST nobody"}).status_code == 404
    assert client.get("/accuracy/trades", params={"limit": 0}).status_code == 422


def test_accuracy_before_the_check_has_run(client, tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "RESULTS_CSV", tmp_path / "missing.csv")
    body = client.get("/accuracy").json()
    assert body["available"] is False and body["overall"] is None and "check_accuracy" in body["explanation"]
    assert client.get("/accuracy/trades").json() == []
