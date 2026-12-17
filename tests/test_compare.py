def two_ids(client):
    cards = client.get("/risk-cards").json()
    return [c["strategy_id"] for c in cards[:3]]


def test_side_by_side_from_the_labels(client):
    ids = two_ids(client)
    r = client.get("/compare", params={"ids": ",".join(map(str, ids))})
    assert r.status_code == 200, r.text
    d = r.json()
    assert [i["label"]["strategy_id"] for i in d["items"]] == ids
    for i in d["items"]:
        label = client.get(f"/label/strategies/{i['label']['strategy_id']}").json()
        assert i["label"]["worst_tested_day_pct"] == label["worst_tested_day_pct"]
    assert len(d["pairs"]) == 3
    for p in d["pairs"]:
        assert p["worst_together_usd"] is None or p["worst_together_usd"] < 0
    text = (d["note"] + " ".join(p["note"] for p in d["pairs"])).lower()
    assert "no winner" in text and "recommend" not in text and "best" not in text


def test_needs_two_to_four_known_strategies(client):
    ids = two_ids(client)
    assert client.get("/compare", params={"ids": str(ids[0])}).status_code == 422
    assert client.get("/compare", params={"ids": f"{ids[0]},{ids[0]}"}).status_code == 422
    assert client.get("/compare", params={"ids": "a,b"}).status_code == 422
    assert client.get("/compare", params={"ids": "1,2,3,4,5"}).status_code == 422
    assert client.get("/compare", params={"ids": f"{ids[0]},999999"}).status_code == 404
