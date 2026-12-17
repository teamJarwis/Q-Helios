import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api import autopilot as api
from app.api.delta import PartialSend, _place
from app.core import actions_log, autopilot_loop
from app.core.safe_write import write_text_atomic
from app.integrations import autopilot as ap
from tests.test_autopilot import SETTINGS, FakeDelta, stop

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def tmp_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "SETTINGS_FILE", tmp_path / "autopilot.json")
    ap._actions.clear()
    ap.STATUS.update(last_run=None, last_result=None, errors_in_a_row=0, last_error=None)



def test_run_now_is_refused_while_a_cycle_runs(client, monkeypatch):
    f = FakeDelta()
    from app.main import app
    app.dependency_overrides[api.client_dep] = lambda: f
    ap.save({**SETTINGS})
    assert ap.CYCLE_LOCK.acquire(blocking=False)
    try:
        r = client.post("/autopilot/run-now")
        assert r.status_code == 409 and "nothing was sent" in r.json()["detail"]
        assert client.post("/autopilot/dry-run").status_code == 200
    finally:
        ap.CYCLE_LOCK.release()
    assert f.placed == []
    assert client.post("/autopilot/run-now").json()["lines"][0]["action"] == "done"


def test_loop_minute_skips_quietly_while_a_cycle_runs(monkeypatch):
    f = FakeDelta()
    monkeypatch.setattr(api, "client_dep", lambda: f)
    ap.save({**SETTINGS})
    assert ap.CYCLE_LOCK.acquire(blocking=False)
    try:
        autopilot_loop.tick()
    finally:
        ap.CYCLE_LOCK.release()
    assert f.placed == [] and ap.STATUS["errors_in_a_row"] == 0



def test_only_one_process_gets_the_autopilot_lock(tmp_path, monkeypatch):
    lock = tmp_path / "autopilot.lock"
    monkeypatch.setattr(autopilot_loop, "LOCK_FILE", lock)
    monkeypatch.setattr(autopilot_loop, "_lock_handle", None)
    assert autopilot_loop._take_machine_lock() is True
    other = subprocess.run(
        [sys.executable, "-c",
         "import sys; from pathlib import Path; from app.core import autopilot_loop as l; "
         f"l.LOCK_FILE = Path({str(lock)!r}); print(l._take_machine_lock())"],
        cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert other.stdout.strip() == "False", other.stderr
    autopilot_loop._lock_handle.close()
    monkeypatch.setattr(autopilot_loop, "_lock_handle", None)
    again = subprocess.run(
        [sys.executable, "-c",
         "from pathlib import Path; from app.core import autopilot_loop as l; "
         f"l.LOCK_FILE = Path({str(lock)!r}); print(l._take_machine_lock())"],
        cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert again.stdout.strip() == "True", again.stderr


def test_demo_recording_server_runs_no_autopilot(monkeypatch):
    monkeypatch.setenv("QH_AUTOPILOT_LOOP", "1")
    monkeypatch.setenv("QH_DEMO_RECORD", "1")
    monkeypatch.setattr(autopilot_loop, "_thread", None)
    autopilot_loop.start()
    assert not autopilot_loop.running() and "recording" in autopilot_loop.NOT_STARTED
    monkeypatch.setattr(autopilot_loop, "NOT_STARTED", None)



class Recorder:

    def __init__(self, refuse=0):
        self.calls, self.refuse = [], refuse

    def place(self, order):
        self.calls.append(("place", order["stop_price"]))
        if self.refuse:
            self.refuse -= 1
            raise RuntimeError("Delta refused POST /v2/orders: reduce_only_order_exceeds_position")
        return {"result": {"id": 901, "stop_price": order["stop_price"]}}

    def cancel(self, order):
        self.calls.append(("cancel", order["id"]))
        return {}


def plan(old=True):
    order = {"product_id": 84, "product_symbol": "BTCUSD", "side": "sell", "size": 3, "stop_price": "47500",
             "stop_order_type": "stop_loss_order", "reduce_only": True}
    return {"action": "replace" if old else "place", "order": order,
            "old": [stop("BTCUSD", "sell", 47000, size=2, oid=55)] if old else []}


def test_replace_places_first_then_cancels():
    d = Recorder()
    done = _place([plan()], d)
    assert d.calls == [("place", "47500"), ("cancel", 55)]
    assert done[0].startswith("Placed stop on BTCUSD at 47500") and done[1].startswith("Cancelled older stop 55")


def test_if_delta_refuses_two_stops_it_falls_back_to_cancel_then_place():
    d = Recorder(refuse=1)
    done = _place([plan()], d)
    assert d.calls == [("place", "47500"), ("cancel", 55), ("place", "47500")]
    assert done[0].startswith("Cancelled older stop 55") and done[1].startswith("Placed stop")


def test_a_refusal_after_the_cancel_says_there_is_no_stop_and_keeps_what_was_done():
    d = Recorder(refuse=2)
    with pytest.raises(PartialSend) as err:
        _place([plan()], d)
    assert "now has NO stop" in err.value.detail and err.value.status_code == 502
    assert err.value.done == ["Cancelled older stop 55 on BTCUSD."]


def test_a_network_error_while_replacing_keeps_the_old_stop():
    class Unreachable(Recorder):
        def place(self, order):
            self.calls.append(("place", order["stop_price"]))
            raise RuntimeError("Delta couldn't be reached for POST /v2/orders (ReadTimeout)")
    d = Unreachable()
    with pytest.raises(PartialSend) as err:
        _place([plan()], d)
    assert d.calls == [("place", "47500")] and err.value.done == []


def test_a_first_refusal_with_nothing_to_replace_changes_nothing():
    d = Recorder(refuse=1)
    with pytest.raises(PartialSend) as err:
        _place([plan(old=False)], d)
    assert d.calls == [("place", "47500")] and err.value.done == []


def test_autopilot_logs_and_counts_a_partial_send(client, monkeypatch):
    class HalfDelta(FakeDelta):
        def place(self, order):
            raise RuntimeError("Delta refused POST /v2/orders: insufficient_margin")
    f = HalfDelta()
    f.orders = [stop("BTCUSD", "sell", 40_000, size=1, oid=7)]
    from app.main import app
    app.dependency_overrides[api.client_dep] = lambda: f
    ap.save({**SETTINGS})
    run = client.post("/autopilot/run-now").json()
    assert run["lines"][0]["action"] == "failed" and "NO stop" in run["lines"][0]["text"]
    assert run["done"] == ["Cancelled older stop 7 on BTCUSD."]
    assert actions_log.read()[-1]["what"] == ["Cancelled older stop 7 on BTCUSD."]
    assert ap.actions_left() == ap.MAX_ACTIONS_PER_HOUR - 1



def test_safe_write_leaves_no_temporary_file(tmp_path):
    target = tmp_path / "x.json"
    write_text_atomic(target, '{"a": 1}')
    write_text_atomic(target, '{"a": 2}')
    assert json.loads(target.read_text()) == {"a": 2} and [p.name for p in tmp_path.iterdir()] == ["x.json"]


def test_a_broken_actions_log_is_set_aside_not_overwritten(tmp_path, monkeypatch):
    log = tmp_path / "actions_log.json"
    monkeypatch.setattr(actions_log, "LOG_FILE", log)
    log.write_text('[{"at": "2026-12-15T10:00:00+00:00", "kind": "stop", "what": ["half')
    actions_log.record("stop", "demo", ["Placed stop"], "test")
    kept = list(tmp_path.glob("actions_log.corrupt-*.json"))
    assert len(kept) == 1 and "half" in kept[0].read_text()
    assert [r["what"] for r in actions_log.read()] == [["Placed stop"]]


def test_gitignore_covers_the_new_files():
    text = (ROOT / ".gitignore").read_text()
    assert "data/autopilot.lock" in text and "data/actions_log.corrupt-*.json" in text and "data/*.tmp" in text


def tp(sym, side, price, size=1, oid=2):
    return {**stop(sym, side, price, size, oid), "stop_order_type": "take_profit_order"}


def test_leftover_stop_and_take_profit_are_planned_for_cancelling():
    leftover = [stop("BTCUSD", "sell", 44_000, oid=11), tp("BTCUSD", "sell", 46_000, oid=12)]
    kept = [stop("ETHUSD", "sell", 2_000, oid=21),
            {**stop("C-BTC-50000-171226", "sell", 10, oid=31)},
            {**stop("BTCUSD", "sell", 43_000, oid=41), "reduce_only": False}]
    held = [ap.OpenPosition(85, "ETHUSD", 1, 2_100.0, 1_500.0)]
    lines = ap.leftover_lines(held, leftover + kept)
    assert [l["symbol"] for l in lines] == ["BTCUSD"]
    assert [o["id"] for o in lines[0]["cancel"]] == [11, 12] and lines[0]["action"] == "cancel"


def test_run_now_cancels_leftovers_and_a_dry_run_does_not(client):
    f = FakeDelta()
    f.positions = []
    f.orders = [stop("BTCUSD", "sell", 44_000, oid=11), tp("BTCUSD", "sell", 46_000, oid=12)]
    from app.main import app
    app.dependency_overrides[api.client_dep] = lambda: f
    ap.save({**SETTINGS})
    dry = client.post("/autopilot/dry-run").json()
    assert f.cancelled == [] and dry["lines"][0]["action"] == "cancel"
    run = client.post("/autopilot/run-now").json()
    assert f.cancelled == [11, 12] and f.placed == []
    assert run["lines"][0]["action"] == "done" and len(run["done"]) == 2
    assert ap.actions_left() == ap.MAX_ACTIONS_PER_HOUR - 2
    assert client.post("/autopilot/run-now").json()["done"] == []
