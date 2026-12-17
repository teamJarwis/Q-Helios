from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.database.connection import engine

CONFIG = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))


def test_neon_is_at_the_newest_migration():
    head = ScriptDirectory.from_config(CONFIG).get_current_head()
    with engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == head


def test_models_match_the_database():
    command.check(CONFIG)
