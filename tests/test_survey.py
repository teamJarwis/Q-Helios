from app.api import survey

GOOD = {"experience": "lt1", "uses_algo": "considered", "looked_at": ["returns", "drawdown"],
        "lost_after_good": "yes", "want_crash_test": "yes", "fall_together": "maybe", "would_set_stop": "yes",
        "label_clear": 4, "comment": "TEST answer"}


def test_answer_and_count(client, monkeypatch):
    monkeypatch.setattr(survey, "_recent", survey.defaultdict(survey.deque))
    before = client.get("/survey/results").json()["answers"]
    r = client.post("/survey/answers", json=GOOD)
    assert r.status_code == 201 and "no name" in r.json()["thanks"]
    d = client.get("/survey/results").json()
    assert d["answers"] == before + 1 and d["counts"]["want_crash_test"]["yes"] >= 1
    assert "TEST answer" in d["comments"] and "not verified people" in d["note"]


def test_bad_answers_refused(client):
    assert client.post("/survey/answers", json={**GOOD, "label_clear": 9}).status_code == 422
    assert client.post("/survey/answers", json={**GOOD, "email": "TEST@example.com"}).status_code == 422
    assert client.post("/survey/answers", json={**GOOD, "looked_at": ["horoscope"]}).status_code == 422


def test_rate_limit():
    survey._recent.clear()
    assert all(survey._allowed("TEST-ip", now=1000.0) for _ in range(survey.RATE_PER_HOUR))
    assert not survey._allowed("TEST-ip", now=1001.0)
    assert survey._allowed("TEST-ip", now=1000.0 + 3601)


def test_wording_lists_the_fixed_sentences(client):
    d = client.get("/wording").json()
    texts = " ".join(s["text"] for s in d["sentences"])
    assert d["count"] == len(d["sentences"]) >= 20
    assert "not advice" in texts and "no name or contact" in texts
