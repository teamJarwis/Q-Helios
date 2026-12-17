from __future__ import annotations

from dataclasses import dataclass, field

HALF = -50.0
WIPED = -99.5


@dataclass
class DeskLine:
    strategy_id: int
    strategy_name: str
    loss_pct: float | None
    subscribers: int
    subscribed_usd: float
    pnl_usd: float | None
    stake_1000_pct: float | None = None
    in_delta_terms: bool = False


@dataclass
class DeskDay:
    scenario_id: int
    scenario_name: str
    strategies: int = 0
    strategies_losing: int = 0
    subscriptions_losing: int = 0
    subscriptions_half: int = 0
    subscriptions_wiped: int = 0
    pnl_usd: float = 0.0
    wiped_usd: float = 0.0
    no_number: int = 0
    lines: list[DeskLine] = field(default_factory=list)


def desk_day(scenario_id: int, scenario_name: str, rows: list[tuple], factors: dict[int, float] | None = None) -> DeskDay:
    day = DeskDay(scenario_id, scenario_name)
    factors = factors or {}
    for sid, name, raw, subs, usd in rows:
        subs, usd = int(subs or 0), float(usd or 0)
        f = factors.get(sid)
        loss = raw if raw is None or f is None else (-100.0 if raw <= WIPED else max(raw * f, -100.0))
        pnl = None if loss is None else loss / 100.0 * usd
        day.lines.append(DeskLine(sid, name, None if loss is None else round(loss, 2), subs, usd,
                                  None if pnl is None else round(pnl, 2), raw, f is not None))
        day.strategies += 1
        if loss is None:
            day.no_number += 1
            continue
        day.pnl_usd += pnl
        if loss < 0:
            day.strategies_losing += 1
            day.subscriptions_losing += subs
        if loss <= HALF:
            day.subscriptions_half += subs
        if loss <= WIPED:
            day.subscriptions_wiped += subs
            day.wiped_usd += usd
    day.pnl_usd, day.wiped_usd = round(day.pnl_usd, 2), round(day.wiped_usd, 2)
    day.lines.sort(key=lambda x: x.pnl_usd if x.pnl_usd is not None else 0)
    return day


@dataclass
class DeskValue:
    stop_pct: float
    subscriptions_wiped_before: int = 0
    subscriptions_wiped_after: int = 0
    subscriptions_kept_from_wipeout: int = 0
    subscriptions_half_before: int = 0
    subscriptions_half_after: int = 0
    stop_orders_fired: int = 0
    pnl_before_usd: float = 0.0
    pnl_after_usd: float = 0.0
    money_kept_usd: float = 0.0


def with_stops(day: DeskDay, stop_pct: float) -> DeskValue:
    v = DeskValue(stop_pct)
    floor = -abs(stop_pct)
    for line in day.lines:
        if line.loss_pct is None:
            continue
        after = max(line.loss_pct, floor)
        v.pnl_before_usd += line.pnl_usd or 0.0
        v.pnl_after_usd += after / 100.0 * line.subscribed_usd
        if line.loss_pct <= WIPED:
            v.subscriptions_wiped_before += line.subscribers
        if after <= WIPED:
            v.subscriptions_wiped_after += line.subscribers
        if line.loss_pct <= HALF:
            v.subscriptions_half_before += line.subscribers
        if after <= HALF:
            v.subscriptions_half_after += line.subscribers
        if line.loss_pct <= floor:
            v.stop_orders_fired += line.subscribers
    v.subscriptions_kept_from_wipeout = v.subscriptions_wiped_before - v.subscriptions_wiped_after
    v.pnl_before_usd, v.pnl_after_usd = round(v.pnl_before_usd, 2), round(v.pnl_after_usd, 2)
    v.money_kept_usd = round(v.pnl_after_usd - v.pnl_before_usd, 2)
    return v
