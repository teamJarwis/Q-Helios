import argparse

import numpy as np

from app.data_sources.historical_scenarios import ASSETS, HOURS, LEAD, load_closes, load_iv
from app.schemas.scenario import ScenarioCreate

TAILS = (0.05, 0.01)
MIN_STRETCHES = 20
PREFIX = "Sampled: "


def tail_scenarios(
    closes: dict[str, np.ndarray], hours: int = HOURS, tails: tuple[float, ...] = TAILS, lead: str = LEAD,
    iv: np.ndarray | None = None,
) -> list[dict]:
    n = len(closes[lead])
    if n <= hours:
        return []
    moves = {a: (c[hours:] / c[:-hours] - 1.0) * 100.0 for a, c in closes.items()}
    lead_moves = moves[lead]
    iv_moves = None
    if iv is not None and len(iv) == n:
        iv_moves = (iv[hours:] / iv[:-hours] - 1.0) * 100.0
    out = []
    for direction in (-1, 1):
        for tail in tails:
            cut = np.quantile(lead_moves, tail if direction < 0 else 1 - tail)
            chosen = lead_moves <= cut if direction < 0 else lead_moves >= cut
            if chosen.sum() < MIN_STRETCHES or np.median(lead_moves[chosen]) * direction <= 0:
                continue
            sample = {
                "direction": direction, "tail": tail, "stretches": int(chosen.sum()),
                "total": len(lead_moves),
                "shocks": {a: round(float(np.median(m[chosen])), 2) for a, m in moves.items()},
                "iv_stretches": 0,
            }
            if iv_moves is not None:
                known = iv_moves[chosen]
                known = known[np.isfinite(known)]
                sample["iv_stretches"] = int(known.size)
                if known.size >= MIN_STRETCHES:
                    sample["shocks"]["IV"] = round(float(np.median(known)), 2)
            out.append(sample)
    return out


def to_scenario(sample: dict, days: int, lead: str = LEAD) -> dict:
    move = sample["shocks"][lead]
    word = "fall" if sample["direction"] < 0 else "rise"
    odds = round(1 / sample["tail"])
    others = ", ".join(f"{a} {v:+.1f}%" for a, v in sample["shocks"].items() if a != "IV")
    if "IV" in sample["shocks"]:
        vol_note = (f"{lead}'s implied volatility (from Delta's option prices) changed by a median "
                    f"{sample['shocks']['IV']:+.1f}% over the {sample['iv_stretches']} of those stretches where it's known.")
    else:
        vol_note = (f"Volatility isn't included: its change is known for only {sample.get('iv_stretches', 0)} of "
                    f"those stretches (at least {MIN_STRETCHES} needed).")
    return ScenarioCreate(
        name=f"{PREFIX}1-in-{odds} day {word} ({lead} {'+' if move > 0 else '−'}{abs(move):.1f}%)",
        description=(f"The {'worst' if word == 'fall' else 'biggest'} {sample['tail']:.0%} of {lead}'s 24-hour "
                     f"{word}s over the last {days} days ({sample['stretches']} of {sample['total']} hourly-start "
                     f"stretches). Each coin's number is its median move in those stretches: {others}. "
                     f"{vol_note}"),
        kind="sampled",
        shocks=sample["shocks"],
        horizon_hours=HOURS,
    ).model_dump()


def main() -> None:
    parser = argparse.ArgumentParser(description="Add sampled bad-day scenarios.")
    parser.add_argument("--days", type=int, default=365)
    args = parser.parse_args()

    from sqlalchemy import select

    from app.database.connection import SessionLocal
    from app.database.models import Scenario

    with SessionLocal() as db:
        times, closes = load_closes(db, args.days, ASSETS)
        samples = tail_scenarios(closes, iv=load_iv(db, times))
        if not samples:
            print(" Not enough price data to sample bad days.")
            return
        print(f"Looked at {times[0]:%d %b %Y} → {times[-1]:%d %b %Y} ({len(times)} hours with every coin's price)")
        names = []
        for sample in samples:
            data = to_scenario(sample, args.days)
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
                continue
            print("     " + ", ".join(f"{a} {v:+.1f}%" for a, v in data["shocks"].items()))
        for old in db.scalars(select(Scenario).where(
                Scenario.kind == "sampled", Scenario.name.like(f"{PREFIX}%"), Scenario.name.not_in(names))):
            print(" replaced older sample: " + old.name)
            db.delete(old)
        db.commit()


if __name__ == "__main__":
    main()
