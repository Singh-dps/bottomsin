"""
BottomSin — Database Models
SQLAlchemy models for storing market data, scores, and signals.
"""

from sqlalchemy import (
    create_engine, Column, Integer, Float, String, DateTime, Boolean, Text, Enum
)
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
import enum

from config.settings import DB_PATH

Base = declarative_base()
engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
SessionLocal = sessionmaker(bind=engine)


class SignalLevel(enum.Enum):
    NO_SIGNAL = "no_signal"
    WATCH = "watch"
    PREPARE = "prepare"
    SCALE_IN = "scale_in"
    FULL_DEPLOY = "full_deploy"


class MarketSnapshot(Base):
    """Stores periodic market data snapshots."""
    __tablename__ = "market_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    # Price Data
    nifty50_close = Column(Float)
    nifty50_open = Column(Float)
    nifty50_high = Column(Float)
    nifty50_low = Column(Float)
    nifty50_volume = Column(Float)

    # VIX
    india_vix = Column(Float)

    # Breadth
    pct_above_200dma = Column(Float)  # % of Nifty 500 above 200 DMA
    pct_above_50dma = Column(Float)   # % of Nifty 500 above 50 DMA
    advance_decline_ratio = Column(Float)

    # Flows (in Crores)
    fii_net_flow = Column(Float)
    dii_net_flow = Column(Float)

    # Derived
    drawdown_from_high = Column(Float)  # Current drawdown from 52-week high
    consecutive_red_days = Column(Integer)


class TechnicalScore(Base):
    """Stores technical analysis scores."""
    __tablename__ = "technical_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    # Individual indicator scores (0-100 each)
    rsi_score = Column(Float, default=0)
    macd_divergence_score = Column(Float, default=0)
    bollinger_score = Column(Float, default=0)
    vix_score = Column(Float, default=0)
    volume_climax_score = Column(Float, default=0)
    breadth_score = Column(Float, default=0)
    advance_decline_score = Column(Float, default=0)
    pcr_score = Column(Float, default=0)
    delivery_score = Column(Float, default=0)
    supertrend_score = Column(Float, default=0)

    # Weighted composite
    total_score = Column(Float, default=0)

    # Metadata
    details = Column(Text)  # JSON string of detailed breakdown


class FundamentalScore(Base):
    """Stores fundamental analysis scores."""
    __tablename__ = "fundamental_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    pe_score = Column(Float, default=0)
    pb_score = Column(Float, default=0)
    dividend_yield_score = Column(Float, default=0)
    earnings_vs_bond_score = Column(Float, default=0)
    fii_dii_score = Column(Float, default=0)
    sip_flow_score = Column(Float, default=0)
    earnings_revision_score = Column(Float, default=0)
    buffett_indicator_score = Column(Float, default=0)

    total_score = Column(Float, default=0)
    details = Column(Text)


class SentimentScore(Base):
    """Stores sentiment/news analysis scores."""
    __tablename__ = "sentiment_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    news_score = Column(Float, default=0)
    social_media_score = Column(Float, default=0)
    google_trends_score = Column(Float, default=0)
    youtube_panic_score = Column(Float, default=0)
    fii_pace_score = Column(Float, default=0)
    mf_redemption_score = Column(Float, default=0)

    total_score = Column(Float, default=0)
    details = Column(Text)


class CrashState(Base):
    """Tracks whether we're in a crash state."""
    __tablename__ = "crash_states"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    is_crash_active = Column(Boolean, default=False)
    crash_start_date = Column(DateTime, nullable=True)
    crash_day_count = Column(Integer, default=0)
    peak_nifty = Column(Float)  # Nifty level when crash started
    current_drawdown = Column(Float)

    # Which criteria triggered (bitmask or JSON)
    criteria_met = Column(Text)  # JSON: {"drawdown": true, "vix": true, ...}
    criteria_count = Column(Integer, default=0)


class BottomSignal(Base):
    """Stores generated bottom signals."""
    __tablename__ = "bottom_signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)

    # Scores
    technical_score = Column(Float)
    fundamental_score = Column(Float)
    sentiment_score = Column(Float)
    composite_score = Column(Float)
    confidence_multiplier = Column(Float, default=1.0)
    final_score = Column(Float)

    # Signal
    signal_level = Column(String(20))  # no_signal, watch, prepare, scale_in, full_deploy
    suggested_allocation = Column(Float)  # % of capital to deploy

    # Market context
    nifty_level = Column(Float)
    drawdown_pct = Column(Float)
    vix_level = Column(Float)

    # Alert sent?
    alert_sent = Column(Boolean, default=False)
    alert_details = Column(Text)


def init_db():
    """Create all tables."""
    Base.metadata.create_all(engine)


def get_session():
    """Get a new database session."""
    return SessionLocal()


if __name__ == "__main__":
    init_db()
    print("✅ Database initialized at:", DB_PATH)
