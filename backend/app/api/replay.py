"""Replay API endpoints for backtest control and execution."""

import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

import redis.asyncio as redis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ws.manager import ws_manager, create_tick_payload, create_trade_payload
from core.broker.replay import ReplayBroker
from core.replay.session import ReplaySession, ReplayState, ReplaySpeed
from core.types import Candle, TimeFrame
from core.data.fetcher import HistoricalDataFetcher
from database.manager import DatabaseManager

router = APIRouter(prefix="/replay", tags=["replay"])

_sessions: Dict[str, ReplaySession] = {}
_brokers: Dict[str, ReplayBroker] = {}

_redis_client: Optional[redis.Redis] = None


async def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")
        _redis_client = redis.from_url(redis_url, decode_responses=True)
    return _redis_client


class BacktestRequest(BaseModel):
    symbol: str
    timeframe: str
    start_date: str
    end_date: str
    initial_balance: float = 10000.0
    strategy_code: Optional[str] = None


class BacktestResult(BaseModel):
    session_id: str
    status: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    max_drawdown: float
    equity_curve: List[Dict[str, Any]]


@router.post("/backtest/run")
async def run_static_backtest(request: BacktestRequest) -> BacktestResult:
    """Run instant batch backtest without streaming."""
    session_id = str(uuid.uuid4())
    candles = await _load_candles(request.symbol, request.timeframe, request.start_date, request.end_date)
    if not candles:
        raise HTTPException(status_code=404, detail="No historical data found")

    broker = ReplayBroker(initial_balance=request.initial_balance)
    broker.load_historical_data(request.symbol, candles)
    await broker.connect()

    equity_curve = []
    initial_balance = request.initial_balance
    current_balance = initial_balance

    trades = []
    winning = 0
    losing = 0

    for i, candle in enumerate(candles):
        await broker.process_candle(candle)
        balance = await broker.get_account_balance()
        equity_curve.append({
            "timestamp": candle.timestamp.isoformat(),
            "equity": balance.total_equity,
            "drawdown": (current_balance - balance.total_equity) / current_balance * 100 if current_balance > 0 else 0,
        })
        current_balance = balance.total_equity

    final_balance = await broker.get_account_balance()
    total_pnl = final_balance.total_equity - initial_balance

    equity_values = [e["equity"] for e in equity_curve]
    peak = equity_values[0] if equity_values else initial_balance
    max_dd = 0.0
    for val in equity_values:
        if val > peak:
            peak = val
        dd = (peak - val) / peak * 100 if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd

    await broker.disconnect()

    return BacktestResult(
        session_id=session_id,
        status="completed",
        total_trades=len(trades),
        winning_trades=winning,
        losing_trades=losing,
        win_rate=winning / len(trades) if trades else 0.0,
        total_pnl=total_pnl,
        max_drawdown=max_dd,
        equity_curve=equity_curve,
    )


@router.post("/session/start")
async def start_replay_session(symbol: str, timeframe: str, initial_balance: float = 10000.0) -> Dict[str, Any]:
    """Create and start a new replay session."""
    session_id = str(uuid.uuid4())
    candles = await _load_candles(symbol, timeframe, "2024-01-01", "2024-12-31")

    if not candles:
        raise HTTPException(status_code=404, detail="No historical data found")

    session = ReplaySession(
        session_id=session_id,
        symbol=symbol,
        timeframe=timeframe,
        candles=candles,
    )

    broker = ReplayBroker(initial_balance=initial_balance)
    broker.load_historical_data(symbol, candles)
    await broker.connect()

    _sessions[session_id] = session
    _brokers[session_id] = broker

    async def tick_callback(candle: Candle, index: int):
        balance = await broker.get_account_balance()
        payload = create_tick_payload(
            candle, index, session_id,
            balance.available_balance, balance.unrealized_pnl
        )
        await ws_manager.send_tick(session_id, payload)

    session.subscribe_tick(tick_callback)
    await session.start()

    return {"session_id": session_id, "status": "playing", "total_candles": len(candles)}


@router.post("/session/{session_id}/pause")
async def pause_session(session_id: str) -> Dict[str, Any]:
    if session_id not in _sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    session = _sessions[session_id]
    await session.pause()
    return {"session_id": session_id, "status": "paused"}


@router.post("/session/{session_id}/resume")
async def resume_session(session_id: str) -> Dict[str, Any]:
    if session_id not in _sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    session = _sessions[session_id]
    await session.resume()
    return {"session_id": session_id, "status": "playing"}


@router.post("/session/{session_id}/stop")
async def stop_session(session_id: str) -> Dict[str, Any]:
    if session_id not in _sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    session = _sessions[session_id]
    await session.stop()
    if session_id in _brokers:
        await _brokers[session_id].disconnect()
        del _brokers[session_id]
    return {"session_id": session_id, "status": "stopped"}


@router.post("/session/{session_id}/seek")
async def seek_session(session_id: str, index: int) -> Dict[str, Any]:
    if session_id not in _sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    session = _sessions[session_id]
    await session.seek(index)
    if session_id in _brokers:
        broker = _brokers[session_id]
        if 0 <= index < len(session.candles):
            await broker.process_candle(session.candles[index])
    return {"session_id": session_id, "index": index}


@router.post("/session/{session_id}/speed")
async def set_session_speed(session_id: str, speed: str) -> Dict[str, Any]:
    if session_id not in _sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    session = _sessions[session_id]
    speed_enum = ReplaySpeed(speed) if speed in [s.value for s in ReplaySpeed] else ReplaySpeed.NORMAL
    await session.set_speed(speed_enum)
    return {"session_id": session_id, "speed": speed_enum.value}


@router.get("/session/{session_id}")
async def get_session_info(session_id: str) -> Dict[str, Any]:
    if session_id not in _sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    session = _sessions[session_id]
    info = session.get_session_info()
    if session_id in _brokers:
        broker = _brokers[session_id]
        balance = await broker.get_account_balance()
        info["balance"] = balance.total_equity
        info["unrealized_pnl"] = balance.unrealized_pnl
        info["positions"] = [
            {"id": p.id, "symbol": p.symbol, "side": p.side.value, "amount": p.amount, "entry_price": p.entry_price}
            for p in broker.positions
        ]
    return info


@router.get("/chart/{symbol}")
async def get_chart_data(
    symbol: str,
    timeframe: str = "1h",
    start_date: str = "2024-01-01",
    end_date: str = "2024-12-31",
    limit: int = 1000
) -> Dict[str, Any]:
    """Fetch OHLCV chart data for a given symbol pair (e.g., btcusdt)."""
    print(f"[CHART] Request: symbol={symbol}, timeframe={timeframe}")
    candles = await _load_candles(symbol.upper(), timeframe, start_date, end_date)
    print(f"[CHART] Loaded {len(candles)} candles")
    
    if not candles:
        raise HTTPException(status_code=404, detail="No chart data found")
    
    candles = candles[-limit:] if len(candles) > limit else candles
    
    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "candles": [
            {
                "time": c.timestamp.isoformat(),
                "open": c.open,
                "high": c.high,
                "low": c.low,
                "close": c.close,
                "volume": c.volume,
            }
            for c in candles
        ]
    }


@router.websocket("/ws/{session_id}")
async def websocket_replay(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for real-time tick streaming."""
    await ws_manager.connect(session_id, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            try:
                command = json.loads(data)
                if command.get("action") == "pause":
                    if session_id in _sessions:
                        await _sessions[session_id].pause()
                elif command.get("action") == "resume":
                    if session_id in _sessions:
                        await _sessions[session_id].resume()
                elif command.get("action") == "seek":
                    if session_id in _sessions:
                        await _sessions[session_id].seek(command.get("index", 0))
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(session_id, websocket)


async def _load_candles(symbol: str, timeframe: str, start_date: str, end_date: str) -> List[Candle]:
    """Load historical candles from CCXT, database, or generate sample data."""
    tf_map = {"1m": TimeFrame.M1, "5m": TimeFrame.M5, "15m": TimeFrame.M15, "30m": TimeFrame.M30, "1h": TimeFrame.H1, "4h": TimeFrame.H4, "1d": TimeFrame.D1, "1w": TimeFrame.W1}
    tf = tf_map.get(timeframe, TimeFrame.H1)
    
    try:
        fetcher = HistoricalDataFetcher(exchange_id="binance", testnet=True)
        candles = await fetcher.fetch_all(
            symbol.upper(),
            tf,
            datetime.fromisoformat(start_date),
            datetime.fromisoformat(end_date),
        )
        if candles:
            print(f"[CHART] Fetched {len(candles)} real candles from CCXT")
            return candles
    except Exception as e:
        print(f"[CHART] CCXT fetch failed: {e}")
    
    try:
        from database.manager import DatabaseManager
        db = DatabaseManager("postgresql://localhost:5432/trading", enable_hypertable=False)
        candles = db.get_ohlcv(
            symbol,
            timeframe,
            datetime.fromisoformat(start_date),
            datetime.fromisoformat(end_date),
        )
        if candles:
            return candles
    except Exception:
        pass

    candles = _generate_sample_candles(symbol, timeframe, 1000, start_date, end_date)
    
    return candles


async def _cache_candles(cache_key: str, candles: List[Candle]) -> None:
    """Cache candles to Redis with TTL."""
    r = await get_redis()
    data = json.dumps([
        {
            "time": c.timestamp.isoformat(),
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        for c in candles
    ])
    await r.setex(cache_key, 3600, data)  # 1 hour TTL


def _generate_sample_candles(symbol: str, timeframe: str, count: int, start_date: str = None, end_date: str = None) -> List[Candle]:
    """Generate sample candles for testing."""
    import random
    base_price = 40000.0 if "BTC" in symbol else 100.0
    candles = []
    
    if start_date:
        base_time = datetime.fromisoformat(start_date)
    else:
        base_time = datetime.now()
    
    interval_hours = {"1m": 1/60, "5m": 5/60, "15m": 15/60, "30m": 30/60, "1h": 1, "2h": 2, "4h": 4, "6h": 6, "12h": 12, "1D": 24, "1W": 24*7, "1M": 24*30}.get(timeframe, 1)
    interval_delta = timedelta(hours=interval_hours)
    
    for i in range(count):
        change = random.uniform(-0.02, 0.02)
        close = base_price * (1 + change)
        open_price = base_price * (1 + random.uniform(-0.01, 0.01))
        high = max(open_price, close) * (1 + random.uniform(0, 0.005))
        low = min(open_price, close) * (1 - random.uniform(0, 0.005))

        candles.append(Candle(
            timestamp=base_time,
            open=open_price,
            high=high,
            low=low,
            close=close,
            volume=random.uniform(100, 1000),
        ))
        base_time += interval_delta
        base_price = close

    return candles