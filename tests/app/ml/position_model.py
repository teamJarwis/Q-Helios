import csv
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from app.engines import crash_test as ct

HOUR = 3600
TRAIN_SHARE = 0.7
MIN_TEST = 10
FEATURES = ["hour", "weekday", "ret_1h", "ret_4h", "ret_24h", "ret_7d", "vol_24h", "pos_24h", "previous"]
ROUNDS = 150
PARAMS = dict(max_depth=3, eta=0.05, subsample=0.8, colsample_bytree=0.8,
              seed=7, nthread=1)


def market_features(times: np.ndarray, closes: np.ndarray, at: datetime) -> dict | None:
    t = ct.to_epoch_seconds(at)
    i = int(np.searchsorted(times, t - HOUR, side="right")) - 1
    if i < 24 * 7 or t - (times[i] + HOUR) > 2 * HOUR:
        return None
    c = closes
    last24 = c[i - 24:i + 1]
    hourly = np.diff(np.log(last24))
    low, high = last24.min(), last24.max()
    return {
        "hour": at.hour, "weekday": at.weekday(),
        "ret_1h": (c[i] / c[i - 1] - 1) * 100, "ret_4h": (c[i] / c[i - 4] - 1) * 100,
        "ret_24h": (c[i] / c[i - 24] - 1) * 100, "ret_7d": (c[i] / c[i - 24 * 7] - 1) * 100,
        "vol_24h": float(np.std(hourly) * 100),
        "pos_24h": float((c[i] - low) / (high - low)) if high > low else 0.5,
        "spot": float(c[i]),
    }


def direction_of(legs) -> int | None:
    if not legs or any(p.contract_type != "future" for p in legs):
        return None
    sides = {p.side for p in legs}
    return None if len(sides) > 1 else int(sides.pop() == "long")


def trade_size(legs) -> float | None:
    sizes = [float(p.quantity_lots) for p in legs if p.quantity_lots is not None]
    if not sizes or len(sizes) != len(legs) or min(sizes) <= 0:
        return None
    return float(np.median(sizes))


def strike_width(legs, spot: float) -> float | None:
    calls = [float(p.strike) for p in legs if p.contract_type == "call" and p.strike is not None]
    puts = [float(p.strike) for p in legs if p.contract_type == "put" and p.strike is not None]
    if len(calls) != 1 or len(puts) != 1 or len(legs) != 2:
        return None
    return ((calls[0] / spot - 1) + (1 - puts[0] / spot)) / 2 * 100


@dataclass
class Sample:
    strategy: str
    opened_at: datetime
    target: float
    previous: float
    features: dict = field(default_factory=dict)


def split(samples: list[Sample]) -> tuple[list[Sample], list[Sample]]:
    ordered = sorted(samples, key=lambda s: s.opened_at)
    cut = int(len(ordered) * TRAIN_SHARE)
    return ordered[:cut], ordered[cut:]


def matrix(samples: list[Sample], strategies: list[str]) -> np.ndarray:
    rows = []
    for s in samples:
        row = [s.features[f] if f != "previous" else s.previous for f in FEATURES]
        row += [1.0 if s.strategy == name else 0.0 for name in strategies]
        rows.append(row)
    return np.array(rows, dtype=float)


@dataclass
class StrategyScore:
    strategy: str
    task: str
    trained_on: int
    tested_on: int
    model: float
    last_trade_guess: float
    most_common_guess: float | None
    flip_guess: float | None
    usable: bool


def score_direction(name, test, predicted, trained_on, majority) -> StrategyScore:
    y = np.array([s.target for s in test])
    acc = lambda guess: float(np.mean(np.asarray(guess) == y) * 100)
    model = acc(predicted)
    last = acc([s.previous for s in test])
    common = acc(np.full(len(y), majority))
    flip = acc([1 - s.previous for s in test])
    return StrategyScore(name, "long/short", trained_on, len(test), round(model, 1), round(last, 1),
                         round(common, 1), round(flip, 1),
                         len(test) >= MIN_TEST and model > max(last, common, flip))


def score_width(name, test, predicted, trained_on) -> StrategyScore:
    y = np.array([s.target for s in test])
    model = float(np.median(np.abs(np.asarray(predicted) - y)))
    last = float(np.median(np.abs(np.array([s.previous for s in test]) - y)))
    return StrategyScore(name, "strike width %", trained_on, len(test), round(model, 3), round(last, 3),
                         None, None, len(test) >= MIN_TEST and model < last)


def size_error_pct(predicted_log, actual_log) -> float:
    return float(np.median(np.abs(np.exp(np.asarray(predicted_log) - np.asarray(actual_log)) - 1.0)) * 100)


def score_size(name, test, predicted, trained_on, usual) -> StrategyScore:
    y = np.array([s.target for s in test])
    model = size_error_pct(predicted, y)
    last = size_error_pct([s.previous for s in test], y)
    common = size_error_pct(np.full(len(y), usual), y)
    return StrategyScore(name, "size (lots)", trained_on, len(test), round(model, 1), round(last, 1),
                         round(common, 1), None, len(test) >= MIN_TEST and model < min(last, common))


def train(samples: list[Sample], names: list[str], task: str):
    import xgboost as xgb

    x, y = matrix(samples, names), np.array([s.target for s in samples])
    objective = "binary:logistic" if task == "long/short" else "reg:squarederror"
    return xgb.train({**PARAMS, "objective": objective}, xgb.DMatrix(x, label=y), num_boost_round=ROUNDS)


def fit_and_score(samples: dict[str, list[Sample]], task: str) -> list[StrategyScore]:
    import xgboost as xgb

    names = sorted(samples)
    parts = {n: split(samples[n]) for n in names}
    older_all = [s for n in names for s in parts[n][0]]
    if not older_all:
        return []
    model = train(older_all, names, task)

    scores = []
    for n in names:
        older, newer = parts[n]
        if not newer:
            continue
        predicted = model.predict(xgb.DMatrix(matrix(newer, names)))
        if task == "long/short":
            predicted = (predicted >= 0.5).astype(float)
            majority = float(round(np.mean([s.target for s in older]))) if older else 1.0
            scores.append(score_direction(n, newer, predicted, len(older), majority))
        elif task == "size (lots)":
            usual = float(np.median([s.target for s in older])) if older else newer[0].previous
            scores.append(score_size(n, newer, predicted, len(older), usual))
        else:
            scores.append(score_width(n, newer, predicted, len(older)))
    return scores


def guess_sides(samples: dict[str, list[Sample]], now_features: dict[str, dict],
                latest: dict[str, float], usable: set[str]) -> dict[str, tuple[str, float]]:
    import xgboost as xgb

    names = sorted(samples)
    wanted = [n for n in names if n in usable and n in now_features and n in latest]
    if not wanted:
        return {}
    model = train([s for n in names for s in samples[n]], names, "long/short")
    now = [Sample(n, now_features[n].get("at"), 0.0, latest[n], now_features[n]) for n in wanted]
    chance = model.predict(xgb.DMatrix(matrix(now, names)))
    return {n: ("long" if p >= 0.5 else "short", float(p)) for n, p in zip(wanted, chance)}


def guess_sizes(samples: dict[str, list[Sample]], now_features: dict[str, dict],
                latest: dict[str, float], usable: set[str]) -> dict[str, float]:
    import xgboost as xgb

    names = sorted(samples)
    wanted = [n for n in names if n in usable and n in now_features and n in latest]
    if not wanted:
        return {}
    model = train([s for n in names for s in samples[n]], names, "size (lots)")
    now = [Sample(n, now_features[n].get("at"), 0.0, latest[n], now_features[n]) for n in wanted]
    return {n: round(float(np.exp(v)), 4) for n, v in zip(wanted, model.predict(xgb.DMatrix(matrix(now, names))))}


SIZE_METHODS = ("model", "last trade", "usual size")


def choose_sizes(scores: list[StrategyScore], samples: dict[str, list[Sample]], now_features: dict[str, dict],
                 latest: dict[str, float]) -> dict[str, tuple[float, str, float]]:
    model_guess = guess_sizes(samples, now_features, latest, {sc.strategy for sc in scores})
    out = {}
    for sc in scores:
        if sc.task != "size (lots)" or sc.tested_on < MIN_TEST or sc.strategy not in latest:
            continue
        options = [(sc.last_trade_guess, 0, "last trade", math.exp(latest[sc.strategy])),
                   (sc.most_common_guess, 1, "usual size",
                    math.exp(float(np.median([x.target for x in samples[sc.strategy]])))),
                   (sc.model, 2, "model", model_guess.get(sc.strategy))]
        error, _, method, lots = min(o for o in options if o[3] is not None)
        out[sc.strategy] = (round(lots, 4), method, error)
    return out



def build_samples(strategies, cache, now: datetime | None = None) -> tuple[dict, dict, dict, dict, dict, dict]:
    from app.engines.runner import pick_trades

    directions: dict[str, list[Sample]] = {}
    widths: dict[str, list[Sample]] = {}
    now_features: dict[str, dict] = {}
    latest: dict[str, float] = {}
    sizes: dict[str, list[Sample]] = {}
    latest_size: dict[str, float] = {}
    cache.preload({s.underlying for s in strategies})
    for s in strategies:
        published = [p for p in s.positions if p.source == "published" and p.opened_at]
        trades, _ = pick_trades([p for p in published if p.closed_at] or published, 100_000)
        trades = sorted(trades, key=lambda legs: min(p.opened_at for p in legs))
        history = cache.history(s.underlying, 400)
        if history is None:
            continue
        times, _h, _l, closes = history
        previous = previous_size = None
        for legs in trades:
            opened = min(p.opened_at for p in legs)
            feats = market_features(times, closes, opened)
            size = trade_size(legs)
            if size is not None:
                if feats is not None and previous_size is not None:
                    sizes.setdefault(s.name, []).append(Sample(s.name, opened, math.log(size), previous_size, feats))
                previous_size = latest_size[s.name] = math.log(size)
            d = direction_of(legs)
            w = strike_width(legs, feats["spot"]) if feats else None
            target, bucket = (d, directions) if d is not None else (w, widths)
            if target is None:
                continue
            if feats is not None and previous is not None:
                bucket.setdefault(s.name, []).append(Sample(s.name, opened, float(target), previous, feats))
            previous = float(target)
            if d is not None:
                latest[s.name] = previous
        if now is not None and (s.name in latest or s.name in latest_size):
            feats = market_features(times, closes, now)
            if feats is not None:
                now_features[s.name] = feats
    return directions, widths, now_features, latest, sizes, latest_size


def save_guesses(db, strategies, guesses: dict, scores: list[StrategyScore], now: datetime,
                 size_guesses: dict | None = None) -> None:
    accuracy = {sc.strategy: sc.model for sc in scores if sc.task == "long/short"}
    size_guesses = size_guesses or {}
    for s in strategies:
        if s.name in guesses:
            s.model_side = guesses[s.name][0]
            s.model_side_accuracy_pct = accuracy[s.name]
            s.model_side_at = now
        else:
            s.model_side = s.model_side_accuracy_pct = s.model_side_at = None
        if s.name in size_guesses:
            s.model_size_lots, s.model_size_method, s.model_size_error_pct = size_guesses[s.name]
            s.model_size_at = now
        else:
            s.model_size_lots = s.model_size_method = s.model_size_error_pct = s.model_size_at = None
    db.commit()


def main() -> None:
    import argparse
    from datetime import timezone

    from sqlalchemy import select

    from app.database.connection import SessionLocal
    from app.database.models import Strategy
    from app.engines.runner import MarketCache, load_strategies

    parser = argparse.ArgumentParser(description="Train and score the position model.")
    parser.add_argument("--save", action="store_true",
                        help="save each usable strategy's guess for its next trade (crash tests use it)")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        strategies = list(load_strategies(db, list(db.scalars(select(Strategy.id)).all())).values())
        directions, widths, now_features, latest, sizes, latest_size = build_samples(
            strategies, MarketCache(db, "1h"), now)
        scores = fit_and_score(directions, "long/short")
        usable = {sc.strategy for sc in scores if sc.usable}
        guesses = guess_sides(directions, now_features, latest, usable)
        size_scores = fit_and_score(sizes, "size (lots)")
        size_guesses = choose_sizes(size_scores, sizes, now_features, latest_size)
        scores = scores + size_scores
        if args.save:
            save_guesses(db, strategies, guesses, scores, now, size_guesses)

    scores = scores + fit_and_score(widths, "strike width %")
    print(f"{'strategy':32} {'guessing':15} {'train':>5} {'test':>5} {'model':>8} {'last trade':>10} "
          f"{'most common':>11} {'flip':>6}  usable?")
    for sc in scores:
        unit = " pt" if sc.task == "strike width %" else "%"
        common = f"{sc.most_common_guess:.0f}{unit}" if sc.most_common_guess is not None else "—"
        flip = f"{sc.flip_guess:.0f}{unit}" if sc.flip_guess is not None else "—"
        fmt = (lambda v: f"{v:.2f}{unit}") if sc.task == "strike width %" else (lambda v: f"{v:.0f}{unit}")
        print(f"{sc.strategy[:32]:32} {sc.task:15} {sc.trained_on:5} {sc.tested_on:5} {fmt(sc.model):>8} "
              f"{fmt(sc.last_trade_guess):>10} {common:>11} {flip:>6}  {'YES' if sc.usable else 'no'}")
    print("\nlong/short: % of newer trades guessed right (higher is better); flip = the opposite of its last trade.")
    print("strike width: typical miss in percentage points (lower is better).")
    print("size: typical miss in % of the real size (lower is better); most common = its usual (median) size.")
    print(f"Usable (beats the simple guesses): {sum(s.usable for s in scores)} of {len(scores)} strategies.")
    if scores:
        out = Path(__file__).resolve().parent.parent.parent / "data" / "position_model.csv"
        out.parent.mkdir(exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(asdict(scores[0]).keys()))
            writer.writeheader()
            writer.writerows(asdict(s) for s in scores)
        print(f"Scores saved to {out}")
    print("\nNext-trade guesses (usable long/short strategies):")
    for name, (side, chance) in sorted(guesses.items()):
        print(f"   {name}: {side} (chance of long {chance:.0%})")
    print("Next-trade sizes (best method on each strategy's newer trades):")
    for name, (lots, method, error) in sorted(size_guesses.items()):
        print(f"   {name}: about {lots:,.0f} lots ({method}, typically {error:.0f}% off)")
    if args.save:
        print("Saved to the strategies table (other strategies' old guesses cleared).")
    else:
        print("(Not saved: add --save to let crash tests use them.)")


if __name__ == "__main__":
    main()
