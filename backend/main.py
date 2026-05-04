"""Main FastAPI application entry point."""

from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.broker import ReplayBroker, PaperBroker, LiveBroker
from core.types import BrokerType, Candle, TimeFrame
from app.api.optimization import router as optimization_router
from app.api.risk import router as risk_router
from app.api.markets_router import router as markets_router


class BrokerConfig(BaseModel):
    broker_type: BrokerType
    initial_balance: float = 10000.0
    exchange: str = "binance"
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    testnet: bool = True


class HistoricalDataRequest(BaseModel):
    symbol: str
    timeframe: TimeFrame
    start: float
    end: float


class CreateOrderRequest(BaseModel):
    symbol: str
    order_type: str
    side: str
    amount: float
    price: Optional[float] = None


connections: dict[str, WebSocket] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.brokers = {}
    yield


app = FastAPI(
    title="Trading Engine API",
    description="Unified broker interface for Replay, Paper, and Live trading",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(optimization_router)
app.include_router(risk_router)
app.include_router(markets_router)


@app.get("/")
async def root():
    return {"status": "online", "service": "Trading Engine"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.post("/api/v1/broker/create")
async def create_broker(config: BrokerConfig):
    """Create a new broker instance."""
    if config.broker_type == BrokerType.REPLAY:
        broker = ReplayBroker(config.initial_balance)
    elif config.broker_type == BrokerType.PAPER:
        broker = PaperBroker(
            config.initial_balance,
            config.exchange,
        )
    elif config.broker_type == BrokerType.LIVE:
        broker = LiveBroker(
            config.exchange,
            config.api_key,
            config.api_secret,
            config.testnet,
        )
    else:
        return {"error": "Invalid broker type"}

    await broker.connect()
    broker_id = f"broker_{len(app.state.brokers)}"
    app.state.brokers[broker_id] = broker

    return {"broker_id": broker_id, "type": config.broker_type}


@app.post("/api/v1/broker/{broker_id}/order")
async def create_order(broker_id: str, request: CreateOrderRequest):
    """Create a new order."""
    broker = app.state.brokers.get(broker_id)
    if not broker:
        return {"error": "Broker not found"}

    from core.types import Order, OrderSide, OrderType

    order = await broker.create_order(
        request.symbol,
        OrderType(request.order_type),
        OrderSide(request.side),
        request.amount,
        request.price,
    )

    return order.model_dump()


@app.get("/api/v1/broker/{broker_id}/balance")
async def get_balance(broker_id: str):
    """Get account balance."""
    broker = app.state.brokers.get(broker_id)
    if not broker:
        return {"error": "Broker not found"}

    balance = await broker.get_account_balance()
    return balance.model_dump()


@app.get("/api/v1/broker/{broker_id}/positions")
async def get_positions(broker_id: str, symbol: Optional[str] = None):
    """Get open positions."""
    broker = app.state.brokers.get(broker_id)
    if not broker:
        return {"error": "Broker not found"}

    positions = await broker.get_open_positions(symbol)
    return [p.model_dump() for p in positions]


@app.post("/api/v1/broker/{broker_id}/historical")
async def fetch_historical(broker_id: str, request: HistoricalDataRequest):
    """Fetch historical OHLCV data."""
    broker = app.state.brokers.get(broker_id)
    if not broker:
        return {"error": "Broker not found"}

    from datetime import datetime

    start = datetime.fromtimestamp(request.start)
    end = datetime.fromtimestamp(request.end)

    candles = await broker.fetch_historical_data(
        request.symbol, request.timeframe, start, end
    )

    return {
        "candles": [c.model_dump() for c in candles],
        "count": len(candles),
    }


@app.websocket("/ws/{broker_id}")
async def websocket_endpoint(websocket: WebSocket, broker_id: str):
    """WebSocket endpoint for real-time tick streaming."""
    await websocket.accept()
    connections[broker_id] = websocket

    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_text(f"Echo: {data}")
    except WebSocketDisconnect:
        del connections[broker_id]


async def broadcast_to_frontend(broker_id: str, data: dict) -> None:
    """Broadcast data to connected frontend."""
    if broker_id in connections:
        await connections[broker_id].send_json(data)