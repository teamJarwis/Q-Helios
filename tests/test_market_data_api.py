SYMBOL = "TESTQHUSD"


def candle(hour: int, close: float, **extra):
    return {"symbol": SYMBOL, "observed_at": f"2026-11-01T{hour:02d}:00:00Z",
            "close": close, **extra}


def test_create_read_latest_delete(client):
    created = client.post("/market-data", json=candle(1, 59500, high=59900, low=59200,
                                                      implied_volatility=52.5))
    assert created.status_code == 201
    body = created.json()
    assert body["interval"] == "1h" and body["source"] == "delta"
    assert body["implied_volatility"] == 52.5

    client.post("/market-data", json=candle(2, 59700))
    latest = client.get("/market-data/latest", params={"symbol": SYMBOL.lower()})
    assert latest.status_code == 200
    assert latest.json()["close"] == 59700

    assert client.delete(f"/market-data/{body['id']}").status_code == 204
    assert client.delete(f"/market-data/{body['id']}").status_code == 404


def test_duplicate_candle_is_409(client):
    assert client.post("/market-data", json=candle(1, 100)).status_code == 201
    assert client.post("/market-data", json=candle(1, 101)).status_code == 409


def test_bulk_upsert(client):
    first = client.post("/market-data/bulk", json={"candles": [
        candle(h, 100 + h) for h in range(10)
    ] + [candle(3, 999)]})
    assert first.status_code == 200
    assert first.json() == {"received": 11, "saved": 10}

    client.post("/market-data/bulk", json={"candles": [candle(5, 555)]})

    rows = client.get("/market-data", params={"symbol": SYMBOL}).json()
    assert len(rows) == 10
    closes = {r["observed_at"][11:13]: r["close"] for r in rows}
    assert closes["03"] == 999 and closes["05"] == 555
    assert [r["observed_at"] for r in rows] == sorted(r["observed_at"] for r in rows)


def test_time_range_and_symbols(client):
    client.post("/market-data/bulk", json={"candles": [candle(h, 100) for h in range(24)]})
    window = client.get("/market-data", params={
        "symbol": SYMBOL, "start": "2026-11-01T05:00:00Z", "end": "2026-11-01T07:00:00Z"
    }).json()
    assert len(window) == 3

    summary = [s for s in client.get("/market-data/symbols").json() if s["symbol"] == SYMBOL]
    assert summary[0]["candles"] == 24


def test_bad_candles_are_422(client):
    assert client.post("/market-data", json=candle(1, 100, high=90)).status_code == 422
    assert client.post("/market-data", json=candle(1, 100, low=110)).status_code == 422
    assert client.post("/market-data", json=candle(1, -5)).status_code == 422
    assert client.post("/market-data", json=candle(1, 100, interval="7m")).status_code == 422


def test_missing_symbol_is_404(client):
    assert client.get("/market-data/latest", params={"symbol": "NOPE"}).status_code == 404


def test_bulk_upsert_keeps_saved_volatility(client):
    client.post("/market-data/bulk", json={"candles": [candle(7, 100, implied_volatility=61.5)]})
    client.post("/market-data/bulk", json={"candles": [candle(7, 101)]})
    row = client.get("/market-data", params={"symbol": SYMBOL}).json()[0]
    assert row["close"] == 101 and row["implied_volatility"] == 61.5

    client.post("/market-data/bulk", json={"candles": [candle(7, 102, implied_volatility=70)]})
    row = client.get("/market-data", params={"symbol": SYMBOL}).json()[0]
    assert row["implied_volatility"] == 70


def test_last_n_days(client):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    old, new = now - timedelta(days=10), now - timedelta(days=2)
    client.post("/market-data/bulk", json={"candles": [
        {"symbol": SYMBOL, "observed_at": t.isoformat(), "close": 1} for t in (old, new)]})
    rows = client.get("/market-data", params={"symbol": SYMBOL, "days": 7}).json()
    assert len(rows) == 1
    assert len(client.get("/market-data", params={"symbol": SYMBOL, "days": 30}).json()) == 2
    assert client.get("/market-data", params={"symbol": SYMBOL, "days": 0}).status_code == 422
