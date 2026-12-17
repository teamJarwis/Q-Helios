import logging

from app.api import delta

KEY, SECRET = "visitorKEY1234567", "visitorSECRET1234567890"
HEAD = {"x-delta-key": KEY, "x-delta-secret": SECRET}


class Spy:
    made = []

    def __init__(self, key, secret, base_url):
        self.key, self.secret, self.base_url = key, secret, base_url
        Spy.made.append(self)

        class H:
            closed = False

            def close(self):
                H.closed = True
        self.http = H()

    def open_positions(self):
        return []


def setup(monkeypatch, owner_key=True, railway=False):
    Spy.made = []
    monkeypatch.setattr(delta, "DeltaClient", Spy)
    if owner_key:
        monkeypatch.setenv("DELTA_API_KEY", "ownerKEY12345678")
        monkeypatch.setenv("DELTA_API_SECRET", "ownerSECRET12345678")
    else:
        monkeypatch.delenv("DELTA_API_KEY", raising=False)
        monkeypatch.delenv("DELTA_API_SECRET", raising=False)
    if railway:
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    else:
        monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)


def test_the_visitors_key_wins_over_the_settings_file(client, monkeypatch, caplog):
    setup(monkeypatch)
    caplog.set_level(logging.DEBUG)
    r = client.get("/delta/positions", headers=HEAD)
    assert r.status_code == 200 and Spy.made[0].base_url == "https://cdn-ind.testnet.deltaex.org"
    assert Spy.made[0].key == "" and Spy.made[0].secret == ""
    assert KEY not in r.text + caplog.text and SECRET not in r.text + caplog.text
    assert client.get("/delta/status", headers=HEAD).json()["note"].startswith("Using the Delta demo key you entered")


def test_on_railway_the_settings_file_key_is_never_used(client, monkeypatch):
    setup(monkeypatch, railway=True)
    r = client.get("/delta/positions")
    assert r.status_code == 401 and Spy.made == []
    assert client.get("/delta/status").json()["configured"] is False
    assert client.get("/delta/positions", headers=HEAD).status_code == 200


def test_owner_key_can_be_switched_off_on_the_mac_too(client, monkeypatch):
    setup(monkeypatch)
    monkeypatch.setenv("QH_DELTA_OWNER_KEY", "0")
    assert client.get("/delta/positions").status_code == 401


def test_my_delta_never_uses_the_owner_key_unless_switched_on(client, monkeypatch):
    setup(monkeypatch)
    assert client.get("/delta/positions").status_code == 401 and Spy.made == []
    monkeypatch.setenv("QH_MY_DELTA_OWNER_FALLBACK", "1")
    assert client.get("/delta/positions").status_code == 200 and Spy.made[0].key == "ownerKEY12345678"


def test_bad_visitor_key_is_refused_without_echo(client, monkeypatch):
    setup(monkeypatch)
    r = client.get("/delta/positions", headers={"x-delta-key": "short", "x-delta-secret": "x"})
    assert r.status_code == 422 and "short" not in r.text


def test_autopilot_cannot_be_switched_on_on_railway(client, monkeypatch, tmp_path):
    from app.integrations import autopilot as ap
    monkeypatch.setattr(ap, "SETTINGS_FILE", tmp_path / "a.json")
    setup(monkeypatch, railway=True)
    r = client.put("/autopilot", json={**{k: v for k, v in ap.DEFAULTS.items() if k not in ("switched_off_reason", "changed_at")},
                                       "enabled": True, "acknowledge": True})
    assert r.status_code == 422 and "owner's own computer" in r.json()["detail"]


def test_on_vercel_the_settings_file_key_is_never_used(client, monkeypatch):
    setup(monkeypatch)
    monkeypatch.setenv("VERCEL", "1")
    assert client.get("/delta/positions").status_code == 401 and Spy.made == []
    assert client.get("/delta/positions", headers=HEAD).status_code == 200


def test_signature_mismatch_is_explained_in_plain_words():
    from app.api.delta import delta_error
    e = delta_error(RuntimeError("Delta refused GET /v2/positions/margined: {'code': 'Signature Mismatch', 'context': {}}"))
    assert "recognised the API key but not the secret" in e.detail and "shown only once" in e.detail
    assert "doesn't know this API key" in delta_error(RuntimeError("Delta refused GET x: {'code': 'invalid_api_key'}")).detail
