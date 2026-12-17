import os
import time
from collections.abc import Iterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import DATABASE_URL
from app.core.paths import STATE_DIR


def _sqlalchemy_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    return url


engine = create_engine(
    _sqlalchemy_url(DATABASE_URL),
    pool_pre_ping=False,
    pool_recycle=240,
    connect_args={"prepare_threshold": None},
)

SessionLocal = sessionmaker(bind=engine)

read_engine = engine.execution_options(isolation_level="AUTOCOMMIT")
ReadSessionLocal = sessionmaker(bind=read_engine)

CHANGE_STAMP = STATE_DIR / ".db_changed"


@event.listens_for(engine, "commit")
def _stamp_change(_connection) -> None:
    try:
        CHANGE_STAMP.write_text(f"{os.getpid()} {time.time()}")
    except OSError:
        pass


def get_db(request: Request = None) -> Iterator[Session]:
    db = ReadSessionLocal() if request is not None and request.method == "GET" else SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_connection() -> bool:
    try:
        with engine.connect() as connection:
            database, server_time, version = connection.execute(
                text("SELECT current_database(), now(), version()")
            ).one()
    except Exception as error:
        print("Could not connect to Neon.")
        print(f"   Reason: {error}")
        return False

    print("Connected to Neon Postgres!")
    print(f"   Database:    {database}")
    print(f"   Server time: {server_time}")
    print(f"   Version:     {version.split(' on ')[0]}")
    return True


if __name__ == "__main__":
    test_connection()
