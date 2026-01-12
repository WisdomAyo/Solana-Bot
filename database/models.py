"""
Solana Trading Bot - Database Models

SQLAlchemy models for persisting trade history, tokens, and positions.
Uses SQLite for simplicity and portability.
"""

from typing import Optional
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime,
    ForeignKey, Text, create_engine
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

Base = declarative_base()


class Token(Base):
    """Discovered token record."""
    
    __tablename__ = "tokens"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    address = Column(String(50), unique=True, nullable=False, index=True)
    symbol = Column(String(20))
    name = Column(String(100))
    decimals = Column(Integer, default=9)
    
    # Discovery info
    discovered_at = Column(DateTime, default=datetime.utcnow)
    source = Column(String(50))  # twitter, manual, etc.
    event_type = Column(String(50))  # launch, announcement, etc.
    
    # Security scores
    rugcheck_score = Column(Float, default=0)
    security_verdict = Column(String(20))  # safe, caution, unsafe
    is_honeypot = Column(Boolean, default=False)
    is_freezable = Column(Boolean, default=False)
    liquidity_usd = Column(Float, default=0)
    
    # Status
    is_tradeable = Column(Boolean, default=True)
    is_blacklisted = Column(Boolean, default=False)
    
    # Relationships
    trades = relationship("Trade", back_populates="token")
    
    def __repr__(self):
        return f"<Token {self.symbol or self.address[:8]}>"


class Trade(Base):
    """Trade record for history and analysis."""
    
    __tablename__ = "trades"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    token_id = Column(Integer, ForeignKey("tokens.id"), nullable=False)
    
    # Trade type
    trade_type = Column(String(10), nullable=False)  # buy, sell
    
    # Amounts
    input_amount = Column(Float, nullable=False)  # SOL for buy, tokens for sell
    output_amount = Column(Float, nullable=False)  # Tokens for buy, SOL for sell
    
    # Prices
    price_usd = Column(Float)
    entry_price_sol = Column(Float)  # Price in SOL per token
    
    # Transaction
    tx_signature = Column(String(100))
    
    # Timing
    executed_at = Column(DateTime, default=datetime.utcnow)
    
    # P/L (for sells)
    profit_loss_sol = Column(Float)
    profit_loss_percent = Column(Float)
    
    # Metadata
    reason = Column(String(100))  # signal, stop_loss, take_profit, etc.
    is_paper = Column(Boolean, default=False)
    
    # Relationships
    token = relationship("Token", back_populates="trades")
    
    def __repr__(self):
        return f"<Trade {self.trade_type} {self.token_id}>"


class Position(Base):
    """Active position record."""
    
    __tablename__ = "positions"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    token_address = Column(String(50), nullable=False, index=True)
    token_symbol = Column(String(20))
    
    # Entry
    entry_price = Column(Float, nullable=False)
    entry_amount_sol = Column(Float, nullable=False)
    token_amount = Column(Float, nullable=False)
    entry_tx = Column(String(100))
    entry_time = Column(DateTime, default=datetime.utcnow)
    
    # Current state
    status = Column(String(20), default="open")  # open, partial, closed
    current_price = Column(Float, default=0)
    highest_price = Column(Float, default=0)
    lowest_price = Column(Float, default=0)
    
    # Exit (if closed)
    exit_price = Column(Float)
    exit_amount_sol = Column(Float)
    exit_tx = Column(String(100))
    exit_time = Column(DateTime)
    
    # Calculated fields
    profit_loss_sol = Column(Float)
    profit_loss_percent = Column(Float)
    
    def __repr__(self):
        return f"<Position {self.token_symbol} {self.status}>"


class ProfitLog(Base):
    """Daily profit tracking."""
    
    __tablename__ = "profit_logs"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False, index=True)
    
    # Daily stats
    starting_capital = Column(Float, nullable=False)
    ending_capital = Column(Float, nullable=False)
    daily_profit = Column(Float, nullable=False)
    daily_profit_percent = Column(Float, nullable=False)
    
    # Trade stats
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    
    # Capital preservation
    is_capital_preserved = Column(Boolean, default=False)
    preserved_amount = Column(Float, default=0)
    
    def __repr__(self):
        return f"<ProfitLog {self.date.date()} {self.daily_profit:+.4f}>"


class BotState(Base):
    """Bot state persistence."""
    
    __tablename__ = "bot_state"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(50), unique=True, nullable=False)
    value = Column(Text)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f"<BotState {self.key}>"


# Database initialization
def create_database(database_url: str):
    """Create database engine and tables."""
    # For async SQLite
    if database_url.startswith("sqlite"):
        async_url = database_url.replace("sqlite:", "sqlite+aiosqlite:")
    else:
        async_url = database_url
    
    engine = create_async_engine(async_url, echo=False)
    return engine


async def init_database(engine):
    """Initialize database tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def get_session_maker(engine):
    """Get async session maker."""
    return sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )
