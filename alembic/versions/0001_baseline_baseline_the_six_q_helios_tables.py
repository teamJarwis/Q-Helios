from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '0001_baseline'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('market_data',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('symbol', sa.String(length=100), nullable=False),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('interval', sa.String(length=10), server_default='1h', nullable=False),
    sa.Column('open', sa.Numeric(precision=18, scale=8), nullable=True),
    sa.Column('high', sa.Numeric(precision=18, scale=8), nullable=True),
    sa.Column('low', sa.Numeric(precision=18, scale=8), nullable=True),
    sa.Column('close', sa.Numeric(precision=18, scale=8), nullable=False),
    sa.Column('volume', sa.Numeric(precision=24, scale=8), nullable=True),
    sa.Column('implied_volatility', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('source', sa.String(length=50), server_default='delta', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('symbol', 'interval', 'observed_at', name='uq_market_data_candle')
    )
    op.create_index('ix_market_data_symbol_time', 'market_data', ['symbol', 'observed_at'], unique=False)
    op.create_table('scenarios',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('shocks', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('horizon_hours', sa.Integer(), server_default='24', nullable=False),
    sa.Column('historical_date', sa.Date(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('fixed', 'historical', 'sampled')", name='ck_scenarios_kind'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('strategies',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('provider', sa.String(length=200), nullable=False),
    sa.Column('underlying', sa.String(length=20), nullable=False),
    sa.Column('instrument_type', sa.String(length=20), nullable=False),
    sa.Column('style', sa.String(length=50), nullable=True),
    sa.Column('leverage', sa.Numeric(precision=8, scale=2), nullable=True),
    sa.Column('tags', postgresql.ARRAY(sa.String(length=50)), server_default='{}', nullable=False),
    sa.Column('subscribers', sa.Integer(), nullable=True),
    sa.Column('total_subscribed_usd', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('returns_7d_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('drawdown_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('worst_trade_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("instrument_type IN ('options', 'futures')", name='ck_strategies_instrument_type'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('crash_test_results',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('scenario_id', sa.Integer(), nullable=False),
    sa.Column('loss_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('loss_low_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('loss_high_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('near_miss_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('near_miss_window_days', sa.Integer(), nullable=True),
    sa.Column('has_enough_data', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('explanation', sa.Text(), nullable=True),
    sa.Column('based_on', sa.Text(), nullable=True),
    sa.Column('engine_version', sa.String(length=50), server_default='v0', nullable=False),
    sa.Column('calculated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('near_miss_count >= 0', name='ck_results_near_miss_nonneg'),
    sa.ForeignKeyConstraint(['scenario_id'], ['scenarios.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_crash_test_results_scenario_id'), 'crash_test_results', ['scenario_id'], unique=False)
    op.create_index(op.f('ix_crash_test_results_strategy_id'), 'crash_test_results', ['strategy_id'], unique=False)
    op.create_index('ix_results_strategy_scenario_time', 'crash_test_results', ['strategy_id', 'scenario_id', 'calculated_at'], unique=False)
    op.create_table('positions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('symbol', sa.String(length=100), nullable=False),
    sa.Column('underlying', sa.String(length=20), nullable=False),
    sa.Column('contract_type', sa.String(length=10), nullable=False),
    sa.Column('side', sa.String(length=5), nullable=False),
    sa.Column('strike', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('expiry', sa.DateTime(timezone=True), nullable=True),
    sa.Column('quantity_lots', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('entry_price', sa.Numeric(precision=18, scale=8), nullable=True),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('pnl_pct', sa.Numeric(precision=10, scale=4), nullable=True),
    sa.Column('source', sa.String(length=20), server_default='published', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("contract_type IN ('call', 'put', 'future')", name='ck_positions_contract_type'),
    sa.CheckConstraint("side IN ('long', 'short')", name='ck_positions_side'),
    sa.CheckConstraint("source IN ('published', 'model_estimate')", name='ck_positions_source'),
    sa.CheckConstraint('quantity_lots > 0', name='ck_positions_quantity_positive'),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_positions_strategy_id'), 'positions', ['strategy_id'], unique=False)
    op.create_table('rules',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=True),
    sa.Column('scenario_id', sa.Integer(), nullable=True),
    sa.Column('metric', sa.String(length=30), nullable=False),
    sa.Column('threshold', sa.Numeric(precision=10, scale=4), nullable=False),
    sa.Column('action', sa.String(length=20), nullable=False),
    sa.Column('stop_loss_pct', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(action = 'stop_loss') = (stop_loss_pct IS NOT NULL)", name='ck_rules_stop_loss_only_with_action'),
    sa.CheckConstraint("action IN ('alert', 'stop_loss')", name='ck_rules_action'),
    sa.CheckConstraint("metric IN ('loss_pct', 'near_miss_count')", name='ck_rules_metric'),
    sa.CheckConstraint('threshold > 0', name='ck_rules_threshold_positive'),
    sa.ForeignKeyConstraint(['scenario_id'], ['scenarios.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_index(op.f('ix_rules_scenario_id'), 'rules', ['scenario_id'], unique=False)
    op.create_index(op.f('ix_rules_strategy_id'), 'rules', ['strategy_id'], unique=False)


def downgrade() -> None:
    op.drop_table('rules')
    op.drop_table('positions')
    op.drop_table('crash_test_results')
    op.drop_table('strategies')
    op.drop_table('scenarios')
    op.drop_table('market_data')
