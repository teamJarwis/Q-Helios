import logging
import math
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError

from app.api.accuracy import router as accuracy_router
from app.api.crash_tests import router as crash_test_router
from app.api.account import router as account_router
from app.api.sltp import router as sltp_router
from app.api.delta import router as delta_router
from app.api.drift import router as drift_router
from app.api.explain import router as explain_router
from app.api.evidence import router as evidence_router
from app.api.desk import router as desk_router
from app.api.label import router as label_router
from app.api.provider import router as provider_router
from app.api.survey import router as survey_router
from app.api.wording import router as wording_router
from app.api.alerts import router as alerts_router
from app.api.market_data import router as market_data_router
from app.api.leverage import router as leverage_router
from app.api.marketplace import router as marketplace_router
from app.api.plans import router as plans_router
from app.api.portfolio import router as portfolio_router
from app.api.portfolios import router as portfolios_router
from app.api.positions import router as position_router
from app.api.routes import router as strategy_router
from app.api.risk import router as risk_router
from app.api.rules import router as rule_router
from app.api.scenarios import router as scenario_router
from app.api.sizing import router as sizing_router
from app.api.compare import router as compare_router
from app.api.autopilot import router as autopilot_router
from app.core import autopilot_loop
from app.api.brief import router as brief_router
from app.api.subscribers import router as subscriber_router
from app.core import auth, demo, hardening
from app.core.paths import ON_VERCEL
from app.core.response_cache import WARMER, ResponseCacheMiddleware
from app.database.connection import engine, read_engine

@asynccontextmanager
async def lifespan(app: FastAPI):
    demo.start()
    # On Vercel the app only runs while answering a request, so the background
    # cache warmer and the every-minute autopilot loop can't run there.
    if not demo._flag("QH_OFFLINE") and not ON_VERCEL:
        WARMER.start(app)
        autopilot_loop.start()
    yield
    demo.SNAPSHOT.save()


app = FastAPI(
    title="Q-Helios API",
    description="Backend for Q-Helios.",
    version="0.1.0",
    lifespan=lifespan,
)

log = logging.getLogger("q-helios")

app.add_middleware(ResponseCacheMiddleware)
app.add_middleware(demo.DemoMiddleware)
app.add_middleware(auth.AuthMiddleware)
app.add_middleware(hardening.HardeningMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=6)



def _json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


@app.exception_handler(RequestValidationError)
def bad_input(request: Request, error: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": _json_safe(jsonable_encoder(error.errors()))})


@app.exception_handler(OperationalError)
def database_unreachable(request: Request, error: OperationalError):
    log.error("Database unreachable on %s %s: %s", request.method, request.url.path, error)
    return JSONResponse(status_code=503, content={"detail": "The database can't be reached right now. Try again shortly."})


@app.exception_handler(IntegrityError)
def database_conflict(request: Request, error: IntegrityError):
    log.warning("Integrity error on %s %s: %s", request.method, request.url.path, error.orig)
    return JSONResponse(status_code=409, content={
        "detail": "This conflicts with data already saved (a duplicate, or a link to something that doesn't exist)."})


@app.exception_handler(DataError)
def database_bad_value(request: Request, error: DataError):
    log.warning("Data error on %s %s: %s", request.method, request.url.path, error.orig)
    return JSONResponse(status_code=422, content={"detail": "A value is too large or not valid for the database."})


app.include_router(account_router)
app.include_router(sltp_router)
app.include_router(strategy_router)
app.include_router(position_router)
app.include_router(scenario_router)
app.include_router(market_data_router)
app.include_router(crash_test_router)
app.include_router(portfolio_router)
app.include_router(rule_router)
app.include_router(risk_router)
app.include_router(sizing_router)
app.include_router(compare_router)
app.include_router(autopilot_router)
app.include_router(brief_router)
app.include_router(plans_router)
app.include_router(subscriber_router)
app.include_router(marketplace_router)
app.include_router(accuracy_router)
app.include_router(portfolios_router)
app.include_router(leverage_router)
app.include_router(drift_router)
app.include_router(explain_router)
app.include_router(evidence_router)
app.include_router(desk_router)
app.include_router(label_router)
app.include_router(provider_router)
app.include_router(survey_router)
app.include_router(wording_router)
app.include_router(alerts_router)
app.include_router(delta_router)


@app.get("/")
def read_root(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/app/")
    return {"message": "Welcome to the Q-Helios API", "frontend": "/app/", "docs": "/docs"}


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@app.get("/app", include_in_schema=False)
def frontend_redirect():
    return RedirectResponse("/app/")


app.mount("/app", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/db-check")
def db_check():
    try:
        with read_engine.connect() as connection:
            row = connection.execute(
                text("SELECT current_database(), now(), version()")
            ).one()
    except Exception as error:
        log.error("db-check failed: %s", error)
        raise HTTPException(status_code=503, detail="Database not reachable (see the server log)")
    return {
        "database": row[0],
        "server_time": row[1].isoformat(),
        "postgres_version": row[2],
    }


STATUS_EVERY_S = 30.0
_status: dict = {"at": None, "answer": None}


@app.get("/status")
def status_check():
    now = time.monotonic()
    if _status["at"] is None or now - _status["at"] >= STATUS_EVERY_S:
        try:
            with read_engine.connect() as connection:
                version = connection.execute(text("SELECT version()")).scalar_one()
            answer = {"database": "ok", "postgres_version": version.split(" on ")[0]}
        except Exception as error:
            log.error("status check failed: %s", error)
            answer = {"database": "unreachable", "postgres_version": None}
        answer["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _status.update(at=now, answer=answer)
    return {**_status["answer"], "age_s": round(now - _status["at"])}
