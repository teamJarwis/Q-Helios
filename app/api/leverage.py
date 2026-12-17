import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.engines import leverage
from app.engines.risk_runner import load_moves, past_monthly_return, past_trade_rois, strategy_assets, strategy_paths
from app.engines.runner import MarketCache, RunSettings, load_strategies
from app.schemas.leverage import LeverageLevel, LeverageRequest, LeverageResponse

router = APIRouter(tags=["Leverage"])


@router.post("/strategies/{strategy_id}/leverage", response_model=LeverageResponse)
def strategy_leverage(strategy_id: int, body: LeverageRequest | None = None, db: Session = Depends(get_db)):
    started = time.perf_counter()
    body = body or LeverageRequest()
    strategy = load_strategies(db, [strategy_id]).get(strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    own = float(strategy.leverage) if strategy.leverage is not None else None
    settings = RunSettings()
    cache = MarketCache(db, settings.interval)
    ends, moves = load_moves(cache, strategy_assets(strategy, settings), body.days, body.horizon_hours)
    paths = strategy_paths(strategy, settings, cache, moves, body.horizon_hours, uncapped=True)
    rois = past_trade_rois(strategy)
    past, _ = past_monthly_return(strategy)

    def done(**kw) -> LeverageResponse:
        return LeverageResponse(strategy_id=strategy.id, strategy_name=strategy.name, amount_usd=body.amount_usd,
                                strategy_leverage=own, past_trades=len(rois), days_used=len(ends),
                                took_ms=round((time.perf_counter() - started) * 1000, 1), **kw)

    if paths.path is None:
        return done(has_enough_data=False, coin=None, loss_per_1pct_move_pct=None, levels=[],
                    explanation=f"No number: {paths.reason}. Q-Helios only shows a number when it has the data.")

    main = max(paths.greeks, key=lambda g: abs(g.delta_usd_per_1pct), default=None)
    per_1pct = abs(main.delta_usd_per_1pct) / settings.capital_usd * 100 if main else None
    futures_only = strategy.instrument_type == "futures"
    table = leverage.levels_table(paths.path, body.levels, body.stop_loss_pct,
                                  per_1pct if futures_only else None, past, rois)
    usd = lambda pct: round(pct * body.amount_usd / 100, 2)
    levels = [LeverageLevel(
        leverage=x.leverage, var_99_pct=x.var_99_pct, var_99_usd=usd(x.var_99_pct), es_99_pct=x.es_99_pct,
        es_99_usd=usd(x.es_99_pct), worst_day_pct=x.worst_day_pct, worst_day_usd=usd(x.worst_day_pct),
        wipeout_days=x.wipeout_days, wipeout_share_pct=x.wipeout_share_pct, stop_days=x.stop_days,
        wipeout_move_pct=x.wipeout_move_pct, past_return_30d_pct=x.past_return_30d_pct,
        past_return_30d_usd=usd(x.past_return_30d_pct) if x.past_return_30d_pct is not None else None,
        past_trades_wiped=x.past_trades_wiped) for x in table]

    one = next((x for x in levels if x.leverage == 1.0), levels[0])
    text = (f"Measured on {len(ends):,} real {body.horizon_hours}-hour moves replayed on {paths.label}. "
            f"×1 is the size {strategy.name} trades on Delta"
            + (f" (it already uses {own:g}× leverage there)" if own else "") + "; ×2 means positions twice that "
            f"size for the same ${body.amount_usd:,.0f}, so every gain and every loss is twice as big, until the "
            f"money is gone. At ×{one.leverage:g} the average loss on the worst 1 day in 100 is "
            f"${abs(min(one.es_99_usd, 0)):,.0f}.")
    first_wipe = next((x for x in levels if x.wipeout_days > 0), None)
    if first_wipe:
        text += (f" From ×{first_wipe.leverage:g}, real days in this period would have taken the whole amount "
                 f"({first_wipe.wipeout_days} day{'s' if first_wipe.wipeout_days != 1 else ''}).")
    if main and futures_only:
        text += (f" The move against it that wipes out the money comes from its sensitivity to {main.asset}"
                 f" ({per_1pct:.2f}% of the amount per 1% move at ×1); Delta liquidates a little before that,"
                 f" at its maintenance margin.")
    elif main:
        text += (" It trades options, whose losses speed up as the price moves, so no single 'wipe-out move' is"
                 " shown: the count of real days that took the whole amount is the measure to look at.")
    text += " Past returns scale the same way and are not a forecast. Options to compare, not advice."
    return done(has_enough_data=True, coin=main.asset if main else None,
                loss_per_1pct_move_pct=round(per_1pct, 4) if per_1pct is not None else None,
                levels=levels, explanation=text)
