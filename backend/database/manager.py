"""Database module with TimescaleDB support for OHLCV data."""

from datetime import datetime
from typing import Optional, List
from uuid import uuid4

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.dialects.postgresql import BIGINT, UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

from core.types import Candle

Base = declarative_base()


class OHLCV(Base):
    """OHLCV candlestick data model for TimescaleDB."""

    __tablename__ = "ohlcv"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    symbol = Column(String(50), nullable=False, index=True)
    timeframe = Column(String(10), nullable=False)
    timestamp = Column(BIGINT, nullable=False, index=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class TradeLedger(Base):
    """Trade execution ledger."""

    __tablename__ = "trade_ledger"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    strategy_id = Column(UUID(as_uuid=True), nullable=True)
    order_id = Column(String(100), nullable=False, index=True)
    symbol = Column(String(50), nullable=False)
    side = Column(String(10), nullable=False)
    order_type = Column(String(20), nullable=False)
    amount = Column(Float, nullable=False)
    price = Column(Float, nullable=True)
    filled_price = Column(Float, nullable=True)
    filled_amount = Column(Float, nullable=True)
    status = Column(String(20), nullable=False)
    commission = Column(Float, default=0)
    realized_pnl = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=True)


class Workspace(Base):
    """Multi-tenant workspace."""

    __tablename__ = "workspaces"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    name = Column(String(255), nullable=False)
    owner_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    plan = Column(String(50), default="free")
    created_at = Column(DateTime, default=datetime.utcnow)


class ExchangeAPIKeys(Base):
    """Encrypted exchange API keys."""

    __tablename__ = "exchange_api_keys"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    exchange = Column(String(50), nullable=False)
    encrypted_keys = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class DatabaseManager:
    """Database manager with TimescaleDB support."""

    def __init__(self, database_url: str, enable_hypertable: bool = True):
        self.engine = create_engine(database_url)
        self.SessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=self.engine
        )
        self.enable_hypertable = enable_hypertable

    def create_tables(self) -> None:
        """Create all database tables."""
        Base.metadata.create_all(bind=self.engine)
        if self.enable_hypertable:
            self._create_hypertable()

    def _create_hypertable(self) -> None:
        """Convert OHLCV table to TimescaleDB hypertable."""
        with self.engine.connect() as conn:
            conn.execute(
                "SELECT create_hypertable('ohlcv', 'timestamp', "
                "if_not_exists => TRUE)"
            )
            conn.commit()

    def insert_ohlcv(self, candles: List[Candle], symbol: str, timeframe: str) -> None:
        """Insert OHLCV candles into the database."""
        with self.SessionLocal() as session:
            for candle in candles:
                ohlcv = OHLCV(
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamp=int(candle.timestamp.timestamp() * 1000),
                    open=candle.open,
                    high=candle.high,
                    low=candle.low,
                    close=candle.close,
                    volume=candle.volume,
                )
                session.add(ohlcv)
            session.commit()

    def get_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        limit: Optional[int] = None,
    ) -> List[Candle]:
        """Fetch OHLCV candles from the database."""
        with self.SessionLocal() as session:
            query = session.query(OHLCV).filter(
                OHLCV.symbol == symbol, OHLCV.timeframe == timeframe
            )
            
            if start:
                start_ts = int(start.timestamp() * 1000)
                query = query.filter(OHLCV.timestamp >= start_ts)
            
            if end:
                end_ts = int(end.timestamp() * 1000)
                query = query.filter(OHLCV.timestamp <= end_ts)
            
            query = query.order_by(OHLCV.timestamp)
            
            if limit:
                query = query.limit(limit)
            
            results = query.all()
            
            return [
                Candle(
                    timestamp=datetime.fromtimestamp(r.timestamp / 1000),
                    open=r.open,
                    high=r.high,
                    low=r.low,
                    close=r.close,
                    volume=r.volume,
                )
                for r in results
            ]

    def insert_trade(self, trade_data: dict) -> str:
        """Insert a trade record."""
        with self.SessionLocal() as session:
            ledger = TradeLedger(**trade_data)
            session.add(ledger)
            session.commit()
            return str(ledger.id)

    def get_session(self) -> Session:
        """Get a new database session."""
        return self.SessionLocal()