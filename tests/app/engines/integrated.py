from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from app.database.models import Scenario, Strategy
from app.engines import crash_test as ct
from app.engines import risk
from app.engines.risk_runner import load_moves, strategy_assets, strategy_paths
from app.engines.runner import MarketCache, RunSettings, run_strategy

ENGINE_VERSION = "integrated-v1"


@dataclass
class Card:
    strategy_id: int
    has_enough_data: bool
    model_side: str | None
    model_side_accuracy_pct: float | None
    var_95_pct: float | None
    var_99_pct: float | None
    es_95_pct: float | None
    es_99_pct: float | None
    worst_day_pct: float | None
    worst_day_end: datetime | None
    days_used: int
    greeks: list[dict]
    crash: list[dict]
    worst_scenario_id: int | None
    worst_scenario_loss_pct: float | None
    subscribers: int | None
    total_subscribed_usd: float | None
    money_at_risk_99_usd: float | None
    summary: str
    engine_version: str
    calculated_at: datetime


class MovesCache:

    def __init__(self, cache: MarketCache, days: int, hours: int):
        self.cache, self.days, self.hours = cache, days, hours
        self._moves: dict = {}

    def get(self, assets: set[str]):
        key = frozenset(assets)
        if key not in self._moves:
            self._moves[key] = load_moves(self.cache, set(assets), self.days, self.hours)
        return self._moves[key]


def score_strategy(strategy: Strategy, scenarios: list[Scenario], settings: RunSettings,
                   cache: MarketCache, moves_cache: MovesCache, now: datetime | None = None) -> Card:
    now = now or datetime.now(timezone.utc)

    outcomes = run_strategy(strategy, scenarios, settings, cache)
    crash = [{"scenario_id": o.scenario_id, "scenario_name": o.scenario_name,
              "has_enough_data": o.has_enough_data, "loss_pct": o.loss_pct,
              "loss_low_pct": o.loss_low_pct, "loss_high_pct": o.loss_high_pct,
              "near_miss_count": o.near_miss_count} for o in outcomes]
    with_numbers = [o for o in outcomes if o.has_enough_data and o.loss_pct is not None]
    worst = min(with_numbers, key=lambda o: o.loss_pct) if with_numbers else None

    ends, moves = moves_cache.get(strategy_assets(strategy, settings))
    paths = strategy_paths(strategy, settings, cache, moves, moves_cache.hours)
    dist = risk.summarise(paths.path) if paths.path is not None else None

    money = float(strategy.total_subscribed_usd) if strategy.total_subscribed_usd is not None else None
    at_risk = money * dist.var[0.99] / 100.0 if (money is not None and dist) else None

    r = lambda v: None if v is None else round(float(v), 4)
    side = getattr(strategy, "model_side", None)
    return Card(
        strategy_id=strategy.id,
        has_enough_data=dist is not None or worst is not None,
        model_side=side,
        model_side_accuracy_pct=r(strategy.model_side_accuracy_pct) if side else None,
        var_95_pct=r(dist.var[0.95]) if dist else None, var_99_pct=r(dist.var[0.99]) if dist else None,
        es_95_pct=r(dist.es[0.95]) if dist else None, es_99_pct=r(dist.es[0.99]) if dist else None,
        worst_day_pct=r(dist.worst) if dist else None,
        worst_day_end=datetime.fromtimestamp(int(ends[dist.worst_index]), tz=timezone.utc) if dist else None,
        days_used=dist.days if dist else 0,
        greeks=[{k: (round(v, 4) if isinstance(v, float) else v) for k, v in vars(g).items()} for g in paths.greeks],
        crash=crash,
        worst_scenario_id=worst.scenario_id if worst else None,
        worst_scenario_loss_pct=r(worst.loss_pct) if worst else None,
        subscribers=strategy.subscribers, total_subscribed_usd=money,
        money_at_risk_99_usd=round(at_risk, 2) if at_risk is not None else None,
        summary=_summary(strategy, dist, worst, paths, at_risk, side),
        engine_version=ENGINE_VERSION, calculated_at=now,
    )


def _summary(strategy, dist, worst, paths, at_risk, side) -> str:
    if dist is None and worst is None:
        return f"No number for {strategy.name}: {paths.reason or 'not enough data'}."
    parts = []
    if worst is not None:
        parts.append(f"Worst scenario: {worst.scenario_name}, about {worst.loss_pct:+.0f}% of the stake.")
    if dist is not None:
        parts.append(f"On 1 day in 100 it would lose at least {abs(min(dist.var[0.99], 0)):.1f}% "
                     f"(VaR 99%), {abs(min(dist.es[0.99], 0)):.1f}% on average on those days (ES 99%).")
    if at_risk is not None and at_risk < 0:
        parts.append(f"Across its ${float(strategy.total_subscribed_usd):,.0f} of subscriptions that's about "
                     f"${abs(at_risk):,.0f} on a 1-in-100 day.")
    if side:
        parts.append(f"Tested on its {side} trades: the position model expects its next trade to be {side}.")
    return " ".join(parts)


def score_all(strategies: list[Strategy], scenarios: list[Scenario], cache: MarketCache,
              days: int = 365, hours: int = 24) -> list[Card]:
    settings = RunSettings()
    cache.preload({p.underlying for s in strategies for p in s.positions} | {s.underlying for s in strategies})
    moves_cache = MovesCache(cache, days, hours)
    now = datetime.now(timezone.utc)
    return [score_strategy(s, scenarios, settings, cache, moves_cache, now) for s in strategies]
