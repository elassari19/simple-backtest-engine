"""Pydantic models for API request/response validation."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    owner_id: UUID


class WorkspaceResponse(BaseModel):
    id: UUID
    name: str
    owner_id: UUID
    plan: str
    created_at: datetime

    class Config:
        from_attributes = True


class StrategyConfig(BaseModel):
    name: str = Field(..., min_length=1)
    parameters: dict = Field(default_factory=dict)
    symbol: str = "BTC/USDT"
    timeframe: str = "1h"


class BacktestRequest(BaseModel):
    strategy: StrategyConfig
    symbol: str = "BTC/USDT"
    timeframe: str = "1h"
    start_time: int
    end_time: int
    initial_balance: float = 10000.0
    broker_type: str = "replay"


class BacktestResponse(BaseModel):
    trades: list = Field(default_factory=list)
    equity_curve: list = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)


class OptimizationRequest(BaseModel):
    strategy: StrategyConfig
    symbol: str = "BTC/USDT"
    timeframe: str = "1h"
    start_time: int
    end_time: int
    parameters_range: dict


class OptimizationJobResponse(BaseModel):
    job_id: str
    status: str
    created_at: datetime


class WebhookSignal(BaseModel):
    action: str = Field(..., pattern="^(buy|sell|close)$")
    symbol: str
    amount: float
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class WebhookResponse(BaseModel):
    success: bool
    message: str
    order_id: Optional[str] = None


class IndicatorConfig(BaseModel):
    type: str
    length: int = Field(..., gt=0)
    source: str = "close"
    params: dict = Field(default_factory=dict)


class DrawingTool(BaseModel):
    type: str
    symbol: str
    timestamps: list
    prices: list
    color: Optional[str] = None
    label: Optional[str] = None


class DrawingToolResponse(BaseModel):
    id: str
    type: str
    symbol: str
    timestamps: list
    prices: list
    color: Optional[str] = None
    label: Optional[str] = None
    created_at: datetime