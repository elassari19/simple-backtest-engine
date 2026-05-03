"""BrokerProxy - Bridges communication between Sandbox and Host broker."""

import asyncio
import json
import uuid
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from enum import Enum

from core.types import Order, OrderSide, OrderType, Position, Candle

logger = logging.getLogger(__name__)


class ProxyMessageType(str, Enum):
    """Types of messages between Sandbox and Host."""
    ORDER_SUBMIT = "order_submit"
    ORDER_CANCEL = "order_cancel"
    ORDER_STATUS = "order_status"
    POSITION_QUERY = "position_query"
    BALANCE_QUERY = "balance_query"
    TICK_UPDATE = "tick_update"
    ERROR = "error"


@dataclass
class ProxyMessage:
    """Message format for sandbox-host communication."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: ProxyMessageType = ProxyMessageType.ORDER_SUBMIT
    payload: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    correlation_id: Optional[str] = None


@dataclass
class BrokerProxyConfig:
    """Configuration for BrokerProxy."""
    max_pending_orders: int = 10
    request_timeout_seconds: int = 30
    enable_order_validation: bool = True
    allow_shortselling: bool = False
    max_position_size: float = 1.0


class OrderValidator:
    """Validates orders before submission to host broker."""

    def __init__(self, config: BrokerProxyConfig):
        self.config = config

    def validate(self, order: Order, current_position: Optional[Position]) -> Optional[str]:
        """Validate order. Returns error message if invalid."""
        if order.quantity <= 0:
            return "Order quantity must be positive"
        
        if self.config.max_position_size and order.quantity > self.config.max_position_size:
            return f"Order size exceeds maximum of {self.config.max_position_size}"
        
        if not self.config.allow_shortselling and order.side == OrderSide.SELL:
            if not current_position or current_position.quantity <= 0:
                return "No position to sell"
        
        return None


class BrokerProxy:
    """Proxies broker operations between sandboxed strategy and host environment."""

    def __init__(
        self,
        host_broker: Any,
        config: Optional[BrokerProxyConfig] = None
    ):
        self.host_broker = host_broker
        self.config = config or BrokerProxyConfig()
        self.validator = OrderValidator(self.config)
        
        self._pending_orders: Dict[str, asyncio.Future] = {}
        self._order_mapping: Dict[str, str] = {}
        self._current_positions: Dict[str, Position] = {}
        self._current_balance: Dict[str, float] = {}
        
        self._message_queue: asyncio.Queue = asyncio.Queue()
        self._running = False

    async def start(self) -> None:
        """Start the proxy message processing loop."""
        self._running = True
        asyncio.create_task(self._process_messages())
        logger.info("BrokerProxy started")

    async def stop(self) -> None:
        """Stop the proxy and cancel pending requests."""
        self._running = False
        for future in self._pending_orders.values():
            if not future.done():
                future.cancel()
        self._pending_orders.clear()
        logger.info("BrokerProxy stopped")

    async def submit_order(self, order: Order) -> str:
        """Submit order from sandbox to host broker."""
        position_key = order.symbol
        current_pos = self._current_positions.get(position_key)
        
        error = self.validator.validate(order, current_pos)
        if error:
            raise ValueError(f"Order validation failed: {error}")
        
        proxy_order_id = str(uuid.uuid4())
        self._order_mapping[proxy_order_id] = order.id
        
        msg = ProxyMessage(
            type=ProxyMessageType.ORDER_SUBMIT,
            payload={
                "proxy_order_id": proxy_order_id,
                "order": {
                    "id": order.id,
                    "symbol": order.symbol,
                    "side": order.side.value,
                    "type": order.type.value,
                    "quantity": order.quantity,
                    "price": order.price,
                    "stop_price": order.stop_price,
                    "stop_loss": order.stop_loss,
                    "take_profit": order.take_profit,
                    "timestamp": order.timestamp.isoformat() if order.timestamp else None
                }
            },
            correlation_id=proxy_order_id
        )
        
        future = asyncio.Future()
        self._pending_orders[proxy_order_id] = future
        
        await self._message_queue.put(msg)
        
        try:
            result = await asyncio.wait_for(
                future,
                timeout=self.config.request_timeout_seconds
            )
            return result.get("host_order_id", order.id)
        except asyncio.TimeoutError:
            raise TimeoutError("Order submission timed out")
        finally:
            self._pending_orders.pop(proxy_order_id, None)

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an order."""
        proxy_id = next((k for k, v in self._order_mapping.items() if v == order_id), None)
        
        if not proxy_id:
            return False
        
        msg = ProxyMessage(
            type=ProxyMessageType.ORDER_CANCEL,
            payload={"order_id": order_id, "proxy_order_id": proxy_id},
            correlation_id=proxy_id
        )
        
        future = asyncio.Future()
        self._pending_orders[proxy_id] = future
        await self._message_queue.put(msg)
        
        try:
            result = await asyncio.wait_for(future, timeout=self.config.request_timeout_seconds)
            return result.get("success", False)
        except asyncio.TimeoutError:
            return False

    async def get_position(self, symbol: str) -> Optional[Position]:
        """Get current position for symbol."""
        return self._current_positions.get(symbol)

    async def get_balance(self, account: str = "default") -> float:
        """Get current account balance."""
        return self._current_balance.get(account, 0.0)

    def update_position(self, symbol: str, position: Optional[Position]) -> None:
        """Update position from host broker updates."""
        if position and position.quantity > 0:
            self._current_positions[symbol] = position
        else:
            self._current_positions.pop(symbol, None)

    def update_balance(self, account: str, balance: float) -> None:
        """Update balance from host broker updates."""
        self._current_balance[account] = balance

    async def _process_messages(self) -> None:
        """Process outgoing messages to host broker."""
        while self._running:
            try:
                msg = await asyncio.wait_for(
                    self._message_queue.get(),
                    timeout=1.0
                )
                
                if msg.type == ProxyMessageType.ORDER_SUBMIT:
                    await self._handle_order_submit(msg)
                elif msg.type == ProxyMessageType.ORDER_CANCEL:
                    await self._handle_order_cancel(msg)
                    
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Error processing message: {e}")

    async def _handle_order_submit(self, msg: ProxyMessage) -> None:
        """Handle order submission to host broker."""
        proxy_id = msg.correlation_id
        order_data = msg.payload["order"]
        
        try:
            order = Order(
                id=order_data["id"],
                symbol=order_data["symbol"],
                side=OrderSide(order_data["side"]),
                type=OrderType(order_data["type"]),
                quantity=order_data["quantity"],
                price=order_data.get("price"),
                stop_price=order_data.get("stop_price"),
                stop_loss=order_data.get("stop_loss"),
                take_profit=order_data.get("take_profit"),
                timestamp=datetime.fromisoformat(order_data["timestamp"]) if order_data.get("timestamp") else datetime.utcnow()
            )
            
            if hasattr(self.host_broker, "submit_order"):
                host_order_id = await self.host_broker.submit_order(order)
                
                future = self._pending_orders.get(proxy_id)
                if future and not future.done():
                    future.set_result({"success": True, "host_order_id": host_order_id})
            else:
                future = self._pending_orders.get(proxy_id)
                if future and not future.done():
                    future.set_result({"success": True, "host_order_id": order.id})
                    
        except Exception as e:
            logger.error(f"Order submission failed: {e}")
            future = self._pending_orders.get(proxy_id)
            if future and not future.done():
                future.set_result({"success": False, "error": str(e)})

    async def _handle_order_cancel(self, msg: ProxyMessage) -> None:
        """Handle order cancellation."""
        proxy_id = msg.correlation_id
        order_id = msg.payload.get("order_id")
        
        try:
            if hasattr(self.host_broker, "cancel_order"):
                success = await self.host_broker.cancel_order(order_id)
            else:
                success = True
                
            future = self._pending_orders.get(proxy_id)
            if future and not future.done():
                future.set_result({"success": success})
                
        except Exception as e:
            logger.error(f"Order cancellation failed: {e}")
            future = self._pending_orders.get(proxy_id)
            if future and not future.done():
                future.set_result({"success": False, "error": str(e)})


def create_broker_proxy(host_broker: Any, config: Optional[BrokerProxyConfig] = None) -> BrokerProxy:
    """Factory function to create BrokerProxy."""
    return BrokerProxy(host_broker, config)