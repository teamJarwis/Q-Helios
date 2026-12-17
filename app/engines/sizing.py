from dataclasses import dataclass


@dataclass
class SizeLine:
    measure: str
    loss_pct: float | None
    max_amount_usd: float | None
    fits: bool | None


def capped(loss_pct: float | None, stop_loss_pct: float | None) -> float | None:
    if loss_pct is None:
        return None
    floor = -min(stop_loss_pct or 100.0, 100.0)
    return max(loss_pct, floor)


def size_line(measure: str, loss_pct: float | None, max_loss_usd: float,
              amount_usd: float | None, stop_loss_pct: float | None) -> SizeLine:
    loss = capped(loss_pct, stop_loss_pct)
    if loss is None:
        return SizeLine(measure, None, None, None)
    if loss >= 0:
        return SizeLine(measure, loss, None, None if amount_usd is None else True)
    most = max_loss_usd / (-loss / 100)
    fits = None if amount_usd is None else amount_usd <= most + 0.005
    return SizeLine(measure, loss, round(most, 2), fits)


def tightest(lines: list[SizeLine]) -> float | None:
    ceilings = [l.max_amount_usd for l in lines if l.max_amount_usd is not None]
    return min(ceilings) if ceilings else None
