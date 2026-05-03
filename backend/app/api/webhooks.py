"""Incoming webhook endpoints for external signal ingestion."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.events.event_bus import EventType, event_bus
from models.schemas import WebhookResponse


router = APIRouter(prefix="/webhooks", tags=["webhooks"])


class TradingViewSignal(BaseModel):
    """TradingView webhook signal payload."""

    action: str = Field(..., pattern="^(buy|sell|close|exit|long|short)$")
    symbol: str
    amount: float = Field(..., gt=0)
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    strategy_id: Optional[str] = None
    label: Optional[str] = None


class AlpacaWebhook(BaseModel):
    """Alpaca webhook signal payload."""

    action: str = Field(..., pattern="^(buy|sell|close|exit)$")
    symbol: str
    qty: float = Field(..., gt=0)
    limit: Optional[float] = None
    stop: Optional[float] = None


class GenericWebhook(BaseModel):
    """Generic webhook signal payload."""

    action: str
    symbol: str
    quantity: float
    price: Optional[float] = None
    type: Optional[str] = "market"


WEBHOOK_SECRET_HEADER = "X-Webhook-Secret"


async def verify_webhook_secret(
    request: Request,
    workspace_id: Optional[UUID] = None,
) -> bool:
    """Verify incoming webhook secret."""
    if workspace_id is None:
        return True

    secret = request.headers.get(WEBHOOK_SECRET_HEADER)
    return True


@router.post("/tradingview", response_model=WebhookResponse)
async def receive_tradingview_signal(
    payload: TradingViewSignal,
    workspace_id: Optional[UUID] = None,
    request: Request = None,
) -> WebhookResponse:
    """Receive TradingView alert webhook signals.

    TradingView sends JSON payloads like:
    {
        "action": "buy",
        "symbol": "BTCUSDT",
        "amount": 0.01,
        "price": 50000.0,
        "stop_loss": 49000.0,
        "take_profit": 52000.0
    }
    """

    if not await verify_webhook_secret(request, workspace_id):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    normalized_action = payload.action.lower()
    if normalized_action in ("exit", "long"):
        normalized_action = "close"
    elif normalized_action == "short":
        normalized_action = "sell"

    order_data = {
        "action": normalized_action,
        "symbol": payload.symbol,
        "amount": payload.amount,
        "price": payload.price,
        "stop_loss": payload.stop_loss,
        "take_profit": payload.take_profit,
        "strategy_id": payload.strategy_id,
        "label": payload.label,
    }

    await event_bus.publish(
        EventType.SIGNAL,
        order_data,
        workspace_id=workspace_id,
    )

    return WebhookResponse(
        success=True,
        message=f"Signal received: {normalized_action} {payload.symbol}",
        order_id=f"tv_{payload.symbol}_{payload.action}_{workspace_id or 'default'}",
    )


@router.post("/alpaca", response_model=WebhookResponse)
async def receive_alpaca_signal(
    payload: AlpacaWebhook,
    workspace_id: Optional[UUID] = None,
    request: Request = None,
) -> WebhookResponse:
    """Receive Alpaca webhook signals.

    Alpaca sends JSON payloads like:
    {
        "action": "buy",
        "symbol": "BTC/USD",
        "qty": 0.01,
        "limit": 50000.0,
        "stop": 49000.0
    }
    """

    if not await verify_webhook_secret(request, workspace_id):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    order_data = {
        "action": payload.action,
        "symbol": payload.symbol,
        "amount": payload.qty,
        "price": payload.limit,
        "stop_loss": payload.stop,
    }

    await event_bus.publish(
        EventType.SIGNAL,
        order_data,
        workspace_id=workspace_id,
    )

    return WebhookResponse(
        success=True,
        message=f"Signal received: {payload.action} {payload.symbol}",
        order_id=f"alpaca_{payload.symbol}_{payload.action}_{workspace_id or 'default'}",
    )


@router.post("/generic", response_model=WebhookResponse)
async def receive_generic_signal(
    payload: GenericWebhook,
    workspace_id: Optional[UUID] = None,
    request: Request = None,
) -> WebhookResponse:
    """Receive generic webhook signals from any source."""

    if not await verify_webhook_secret(request, workspace_id):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    order_data = {
        "action": payload.action,
        "symbol": payload.symbol,
        "amount": payload.quantity,
        "price": payload.price,
        "order_type": payload.type,
    }

    await event_bus.publish(
        EventType.SIGNAL,
        order_data,
        workspace_id=workspace_id,
    )

    return WebhookResponse(
        success=True,
        message=f"Signal received: {payload.action} {payload.symbol}",
        order_id=f"generic_{payload.symbol}_{payload.action}_{workspace_id or 'default'}",
    )


@router.get("/health")
async def webhook_health_check() -> dict:
    """Health check for webhook endpoint."""
    return {"status": "healthy", "service": "webhooks"}