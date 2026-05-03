"""Trade Markers - Format trade markers for frontend visualization."""

from datetime import datetime
from typing import List, Optional
from dataclasses import dataclass
from enum import Enum

from core.types import Position, Order, OrderSide


class MarkerType(str, Enum):
    ENTRY_LONG = "entry_long"
    EXIT_LONG = "exit_long"
    ENTRY_SHORT = "entry_short"
    EXIT_SHORT = "exit_short"
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"


@dataclass
class TradeMarker:
    """Trade marker for chart visualization."""
    time: datetime
    price: float
    marker_type: MarkerType
    position_id: str
    symbol: str
    amount: float
    pnl: Optional[float] = None
    labels: Optional[List[str]] = None


def format_position_entry(
    position: Position,
    marker_type: MarkerType,
) -> TradeMarker:
    """Format position entry as trade marker."""
    return TradeMarker(
        time=position.opened_at,
        price=position.entry_price,
        marker_type=marker_type,
        position_id=position.id,
        symbol=position.symbol,
        amount=position.amount,
    )


def format_position_exit(
    position: Position,
    exit_price: float,
    exit_time: datetime,
    marker_type: MarkerType,
    reason: str,
) -> TradeMarker:
    """Format position exit as trade marker with PnL."""
    pnl = (exit_price - position.entry_price) * position.amount
    if position.side == OrderSide.SELL:
        pnl = -pnl
    
    labels = [reason]
    if position.stop_loss and exit_price == position.stop_loss:
        labels.append("SL")
    if position.take_profit and exit_price == position.take_profit:
        labels.append("TP")
    
    return TradeMarker(
        time=exit_time,
        price=exit_price,
        marker_type=marker_type,
        position_id=position.id,
        symbol=position.symbol,
        amount=position.amount,
        pnl=pnl,
        labels=labels,
    )


def convert_positions_to_markers(
    positions: List[Position],
    prices: dict[str, float],
) -> List[TradeMarker]:
    """Convert positions to markers for chart display.
    
    Marks entries/exits with appropriate colors and shapes.
    """
    markers = []
    
    for pos in positions:
        if pos.side == OrderSide.BUY:
            entry_type = MarkerType.ENTRY_LONG
            exit_type = MarkerType.EXIT_LONG
        else:
            entry_type = MarkerType.ENTRY_SHORT
            exit_type = MarkerType.EXIT_SHORT
        
        entry_marker = format_position_entry(pos, entry_type)
        markers.append(entry_marker)
        
        if pos.closed_at:
            current_price = prices.get(pos.symbol, pos.entry_price)
            exit_marker = format_position_exit(
                pos,
                current_price,
                pos.closed_at,
                exit_type,
                "close",
            )
            markers.append(exit_marker)
        
        elif pos.stop_loss is not None:
            sl_marker = TradeMarker(
                time=pos.opened_at,
                price=pos.stop_loss,
                marker_type=MarkerType.STOP_LOSS,
                position_id=pos.id,
                symbol=pos.symbol,
                amount=pos.amount,
            )
            markers.append(sl_marker)
        
        elif pos.take_profit is not None:
            tp_marker = TradeMarker(
                time=pos.opened_at,
                price=pos.take_profit,
                marker_type=MarkerType.TAKE_PROFIT,
                position_id=pos.id,
                symbol=pos.symbol,
                amount=pos.amount,
            )
            markers.append(tp_marker)
    
    return markers


def format_order_marker(order: Order) -> Optional[TradeMarker]:
    """Format an order as a marker if it's filled."""
    if order.status != "filled":
        return None
    
    if order.side == OrderSide.BUY:
        marker_type = MarkerType.ENTRY_LONG
    else:
        marker_type = MarkerType.ENTRY_SHORT
    
    return TradeMarker(
        time=order.created_at,
        price=order.filled_price or order.price or 0,
        marker_type=marker_type,
        position_id=order.id,
        symbol=order.symbol,
        amount=order.amount,
    )


def format_tick_payload(
    markers: List[TradeMarker],
    current_price: float,
    timestamp: datetime,
) -> dict:
    """Format tick payload for frontend WebSocket stream."""
    return {
        "type": "tick",
        "timestamp": timestamp.isoformat(),
        "price": current_price,
        "markers": [
            {
                "time": m.time.isoformat(),
                "price": m.price,
                "type": m.marker_type.value,
                "position_id": m.position_id,
                "symbol": m.symbol,
                "amount": m.amount,
                "pnl": m.pnl,
                "labels": m.labels or [],
            }
            for m in markers
        ],
    }