from sqlalchemy import text

from app.database.connection import engine
from app.main import db_check


def test_can_run_a_query():
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar() == 1


def test_write_and_read_back():
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS pg_temp.qh_test"))
        connection.execute(
            text("CREATE TEMP TABLE qh_test (id int, note text) ON COMMIT DROP")
        )
        connection.execute(
            text("INSERT INTO qh_test VALUES (:id, :note)"),
            {"id": 1, "note": "hello neon"},
        )
        note = connection.execute(
            text("SELECT note FROM qh_test WHERE id = 1")
        ).scalar()
    assert note == "hello neon"


def test_db_check_endpoint_function():
    result = db_check()
    assert result["database"] == "neondb"
    assert "PostgreSQL" in result["postgres_version"]
