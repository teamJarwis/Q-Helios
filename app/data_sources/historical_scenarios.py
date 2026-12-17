import argparse
from datetime import datetime, timedelta, timezone

import numpy as np

from app.schemas.scenario import ScenarioCreate

ASSETS = ["BTC", "ETH", "XRP", "SOL", "XAUT"]
LEAD = "BTC"
HOURS = 24
MIN_GAP_DAYS = 7


def pick_big_days(
    times: list[datetime],
    closes: dict[str, np.ndarray],
    per_direction: int = 3,
    hours: int = HOURS,
    lead: str = LEAD,
    min_gap_days: float = MIN_GAP_DAYS,
) -> list[dict]:
    lead_close = closes[lead]
    n = len(lead_close)
    if n <= hours:
        return []
    moves = lead_close[hours:] / lead_close[:-hours] - 1.0
    picked: list[int] = []
    result = []
    for direction in (-1, 1):
        order = np.argsort(moves * -direction)
        count = 0
        for i in order:
            if count >= per_direction or moves[i] * direction <= 0:
                break
            if any(abs(times[int(i)] - times[j]) < timedelta(days=min_gap_days) for j in picked):
                continue
            picked.append(int(i))
            count += 1
            result.append({
                "start": times[i],
                "end": times[i + hours],
                "shocks": {a: round(float(c[i + hours] / c[i] - 1.0) * 100, 2) for a, c in closes.items()},
            })
    return result


def to_scenario(day: dict, lead: str = LEAD) -> dict:
    move = day["shocks"][lead]
    sign = "+" if move > 0 else "−"
    others = ", ".join(f"{a} {v:+.1f}%" for a, v in day["shocks"].items())
    shocks = dict(day["shocks"])
    if day.get("iv_change") is not None:
        shocks["IV"] = day["iv_change"]
        vol_note = f" {lead}'s implied volatility (from Delta's option prices) changed {day['iv_change']:+.1f}%."
    else:
        vol_note = (" Volatility's change that day isn't known (no saved implied volatility),"
                    " so it's left out; crash-test ranges already allow volatility 25% higher or lower.")
    return ScenarioCreate(
        name=f"Real day {day['end']:%d %b %Y}: {lead} {sign}{abs(move):.1f}%",
        description=(f"What really happened from {day['start']:%d %b %H:%M} to {day['end']:%d %b %H:%M} UTC: "
                     f"{others}. Prices from Delta Exchange (hourly closes).{vol_note}"),
        kind="historical",
        shocks=shocks,
        horizon_hours=HOURS,
        historical_date=day["end"].date(),
    ).model_dump()


def load_closes(db, days: int, assets: list[str] = ASSETS) -> tuple[list[datetime], dict[str, np.ndarray]]:
    from app.engines.runner import MarketCache

    since = datetime.now(timezone.utc) - timedelta(days=days)
    loaded = MarketCache(db, "1h")._fetch(list(assets), since)
    if LEAD not in loaded:
        return [], {}
    common = loaded[LEAD].times
    for raw in loaded.values():
        common = np.intersect1d(common, raw.times)
    keep = np.concatenate([[True], np.diff(common) == 3600]) if len(common) else np.array([], dtype=bool)
    kept = common[keep]
    closes = {a: raw.close[np.searchsorted(raw.times, kept)] for a, raw in loaded.items()}
    return [datetime.fromtimestamp(int(x), tz=timezone.utc) for x in kept], closes


def load_iv(db, times: list[datetime], asset: str = LEAD) -> np.ndarray:
    from app.engines.runner import MarketCache

    out = np.full(len(times), np.nan)
    if not times:
        return out
    raw = MarketCache(db, "1h")._fetch([asset], times[0]).get(asset)
    if raw is None:
        return out
    want = np.array([int(t.timestamp()) for t in times], dtype=np.int64)
    i = np.clip(np.searchsorted(raw.times, want), 0, len(raw.times) - 1)
    found = raw.times[i] == want
    out[found] = raw.iv[i[found]]
    return out


def iv_change(db, start: datetime, end: datetime, asset: str = LEAD) -> float | None:
    from sqlalchemy import func, select

    from app.database.models import MarketData

    values = []
    for moment in (start, end):
        value = db.scalars(
            select(MarketData.implied_volatility).where(
                MarketData.symbol == f"{asset}USD", MarketData.interval == "1h",
                MarketData.implied_volatility.is_not(None),
                MarketData.observed_at.between(moment - timedelta(hours=1), moment + timedelta(hours=1)),
            ).order_by(func.abs(func.extract("epoch", MarketData.observed_at - moment)))
            .limit(1)
        ).first()
        if value is None:
            return None
        values.append(float(value))
    return round((values[1] / values[0] - 1.0) * 100, 1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Add scenarios copied from real big days.")
    parser.add_argument("--per-direction", type=int, default=3)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--replace", action="store_true",
                        help='remove "Real day" scenarios from earlier runs that aren\'t picked now')
    args = parser.parse_args()

    from sqlalchemy import select

    from app.database.connection import SessionLocal
    from app.database.models import Scenario

    with SessionLocal() as db:
        times, closes = load_closes(db, args.days)
        days = pick_big_days(times, closes, args.per_direction)
        if times:
            print(f"Looked at {times[0]:%d %b %Y} → {times[-1]:%d %b %Y} ({len(times)} hours with every coin's price)")
        names = []
        for day in days:
            day["iv_change"] = iv_change(db, day["start"], day["end"])
            data = to_scenario(day)
            names.append(data["name"])
            exists = db.scalars(select(Scenario).where(Scenario.name == data["name"])).first()
            if exists is None:
                db.add(Scenario(**data))
                print("added: " + data["name"])
            elif exists.shocks != data["shocks"] or exists.description != data["description"]:
                exists.shocks, exists.description = data["shocks"], data["description"]
                print("updated: " + data["name"])
            else:
                print("   already there: " + data["name"])
            print("     " + ", ".join(f"{a} {v:+.1f}%" for a, v in data["shocks"].items()))
        if args.replace and days:
            old = db.scalars(select(Scenario).where(
                Scenario.kind == "historical", Scenario.name.like("Real day %"),
                Scenario.name.not_in(names))).all()
            for scenario in old:
                print(" removed older pick: " + scenario.name)
                db.delete(scenario)
        db.commit()
        if not days:
            print(" Not enough price data to find real days.")


if __name__ == "__main__":
    main()
