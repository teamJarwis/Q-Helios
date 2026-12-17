<<<<<<< HEAD
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0004_model_size'
down_revision: Union[str, Sequence[str], None] = '0003_cards_subscribers'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('strategies', sa.Column('model_size_lots', sa.Numeric(precision=18, scale=4), nullable=True))
    op.add_column('strategies', sa.Column('model_size_method', sa.String(length=20), nullable=True))
    op.add_column('strategies', sa.Column('model_size_error_pct', sa.Numeric(precision=8, scale=2), nullable=True))
    op.add_column('strategies', sa.Column('model_size_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint('ck_strategies_model_size_method', 'strategies',
                               "model_size_method IN ('model', 'last trade', 'usual size')")
    op.create_check_constraint('ck_strategies_model_size_lots', 'strategies', "model_size_lots > 0")


def downgrade() -> None:
    op.drop_constraint('ck_strategies_model_size_lots', 'strategies', type_='check')
    op.drop_constraint('ck_strategies_model_size_method', 'strategies', type_='check')
    op.drop_column('strategies', 'model_size_at')
    op.drop_column('strategies', 'model_size_error_pct')
    op.drop_column('strategies', 'model_size_method')
    op.drop_column('strategies', 'model_size_lots')
=======
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0004_model_size'
down_revision: Union[str, Sequence[str], None] = '0003_cards_subscribers'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('strategies', sa.Column('model_size_lots', sa.Numeric(precision=18, scale=4), nullable=True))
    op.add_column('strategies', sa.Column('model_size_method', sa.String(length=20), nullable=True))
    op.add_column('strategies', sa.Column('model_size_error_pct', sa.Numeric(precision=8, scale=2), nullable=True))
    op.add_column('strategies', sa.Column('model_size_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint('ck_strategies_model_size_method', 'strategies',
                               "model_size_method IN ('model', 'last trade', 'usual size')")
    op.create_check_constraint('ck_strategies_model_size_lots', 'strategies', "model_size_lots > 0")


def downgrade() -> None:
    op.drop_constraint('ck_strategies_model_size_lots', 'strategies', type_='check')
    op.drop_constraint('ck_strategies_model_size_method', 'strategies', type_='check')
    op.drop_column('strategies', 'model_size_at')
    op.drop_column('strategies', 'model_size_error_pct')
    op.drop_column('strategies', 'model_size_method')
    op.drop_column('strategies', 'model_size_lots')
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
