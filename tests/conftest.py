import os

os.environ["QH_POSITION_ALERTS"] = "0"
os.environ["QH_AUTOPILOT_LOOP"] = "0"
os.environ["QH_RATE_LIMIT"] = "0"
os.environ["QH_API_KEYS"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.connection import engine, get_db
from app.main import app
from app.core.response_cache import CACHE

os.environ["QH_API_KEYS"] = ""

CACHE.enabled = False


@pytest.fixture
def client():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    db.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(autouse=True)
def _actions_log_in_tmp(tmp_path, monkeypatch):
    from app.core import actions_log

    monkeypatch.setattr(actions_log, "LOG_FILE", tmp_path / "actions_log.json")
