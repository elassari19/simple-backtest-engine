"""WebSocket Manager for real-time tick streaming."""

import asyncio
import json
from typing import Dict, Set, List, Any
from fastapi import WebSocket

from core.types import Candle


class ConnectionManager:
    """Manages WebSocket connections for replay tick streaming."""

    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}

    async def connect(self, session_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        if session_id not in self.active_connections:
            self.active_connections[session_id] = set()
        self.active_connections[session_id].add(websocket)

    def disconnect(self, session_id: str, websocket: WebSocket) -> None:
        if session_id in self.active_connections:
            self.active_connections[session_id].discard(websocket)
            if not self.active_connections[session_id]:
                del self.active_connections[session_id]

    async def send_tick(self, session_id: str, data: Dict[str, Any]) -> None:
        if session_id in self.active_connections:
            disconnected = set()
            for websocket in self.active_connections[session_id]:
                try:
                    await websocket.send_json(data)
                except Exception:
                    disconnected.add(websocket)
            for ws in disconnected:
                self.disconnect(session_id, ws)

    async def broadcast(self, session_id: str, message: str) -> None:
        if session_id in self.active_connections:
            disconnected = set()
            for websocket in self.active_connections[session_id]:
                try:
                    await websocket.send_text(message)
                except Exception:
                    disconnected.add(websocket)
            for ws in disconnected:
                self.disconnect(session_id, ws)


ws_manager = ConnectionManager()


def create_tick_payload(candle: Candle, index: int, session_id: str, balance: float = 0.0, pnl: float = 0.0) -> Dict[str, Any]:
    """Format tick payload for frontend."""
    return {
        "type": "tick",
        "session_id": session_id,
        "index": index,
        "timestamp": candle.timestamp.isoformat(),
        "open": candle.open,
        "high": candle.high,
        "low": candle.low,
        "close": candle.close,
        "volume": candle.volume,
        "balance": balance,
        "unrealized_pnl": pnl,
    }


def create_trade_payload(order_data: Dict[str, Any]) -> Dict[str, Any]:
    """Format trade event payload for frontend."""
    return {
        "type": "trade",
        "event": order_data,
    }