from sqlalchemy import create_engine, inspect

from app.core.config import DATABASE_URL, DATABASE_URL_UNPOOLED
from app.database.connection import _sqlalchemy_url
from app.database.models import Base

direct_engine = create_engine(_sqlalchemy_url(DATABASE_URL_UNPOOLED or DATABASE_URL))


def create_tables() -> list[str]:
    Base.metadata.create_all(direct_engine)
    return sorted(inspect(direct_engine).get_table_names())


if __name__ == "__main__":
    tables = create_tables()
    print("Tables in Neon:")
    for name in tables:
        print(f"   - {name}")
