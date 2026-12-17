<<<<<<< HEAD
import json
import sys
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text

sys.path.insert(0, ".")
from app.database.connection import engine

sys.stdout.reconfigure(encoding="utf-8")
API = "http://127.0.0.1:8000"
c = httpx.Client(base_url=API, timeout=120)
TABLES = ["strategies", "positions", "scenarios", "market_data", "crash_test_results",
          "rules", "subscribers", "subscriptions", "risk_cards"]
rows, ops_seen = [], set()


def counts():
    with engine.connect() as conn:
        return {t: conn.execute(text(f"select count(*) from {t}")).scalar() for t in TABLES}


def in_db(sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).first()


def call(method, path, template, expect, **kw):
    r = c.request(method, path, **kw)
    ops_seen.add(f"{method} {template}")
    ok = r.status_code == expect
    rows.append((ok, method, path, expect, r.status_code, r.elapsed.total_seconds() * 1000))
    if not ok:
        print(f"   !! {method} {path} → {r.status_code}: {r.text[:300]}")
    return r


def check(label, condition):
    rows.append((bool(condition), "CHECK", label, "", "", 0))
    if not condition:
        print(f"   !! check failed: {label}")


def clean_up():
    removed = 0
    for s in c.get("/strategies?limit=200").json():
        if s["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/strategies/{s['id']}").status_code == 204
    for s in c.get("/scenarios?limit=500").json():
        if s["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/scenarios/{s['id']}").status_code == 204
    for s in c.get("/subscribers").json():
        if s["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/subscribers/{s['id']}").status_code == 204
    for r in c.get("/rules").json():
        if r["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/rules/{r['id']}").status_code == 204
    for x in c.get("/market-data?symbol=LIVECHECKUSD").json():
        removed += c.delete(f"/market-data/{x['id']}").status_code == 204
    return removed


print("Leftover LIVECHECK rows removed before starting:", clean_up())
before = counts()
now = datetime.now(timezone.utc)
try:

    call("GET", "/", "/", 200)
    call("GET", "/health", "/health", 200)
    check("db-check names the database", call("GET", "/db-check", "/db-check", 200).json().get("database"))

    btc = call("GET", "/market-data/latest?symbol=BTCUSD", "/market-data/latest", 200).json()
    spot = btc["close"]
    check("symbols list includes BTCUSD",
          any(s["symbol"] == "BTCUSD" for s in call("GET", "/market-data/symbols", "/market-data/symbols", 200).json()))
    t0 = datetime(2020, 1, 1, tzinfo=timezone.utc)
    candle = call("POST", "/market-data", "/market-data", 201, json={
        "symbol": "livecheckusd", "observed_at": t0.isoformat(), "close": 100, "high": 101, "low": 99,
        "open": 100, "source": "livecheck"}).json()
    check("candle saved in Neon with tidied symbol",
          in_db("select symbol, close from market_data where id=:i", i=candle["id"]) == ("LIVECHECKUSD", 100))
    call("POST", "/market-data/bulk", "/market-data/bulk", 200, json={"candles": [
        {"symbol": "LIVECHECKUSD", "observed_at": (t0 + timedelta(hours=h)).isoformat(), "close": 100 + h,
         "source": "livecheck"} for h in (1, 2)]})
    listed = call("GET", "/market-data?symbol=LIVECHECKUSD", "/market-data", 200).json()
    check("3 LIVECHECK candles read back in time order", [x["close"] for x in listed] == [100, 101, 102])
    call("POST", "/market-data", "/market-data", 422, json={"symbol": "X", "observed_at": t0.isoformat(),
                                                            "close": 100, "high": 90, "low": 95})
    for x in listed:
        call("DELETE", f"/market-data/{x['id']}", "/market-data/{candle_id}", 204)
    call("DELETE", f"/market-data/{candle['id']}", "/market-data/{candle_id}", 404)

    n_before = len(c.get("/scenarios?limit=500").json())
    std = call("POST", "/scenarios/standard", "/scenarios/standard", 200).json()
    check("standard scenarios: 20 returned, none added twice",
          len(std) == 20 and len(c.get("/scenarios?limit=500").json()) == n_before)
    sc = call("POST", "/scenarios", "/scenarios", 201, json={
        "name": "LIVECHECK BTC −7% and ETH −9%", "kind": "fixed", "shocks": {" btc": -7, "eth": -9},
        "horizon_hours": 24}).json()
    check("scenario asset names tidied", sc["shocks"] == {"BTC": -7.0, "ETH": -9.0})
    check("scenario saved in Neon",
          in_db("select shocks->>'BTC', horizon_hours from scenarios where id=:i", i=sc["id"]) == ("-7.0", 24))
    call("GET", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 200)
    check("filter kind=fixed&asset=ETH finds it",
          sc["id"] in [s["id"] for s in call("GET", "/scenarios?kind=fixed&asset=eth&limit=500", "/scenarios", 200).json()])
    call("POST", "/scenarios", "/scenarios", 409, json={"name": sc["name"], "kind": "fixed", "shocks": {"BTC": 1}})
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 200, json={"description": "live check"})
    check("PATCH changed only the description",
          in_db("select description, shocks->>'ETH' from scenarios where id=:i", i=sc["id"]) == ("live check", "-9.0"))
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 422, json={"kind": "historical"})
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 422, json={"name": None})
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 422, json={"shocks": {"BTC": -150}})
    call("GET", "/scenarios/999999999", "/scenarios/{scenario_id}", 404)

    st = call("POST", "/strategies", "/strategies", 201, json={
        "name": "LIVECHECK BTC long", "provider": "LIVECHECK", "underlying": "BTC", "instrument_type": "futures",
        "subscribers": 3, "total_subscribed_usd": 3000}).json()
    sid = st["id"]
    check("strategy saved in Neon", in_db("select name from strategies where id=:i", i=sid) == ("LIVECHECK BTC long",))
    call("GET", f"/strategies/{sid}", "/strategies/{strategy_id}", 200)
    check("strategy in list", sid in [s["id"] for s in call("GET", "/strategies?limit=200", "/strategies", 200).json()])
    call("POST", "/strategies", "/strategies", 409, json={"name": "LIVECHECK BTC long", "provider": "x",
                                                         "underlying": "BTC", "instrument_type": "futures"})
    call("PATCH", f"/strategies/{sid}", "/strategies/{strategy_id}", 200, json={"style": "trend"})
    check("strategy PATCH saved", in_db("select style from strategies where id=:i", i=sid) == ("trend",))
    call("PATCH", f"/strategies/{sid}", "/strategies/{strategy_id}", 422, json={"leverage": -1})
    pos, entries = [], []
    for day in (6, 4, 2):
        opened = (now - timedelta(days=day)).replace(minute=0, second=0, microsecond=0)
        entries.append(c.get("/market-data", params={"symbol": "BTCUSD", "start": opened.isoformat(),
                                                     "limit": 1}).json()[0]["close"])
        pos.append(call("POST", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 201, json={
            "symbol": "BTCUSD", "underlying": "BTC", "contract_type": "future", "side": "long",
            "quantity_lots": 100, "entry_price": entries[-1],
            "opened_at": opened.isoformat(),
            "closed_at": (now - timedelta(days=day - 1)).isoformat(), "pnl_pct": 1.5}).json())
    check("positions saved in Neon",
          in_db("select count(*) from positions where strategy_id=:i", i=sid) == (3,))
    check("positions read back",
          len(call("GET", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 200).json()) == 3)
    call("GET", f"/positions/{pos[0]['id']}", "/positions/{position_id}", 200)
    call("PATCH", f"/positions/{pos[0]['id']}", "/positions/{position_id}", 200, json={"pnl_pct": 2.0})
    check("position PATCH saved", float(in_db("select pnl_pct from positions where id=:i", i=pos[0]["id"])[0]) == 2.0)
    call("POST", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 422, json={
        "symbol": "C-BTC", "underlying": "BTC", "contract_type": "call", "side": "long", "quantity_lots": 1})
    extra = call("POST", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 201, json={
        "symbol": "BTCUSD", "underlying": "BTC", "contract_type": "future", "side": "long", "quantity_lots": 1,
        "entry_price": 1, "opened_at": (now - timedelta(days=30)).isoformat(),
        "closed_at": (now - timedelta(days=29)).isoformat()}).json()
    call("DELETE", f"/positions/{extra['id']}", "/positions/{position_id}", 204)
    call("GET", f"/positions/{extra['id']}", "/positions/{position_id}", 404)

    btc_down10 = next(s for s in std if s["shocks"] == {"BTC": -10.0})
    ct = call("POST", f"/strategies/{sid}/crash-test", "/strategies/{strategy_id}/crash-test", 200,
              json={"scenario_ids": [sc["id"], btc_down10["id"]], "trades_to_test": 3}).json()
    loss = {r["scenario_id"]: r["loss_pct"] for r in ct["results"]}
    expected = -sorted(entries)[1] / 1000
    print(f"   crash test −10% BTC: engine {loss[btc_down10['id']]}%, by hand {expected:.2f}%")
    check("crash test: 0.1 BTC long, −10% BTC = −(0.1 × entry × 10%) / $1,000",
          loss[btc_down10["id"]] is not None and abs(loss[btc_down10["id"]] - expected) < 1.0)
    check("crash test: −7% scenario loses less than −10%", loss[sc["id"]] > loss[btc_down10["id"]])
    stored = call("GET", f"/crash-test-results?strategy_id={sid}", "/crash-test-results", 200).json()
    check("2 crash-test results stored", len(stored) == 2)
    call("GET", f"/crash-test-results/{stored[0]['id']}", "/crash-test-results/{result_id}", 200)
    call("DELETE", f"/crash-test-results/{stored[0]['id']}", "/crash-test-results/{result_id}", 204)
    call("GET", f"/crash-test-results/{stored[0]['id']}", "/crash-test-results/{result_id}", 404)
    call("POST", f"/strategies/{sid}/crash-test", "/strategies/{strategy_id}/crash-test", 200,
         json={"scenario_ids": [btc_down10["id"]], "trades_to_test": 3})

    real = c.get("/strategies?limit=200").json()
    real_ids = [s["id"] for s in real if not s["name"].startswith("LIVECHECK")][:2]
    pf = call("POST", "/portfolio/crash-test", "/portfolio/crash-test", 200, json={
        "holdings": [{"strategy_id": sid, "amount_usd": 500}, {"strategy_id": real_ids[0], "amount_usd": 500}]}).json()
    check("portfolio crash test has scenarios", len(pf["scenarios"]) > 0)
    call("POST", "/portfolio/crash-test", "/portfolio/crash-test", 404, json={
        "holdings": [{"strategy_id": 999999999, "amount_usd": 5}]})
    rk = call("POST", f"/strategies/{sid}/risk", "/strategies/{strategy_id}/risk", 200, json={"days": 90}).json()
    check("risk: VaR 99 and ES 99 are numbers, ES ≤ VaR",
          rk["has_enough_data"] and rk["es_99_pct"] <= rk["var_99_pct"])
    call("POST", f"/strategies/{sid}/risk", "/strategies/{strategy_id}/risk", 422, json={"days": 5})
    call("POST", "/portfolio/risk", "/portfolio/risk", 200, json={"days": 90, "holdings": [
        {"strategy_id": sid, "amount_usd": 500}, {"strategy_id": real_ids[0], "amount_usd": 500}]})
    cards = call("GET", "/risk-cards", "/risk-cards", 200).json()
    check("risk cards exist for the real strategies", len(cards) >= 15)
    call("GET", f"/strategies/{real_ids[0]}/risk-card", "/strategies/{strategy_id}/risk-card", 200)
    call("GET", f"/strategies/{sid}/risk-card", "/strategies/{strategy_id}/risk-card", 404)
    wi = call("POST", "/portfolio/what-if", "/portfolio/what-if", 200, json={
        "days": 90, "include_other_strategies": False,
        "holdings": [{"strategy_id": sid, "amount_usd": 500}, {"strategy_id": real_ids[1], "amount_usd": 500}]}).json()
    check("what-if: first plan is the current one, and it says it's not advice",
          wi["plans"][0]["kind"] == "current" and "not advice" in wi["explanation"])
    call("GET", "/marketplace/risk", "/marketplace/risk", 200)
    call("GET", "/marketplace/risk?threshold_pct=0", "/marketplace/risk", 422)

    sub = call("POST", "/subscribers", "/subscribers", 201, json={"name": "LIVECHECK Asha"}).json()
    check("subscriber saved in Neon", in_db("select name from subscribers where id=:i", i=sub["id"]) == ("LIVECHECK Asha",))
    call("GET", "/subscribers", "/subscribers", 200)
    call("PATCH", f"/subscribers/{sub['id']}", "/subscribers/{subscriber_id}", 200, json={"note": "live"})
    call("POST", "/subscribers", "/subscribers", 409, json={"name": "LIVECHECK Asha"})
    s1 = call("POST", f"/subscribers/{sub['id']}/subscriptions", "/subscribers/{subscriber_id}/subscriptions", 201,
              json={"strategy_id": sid, "amount_usd": 400, "stop_loss_pct": 20}).json()
    call("POST", f"/subscribers/{sub['id']}/subscriptions", "/subscribers/{subscriber_id}/subscriptions", 201,
         json={"strategy_id": real_ids[1], "amount_usd": 600})
    call("POST", f"/subscribers/{sub['id']}/subscriptions", "/subscribers/{subscriber_id}/subscriptions", 409,
         json={"strategy_id": sid, "amount_usd": 1})
    call("PATCH", f"/subscriptions/{s1['id']}", "/subscriptions/{subscription_id}", 200, json={"amount_usd": 450})
    check("subscription PATCH saved", float(in_db("select amount_usd from subscriptions where id=:i", i=s1["id"])[0]) == 450)
    check("subscriber total = 1050",
          call("GET", f"/subscribers/{sub['id']}", "/subscribers/{subscriber_id}", 200).json()["total_usd"] == 1050)
    rule = call("POST", "/rules", "/rules", 201, json={
        "name": "LIVECHECK stop at 20% if −10% costs 5%", "subscriber_id": sub["id"], "strategy_id": sid,
        "scenario_id": btc_down10["id"], "metric": "loss_pct", "threshold": 5, "action": "stop_loss",
        "stop_loss_pct": 20}).json()
    call("GET", "/rules", "/rules", 200)
    call("GET", f"/rules/{rule['id']}", "/rules/{rule_id}", 200)
    call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 200, json={"threshold": 4})
    chk = call("POST", "/rules/check", "/rules/check", 200, json={"rule_ids": [rule["id"]]}).json()
    check("rule fired on the −10% scenario, loss shown capped at the 20% stop",
          chk["triggered"] == 1 and chk["results"][0]["loss_with_stop_pct"] >= -20)
    call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 422, json={"stop_loss_pct": 2})
    alert = call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 200, json={"action": "alert"}).json()
    check("switching to a plain alert drops the stop-loss", alert["stop_loss_pct"] is None)
    call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 422, json={"action": "stop_loss"})
    rep = call("GET", f"/subscribers/{sub['id']}/report?include_other_strategies=false",
               "/subscribers/{subscriber_id}/report", 200).json()
    check("report has the subscriber's rule and what-if plans",
          any(r["rule_id"] == rule["id"] for r in rep["rules"]["results"]) and rep["what_if"]["plans"])
    call("DELETE", f"/subscriptions/{s1['id']}", "/subscriptions/{subscription_id}", 204)
    call("DELETE", f"/rules/{rule['id']}", "/rules/{rule_id}", 204)
    call("DELETE", f"/subscribers/{sub['id']}", "/subscribers/{subscriber_id}", 204)
    check("deleting the subscriber removed its subscriptions",
          in_db("select count(*) from subscriptions where subscriber_id=:i", i=sub["id"]) == (0,))

    call("DELETE", f"/strategies/{sid}", "/strategies/{strategy_id}", 204)
    check("strategy delete removed its positions and results",
          in_db("select (select count(*) from positions where strategy_id=:i)"
                " + (select count(*) from crash_test_results where strategy_id=:i)", i=sid) == (0,))
    call("DELETE", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 204)
    call("GET", f"/strategies/{sid}", "/strategies/{strategy_id}", 404)

finally:
    left_over = clean_up()
    if left_over:
        print(f"   !! the run stopped early: removed {left_over} LIVECHECK rows")

after = counts()
check(f"every table back to its starting count {json.dumps(before)}", after == before)
left = in_db("select (select count(*) from strategies where name like 'LIVECHECK%')"
             " + (select count(*) from scenarios where name like 'LIVECHECK%')"
             " + (select count(*) from subscribers where name like 'LIVECHECK%')"
             " + (select count(*) from market_data where symbol like 'LIVECHECK%')")
check("no LIVECHECK rows left", left == (0,))

all_ops = {f"{m.upper()} {p}" for p, ops in c.get("/openapi.json").json()["paths"].items() for m in ops}
missing = sorted(all_ops - ops_seen)
calls = [r for r in rows if r[1] != "CHECK"]
checks = [r for r in rows if r[1] == "CHECK"]
print(f"\nHTTP calls: {sum(r[0] for r in calls)}/{len(calls)} gave the expected status")
print(f"Data checks: {sum(r[0] for r in checks)}/{len(checks)} passed")
print(f"Endpoints covered: {len(all_ops & ops_seen)}/{len(all_ops)}" + (f"  missing: {missing}" if missing else ""))
slow = sorted(calls, key=lambda r: -r[5])[:5]
print("Slowest:", ", ".join(f"{r[1]} {r[2].split('?')[0]} {r[5]:.0f} ms" for r in slow))
sys.exit(0 if all(r[0] for r in rows) and not missing else 1)
=======
import json
import sys
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text

sys.path.insert(0, ".")
from app.database.connection import engine

sys.stdout.reconfigure(encoding="utf-8")
API = "http://127.0.0.1:8000"
c = httpx.Client(base_url=API, timeout=120)
TABLES = ["strategies", "positions", "scenarios", "market_data", "crash_test_results",
          "rules", "subscribers", "subscriptions", "risk_cards"]
rows, ops_seen = [], set()


def counts():
    with engine.connect() as conn:
        return {t: conn.execute(text(f"select count(*) from {t}")).scalar() for t in TABLES}


def in_db(sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).first()


def call(method, path, template, expect, **kw):
    r = c.request(method, path, **kw)
    ops_seen.add(f"{method} {template}")
    ok = r.status_code == expect
    rows.append((ok, method, path, expect, r.status_code, r.elapsed.total_seconds() * 1000))
    if not ok:
        print(f"   !! {method} {path} → {r.status_code}: {r.text[:300]}")
    return r


def check(label, condition):
    rows.append((bool(condition), "CHECK", label, "", "", 0))
    if not condition:
        print(f"   !! check failed: {label}")


def clean_up():
    removed = 0
    for s in c.get("/strategies?limit=200").json():
        if s["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/strategies/{s['id']}").status_code == 204
    for s in c.get("/scenarios?limit=500").json():
        if s["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/scenarios/{s['id']}").status_code == 204
    for s in c.get("/subscribers").json():
        if s["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/subscribers/{s['id']}").status_code == 204
    for r in c.get("/rules").json():
        if r["name"].startswith("LIVECHECK"):
            removed += c.delete(f"/rules/{r['id']}").status_code == 204
    for x in c.get("/market-data?symbol=LIVECHECKUSD").json():
        removed += c.delete(f"/market-data/{x['id']}").status_code == 204
    return removed


print("Leftover LIVECHECK rows removed before starting:", clean_up())
before = counts()
now = datetime.now(timezone.utc)
try:

    call("GET", "/", "/", 200)
    call("GET", "/health", "/health", 200)
    check("db-check names the database", call("GET", "/db-check", "/db-check", 200).json().get("database"))

    btc = call("GET", "/market-data/latest?symbol=BTCUSD", "/market-data/latest", 200).json()
    spot = btc["close"]
    check("symbols list includes BTCUSD",
          any(s["symbol"] == "BTCUSD" for s in call("GET", "/market-data/symbols", "/market-data/symbols", 200).json()))
    t0 = datetime(2020, 1, 1, tzinfo=timezone.utc)
    candle = call("POST", "/market-data", "/market-data", 201, json={
        "symbol": "livecheckusd", "observed_at": t0.isoformat(), "close": 100, "high": 101, "low": 99,
        "open": 100, "source": "livecheck"}).json()
    check("candle saved in Neon with tidied symbol",
          in_db("select symbol, close from market_data where id=:i", i=candle["id"]) == ("LIVECHECKUSD", 100))
    call("POST", "/market-data/bulk", "/market-data/bulk", 200, json={"candles": [
        {"symbol": "LIVECHECKUSD", "observed_at": (t0 + timedelta(hours=h)).isoformat(), "close": 100 + h,
         "source": "livecheck"} for h in (1, 2)]})
    listed = call("GET", "/market-data?symbol=LIVECHECKUSD", "/market-data", 200).json()
    check("3 LIVECHECK candles read back in time order", [x["close"] for x in listed] == [100, 101, 102])
    call("POST", "/market-data", "/market-data", 422, json={"symbol": "X", "observed_at": t0.isoformat(),
                                                            "close": 100, "high": 90, "low": 95})
    for x in listed:
        call("DELETE", f"/market-data/{x['id']}", "/market-data/{candle_id}", 204)
    call("DELETE", f"/market-data/{candle['id']}", "/market-data/{candle_id}", 404)

    n_before = len(c.get("/scenarios?limit=500").json())
    std = call("POST", "/scenarios/standard", "/scenarios/standard", 200).json()
    check("standard scenarios: 20 returned, none added twice",
          len(std) == 20 and len(c.get("/scenarios?limit=500").json()) == n_before)
    sc = call("POST", "/scenarios", "/scenarios", 201, json={
        "name": "LIVECHECK BTC −7% and ETH −9%", "kind": "fixed", "shocks": {" btc": -7, "eth": -9},
        "horizon_hours": 24}).json()
    check("scenario asset names tidied", sc["shocks"] == {"BTC": -7.0, "ETH": -9.0})
    check("scenario saved in Neon",
          in_db("select shocks->>'BTC', horizon_hours from scenarios where id=:i", i=sc["id"]) == ("-7.0", 24))
    call("GET", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 200)
    check("filter kind=fixed&asset=ETH finds it",
          sc["id"] in [s["id"] for s in call("GET", "/scenarios?kind=fixed&asset=eth&limit=500", "/scenarios", 200).json()])
    call("POST", "/scenarios", "/scenarios", 409, json={"name": sc["name"], "kind": "fixed", "shocks": {"BTC": 1}})
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 200, json={"description": "live check"})
    check("PATCH changed only the description",
          in_db("select description, shocks->>'ETH' from scenarios where id=:i", i=sc["id"]) == ("live check", "-9.0"))
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 422, json={"kind": "historical"})
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 422, json={"name": None})
    call("PATCH", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 422, json={"shocks": {"BTC": -150}})
    call("GET", "/scenarios/999999999", "/scenarios/{scenario_id}", 404)

    st = call("POST", "/strategies", "/strategies", 201, json={
        "name": "LIVECHECK BTC long", "provider": "LIVECHECK", "underlying": "BTC", "instrument_type": "futures",
        "subscribers": 3, "total_subscribed_usd": 3000}).json()
    sid = st["id"]
    check("strategy saved in Neon", in_db("select name from strategies where id=:i", i=sid) == ("LIVECHECK BTC long",))
    call("GET", f"/strategies/{sid}", "/strategies/{strategy_id}", 200)
    check("strategy in list", sid in [s["id"] for s in call("GET", "/strategies?limit=200", "/strategies", 200).json()])
    call("POST", "/strategies", "/strategies", 409, json={"name": "LIVECHECK BTC long", "provider": "x",
                                                         "underlying": "BTC", "instrument_type": "futures"})
    call("PATCH", f"/strategies/{sid}", "/strategies/{strategy_id}", 200, json={"style": "trend"})
    check("strategy PATCH saved", in_db("select style from strategies where id=:i", i=sid) == ("trend",))
    call("PATCH", f"/strategies/{sid}", "/strategies/{strategy_id}", 422, json={"leverage": -1})
    pos, entries = [], []
    for day in (6, 4, 2):
        opened = (now - timedelta(days=day)).replace(minute=0, second=0, microsecond=0)
        entries.append(c.get("/market-data", params={"symbol": "BTCUSD", "start": opened.isoformat(),
                                                     "limit": 1}).json()[0]["close"])
        pos.append(call("POST", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 201, json={
            "symbol": "BTCUSD", "underlying": "BTC", "contract_type": "future", "side": "long",
            "quantity_lots": 100, "entry_price": entries[-1],
            "opened_at": opened.isoformat(),
            "closed_at": (now - timedelta(days=day - 1)).isoformat(), "pnl_pct": 1.5}).json())
    check("positions saved in Neon",
          in_db("select count(*) from positions where strategy_id=:i", i=sid) == (3,))
    check("positions read back",
          len(call("GET", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 200).json()) == 3)
    call("GET", f"/positions/{pos[0]['id']}", "/positions/{position_id}", 200)
    call("PATCH", f"/positions/{pos[0]['id']}", "/positions/{position_id}", 200, json={"pnl_pct": 2.0})
    check("position PATCH saved", float(in_db("select pnl_pct from positions where id=:i", i=pos[0]["id"])[0]) == 2.0)
    call("POST", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 422, json={
        "symbol": "C-BTC", "underlying": "BTC", "contract_type": "call", "side": "long", "quantity_lots": 1})
    extra = call("POST", f"/strategies/{sid}/positions", "/strategies/{strategy_id}/positions", 201, json={
        "symbol": "BTCUSD", "underlying": "BTC", "contract_type": "future", "side": "long", "quantity_lots": 1,
        "entry_price": 1, "opened_at": (now - timedelta(days=30)).isoformat(),
        "closed_at": (now - timedelta(days=29)).isoformat()}).json()
    call("DELETE", f"/positions/{extra['id']}", "/positions/{position_id}", 204)
    call("GET", f"/positions/{extra['id']}", "/positions/{position_id}", 404)

    btc_down10 = next(s for s in std if s["shocks"] == {"BTC": -10.0})
    ct = call("POST", f"/strategies/{sid}/crash-test", "/strategies/{strategy_id}/crash-test", 200,
              json={"scenario_ids": [sc["id"], btc_down10["id"]], "trades_to_test": 3}).json()
    loss = {r["scenario_id"]: r["loss_pct"] for r in ct["results"]}
    expected = -sorted(entries)[1] / 1000
    print(f"   crash test −10% BTC: engine {loss[btc_down10['id']]}%, by hand {expected:.2f}%")
    check("crash test: 0.1 BTC long, −10% BTC = −(0.1 × entry × 10%) / $1,000",
          loss[btc_down10["id"]] is not None and abs(loss[btc_down10["id"]] - expected) < 1.0)
    check("crash test: −7% scenario loses less than −10%", loss[sc["id"]] > loss[btc_down10["id"]])
    stored = call("GET", f"/crash-test-results?strategy_id={sid}", "/crash-test-results", 200).json()
    check("2 crash-test results stored", len(stored) == 2)
    call("GET", f"/crash-test-results/{stored[0]['id']}", "/crash-test-results/{result_id}", 200)
    call("DELETE", f"/crash-test-results/{stored[0]['id']}", "/crash-test-results/{result_id}", 204)
    call("GET", f"/crash-test-results/{stored[0]['id']}", "/crash-test-results/{result_id}", 404)
    call("POST", f"/strategies/{sid}/crash-test", "/strategies/{strategy_id}/crash-test", 200,
         json={"scenario_ids": [btc_down10["id"]], "trades_to_test": 3})

    real = c.get("/strategies?limit=200").json()
    real_ids = [s["id"] for s in real if not s["name"].startswith("LIVECHECK")][:2]
    pf = call("POST", "/portfolio/crash-test", "/portfolio/crash-test", 200, json={
        "holdings": [{"strategy_id": sid, "amount_usd": 500}, {"strategy_id": real_ids[0], "amount_usd": 500}]}).json()
    check("portfolio crash test has scenarios", len(pf["scenarios"]) > 0)
    call("POST", "/portfolio/crash-test", "/portfolio/crash-test", 404, json={
        "holdings": [{"strategy_id": 999999999, "amount_usd": 5}]})
    rk = call("POST", f"/strategies/{sid}/risk", "/strategies/{strategy_id}/risk", 200, json={"days": 90}).json()
    check("risk: VaR 99 and ES 99 are numbers, ES ≤ VaR",
          rk["has_enough_data"] and rk["es_99_pct"] <= rk["var_99_pct"])
    call("POST", f"/strategies/{sid}/risk", "/strategies/{strategy_id}/risk", 422, json={"days": 5})
    call("POST", "/portfolio/risk", "/portfolio/risk", 200, json={"days": 90, "holdings": [
        {"strategy_id": sid, "amount_usd": 500}, {"strategy_id": real_ids[0], "amount_usd": 500}]})
    cards = call("GET", "/risk-cards", "/risk-cards", 200).json()
    check("risk cards exist for the real strategies", len(cards) >= 15)
    call("GET", f"/strategies/{real_ids[0]}/risk-card", "/strategies/{strategy_id}/risk-card", 200)
    call("GET", f"/strategies/{sid}/risk-card", "/strategies/{strategy_id}/risk-card", 404)
    wi = call("POST", "/portfolio/what-if", "/portfolio/what-if", 200, json={
        "days": 90, "include_other_strategies": False,
        "holdings": [{"strategy_id": sid, "amount_usd": 500}, {"strategy_id": real_ids[1], "amount_usd": 500}]}).json()
    check("what-if: first plan is the current one, and it says it's not advice",
          wi["plans"][0]["kind"] == "current" and "not advice" in wi["explanation"])
    call("GET", "/marketplace/risk", "/marketplace/risk", 200)
    call("GET", "/marketplace/risk?threshold_pct=0", "/marketplace/risk", 422)

    sub = call("POST", "/subscribers", "/subscribers", 201, json={"name": "LIVECHECK Asha"}).json()
    check("subscriber saved in Neon", in_db("select name from subscribers where id=:i", i=sub["id"]) == ("LIVECHECK Asha",))
    call("GET", "/subscribers", "/subscribers", 200)
    call("PATCH", f"/subscribers/{sub['id']}", "/subscribers/{subscriber_id}", 200, json={"note": "live"})
    call("POST", "/subscribers", "/subscribers", 409, json={"name": "LIVECHECK Asha"})
    s1 = call("POST", f"/subscribers/{sub['id']}/subscriptions", "/subscribers/{subscriber_id}/subscriptions", 201,
              json={"strategy_id": sid, "amount_usd": 400, "stop_loss_pct": 20}).json()
    call("POST", f"/subscribers/{sub['id']}/subscriptions", "/subscribers/{subscriber_id}/subscriptions", 201,
         json={"strategy_id": real_ids[1], "amount_usd": 600})
    call("POST", f"/subscribers/{sub['id']}/subscriptions", "/subscribers/{subscriber_id}/subscriptions", 409,
         json={"strategy_id": sid, "amount_usd": 1})
    call("PATCH", f"/subscriptions/{s1['id']}", "/subscriptions/{subscription_id}", 200, json={"amount_usd": 450})
    check("subscription PATCH saved", float(in_db("select amount_usd from subscriptions where id=:i", i=s1["id"])[0]) == 450)
    check("subscriber total = 1050",
          call("GET", f"/subscribers/{sub['id']}", "/subscribers/{subscriber_id}", 200).json()["total_usd"] == 1050)
    rule = call("POST", "/rules", "/rules", 201, json={
        "name": "LIVECHECK stop at 20% if −10% costs 5%", "subscriber_id": sub["id"], "strategy_id": sid,
        "scenario_id": btc_down10["id"], "metric": "loss_pct", "threshold": 5, "action": "stop_loss",
        "stop_loss_pct": 20}).json()
    call("GET", "/rules", "/rules", 200)
    call("GET", f"/rules/{rule['id']}", "/rules/{rule_id}", 200)
    call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 200, json={"threshold": 4})
    chk = call("POST", "/rules/check", "/rules/check", 200, json={"rule_ids": [rule["id"]]}).json()
    check("rule fired on the −10% scenario, loss shown capped at the 20% stop",
          chk["triggered"] == 1 and chk["results"][0]["loss_with_stop_pct"] >= -20)
    call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 422, json={"stop_loss_pct": 2})
    alert = call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 200, json={"action": "alert"}).json()
    check("switching to a plain alert drops the stop-loss", alert["stop_loss_pct"] is None)
    call("PATCH", f"/rules/{rule['id']}", "/rules/{rule_id}", 422, json={"action": "stop_loss"})
    rep = call("GET", f"/subscribers/{sub['id']}/report?include_other_strategies=false",
               "/subscribers/{subscriber_id}/report", 200).json()
    check("report has the subscriber's rule and what-if plans",
          any(r["rule_id"] == rule["id"] for r in rep["rules"]["results"]) and rep["what_if"]["plans"])
    call("DELETE", f"/subscriptions/{s1['id']}", "/subscriptions/{subscription_id}", 204)
    call("DELETE", f"/rules/{rule['id']}", "/rules/{rule_id}", 204)
    call("DELETE", f"/subscribers/{sub['id']}", "/subscribers/{subscriber_id}", 204)
    check("deleting the subscriber removed its subscriptions",
          in_db("select count(*) from subscriptions where subscriber_id=:i", i=sub["id"]) == (0,))

    call("DELETE", f"/strategies/{sid}", "/strategies/{strategy_id}", 204)
    check("strategy delete removed its positions and results",
          in_db("select (select count(*) from positions where strategy_id=:i)"
                " + (select count(*) from crash_test_results where strategy_id=:i)", i=sid) == (0,))
    call("DELETE", f"/scenarios/{sc['id']}", "/scenarios/{scenario_id}", 204)
    call("GET", f"/strategies/{sid}", "/strategies/{strategy_id}", 404)

finally:
    left_over = clean_up()
    if left_over:
        print(f"   !! the run stopped early: removed {left_over} LIVECHECK rows")

after = counts()
check(f"every table back to its starting count {json.dumps(before)}", after == before)
left = in_db("select (select count(*) from strategies where name like 'LIVECHECK%')"
             " + (select count(*) from scenarios where name like 'LIVECHECK%')"
             " + (select count(*) from subscribers where name like 'LIVECHECK%')"
             " + (select count(*) from market_data where symbol like 'LIVECHECK%')")
check("no LIVECHECK rows left", left == (0,))

all_ops = {f"{m.upper()} {p}" for p, ops in c.get("/openapi.json").json()["paths"].items() for m in ops}
missing = sorted(all_ops - ops_seen)
calls = [r for r in rows if r[1] != "CHECK"]
checks = [r for r in rows if r[1] == "CHECK"]
print(f"\nHTTP calls: {sum(r[0] for r in calls)}/{len(calls)} gave the expected status")
print(f"Data checks: {sum(r[0] for r in checks)}/{len(checks)} passed")
print(f"Endpoints covered: {len(all_ops & ops_seen)}/{len(all_ops)}" + (f"  missing: {missing}" if missing else ""))
slow = sorted(calls, key=lambda r: -r[5])[:5]
print("Slowest:", ", ".join(f"{r[1]} {r[2].split('?')[0]} {r[5]:.0f} ms" for r in slow))
sys.exit(0 if all(r[0] for r in rows) and not missing else 1)
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
