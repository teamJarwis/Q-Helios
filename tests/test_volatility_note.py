import pytest


def test_volatility_note_matches_the_options_expiry(client):
    strategies = [s for s in client.get("/strategies?limit=200").json()
                  if s["instrument_type"] == "options" and not s["name"].startswith("TEST")]
    if not strategies:
        pytest.skip("needs the Marketplace option strategies")
    for s in strategies[:3]:
        d = client.post(f"/strategies/{s['id']}/risk", json={"days": 60}).json()
        text = (d.get("explanation") or "") + (d.get("based_on") or "")
        assert "there isn't a year of saved" not in text
        assert "volatility" in text.lower()
