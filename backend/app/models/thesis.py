import uuid
from sqlalchemy import (
    UUID, Column, DateTime, Enum, ForeignKey,
    Integer, Numeric, SmallInteger, String, Text, func
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.connection import Base


class InvestmentThesis(Base):
    __tablename__ = "investment_theses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticker = Column(String(10), nullable=False, index=True)
    title = Column(String(512), nullable=False)
    thesis_text = Column(Text, nullable=False)
    key_assumptions = Column(JSONB, default=list)
    bear_case = Column(Text)
    bull_case = Column(Text)
    price_target = Column(Numeric(10, 2))
    time_horizon = Column(String(50))
    status = Column(
        Enum("active", "monitoring", "invalidated", "realized", name="thesis_status"),
        nullable=False,
        default="active",
        index=True,
    )
    conviction_score = Column(SmallInteger)
    created_by = Column(String(100))
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), nullable=False)

    alerts = relationship("ThesisAlert", back_populates="thesis", cascade="all, delete-orphan")


class Signal(Base):
    __tablename__ = "signals"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticker = Column(String(10), nullable=False, index=True)
    signal_type = Column(
        Enum(
            "sec_filing", "insider_trade", "earnings_beat", "earnings_miss",
            "guidance_raise", "guidance_cut", "analyst_upgrade",
            "analyst_downgrade", "news_event", "price_alert",
            name="signal_type",
        ),
        nullable=False,
        index=True,
    )
    headline = Column(Text, nullable=False)
    body = Column(Text)
    source = Column(String(255))
    signal_date = Column(DateTime, server_default=func.now(), nullable=False)
    raw_data = Column(JSONB, default=dict)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    alerts = relationship("ThesisAlert", back_populates="signal")


class ThesisAlert(Base):
    __tablename__ = "thesis_alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    thesis_id = Column(UUID(as_uuid=True), ForeignKey("investment_theses.id", ondelete="CASCADE"), nullable=False, index=True)
    signal_id = Column(UUID(as_uuid=True), ForeignKey("signals.id", ondelete="CASCADE"), nullable=False)
    relevance_score = Column(Numeric(5, 4), nullable=False)
    impact = Column(String(20))
    explanation = Column(Text)
    notified_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    thesis = relationship("InvestmentThesis", back_populates="alerts")
    signal = relationship("Signal", back_populates="alerts")


class ResearchSession(Base):
    __tablename__ = "research_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticker = Column(String(10))
    query = Column(Text, nullable=False)
    retrieval_strategy = Column(String(20), nullable=False)
    response = Column(Text)
    sources = Column(JSONB, default=list)
    latency_ms = Column(Integer)
    token_usage = Column(JSONB, default=dict)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
