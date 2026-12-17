import httpx

from app.alerts import telegram


def test_only_new_alerts_are_sent_and_cleared_ones_forgotten():
    now = {"rule|1|2|3": "A", "alarm|5": "B"}
    send, keep = telegram.new_alerts(now, set())
    assert send == ["B", "A"] and keep == {"rule|1|2|3", "alarm|5"}
    send, keep = telegram.new_alerts(now, keep)
    assert send == [] and keep == {"rule|1|2|3", "alarm|5"}
    send, keep = telegram.new_alerts({"alarm|5": "B"}, keep)
    assert send == [] and keep == {"alarm|5"}
    send, _ = telegram.new_alerts({"alarm|5": "B", "rule|1|2|3": "A"}, keep)
    assert send == ["A"]


def test_at_most_max_per_run():
    now = {f"alarm|{i}": str(i) for i in range(50)}
    send, keep = telegram.new_alerts(now, set())
    assert len(send) == telegram.MAX_PER_RUN and len(keep) == telegram.MAX_PER_RUN


def test_send_uses_the_bot_and_hides_the_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "TEST-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    seen = []

    def handler(request):
        seen.append((request.url.path, request.read()))
        return httpx.Response(200, json={"ok": True})

    telegram.send("hello", httpx.Client(transport=httpx.MockTransport(handler)))
    assert seen[0][0] == "/botTEST-token/sendMessage" and b'"chat_id":"42"' in seen[0][1].replace(b" ", b"")

    refused = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"description": "Unauthorized"})))
    try:
        telegram.send("x", refused)
        raise AssertionError("should refuse")
    except RuntimeError as err:
        assert "Unauthorized" in str(err) and "TEST-token" not in str(err)


def test_api_off_by_default(client, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert client.get("/alerts/status").json()["configured"] is False
    assert client.post("/alerts/test").status_code == 503
    p = client.get("/alerts/preview").json()
    assert set(p) == {"on_now", "already_sent", "would_send"}
