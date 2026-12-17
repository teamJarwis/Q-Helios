from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0005_portfolios'
down_revision: Union[str, Sequence[str], None] = '0004_model_size'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('portfolios',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('portfolio_holdings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('portfolio_id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('amount_usd', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('stop_loss_pct', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.CheckConstraint('amount_usd > 0', name='ck_portfolio_holdings_amount_positive'),
    sa.CheckConstraint('stop_loss_pct IS NULL OR (stop_loss_pct >= 5 AND stop_loss_pct <= 95)', name='ck_portfolio_holdings_stop_loss_range'),
    sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('portfolio_id', 'strategy_id', name='uq_portfolio_holdings_portfolio_strategy')
    )
    op.create_index(op.f('ix_portfolio_holdings_portfolio_id'), 'portfolio_holdings', ['portfolio_id'], unique=False)
    op.create_index(op.f('ix_portfolio_holdings_strategy_id'), 'portfolio_holdings', ['strategy_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_portfolio_holdings_strategy_id'), table_name='portfolio_holdings')
    op.drop_index(op.f('ix_portfolio_holdings_portfolio_id'), table_name='portfolio_holdings')
    op.drop_table('portfolio_holdings')
    op.drop_table('portfolios')
