import csv
import io
from datetime import datetime
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Position, Strategy
from app.engines import risk
from app.engines.risk_runner import load_moves, strategy_paths
from app.engines.runner import MarketCache, RunSettings, load_scenarios, load_strategies, run_strategy
from app.evaluation import evidence as ev
from app.schemas.base import RequestModel

router = APIRouter(tags=["Provider check"])

COLUMNS = ["symbol", "underlying", "contract_type", "side", "strike", "expiry", "quantity_lots", "entry_price",
           "opened_at", "closed_at", "pnl_pct"]
MAX_ROWS = 20_000
COINS = {"BTC", "ETH", "XRP", "SOL", "XAUT"}


class ProviderCheckRequest(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    underlying: str = Field(pattern=r"^(BTC|ETH|XRP|SOL|XAUT)$")
    csv: str = Field(min_length=1, max_length=5_000_000)
    min_trades: int = Field(20, ge=1, le=10_000, description="Delta's limit: at least this many finished trades.")
    max_worst_day_loss_pct: float = Field(100, gt=0, le=100,
                                          description="Delta's limit: the worst tested day must lose LESS than this.")
    max_one_in_100_loss_pct: float = Field(50, gt=0, le=100,
                                           description="Delta's limit: the 1-in-100 day must lose less than this.")


class LimitCheck(BaseModel):
    limit: str
    value: str
    met: bool | None


class ScenarioLine(BaseModel):
    scenario_name: str
    loss_pct: float | None
    near_miss_count: int


class ProviderCheckResponse(BaseModel):
    name: str
    legs: int
    trades: int
    worst_tested_day_pct: float | None
    worst_tested_day: str | None
    one_in_100_day_pct: float | None
    hidden_bad_weeks: int | None
    looked_fine_days: int | None
    worst_hidden_week_pct: float | None
    scenarios: list[ScenarioLine]
    limits: list[LimitCheck]
    meets_all_limits: bool
    note: str


NOTE = ("Built in memory from the uploaded history and never saved. Same engines as every listed strategy (its last "
        "10 trades on every scenario, a year of real moves). The limits are Delta's listing policy, set in the request; "
        "Q-Helios only measures. Percentages are of a $1,000 stake.")


def _time(value: str, row: int, col: str) -> datetime | None:
    if not value:
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Row {row}: {col} '{value}' is not a date (use ISO 8601, UTC)")
    if t.tzinfo is None:
        raise HTTPException(status_code=422, detail=f"Row {row}: {col} needs a time zone (e.g. ...Z for UTC)")
    return t


def _num(value: str, row: int, col: str, required: bool = False) -> Decimal | None:
    if value == "":
        if required:
            raise HTTPException(status_code=422, detail=f"Row {row}: {col} is empty")
        return None
    try:
        x = Decimal(value)
    except InvalidOperation:
        raise HTTPException(status_code=422, detail=f"Row {row}: {col} '{value}' is not a number")
    if not x.is_finite():
        raise HTTPException(status_code=422, detail=f"Row {row}: {col} must be a finite number")
    return x


def parse_legs(text: str) -> list[Position]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(status_code=422, detail=f"CSV is missing column(s): {', '.join(missing)}")
    legs = []
    for row, r in enumerate(reader, start=2):
        if row - 1 > MAX_ROWS:
            raise HTTPException(status_code=422, detail=f"At most {MAX_ROWS} rows")
        r = {k: (v or "").strip() for k, v in r.items() if k}
        if r["contract_type"] not in ("call", "put", "future"):
            raise HTTPException(status_code=422, detail=f"Row {row}: contract_type must be call, put or future")
        if r["side"] not in ("long", "short"):
            raise HTTPException(status_code=422, detail=f"Row {row}: side must be long or short")
        if r["underlying"] not in COINS:
            raise HTTPException(status_code=422, detail=f"Row {row}: underlying must be one of {', '.join(sorted(COINS))}")
        lots = _num(r["quantity_lots"], row, "quantity_lots", required=True)
        if lots <= 0:
            raise HTTPException(status_code=422, detail=f"Row {row}: quantity_lots must be above 0")
        legs.append(Position(
            symbol=r["symbol"] or f"{r['underlying']}USD", underlying=r["underlying"], contract_type=r["contract_type"],
            side=r["side"], strike=_num(r["strike"], row, "strike"), expiry=_time(r["expiry"], row, "expiry"),
            quantity_lots=lots, entry_price=_num(r["entry_price"], row, "entry_price"),
            opened_at=_time(r["opened_at"], row, "opened_at"), closed_at=_time(r["closed_at"], row, "closed_at"),
            pnl_pct=_num(r["pnl_pct"], row, "pnl_pct"), source="published"))
    if not legs:
        raise HTTPException(status_code=422, detail="CSV has no rows")
    return legs


def _iso(t):
    return "" if t is None else t.isoformat()


@router.get("/provider/sample.csv", response_class=PlainTextResponse)
def sample_csv(strategy_id: int = Query(...), db: Session = Depends(get_db)):
    s = load_strategies(db, [strategy_id]).get(strategy_id)
    if s is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    for p in sorted(s.positions, key=lambda p: (p.opened_at is None, p.opened_at or datetime.min)):
        if p.source != "published":
            continue
        w.writerow([p.symbol, p.underlying, p.contract_type, p.side, "" if p.strike is None else p.strike,
                    _iso(p.expiry), p.quantity_lots, "" if p.entry_price is None else p.entry_price,
                    _iso(p.opened_at), _iso(p.closed_at), "" if p.pnl_pct is None else p.pnl_pct])
    return PlainTextResponse(out.getvalue(), media_type="text/csv")


@router.post("/provider/check", response_model=ProviderCheckResponse)
def provider_check(body: ProviderCheckRequest, db: Session = Depends(get_db)):
    legs = parse_legs(body.csv)
    strategy = Strategy(name=body.name, provider="(pre-listing check)", underlying=body.underlying,
                        instrument_type="futures" if all(p.contract_type == "future" for p in legs) else "options")
    strategy.positions = legs
    settings = RunSettings(use_position_model=False)
    cache = MarketCache(db, settings.interval)
    outcomes = run_strategy(strategy, load_scenarios(db, None), settings, cache)
    _ends, moves = load_moves(cache, {p.underlying for p in legs}, 365, 24)
    paths = strategy_paths(strategy, settings, cache, moves, 24)
    if strategy in db:
        db.expunge(strategy)
    done = [o for o in outcomes if o.has_enough_data and o.loss_pct is not None]
    worst = min(done, key=lambda o: o.loss_pct, default=None)
    var99 = None if paths.path is None or len(paths.path) < risk.MIN_DAYS else round(risk.var_es(paths.path, 0.99)[0], 2)
    times, rois = ev.strategy_results(strategy)
    hidden = ev.hidden_weeks(body.name, times, rois)
    trades = len(rois)

    limits = [
        LimitCheck(limit=f"At least {body.min_trades} finished trades", value=str(trades), met=trades >= body.min_trades),
        LimitCheck(limit=f"Worst tested day loses less than {body.max_worst_day_loss_pct:g}%",
                   value="no number" if worst is None else f"{worst.loss_pct:.1f}% ({worst.scenario_name})",
                   met=None if worst is None else worst.loss_pct > -body.max_worst_day_loss_pct),
        LimitCheck(limit=f"1-in-100 day loses less than {body.max_one_in_100_loss_pct:g}%",
                   value="no number" if var99 is None else f"{var99:.1f}%",
                   met=None if var99 is None else var99 > -body.max_one_in_100_loss_pct),
    ]
    return ProviderCheckResponse(
        name=body.name, legs=len(legs), trades=trades,
        worst_tested_day_pct=None if worst is None else worst.loss_pct,
        worst_tested_day=None if worst is None else worst.scenario_name, one_in_100_day_pct=var99,
        hidden_bad_weeks=None if hidden is None else hidden.hidden_bad_weeks,
        looked_fine_days=None if hidden is None else hidden.looked_fine_days,
        worst_hidden_week_pct=None if hidden is None else hidden.worst_next_week_pct,
        scenarios=sorted((ScenarioLine(scenario_name=o.scenario_name, loss_pct=o.loss_pct,
                                       near_miss_count=o.near_miss_count) for o in outcomes),
                         key=lambda x: x.loss_pct if x.loss_pct is not None else 0),
        limits=limits, meets_all_limits=all(x.met is True for x in limits), note=NOTE)
