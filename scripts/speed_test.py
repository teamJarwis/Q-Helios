<<<<<<< HEAD
import argparse
import csv
import statistics
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"


def cases(client: httpx.Client) -> list[tuple[str, str, str, dict | None]]:
    strategies = client.get("/strategies?limit=200").json()
    real = [s for s in strategies if not s["name"].startswith(("TEST", "LIVECHECK"))]
    if len(real) < 3:
        sys.exit("Needs the Marketplace strategies in the database.")
    fut = next(s["id"] for s in real if s["instrument_type"] == "futures")
    opt = next(s["id"] for s in real if s["instrument_type"] == "options")
    hold = [{"strategy_id": s["id"], "amount_usd": 300} for s in real[:3]]
    subs = client.get("/subscribers").json()
    RISK = {"horizon_hours": 24, "days": 365, "trades_to_test": 10}
    c = [
        ("health", "GET", "/health", None),
        ("db-check (1 Neon trip)", "GET", "/db-check", None),
        ("strategies list", "GET", "/strategies?limit=200", None),
        ("scenarios list", "GET", "/scenarios?limit=500", None),
        ("positions of 1 strategy", "GET", f"/strategies/{fut}/positions?limit=50&open_only=false", None),
        ("market-data latest (BTC)", "GET", "/market-data/latest?symbol=BTCUSD", None),
        ("risk cards (all)", "GET", "/risk-cards", None),
        ("risk card (1)", "GET", f"/strategies/{fut}/risk-card", None),
        ("crash-test results", "GET", f"/crash-test-results?strategy_id={fut}&latest_only=true&limit=200", None),
        ("rules list", "GET", "/rules", None),
        ("rules check", "POST", "/rules/check", {}),
        ("accuracy", "GET", "/accuracy", None),
        ("marketplace risk", "GET", "/marketplace/risk", None),
        ("crash test futures (no save)", "POST", f"/strategies/{fut}/crash-test", {"save": False}),
        ("crash test options (no save)", "POST", f"/strategies/{opt}/crash-test", {"save": False}),
        ("VaR/ES futures", "POST", f"/strategies/{fut}/risk", RISK),
        ("VaR/ES options", "POST", f"/strategies/{opt}/risk", RISK),
        ("leverage", "POST", f"/strategies/{fut}/leverage", {"amount_usd": 1000, "levels": [0.5, 1, 2, 3, 5, 10]}),
        ("portfolio crash test (3)", "POST", "/portfolio/crash-test", {"holdings": hold}),
        ("portfolio VaR/ES (3)", "POST", "/portfolio/risk", {"holdings": hold}),
        ("what-if plans (3)", "POST", "/portfolio/what-if", {"holdings": hold}),
        ("builder (all 15)", "POST", "/portfolio/builder", {"budget_usd": 1000, "max_share_pct": 50}),
    ]
    if subs:
        c.append(("subscriber report", "GET", f"/subscribers/{subs[0]['id']}/report", None))
    return c


def main() -> None:
    ap = argparse.ArgumentParser(description="Time the running Q-Helios server.")
    ap.add_argument("--repeat", type=int, default=3, help="warm calls per endpoint (default 3)")
    ap.add_argument("--csv", help="also write the results to this CSV file")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    with httpx.Client(base_url=BASE, timeout=300) as client:
        try:
            client.get("/health")
        except httpx.HTTPError:
            sys.exit(f"No server at {BASE}: start it with  uvicorn app.main:app --reload")
        rows = []
        print(f"{'endpoint':32} {'first ms':>8} {'again ms':>8} {'server':>8} {'maths':>7}  first from  status")
        for name, method, path, body in cases(client):
            times, last, first_from = [], None, ""
            for _ in range(1 + args.repeat):
                t = time.perf_counter()
                r = client.request(method, path, json=body)
                times.append((time.perf_counter() - t) * 1000)
                first_from = first_from or {"hit": "memory", "miss": "worked out"}.get(r.headers.get("x-cache"), "no cache")
                last = r
            data = last.json() if last.headers.get("content-type", "").startswith("application/json") else {}
            took = data.get("took_ms") if isinstance(data, dict) else None
            eng = data.get("engine_ms") if isinstance(data, dict) else None
            warm = statistics.median(times[1:]) if args.repeat else times[0]
            row = dict(endpoint=name, cold_ms=round(times[0]), warm_ms=round(warm),
                       server_ms=round(took) if took is not None else None,
                       maths_ms=round(eng) if eng is not None else None,
                       first_from=first_from, bytes=len(last.content), status=last.status_code)
            rows.append(row)
            f = lambda v: "–" if v is None else f"{v:,}"
            print(f"{name:32} {f(row['cold_ms']):>8} {f(row['warm_ms']):>8} {f(row['server_ms']):>8} "
                  f"{f(row['maths_ms']):>7}  {first_from:10}  {last.status_code} ({len(last.content) / 1024:,.0f} KB)")
        print(f"\nTotal warm: {sum(r['warm_ms'] for r in rows):,} ms over {len(rows)} endpoints.")
        if args.csv:
            with open(args.csv, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            print(f"Written: {args.csv}")


if __name__ == "__main__":
    main()
=======
import argparse
import csv
import statistics
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"


def cases(client: httpx.Client) -> list[tuple[str, str, str, dict | None]]:
    strategies = client.get("/strategies?limit=200").json()
    real = [s for s in strategies if not s["name"].startswith(("TEST", "LIVECHECK"))]
    if len(real) < 3:
        sys.exit("Needs the Marketplace strategies in the database.")
    fut = next(s["id"] for s in real if s["instrument_type"] == "futures")
    opt = next(s["id"] for s in real if s["instrument_type"] == "options")
    hold = [{"strategy_id": s["id"], "amount_usd": 300} for s in real[:3]]
    subs = client.get("/subscribers").json()
    RISK = {"horizon_hours": 24, "days": 365, "trades_to_test": 10}
    c = [
        ("health", "GET", "/health", None),
        ("db-check (1 Neon trip)", "GET", "/db-check", None),
        ("strategies list", "GET", "/strategies?limit=200", None),
        ("scenarios list", "GET", "/scenarios?limit=500", None),
        ("positions of 1 strategy", "GET", f"/strategies/{fut}/positions?limit=50&open_only=false", None),
        ("market-data latest (BTC)", "GET", "/market-data/latest?symbol=BTCUSD", None),
        ("risk cards (all)", "GET", "/risk-cards", None),
        ("risk card (1)", "GET", f"/strategies/{fut}/risk-card", None),
        ("crash-test results", "GET", f"/crash-test-results?strategy_id={fut}&latest_only=true&limit=200", None),
        ("rules list", "GET", "/rules", None),
        ("rules check", "POST", "/rules/check", {}),
        ("accuracy", "GET", "/accuracy", None),
        ("marketplace risk", "GET", "/marketplace/risk", None),
        ("crash test futures (no save)", "POST", f"/strategies/{fut}/crash-test", {"save": False}),
        ("crash test options (no save)", "POST", f"/strategies/{opt}/crash-test", {"save": False}),
        ("VaR/ES futures", "POST", f"/strategies/{fut}/risk", RISK),
        ("VaR/ES options", "POST", f"/strategies/{opt}/risk", RISK),
        ("leverage", "POST", f"/strategies/{fut}/leverage", {"amount_usd": 1000, "levels": [0.5, 1, 2, 3, 5, 10]}),
        ("portfolio crash test (3)", "POST", "/portfolio/crash-test", {"holdings": hold}),
        ("portfolio VaR/ES (3)", "POST", "/portfolio/risk", {"holdings": hold}),
        ("what-if plans (3)", "POST", "/portfolio/what-if", {"holdings": hold}),
        ("builder (all 15)", "POST", "/portfolio/builder", {"budget_usd": 1000, "max_share_pct": 50}),
    ]
    if subs:
        c.append(("subscriber report", "GET", f"/subscribers/{subs[0]['id']}/report", None))
    return c


def main() -> None:
    ap = argparse.ArgumentParser(description="Time the running Q-Helios server.")
    ap.add_argument("--repeat", type=int, default=3, help="warm calls per endpoint (default 3)")
    ap.add_argument("--csv", help="also write the results to this CSV file")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    with httpx.Client(base_url=BASE, timeout=300) as client:
        try:
            client.get("/health")
        except httpx.HTTPError:
            sys.exit(f"No server at {BASE}: start it with  uvicorn app.main:app --reload")
        rows = []
        print(f"{'endpoint':32} {'first ms':>8} {'again ms':>8} {'server':>8} {'maths':>7}  first from  status")
        for name, method, path, body in cases(client):
            times, last, first_from = [], None, ""
            for _ in range(1 + args.repeat):
                t = time.perf_counter()
                r = client.request(method, path, json=body)
                times.append((time.perf_counter() - t) * 1000)
                first_from = first_from or {"hit": "memory", "miss": "worked out"}.get(r.headers.get("x-cache"), "no cache")
                last = r
            data = last.json() if last.headers.get("content-type", "").startswith("application/json") else {}
            took = data.get("took_ms") if isinstance(data, dict) else None
            eng = data.get("engine_ms") if isinstance(data, dict) else None
            warm = statistics.median(times[1:]) if args.repeat else times[0]
            row = dict(endpoint=name, cold_ms=round(times[0]), warm_ms=round(warm),
                       server_ms=round(took) if took is not None else None,
                       maths_ms=round(eng) if eng is not None else None,
                       first_from=first_from, bytes=len(last.content), status=last.status_code)
            rows.append(row)
            f = lambda v: "–" if v is None else f"{v:,}"
            print(f"{name:32} {f(row['cold_ms']):>8} {f(row['warm_ms']):>8} {f(row['server_ms']):>8} "
                  f"{f(row['maths_ms']):>7}  {first_from:10}  {last.status_code} ({len(last.content) / 1024:,.0f} KB)")
        print(f"\nTotal warm: {sum(r['warm_ms'] for r in rows):,} ms over {len(rows)} endpoints.")
        if args.csv:
            with open(args.csv, "w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
            print(f"Written: {args.csv}")


if __name__ == "__main__":
    main()
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
