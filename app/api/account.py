import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.delta import account_risk, stop_health_for
from app.database.connection import get_db
from app.integrations.delta_orders import LIVE_URL, TESTNET_URL, DeltaClient
from app.schemas.base import RequestModel
from app.schemas.delta import AccountRisk, StopHealth

router = APIRouter(prefix="/account", tags=["Analyze my own account (read only, key never stored)"])

SLOTS = threading.BoundedSemaphore(3)

NOTE = ("Your key was used once, for this answer only. It is not saved, not logged and not kept in memory afterwards. "
        "Q-Helios only reads: it never places, changes or cancels an order. Facts, not advice.")


class AccountRequest(RequestModel):
    environment: Literal["demo", "live"]


class Target(BaseModel):
    style: str
    label: str
    price: float
    lots: float
    gain_usd: float
    why: str


class Suggestion(BaseModel):
    symbol: str
    side: Literal["long", "short"]
    lots: float
    entry_price: float
    mark_price: float | None
    liquidation_price: float | None
    current_stop: float | None
    stop_price: float | None
    stop_loss_usd: float | None
    stop_why: str
    warning: str | None
    targets: list[Target]


class AccountAnalysis(BaseModel):
    environment: Literal["demo", "live"]
    risk: AccountRisk
    stops: StopHealth
    suggestions: list[Suggestion] = Field(default_factory=list, description="Stop-loss and take-profit prices to copy into Delta yourself. Nothing is sent.")
    suggestions_note: str | None = None
    note: str


def _suggest(client) -> list[dict]:
    from app.integrations.suggest import CHART_HOURS, futures, suggestions

    held, orders = client.open_positions(), client.open_orders()
    syms = sorted({p.symbol for p in futures(held)})
    marks = {s: client.mark_price(s) for s in syms}
    charts = {s: client.candles(s, CHART_HOURS) for s in syms}
    return suggestions(held, orders, marks, charts)


def _looks_like_a_key(key: str, secret: str) -> bool:
    return 8 <= len(key) <= 128 and 8 <= len(secret) <= 256 and not any(c.isspace() for c in key + secret)


def _plain(err: HTTPException) -> HTTPException:
    text = str(err.detail)
    if "whitelist" in text:
        where = text.split("(")[1].split(")")[0] if "(" in text else "this server's address"
        return HTTPException(status_code=502, detail=(
            f"Delta refused this key from the address {where}, which isn't on the key's allowed list. On Delta, edit the "
            f"key (API Keys) and add {where}, or run Q-Helios on your own computer and add that address instead."))
    if "recognised the API key" in text or "doesn't know this API key" in text:
        return err
    if "invalid_api_key" in text or "invalid_signature" in text or "Unauthorized" in text:
        return HTTPException(status_code=502, detail="Delta didn't accept that key and secret. Check them, and that the "
                                                     "key is for the same account type you chose (demo or real).")
    return err


@router.post("/analyze", response_model=AccountAnalysis)
def analyze(body: AccountRequest, db: Session = Depends(get_db),
            x_delta_key: str | None = Header(default=None),
            x_delta_secret: str | None = Header(default=None)):
    key, secret = (x_delta_key or "").strip(), (x_delta_secret or "").strip()
    if not _looks_like_a_key(key, secret):
        raise HTTPException(status_code=422, detail="Enter your Delta API key and secret (no spaces).")
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Several accounts are being analysed right now. Try again in a moment.")
    client = DeltaClient(key, secret, LIVE_URL if body.environment == "live" else TESTNET_URL)
    del key, secret
    try:
        try:
            risk = account_risk(client, db, body.environment)
            stops = stop_health_for(client, db, body.environment)
        except HTTPException as err:
            raise _plain(err) from None
        try:
            ideas, ideas_note = _suggest(client), None
        except RuntimeError:
            ideas, ideas_note = [], "Delta didn't send the chart in time, so no stop or take-profit numbers this time. Try again."
        return AccountAnalysis(environment=body.environment, risk=risk, stops=stops, suggestions=ideas,
                               suggestions_note=ideas_note, note=NOTE)
    finally:
        client.key = client.secret = ""
        client.http.close()
        SLOTS.release()


from app.api.sltp import SlTpRequest, SlTpSend  # noqa: E402

_ADDRESS = {"at": 0.0, "value": None}


@router.get("/server-address")
def server_address():
    """The internet address this server uses to reach Delta: the one a visitor must allow on their API key."""
    import httpx

    if time.monotonic() - _ADDRESS["at"] > 600 or _ADDRESS["value"] is None:
        try:
            _ADDRESS["value"] = httpx.get("https://api.ipify.org", params={"format": "json"}, timeout=5).json().get("ip")
        except Exception:
            _ADDRESS["value"] = None
        _ADDRESS["at"] = time.monotonic()
    return {"address": _ADDRESS["value"],
            "note": "Add this address to your Delta API key's allowed list. It can change if the site is moved or restarted."}


def _visitor_client(x_delta_key: str | None, x_delta_secret: str | None) -> DeltaClient:
    key, secret = (x_delta_key or "").strip(), (x_delta_secret or "").strip()
    if not _looks_like_a_key(key, secret):
        raise HTTPException(status_code=422, detail="Enter your Delta API key and secret (no spaces).")
    return DeltaClient(key, secret, TESTNET_URL)


def _with_visitor(x_delta_key, x_delta_secret, work):
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Several accounts are being worked on right now. Try again in a moment.")
    try:
        client = _visitor_client(x_delta_key, x_delta_secret)
    except HTTPException:
        SLOTS.release()
        raise
    try:
        try:
            return work(client)
        except HTTPException as err:
            raise _plain(err) from None
    finally:
        client.key = client.secret = ""
        client.http.close()
        SLOTS.release()


@router.post("/sltp/preview")
def visitor_sltp_preview(body: SlTpRequest, x_delta_key: str | None = Header(default=None),
                         x_delta_secret: str | None = Header(default=None)):
    from app.api.sltp import _build

    return _with_visitor(x_delta_key, x_delta_secret, lambda c: _build(body, c)[0])


@router.post("/sltp/send")
def visitor_sltp_send(body: SlTpSend, x_delta_key: str | None = Header(default=None),
                      x_delta_secret: str | None = Header(default=None)):
    from app.api.sltp import send

    return _with_visitor(x_delta_key, x_delta_secret, lambda c: send(body, c))
