<<<<<<< HEAD
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0002_model_side'
down_revision: Union[str, Sequence[str], None] = '0001_baseline'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('strategies', sa.Column('model_side', sa.String(length=10), nullable=True))
    op.add_column('strategies', sa.Column('model_side_accuracy_pct', sa.Numeric(precision=6, scale=2), nullable=True))
    op.add_column('strategies', sa.Column('model_side_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint('ck_strategies_model_side', 'strategies', "model_side IN ('long', 'short')")


def downgrade() -> None:
    op.drop_constraint('ck_strategies_model_side', 'strategies', type_='check')
    op.drop_column('strategies', 'model_side_at')
    op.drop_column('strategies', 'model_side_accuracy_pct')
    op.drop_column('strategies', 'model_side')
=======
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0002_model_side'
down_revision: Union[str, Sequence[str], None] = '0001_baseline'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('strategies', sa.Column('model_side', sa.String(length=10), nullable=True))
    op.add_column('strategies', sa.Column('model_side_accuracy_pct', sa.Numeric(precision=6, scale=2), nullable=True))
    op.add_column('strategies', sa.Column('model_side_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint('ck_strategies_model_side', 'strategies', "model_side IN ('long', 'short')")


def downgrade() -> None:
    op.drop_constraint('ck_strategies_model_side', 'strategies', type_='check')
    op.drop_column('strategies', 'model_side_at')
    op.drop_column('strategies', 'model_side_accuracy_pct')
    op.drop_column('strategies', 'model_side')
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
