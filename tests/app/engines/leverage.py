from dataclasses import dataclass

import numpy as np

from app.engines import risk

DEFAULT_LEVELS = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)


@dataclass
class Level:
    leverage: float
    var_99_pct: float
    es_99_pct: float
    worst_day_pct: float
    wipeout_days: int
    wipeout_share_pct: float
    stop_days: int | None
    wipeout_move_pct: float | None
    past_return_30d_pct: float | None
    past_trades_wiped: int | None


def levels_table(raw_pct: np.ndarray, levels: list[float], stop_loss_pct: float | None = None,
                 loss_per_1pct: float | None = None, past_return_pct: float | None = None,
                 past_rois: list[float] | None = None) -> list[Level]:
    raw = np.asarray(raw_pct, float)
    floor = -min(100.0, stop_loss_pct or 100.0)
    rois = np.asarray(past_rois or [], float)
    out = []
    for m in levels:
        scaled = m * raw
        path = np.maximum(scaled, floor)
        var, es = risk.var_es(path, 0.99)
        wiped = int(np.sum(scaled <= -100.0))
        sens = abs(loss_per_1pct or 0.0) * m
        out.append(Level(
            leverage=float(m), var_99_pct=round(var, 2), es_99_pct=round(es, 2),
            worst_day_pct=round(float(path.min()), 2), wipeout_days=wiped,
            wipeout_share_pct=round(100.0 * wiped / len(raw), 2) if len(raw) else 0.0,
            stop_days=int(np.sum(scaled <= floor)) if stop_loss_pct else None,
            wipeout_move_pct=round(100.0 / sens, 2) if sens > 1e-9 else None,
            past_return_30d_pct=round(m * past_return_pct, 3) if past_return_pct is not None else None,
            past_trades_wiped=int(np.sum(m * rois <= -100.0)) if len(rois) else None,
        ))
    return out
