"""Base Broker Interface - Unified broker interface for all execution modes."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, List, TYPE_CHECKING
from uuid import uuid4

from core.types import (
    Order,
    OrderSide,
    OrderType,
    OrderStatus,
    Position,
    AccountBalance,
    Candle,
    TimeFrame,
)

if TYPE_CHECKING:
    from core.risk.portfolio_risk import PortfolioRiskManager


class BaseBroker(ABC):
    """Abstract base class for all broker implementations.
    
    Provides a unified interface for order execution across
    Replay, Paper, and Live trading modes.
    """

    def __init__(self, initial_balance: float = 10000.0):
        self.initial_balance = initial_balance
        self._balance = initial_balance
        self._positions: dict[str, Position] = {}
        self._pending_orders: dict[str, Order] = {}
        self._symbol: Optional[str] = None
        self._risk_manager: Optional["PortfolioRiskManager"] = None

    @property
    def balance(self) -> float:
        return self._balance

    @property
    def positions(self) -> List[Position]:
        return list(self._positions.values())

    @property
    def pending_orders(self) -> List[Order]:
        return list(self._pending_orders.values())

    @property
    def risk_manager(self) -> Optional["PortfolioRiskManager"]:
        return self._risk_manager

    def set_risk_manager(self, risk_manager: "PortfolioRiskManager") -> None:
        """Set the risk manager for order intercept."""
        self._risk_manager = risk_manager

    @abstractmethod
    async def connect(self) -> None:
        """Initialize broker connection."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Cleanup broker resources."""
        pass

    @abstractmethod
    async def create_order(
        self,
        symbol: str,
        order_type: OrderType,
        side: OrderSide,
        amount: float,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
    ) -> Order:
        """Create a new order."""
        pass

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""
        pass

    @abstractmethod
    async def get_account_balance(self) -> AccountBalance:
        """Get current account balance and PnL."""
        pass

    @abstractmethod
    async def get_open_positions(self, symbol: Optional[str] = None) -> List[Position]:
        """Get open positions."""
        pass

    @abstractmethod
    async def fetch_historical_data(
        self,
        symbol: str,
        timeframe: TimeFrame,
        start: datetime,
        end: datetime,
    ) -> List[Candle]:
        """Fetch historical OHLCV data."""
        pass

    async def check_order_risk(
        self,
        symbol: str,
        side: OrderSide,
        amount: float,
        price: float,
    ) -> tuple[bool, str]:
        """Check if an order passes risk validation.
        
        Returns:
            (passed, message) - whether order passed and any message
        """
        if self._risk_manager is None:
            return True, "No risk manager configured"
        
        balance = await self.get_account_balance()
        current_equity = balance.total_equity
        
        current_positions = {}
        for pos in self._positions.values():
            pos_value = pos.amount * pos.entry_price
            current_positions[pos.symbol] = current_positions.get(pos.symbol, 0) + pos_value
        
        result = self._risk_manager.check_order_risk(
            symbol=symbol,
            side=side.value,
            amount=amount,
            price=price,
            current_equity=current_equity,
            current_positions=current_positions,
        )
        
        return result.passed, result.message

    async def process_candle(self, candle: Candle) -> None:
        """Process a candle tick - check stop loss/take profit, fill pending orders."""
        pending = list(self._pending_orders.values())
        for order in pending:
            if self._should_fill_order(order, candle):
                await self._fill_order(order, candle)

        for position in self._positions.values():
            self._check_stop_loss_take_profit(position, candle)

    def _should_fill_order(self, order: Order, candle: Candle) -> bool:
        """Determine if an order should be filled based on the current candle."""
        if order.status != OrderStatus.PENDING:
            return False

        if order.order_type == OrderType.MARKET:
            return True

        if order.order_type == OrderType.LIMIT and order.price is not None:
            if order.side == OrderSide.BUY and candle.low <= order.price <= candle.high:
                return True
            if order.side == OrderSide.SELL and candle.low <= order.price <= candle.high:
                return True

        if (
            order.order_type in (OrderType.STOP, OrderType.STOP_LIMIT)
            and order.stop_price is not None
        ):
            if order.side == OrderSide.BUY and candle.high >= order.stop_price:
                return True
            if order.side == OrderSide.SELL and candle.low <= order.stop_price:
                return True

        return False

    async def _fill_order(self, order: Order, candle: Candle) -> None:
        """Fill an order at the appropriate price."""
        fill_price = order.price if order.price else candle.close
        order.status = OrderStatus.FILLED
        order.filled_amount = order.amount
        order.filled_price = fill_price
        order.updated_at = datetime.utcnow()

        position = Position(
            id=str(uuid4()),
            symbol=order.symbol,
            side=order.side,
            amount=order.amount,
            entry_price=fill_price,
            opened_at=datetime.utcnow(),
        )
        self._positions[position.id] = position

        del self._pending_orders[order.id]

    def _check_stop_loss_take_profit(self, position: Position, candle: Candle) -> None:
        """Check if stop loss or take profit is triggered."""
        if position.stop_loss is None and position.take_profit is None:
            return

        current_price = candle.close

        if position.side == OrderSide.BUY:
            if (
                position.stop_loss is not None
                and current_price <= position.stop_loss
            ):
                self._close_position(position, position.stop_loss, "stop_loss")
            elif (
                position.take_profit is not None
                and current_price >= position.take_profit
            ):
                self._close_position(position, position.take_profit, "take_profit")

        elif position.side == OrderSide.SELL:
            if (
                position.stop_loss is not None
                and current_price >= position.stop_loss
            ):
                self._close_position(position, position.stop_loss, "stop_loss")
            elif (
                position.take_profit is not None
                and current_price <= position.take_profit
            ):
                self._close_position(position, position.take_profit, "take_profit")

    def _close_position(
        self, position: Position, exit_price: float, reason: str
    ) -> None:
        """Close a position and calculate realized PnL."""
        position.closed_at = datetime.utcnow()
        pnl = (exit_price - position.entry_price) * position.amount
        if position.side == OrderSide.SELL:
            pnl = -pnl
        position.realized_pnl = pnl
        self._balance += pnl
        del self._positions[position.id]

    def get_unrealized_pnl(self) -> float:
        """Calculate total unrealized PnL across all positions."""
        return sum(p.unrealized_pnl for p in self._positions.values())

    def calculate_position_pnl(
        self, position: Position, current_price: float
    ) -> float:
        """Calculate unrealized PnL for a position at current price."""
        if position.side == OrderSide.BUY:
            return (current_price - position.entry_price) * position.amount
        else:
            return (position.entry_price - current_price) * position.amount