from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0003_cards_subscribers'
down_revision: Union[str, Sequence[str], None] = '0002_model_side'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('subscribers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('risk_cards',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('has_enough_data', sa.Boolean(), nullable=False),
    sa.Column('model_side', sa.String(length=10), nullable=True),
    sa.Column('model_side_accuracy_pct', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('var_95_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('var_99_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('es_95_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('es_99_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('worst_day_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('worst_day_end', sa.DateTime(timezone=True), nullable=True),
    sa.Column('days_used', sa.Integer(), server_default='0', nullable=False),
    sa.Column('greeks', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('crash', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('worst_scenario_id', sa.Integer(), nullable=True),
    sa.Column('worst_scenario_loss_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('subscribers', sa.Integer(), nullable=True),
    sa.Column('total_subscribed_usd', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('money_at_risk_99_usd', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('engine_version', sa.String(length=50), nullable=False),
    sa.Column('calculated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('strategy_id')
    )
    op.create_table('subscriptions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('subscriber_id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('amount_usd', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('stop_loss_pct', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('amount_usd > 0', name='ck_subscriptions_amount_positive'),
    sa.CheckConstraint('stop_loss_pct IS NULL OR (stop_loss_pct >= 5 AND stop_loss_pct <= 95)', name='ck_subscriptions_stop_loss_range'),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['subscriber_id'], ['subscribers.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('subscriber_id', 'strategy_id', name='uq_subscriptions_subscriber_strategy')
    )
    op.create_index(op.f('ix_subscriptions_strategy_id'), 'subscriptions', ['strategy_id'], unique=False)
    op.create_index(op.f('ix_subscriptions_subscriber_id'), 'subscriptions', ['subscriber_id'], unique=False)
    op.add_column('rules', sa.Column('subscriber_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_rules_subscriber_id'), 'rules', ['subscriber_id'], unique=False)
    op.create_foreign_key('fk_rules_subscriber_id', 'rules', 'subscribers', ['subscriber_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint('fk_rules_subscriber_id', 'rules', type_='foreignkey')
    op.drop_index(op.f('ix_rules_subscriber_id'), table_name='rules')
    op.drop_column('rules', 'subscriber_id')
    op.drop_index(op.f('ix_subscriptions_subscriber_id'), table_name='subscriptions')
    op.drop_index(op.f('ix_subscriptions_strategy_id'), table_name='subscriptions')
    op.drop_table('subscriptions')
    op.drop_table('risk_cards')
    op.drop_table('subscribers')
