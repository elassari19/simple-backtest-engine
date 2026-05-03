"""Live Broker - CCXT direct exchange integration."""

from datetime import datetime
from typing import Optional, List
from uuid import uuid4

import ccxt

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


class LiveBroker(BaseBroker):
    """Broker for live trading via CCXT exchange integration.
    
    Wraps CCXT to translate create_order calls into actual
    API calls. Handles API rate limits and authentication.
    """

    def __init__(
        self,
        exchange_id: str = "binance",
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        testnet: bool = True,
    ):
        super().__init__()
        self.exchange_id = exchange_id
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self._exchange: Optional[ccxt.Exchange] = None
        self._connected = False

    async def connect(self) -> None:
        """Initialize CCXT exchange connection."""
        exchange_class = getattr(ccxt, self.exchange_id)
        
        config = {"enableRateLimit": True}
        if self.testnet and hasattr(exchange_class, "testnet"):
            config["testnet"] = True
        
        if self.api_key and self.api_secret:
            config["apiKey"] = self.api_key
            config["secret"] = self.api_secret

        self._exchange = exchange_class(config)
        
        if hasattr(self._exchange, "check_required_credentials"):
            self._exchange.check_required_credentials()
        
        self._connected = True
        await self._fetch_balance()

    async def disconnect(self) -> None:
        """Cleanup broker resources."""
        self._connected = False

    async def _fetch_balance(self) -> None:
        """Fetch account balance from exchange."""
        if not self._exchange:
            return
        
        try:
            balance = await self._exchange.fetch_balance()
            self._balance = balance["free"].get("USDT", 0) or balance.get("free", 0)
        except Exception:
            pass

    async def create_order(
        self,
        symbol: str,
        order_type: OrderType,
        side: OrderSide,
        amount: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Create a real order on the exchange."""
        if not self._exchange:
            raise RuntimeError("Exchange not connected")

        ccxt_type = self._map_order_type(order_type)
        ccxt_side = side.value
        
        ccxt_params = {}
        if stop_price:
            ccxt_params["stopPrice"] = stop_price
        
        try:
            result = await self._exchange.create_order(
                symbol,
                ccxt_type,
                ccxt_side,
                amount,
                price,
                ccxt_params,
            )
            
            order = Order(
                id=result.get("id", str(uuid4())),
                symbol=symbol,
                order_type=order_type,
                side=side,
                amount=amount,
                price=price,
                stop_price=stop_price,
                status=self._map_order_status(result.get("status")),
                filled_amount=result.get("filled", 0),
                filled_price=result.get("average", price),
                created_at=datetime.utcnow(),
            )
            
            self._pending_orders[order.id] = order
            return order
            
        except ccxt.InsufficientFunds as e:
            order = Order(
                id=str(uuid4()),
                symbol=symbol,
                order_type=order_type,
                side=side,
                amount=amount,
                price=price,
                stop_price=stop_price,
                status=OrderStatus.REJECTED,
                created_at=datetime.utcnow(),
            )
            return order
            
        except Exception as e:
            order = Order(
                id=str(uuid4()),
                symbol=symbol,
                order_type=order_type,
                side=side,
                amount=amount,
                price=price,
                stop_price=stop_price,
                status=OrderStatus.REJECTED,
                created_at=datetime.utcnow(),
            )
            return order

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order on the exchange."""
        if not self._exchange:
            return False
        
        try:
            await self._exchange.cancel_order(order_id)
            if order_id in self._pending_orders:
                order = self._pending_orders[order_id]
                order.status = OrderStatus.CANCELLED
                order.updated_at = datetime.utcnow()
                del self._pending_orders[order_id]
            return True
        except Exception:
            return False

    async def get_account_balance(self) -> AccountBalance:
        """Get current account balance from exchange."""
        if not self._exchange:
            return AccountBalance(
                total_equity=0,
                available_balance=0,
                unrealized_pnl=0,
                realized_pnl=0,
                positions_value=0,
            )
        
        await self._fetch_balance()
        
        try:
            balance = await self._exchange.fetch_balance()
            total = balance.get("total", {})
            unrealized = self.get_unrealized_pnl()
            
            return AccountBalance(
                total_equity=sum(total.values()) + unrealized,
                available_balance=self._balance,
                unrealized_pnl=unrealized,
                realized_pnl=0,
                positions_value=sum(
                    p.amount * p.entry_price for p in self._positions.values()
                ),
            )
        except Exception:
            return AccountBalance(
                total_equity=self._balance,
                available_balance=self._balance,
                unrealized_pnl=0,
                realized_pnl=0,
                positions_value=0,
            )

    async def get_open_positions(self, symbol: Optional[str] = None) -> List[Position]:
        """Get open positions."""
        if not self._exchange:
            return []
        
        try:
            positions = await self._exchange.fetch_positions()
            result = []
            for pos in positions:
                if pos.get("contracts", 0) > 0:
                    pos_symbol = pos.get("symbol", "")
                    if symbol and pos_symbol != symbol:
                        continue
                    position = Position(
                        id=pos.get("id", str(uuid4())),
                        symbol=pos_symbol,
                        side=OrderSide.BUY if pos.get("contracts", 0) > 0 else OrderSide.SELL,
                        amount=abs(pos.get("contracts", 0)),
                        entry_price=pos.get("entryPrice", 0),
                        unrealized_pnl=pos.get("unrealizedPnl", 0),
                        opened_at=datetime.utcnow(),
                    )
                    result.append(position)
            return result
        except Exception:
            return []

    async def fetch_historical_data(
        self,
        symbol: str,
        timeframe: TimeFrame,
        start: datetime,
        end: datetime,
    ) -> List[Candle]:
        """Fetch historical OHLCV data from exchange."""
        if not self._exchange:
            return []
        
        ccxt_timeframe = self._map_timeframe(timeframe)
        
        try:
            ohlcv = await self._exchange.fetch_ohlcv(
                symbol, ccxt_timeframe, since=int(start.timestamp() * 1000)
            )
            
            return [
                Candle(
                    timestamp=datetime.fromtimestamp(c[0] / 1000),
                    open=c[1],
                    high=c[2],
                    low=c[3],
                    close=c[4],
                    volume=c[5],
                )
                for c in ohlcv
                if datetime.fromtimestamp(c[0] / 1000) <= end
            ]
        except Exception:
            return []

    def _map_order_type(self, order_type: OrderType) -> str:
        """Map internal order type to CCXT order type."""
        mapping = {
            OrderType.MARKET: "market",
            OrderType.LIMIT: "limit",
            OrderType.STOP: "stop",
            OrderType.STOP_LIMIT: "stop_limit",
        }
        return mapping.get(order_type, "market")

    def _map_timeframe(self, timeframe: TimeFrame) -> str:
        """Map internal timeframe to CCXT timeframe."""
        return timeframe.value

    def _map_order_status(self, status: Optional[str]) -> OrderStatus:
        """Map CCXT order status to internal status."""
        mapping = {
            "open": OrderStatus.PENDING,
            "closed": OrderStatus.FILLED,
            "canceled": OrderStatus.CANCELLED,
            "rejected": OrderStatus.REJECTED,
        }
        return mapping.get(status or "", OrderStatus.PENDING)