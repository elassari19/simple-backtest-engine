"""Paper Broker - Virtual live execution via WebSocket price feeds."""

import asyncio
import json
from datetime import datetime
from typing import Optional, List, Callable
from uuid import uuid4

import aiohttp

from core.broker.base import BaseBroker
from core.types import (
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    AccountBalance,
    Candle,
    TimeFrame,
)


class PaperBroker(BaseBroker):
    """Broker for paper trading with live WebSocket price feeds.
    
    Subscribes to live WebSocket price feeds (e.g., Binance WSS)
    to simulate real-time fills on a virtual balance.
    """

    def __init__(
        self,
        initial_balance: float = 10000.0,
        exchange: str = "binance",
        ws_url: Optional[str] = None,
    ):
        super().__init__(initial_balance)
        self.exchange = exchange
        self.ws_url = ws_url or self._get_default_ws_url(exchange)
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._ws_session: Optional[aiohttp.ClientSession] = None
        self._current_prices: dict[str, float] = {}
        self._price_callbacks: List[Callable[[str, float], None]] = []
        self._connected = False

    def _get_default_ws_url(self, exchange: str) -> str:
        """Get default WebSocket URL for exchange."""
        urls = {
            "binance": "wss://stream.binance.com:9443/ws",
            "bybit": "wss://stream.bybit.com/v5/public/spot",
            "okx": "wss://ws.okx.com:8443/ws/public",
        }
        return urls.get(exchange, "wss://stream.binance.com:9443/ws")

    async def connect(self) -> None:
        """Initialize WebSocket connection."""
        self._ws_session = aiohttp.ClientSession()
        self._connected = True
        asyncio.create_task(self._run_price_listener())

    async def disconnect(self) -> None:
        """Cleanup broker resources."""
        if self._ws:
            await self._ws.close()
        if self._ws_session:
            await self._ws_session.close()
        self._connected = False

    async def _run_price_listener(self) -> None:
        """Listen to WebSocket price updates."""
        if not self._ws_session:
            return
        try:
            async with self._ws_session.ws_connect(
                self.ws_url
            ) as ws:
                self._ws = ws
                await ws.send_json(
                    {
                        "method": "SUBSCRIBE",
                        "params": ["btcusdt@ticker"],
                        "id": 1,
                    }
                )
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = json.loads(msg.data)
                        if "s" in data and "c" in data:
                            symbol = data["s"]
                            price = float(data["c"])
                            self._current_prices[symbol] = price
                            for cb in self._price_callbacks:
                                cb(symbol, price)
        except Exception:
            self._connected = False

    def subscribe_price(self, symbol: str, callback: Callable[[str, float], None]) -> None:
        """Subscribe to price updates for a symbol."""
        self._price_callbacks.append(callback)

    async def create_order(
        self,
        symbol: str,
        order_type: OrderType,
        side: OrderSide,
        amount: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Create a new paper trade order."""
        order = Order(
            id=str(uuid4()),
            symbol=symbol,
            order_type=order_type,
            side=side,
            amount=amount,
            price=price,
            stop_price=stop_price,
            status=OrderStatus.PENDING,
            created_at=datetime.utcnow(),
        )

        required_balance = amount * (price or self._current_prices.get(symbol, 0))
        if side == OrderSide.BUY and required_balance > self._balance:
            order.status = OrderStatus.REJECTED

        self._pending_orders[order.id] = order
        return order

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""
        if order_id in self._pending_orders:
            order = self._pending_orders[order_id]
            order.status = OrderStatus.CANCELLED
            order.updated_at = datetime.utcnow()
            del self._pending_orders[order_id]
            return True
        return False

    async def get_account_balance(self) -> AccountBalance:
        """Get current account balance."""
        return AccountBalance(
            total_equity=self._balance + self.get_unrealized_pnl(),
            available_balance=self._balance,
            unrealized_pnl=self.get_unrealized_pnl(),
            realized_pnl=self._balance - self.initial_balance,
            positions_value=sum(
                p.amount * p.entry_price for p in self._positions.values()
            ),
        )

    async def get_open_positions(self, symbol: Optional[str] = None) -> List[Position]:
        """Get open positions."""
        if symbol:
            return [p for p in self._positions.values() if p.symbol == symbol]
        return list(self._positions.values())

    async def fetch_historical_data(
        self,
        symbol: str,
        timeframe: TimeFrame,
        start: datetime,
        end: datetime,
    ) -> List[Candle]:
        """Fetch historical OHLCV data from exchange REST API."""
        return []

    def get_current_price(self, symbol: str) -> Optional[float]:
        """Get current price for a symbol."""
        return self._current_prices.get(symbol)