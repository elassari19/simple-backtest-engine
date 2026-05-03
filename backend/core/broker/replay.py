"""Replay Broker - Historical simulation broker for backtesting."""

from datetime import datetime
from typing import Optional, List
from uuid import uuid4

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


class ReplayBroker(BaseBroker):
    """Broker for historical replay/backtesting execution.
    
    Simulates fills based on historical OHLCV data. Maintains an internal
    dictionary of fake balances. Fills limit orders when price crosses
    the threshold.
    """

    def __init__(self, initial_balance: float = 10000.0):
        super().__init__(initial_balance)
        self._historical_data: dict[str, List[Candle]] = {}
        self._connected = False

    async def connect(self) -> None:
        """Initialize broker connection (no-op for replay)."""
        self._connected = True

    async def disconnect(self) -> None:
        """Cleanup broker resources."""
        self._connected = False

    def load_historical_data(self, symbol: str, candles: List[Candle]) -> None:
        """Load historical OHLCV data for a symbol."""
        self._historical_data[symbol] = sorted(
            candles, key=lambda c: c.timestamp
        )

    async def create_order(
        self,
        symbol: str,
        order_type: OrderType,
        side: OrderSide,
        amount: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Create a new order in replay mode."""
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

        required_balance = amount * (price or 0)
        if side == OrderSide.BUY and required_balance > self._balance:
            order.status = OrderStatus.REJECTED
        elif side == OrderSide.SELL:
            position = self._find_position_by_symbol(symbol)
            if not position or position.amount < amount:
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
        """Fetch historical OHLCV data."""
        if symbol in self._historical_data:
            return [
                c
                for c in self._historical_data[symbol]
                if start <= c.timestamp <= end
            ]
        return []

    def get_historical_data(self, symbol: str) -> List[Candle]:
        """Get pre-loaded historical data for a symbol."""
        return self._historical_data.get(symbol, [])

    def _find_position_by_symbol(self, symbol: str) -> Optional[Position]:
        """Find an open position for a symbol."""
        for position in self._positions.values():
            if position.symbol == symbol and position.closed_at is None:
                return position
        return None