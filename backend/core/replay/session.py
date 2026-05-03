"""Replay Session - State manager for historical replay/backtesting."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Callable, Optional, List, Dict, Any

from core.types import Candle


class ReplayState(str, Enum):
    IDLE = "idle"
    PLAYING = "playing"
    PAUSED = "paused"
    COMPLETED = "completed"


class ReplaySpeed(str, Enum):
    NORMAL = "1x"
    FAST = "2x"
    FAST_2 = "5x"
    FAST_3 = "10x"


SPEED_MULTIPLIERS = {
    ReplaySpeed.NORMAL: 1.0,
    ReplaySpeed.FAST: 2.0,
    ReplaySpeed.FAST_2: 5.0,
    ReplaySpeed.FAST_3: 10.0,
}


@dataclass
class ReplaySession:
    """State manager for replay/backtest sessions."""

    session_id: str
    symbol: str
    timeframe: str
    candles: List[Candle] = field(default_factory=list)
    current_index: int = 0
    play_speed: ReplaySpeed = ReplaySpeed.NORMAL
    state: ReplayState = ReplayState.IDLE

    _tick_callbacks: List[Callable[[Candle, int], None]] = field(default_factory=list)
    _order_callbacks: List[Callable[[Dict[str, Any]], None]] = field(default_factory=list)
    _loop_task: Optional[asyncio.Task] = None
    _candle_interval: float = 0.05

    @property
    def current_candle(self) -> Optional[Candle]:
        if 0 <= self.current_index < len(self.candles):
            return self.candles[self.current_index]
        return None

    @property
    def progress(self) -> float:
        if not self.candles:
            return 0.0
        return self.current_index / len(self.candles)

    @property
    def is_playing(self) -> bool:
        return self.state == ReplayState.PLAYING

    def subscribe_tick(self, callback: Callable[[Candle, int], None]) -> None:
        self._tick_callbacks.append(callback)

    def subscribe_order(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        self._order_callbacks.append(callback)

    def emit_tick(self, candle: Candle, index: int) -> None:
        for cb in self._tick_callbacks:
            try:
                cb(candle, index)
            except Exception:
                pass

    def emit_order_event(self, event: Dict[str, Any]) -> None:
        for cb in self._order_callbacks:
            try:
                cb(event)
            except Exception:
                pass

    async def start(self) -> None:
        if self.state == ReplayState.IDLE:
            self.state = ReplayState.PLAYING
            self._loop_task = asyncio.create_task(self._run_loop())

    async def pause(self) -> None:
        self.state = ReplayState.PAUSED
        if self._loop_task:
            self._loop_task.cancel()
            self._loop_task = None

    async def resume(self) -> None:
        if self.state == ReplayState.PAUSED:
            await self.start()

    async def stop(self) -> None:
        self.state = ReplayState.IDLE
        self.current_index = 0
        if self._loop_task:
            self._loop_task.cancel()
            self._loop_task = None

    async def seek(self, index: int) -> None:
        if 0 <= index < len(self.candles):
            self.current_index = index
            if self.current_candle:
                self.emit_tick(self.current_candle, self.current_index)

    async def set_speed(self, speed: ReplaySpeed) -> None:
        self.play_speed = speed

    async def _run_loop(self) -> None:
        try:
            while self.current_index < len(self.candles) and self.state == ReplayState.PLAYING:
                candle = self.candles[self.current_index]
                self.emit_tick(candle, self.current_index)

                self.current_index += 1

                multiplier = SPEED_MULTIPLIERS.get(self.play_speed, 1.0)
                await asyncio.sleep(self._candle_interval / multiplier)

            if self.current_index >= len(self.candles):
                self.state = ReplayState.COMPLETED

        except asyncio.CancelledError:
            pass
        except Exception:
            self.state = ReplayState.IDLE

    def get_session_info(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "total_candles": len(self.candles),
            "current_index": self.current_index,
            "progress": self.progress,
            "state": self.state.value,
            "speed": self.play_speed.value,
        }