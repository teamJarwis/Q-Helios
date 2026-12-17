import re

import pytest

from app.ai import explain as ai

FACTS = [
    "Strategy: TEST QH, which trades QHTEST.",
    "If the price of QHTEST falls 5% in one day, the strategy would lose about 4.8% of the money put in.",
    "That loss could be anywhere from 3.8% to 5.7%.",
    "Behaviour alarm says: Acting like its usual self.",
    "There is no sign that its results have changed.",
]
GOOD = [
    "If the price of QHTEST falls 5% in a day, the strategy would lose about 4.8% of its money.",
    "The loss could be between 3.8% and 5.7%.",
    "Nothing shows that its results have changed, there is no sign of it.",
]


@pytest.fixture(autouse=True)
def no_saved_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "CACHE_FILE", tmp_path / "explanations.json")
    ai._memory.clear()
    yield
    ai._memory.clear()


def fake(*answers):
    asked = []

    def ask(messages):
        asked.append(messages)
        return list(answers[min(len(asked), len(answers)) - 1])
    return ask, asked


def test_numbers_must_come_from_the_fact_and_none_left_out():
    fact = FACTS[1]
    assert ai.number_problems(GOOD[0], fact) == []
    assert ai.number_problems("It would lose about 5% if QHTEST falls 5%.", fact) == []
    assert "not in the fact: 7" in ai.number_problems("It would lose 4.8% or 7% if QHTEST falls 5%.", fact)[0]
    assert "left out: 5" in ai.number_problems("It would lose about 4.8%.", fact)[0]


def test_meaning_and_advice_checks():
    fact = FACTS[1]
    assert ai.check(GOOD[0], fact) == []
    assert any("direction" in p for p in ai.check("If QHTEST rises 5% the strategy would lose 4.8%.", fact))
    assert any("direction" in p for p in ai.check("If QHTEST falls 5% the strategy would gain 4.8%.", fact))
    assert any("not/no" in p for p in ai.check("If QHTEST falls 5% it would not lose 4.8%.", fact))
    assert any("advice" in p for p in ai.check("If QHTEST falls 5% it would lose 4.8%, so you should avoid it.", fact))
    assert ai.check("", fact) == ["it is empty"]


def test_good_sentences_are_used_and_fixed_facts_never_sent():
    ask, asked = fake(GOOD)
    answer = ai.explain(FACTS, ask=ask)
    assert answer["source"] == "local AI" and answer["attempts"] == 1 and answer["problems"] == []
    assert [s["source"] for s in answer["sentences"]] == ["rules", "local AI", "local AI", "rules", "local AI"]
    sent = asked[0][-1]["content"]
    assert "Behaviour alarm says" not in sent and "Strategy:" not in sent
    assert answer["text"].startswith("Strategy: TEST QH")


def test_a_failing_sentence_is_retried_then_replaced_by_its_fact():
    bad = ["If QHTEST rises 5% the strategy would lose 4.8%.", GOOD[1], GOOD[2]]
    ask, asked = fake(bad, ["Still wrong: QHTEST rises 5%, loss 4.8%."])
    answer = ai.explain(FACTS, ask=ask)
    assert answer["attempts"] == 2 and answer["source"] == "local AI + rules"
    assert answer["sentences"][1] == {"text": FACTS[1], "source": "rules", "fixed": False}
    assert answer["sentences"][0]["fixed"] and answer["sentences"][3]["fixed"]
    assert len(asked[1][-1]["content"].split("Last time")[0].strip().splitlines()) == 3
    assert answer["problems"] and "fact 2" in answer["problems"][0]


def test_retry_can_fix_it():
    bad = ["If QHTEST rises 5% the strategy would lose 4.8%.", GOOD[1], GOOD[2]]
    ask, _ = fake(bad, [GOOD[0]])
    answer = ai.explain(FACTS, ask=ask)
    assert answer["source"] == "local AI" and answer["sentences"][1]["text"] == GOOD[0]


def test_model_not_running_gives_the_facts():
    def down(messages):
        raise RuntimeError("the local model didn't answer (refused)")
    answer = ai.explain(FACTS, ask=down)
    assert answer["source"] == "rules" and answer["model"] is None and answer["text"] == " ".join(FACTS)


def test_same_facts_answered_from_the_cache():
    ask, asked = fake(GOOD)
    first = ai.explain(FACTS, ask=ask)
    ai._memory.clear()
    assert ai.explain(FACTS, ask=ask) == first and len(asked) == 1


def test_move_words_keep_who_moves():
    assert ai.move_words("BTC −5% in a day") == "the price of BTC falls 5% in one day"
    assert ai.move_words("ETH +10% in a day") == "the price of ETH rises 10% in one day"


def test_api_explains_a_stored_strategy_with_only_its_facts(client, monkeypatch):
    strategies = client.get("/risk-cards").json()
    if not strategies:
        pytest.skip("no risk cards stored")
    sid = strategies[0]["strategy_id"]

    def echo(messages):
        body = messages[-1]["content"].split("\n\n", 1)[1].split("\n\nLast time")[0]
        return [re.sub(r"^\d+\. ", "", line) for line in body.splitlines()]
    monkeypatch.setattr(ai, "ask_ollama", echo)
    r = client.get(f"/explain/strategies/{sid}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["source"] == "local AI" and d["facts"] and len(d["sentences"]) == len(d["facts"])
    assert "not advice" in d["note"] and d["checks"]
    assert client.get("/explain/strategies/999999999").status_code == 404


def test_status_has_its_fields(client):
    d = client.get("/explain/status").json()
    assert set(d) == {"running", "has_model", "model"}



from types import SimpleNamespace as NS

from app.ai import trades as tr


def leg(kind, side, strike=None, lots=1):
    return NS(contract_type=kind, side=side, strike=strike, quantity_lots=lots)


def test_legs_in_words_say_which_way_it_gains():
    assert tr.describe_legs([leg("future", "long", lots=2)], "QHTEST") == \
        "It was long 2 lot(s) of QHTEST futures, so it gains when the price of QHTEST rises."
    assert "gains when the price of QHTEST falls" in tr.describe_legs([leg("future", "short")], "QHTEST")
    strangle = tr.describe_legs([leg("call", "short", 61200), leg("put", "short", 57600)], "QHTEST")
    assert "sold a QHTEST call at 61,200" in strangle and "stays between those two strikes" in strangle


def test_verdict_is_decided_by_rules_from_the_numbers():
    assert tr._explained(-3.2, -3.5, -2.9, -3.18)[0] == "yes"
    assert tr._explained(-3.96, -3.3, -2.6, -2.95)[0] == "mostly"
    assert tr._explained(1.19, 2.0, 2.7, 2.34)[0] == "no"
    assert tr._explained(-0.36, 0.2, 0.4, 0.29)[0] == "no"
    assert tr._explained(1.0, None, None, None)[0] == "not re-run"


def test_trade_verdicts_and_labels_are_never_reworded():
    for fixed in ("Trade: opened 01 Dec 2026 16:00 UTC", "In short: the price move explains this result.",
                  "Behaviour alarm when it opened: off."):
        assert fixed.startswith(ai.FIXED)


def test_trade_api_on_a_stored_strategy(client, monkeypatch):
    cards = client.get("/risk-cards").json()
    if not cards:
        pytest.skip("no risk cards stored")
    sid = cards[0]["strategy_id"]
    r = client.get(f"/explain/strategies/{sid}/trades?limit=3")
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["trades"]) <= 3 and sum(d["counts"].values()) == len(d["trades"])
    if not d["trades"]:
        pytest.skip("no finished trades")
    t = d["trades"][0]
    assert t["explained"] in ("yes", "mostly", "no", "not re-run") and t["verdict"].startswith("In short:")

    def echo(messages):
        body = messages[-1]["content"].split("\n\n", 1)[1].split("\n\nLast time")[0]
        return [re.sub(r"^\d+\. ", "", line) for line in body.splitlines()]
    monkeypatch.setattr(ai, "ask_ollama", echo)
    one = client.get(f"/explain/strategies/{sid}/trades/0").json()
    assert one["trade"]["opened_at"] == t["opened_at"] and one["facts"][0].startswith("Trade:")
    assert any(f.startswith("In short:") for f in one["facts"])
    assert client.get(f"/explain/strategies/{sid}/trades/49").status_code in (200, 404)
    assert client.get(f"/explain/strategies/{sid}/trades/99").status_code == 422



from app.engines import drift as dr
from app.ml import risk_model as rm


def fake_trades(n, start=0.0, bad_after=None):
    out = []
    for i in range(n):
        roi = -1.0 if bad_after is not None and i >= bad_after else (0.5 if i % 3 else -0.4)
        t0 = start + i * 86400
        out.append(dr.Trade(opened_at=t0, closed_at=t0 + 3600, roi_pct=roi, hold_hours=1.0, size_lots=1.0,
                            long=True, vol_24h=0.5, ret_24h=0.0, ret_7d=0.0))
    return out


def test_risk_model_points_use_only_the_past():
    pts = rm.strategy_points("TEST A", fake_trades(60), futures=True)
    assert len(pts) == 60 - rm.NEXT + 1 - rm.MIN_BEFORE
    assert all(p.window_closed > p.at for p in pts)
    assert len(pts[0].x) == len(rm.FEATURES)


def test_risk_model_scores_only_on_newer_points():
    pts = []
    for k in range(6):
        pts += rm.strategy_points(f"TEST {k}", fake_trades(80, bad_after=55 + k), futures=bool(k % 2))
    e = rm.evaluate(pts)
    assert e is not None and e.train_points + e.test_points <= len(pts)
    assert 0 <= e.model_brier <= 1 and 0 <= e.baseline_brier <= 1
    assert e.usable == (e.model_brier < e.baseline_brier)


def test_auc_and_brier():
    import numpy as np
    assert rm.auc(np.array([0.9, 0.8, 0.1]), np.array([1, 1, 0])) == 1.0
    assert rm.auc(np.array([0.5, 0.5]), np.array([1, 1])) is None
    assert rm.brier(np.array([1.0, 0.0]), np.array([1.0, 0.0])) == 0.0
