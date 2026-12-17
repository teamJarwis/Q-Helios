import logging
import os
import threading
import time
from pathlib import Path
from app.core.paths import STATE_DIR

log = logging.getLogger("q-helios.autopilot")
EVERY_S = 60
_thread: threading.Thread | None = None
LOCK_FILE = STATE_DIR / "autopilot.lock"
_lock_handle = None
NOT_STARTED: str | None = None


def _take_machine_lock() -> bool:
    global _lock_handle
    if _lock_handle is not None:
        return True
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_FILE, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    _lock_handle = handle
    return True


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def tick() -> None:
    from app.alerts import position_watch

    position_watch.tick()
    _autopilot_tick()


def _autopilot_tick() -> None:
    from fastapi import HTTPException

    from app.api import autopilot as api
    from app.database.connection import SessionLocal
    from app.integrations import autopilot as ap

    settings = ap.load()
    if not settings["enabled"]:
        return
    db = SessionLocal()
    try:
        result = api.run_cycle(db, api.client_dep(), send=True)
        ap.STATUS.update(last_run=result.at, last_result=result, errors_in_a_row=0, last_error=None)
    except ap.CycleBusy:
        log.info("autopilot: a cycle started from the page is still running; this minute is skipped")
        return
    except (RuntimeError, HTTPException) as err:
        why = getattr(err, "detail", None) or str(err)
        ap.STATUS["last_error"] = why
        if "busy or down" in why or "couldn't be reached" in why:
            ap.STATUS["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            log.warning("autopilot: Delta unavailable, retrying next cycle: %s", why)
            return
        ap.STATUS["errors_in_a_row"] += 1
        ap.STATUS["last_run"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        log.warning("autopilot cycle failed (%d in a row): %s", ap.STATUS["errors_in_a_row"], why)
        if ap.STATUS["errors_in_a_row"] >= ap.MAX_ERRORS:
            ap.save({**settings, "enabled": False,
                     "switched_off_reason": f"Switched off after {ap.MAX_ERRORS} failed cycles in a row. Last: {why}"})
            ap.STATUS["errors_in_a_row"] = 0
    finally:
        db.close()


def _loop() -> None:
    while True:
        time.sleep(EVERY_S)
        try:
            tick()
        except Exception:
            log.exception("autopilot cycle crashed")


def start() -> None:
    global _thread, NOT_STARTED
    if os.getenv("QH_AUTOPILOT_LOOP", "1") == "0" or running():
        return
    if os.getenv("QH_DEMO_RECORD", "").strip() not in ("", "0"):
        NOT_STARTED = "This server is recording the offline demo, so it runs no autopilot."
        log.info("autopilot loop not started: %s", NOT_STARTED)
        return
    if not _take_machine_lock():
        NOT_STARTED = "Another Q-Helios server on this computer already runs the autopilot."
        log.warning("autopilot loop not started: %s", NOT_STARTED)
        return
    NOT_STARTED = None
    _thread = threading.Thread(target=_loop, name="qh-autopilot", daemon=True)
    _thread.start()
