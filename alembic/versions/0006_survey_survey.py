from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0006_survey'
down_revision: Union[str, Sequence[str], None] = '0005_portfolios'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('survey_answers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('experience', sa.String(length=10), nullable=False),
    sa.Column('uses_algo', sa.String(length=12), nullable=False),
    sa.Column('looked_at', postgresql.ARRAY(sa.String(length=20)), server_default='{}', nullable=False),
    sa.Column('lost_after_good', sa.String(length=12), nullable=False),
    sa.Column('want_crash_test', sa.String(length=8), nullable=False),
    sa.Column('fall_together', sa.String(length=8), nullable=False),
    sa.Column('would_set_stop', sa.String(length=8), nullable=False),
    sa.Column('label_clear', sa.Integer(), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('source', sa.String(length=10), server_default='app', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('label_clear IS NULL OR (label_clear >= 1 AND label_clear <= 5)', name='ck_survey_answers_label_clear_range'),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('survey_answers')
