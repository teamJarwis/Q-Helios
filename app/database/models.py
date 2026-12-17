from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass



def created_at_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())



class Strategy(Base):

    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    provider: Mapped[str] = mapped_column(String(200))
    underlying: Mapped[str] = mapped_column(String(20))
    instrument_type: Mapped[str] = mapped_column(String(20))
    style: Mapped[str | None] = mapped_column(String(50))
    leverage: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(50)), server_default="{}")

    subscribers: Mapped[int | None] = mapped_column(Integer)
    total_subscribed_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    returns_7d_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    drawdown_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    worst_trade_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    model_side: Mapped[str | None] = mapped_column(String(10))
    model_side_accuracy_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    model_side_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model_size_lots: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    model_size_method: Mapped[str | None] = mapped_column(String(20))
    model_size_error_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    model_size_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    positions: Mapped[list["Position"]] = relationship(
        back_populates="strategy", cascade="all, delete-orphan"
    )
    crash_test_results: Mapped[list["CrashTestResult"]] = relationship(
        back_populates="strategy", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("instrument_type IN ('options', 'futures')", name="ck_strategies_instrument_type"),
        CheckConstraint("model_side IN ('long', 'short')", name="ck_strategies_model_side"),
        CheckConstraint("model_size_method IN ('model', 'last trade', 'usual size')",
                        name="ck_strategies_model_size_method"),
        CheckConstraint("model_size_lots > 0", name="ck_strategies_model_size_lots"),
    )



class Position(Base):

    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(
        ForeignKey("strategies.id", ondelete="CASCADE"), index=True
    )

    symbol: Mapped[str] = mapped_column(String(100))
    underlying: Mapped[str] = mapped_column(String(20))
    contract_type: Mapped[str] = mapped_column(String(10))
    side: Mapped[str] = mapped_column(String(5))
    strike: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quantity_lots: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    entry_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))

    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pnl_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    source: Mapped[str] = mapped_column(String(20), server_default="published")

    created_at: Mapped[datetime] = created_at_column()

    strategy: Mapped[Strategy] = relationship(back_populates="positions")

    __table_args__ = (
        CheckConstraint("contract_type IN ('call', 'put', 'future')", name="ck_positions_contract_type"),
        CheckConstraint("side IN ('long', 'short')", name="ck_positions_side"),
        CheckConstraint("source IN ('published', 'model_estimate')", name="ck_positions_source"),
        CheckConstraint("quantity_lots > 0", name="ck_positions_quantity_positive"),
    )



class MarketData(Base):

    __tablename__ = "market_data"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(100))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interval: Mapped[str] = mapped_column(String(10), server_default="1h")

    open: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    high: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    low: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    close: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    volume: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    implied_volatility: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    source: Mapped[str] = mapped_column(String(50), server_default="delta")
    created_at: Mapped[datetime] = created_at_column()

    __table_args__ = (
        UniqueConstraint("symbol", "interval", "observed_at", name="uq_market_data_candle"),
        Index("ix_market_data_symbol_time", "symbol", "observed_at"),
    )



class Scenario(Base):

    __tablename__ = "scenarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str | None] = mapped_column(Text)

    kind: Mapped[str] = mapped_column(String(20))
    shocks: Mapped[dict] = mapped_column(JSONB)
    horizon_hours: Mapped[int] = mapped_column(Integer, server_default="24")
    historical_date: Mapped[date | None] = mapped_column(Date)

    created_at: Mapped[datetime] = created_at_column()

    crash_test_results: Mapped[list["CrashTestResult"]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("kind IN ('fixed', 'historical', 'sampled')", name="ck_scenarios_kind"),
    )



class CrashTestResult(Base):

    __tablename__ = "crash_test_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(
        ForeignKey("strategies.id", ondelete="CASCADE"), index=True
    )
    scenario_id: Mapped[int] = mapped_column(
        ForeignKey("scenarios.id", ondelete="CASCADE"), index=True
    )

    loss_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    loss_low_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    loss_high_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))

    near_miss_count: Mapped[int] = mapped_column(Integer, server_default="0")
    near_miss_window_days: Mapped[int | None] = mapped_column(Integer)

    has_enough_data: Mapped[bool] = mapped_column(Boolean, server_default="true")
    explanation: Mapped[str | None] = mapped_column(Text)
    based_on: Mapped[str | None] = mapped_column(Text)
    engine_version: Mapped[str] = mapped_column(String(50), server_default="v0")

    calculated_at: Mapped[datetime] = created_at_column()

    strategy: Mapped[Strategy] = relationship(back_populates="crash_test_results")
    scenario: Mapped[Scenario] = relationship(back_populates="crash_test_results")

    __table_args__ = (
        CheckConstraint("near_miss_count >= 0", name="ck_results_near_miss_nonneg"),
        Index("ix_results_strategy_scenario_time", "strategy_id", "scenario_id", "calculated_at"),
    )



class Rule(Base):

    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    subscriber_id: Mapped[int | None] = mapped_column(
        ForeignKey("subscribers.id", ondelete="CASCADE"), index=True
    )
    strategy_id: Mapped[int | None] = mapped_column(
        ForeignKey("strategies.id", ondelete="CASCADE"), index=True
    )
    scenario_id: Mapped[int | None] = mapped_column(
        ForeignKey("scenarios.id", ondelete="CASCADE"), index=True
    )
    metric: Mapped[str] = mapped_column(String(30))
    threshold: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    action: Mapped[str] = mapped_column(String(20))
    stop_loss_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default="true")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()

    __table_args__ = (
        CheckConstraint("metric IN ('loss_pct', 'near_miss_count')", name="ck_rules_metric"),
        CheckConstraint("action IN ('alert', 'stop_loss')", name="ck_rules_action"),
        CheckConstraint("threshold > 0", name="ck_rules_threshold_positive"),
        CheckConstraint(
            "(action = 'stop_loss') = (stop_loss_pct IS NOT NULL)", name="ck_rules_stop_loss_only_with_action"
        ),
    )



class Subscriber(Base):

    __tablename__ = "subscribers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()

    subscriptions: Mapped[list["Subscription"]] = relationship(
        back_populates="subscriber", cascade="all, delete-orphan"
    )


class Subscription(Base):

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    subscriber_id: Mapped[int] = mapped_column(ForeignKey("subscribers.id", ondelete="CASCADE"), index=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id", ondelete="CASCADE"), index=True)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    stop_loss_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    created_at: Mapped[datetime] = created_at_column()

    subscriber: Mapped[Subscriber] = relationship(back_populates="subscriptions")
    strategy: Mapped[Strategy] = relationship()

    __table_args__ = (
        UniqueConstraint("subscriber_id", "strategy_id", name="uq_subscriptions_subscriber_strategy"),
        CheckConstraint("amount_usd > 0", name="ck_subscriptions_amount_positive"),
        CheckConstraint("stop_loss_pct IS NULL OR (stop_loss_pct >= 5 AND stop_loss_pct <= 95)",
                        name="ck_subscriptions_stop_loss_range"),
    )



class RiskCard(Base):

    __tablename__ = "risk_cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id", ondelete="CASCADE"), unique=True)
    has_enough_data: Mapped[bool] = mapped_column(Boolean)
    model_side: Mapped[str | None] = mapped_column(String(10))
    model_side_accuracy_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    var_95_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    var_99_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    es_95_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    es_99_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    worst_day_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    worst_day_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    days_used: Mapped[int] = mapped_column(Integer, server_default="0")
    greeks: Mapped[list] = mapped_column(JSONB, server_default="[]")
    crash: Mapped[list] = mapped_column(JSONB, server_default="[]")
    worst_scenario_id: Mapped[int | None] = mapped_column(Integer)
    worst_scenario_loss_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    subscribers: Mapped[int | None] = mapped_column(Integer)
    total_subscribed_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    money_at_risk_99_usd: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    summary: Mapped[str] = mapped_column(Text)
    engine_version: Mapped[str] = mapped_column(String(50))
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    strategy: Mapped[Strategy] = relationship()




class Portfolio(Base):

    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    holdings: Mapped[list["PortfolioHolding"]] = relationship(
        back_populates="portfolio", cascade="all, delete-orphan", order_by="PortfolioHolding.id"
    )


class PortfolioHolding(Base):

    __tablename__ = "portfolio_holdings"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id", ondelete="CASCADE"), index=True)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    stop_loss_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))

    portfolio: Mapped[Portfolio] = relationship(back_populates="holdings")
    strategy: Mapped[Strategy] = relationship()

    __table_args__ = (
        UniqueConstraint("portfolio_id", "strategy_id", name="uq_portfolio_holdings_portfolio_strategy"),
        CheckConstraint("amount_usd > 0", name="ck_portfolio_holdings_amount_positive"),
        CheckConstraint("stop_loss_pct IS NULL OR (stop_loss_pct >= 5 AND stop_loss_pct <= 95)",
                        name="ck_portfolio_holdings_stop_loss_range"),
    )


class SurveyAnswer(Base):

    __tablename__ = "survey_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    experience: Mapped[str] = mapped_column(String(10))
    uses_algo: Mapped[str] = mapped_column(String(12))
    looked_at: Mapped[list[str]] = mapped_column(ARRAY(String(20)), server_default="{}")
    lost_after_good: Mapped[str] = mapped_column(String(12))
    want_crash_test: Mapped[str] = mapped_column(String(8))
    fall_together: Mapped[str] = mapped_column(String(8))
    would_set_stop: Mapped[str] = mapped_column(String(8))
    label_clear: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10), server_default="app")
    created_at: Mapped[datetime] = created_at_column()

    __table_args__ = (
        CheckConstraint("label_clear IS NULL OR (label_clear >= 1 AND label_clear <= 5)",
                        name="ck_survey_answers_label_clear_range"),
    )
